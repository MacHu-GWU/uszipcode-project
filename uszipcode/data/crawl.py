# -*- coding: utf-8 -*-

"""
Run one crawler: fetch (cached) -> parse (offline) -> each claimed Field reads its
value from the source rows -> check the output contract -> write.

The output contract (rules D1-D9) is checked before anything is written; on any
error the previous output stays. A crawler output is ``<name>.csv`` (header
``zipcode`` + the claimed Fields, one row per ZIP in the source, sorted, NULL =
empty cell; a history crawler has ``zipcode,year`` and one row per ZIP and year)
plus ``<name>.json`` (counts and the manifest of the downloads).
Keys are normalized with ``normalize_zip``; keys that are not ZIPs (``00000``,
``99999``, text) are skipped and counted.
"""

import collections
import collections.abc
import csv
import json
import math
import os
from collections.abc import Iterable, Sequence
from typing import Any

from .zipcodes import normalize_zip
from . import fetch
from .core import ContractError, Crawler, Field, Paths, PipelineError
from .files import replace

MAX_LISTED = 20
MAX_CELL_CHARS = 1 << 26  # a text value may be long (a GeoJSON boundary); the csv module allows 131,072 by default


def _null(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def coerce(field: Field, value):
    """
    Check ``value`` against the Field's dtype and the limits of its validator. Returns ``(value, error)``;
    error is ``(rule, short text)`` or None.
    """
    if _null(value):
        return None, None
    if field.dtype is int:
        if isinstance(value, bool) or not isinstance(value, int):
            return None, ("D3", "%r is not an int" % (value,))
    elif field.dtype is float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None, ("D3", "%r is not a float" % (value,))
        value = float(value)
        if math.isnan(value) or math.isinf(value):
            return None, ("D6", "%r is not a finite number" % (value,))
    elif not isinstance(value, str):
        return None, ("D3", "%r is not a str" % (value,))
    else:
        value = value.strip()
    problem = field.validator.problem(value) if field.validator else None
    return value, ("D8", problem) if problem else None


def _too_few_values(field: Field, values: Iterable[tuple[Any, Any]]) -> list[str]:
    """D9, from the ``(key, value)`` of every row. A history Field needs enough values in every year."""
    needed = field.validator.min_values if field.validator else 0
    counts = collections.Counter()
    if needed:
        for key, value in values:
            counts["" if isinstance(key, str) else " of %d" % key[1]] += value is not None
    return ["[D9] Field %r has %s values%s, but its validator expects at least %s: the source may be incomplete"
            % (field.name, format(n, ","), year, format(needed, ",")) for year, n in sorted(counts.items()) if n < needed]


def _year(value) -> int | None:
    try:
        year = int(value)
    except (TypeError, ValueError):
        return None
    return year if 1900 <= year <= 2100 else None


def _label(key) -> str:
    return "zipcode %s, year %d" % key if isinstance(key, tuple) else "zipcode %s" % key


def check_rows(crawler: Crawler, catalog: dict[str, Field],
               rows: Iterable) -> tuple[list[tuple], dict]:
    """
    Let each claimed Field read its value from the source rows of ``parse()`` and apply rules D1-D9.
    Returns ``(records, stats)``: records are ``(key, [value per claimed Field])`` sorted by key; the key
    is the zipcode, or ``(zipcode, year)`` for a history crawler.
    """
    claims = list(crawler.fields)
    errors, records, first_row = [], {}, {}
    skipped, skipped_examples, n_rows = 0, [], 0
    for i, row in enumerate(rows, start=1):
        n_rows += 1
        if not (isinstance(row, tuple) and len(row) == 2 and isinstance(row[1], collections.abc.Mapping)):
            errors.append("row %d: parse() must yield (zipcode, {column: value}), got %r" % (i, row))
            continue
        key, source_row = row
        z = normalize_zip(key)
        if z is None:
            skipped += 1
            if len(skipped_examples) < 5:
                skipped_examples.append(str(key))
            continue
        if crawler.history:
            year = _year(source_row.get("year"))
            if year is None:
                errors.append("[D7] row %d, zipcode %s: a history source row needs a year, got %r"
                              % (i, z, source_row.get("year")))
                continue
            z = (z, year)
        if z in records:
            errors.append("[D1] row %d: %s appears again (first at row %d): aggregate multi-row sources in parse()"
                          % (i, _label(z), first_row[z]))
            continue
        out = []
        for name in claims:
            try:
                raw_value = catalog[name].extract(source_row)
            except Exception as e:  # the source column is gone, or a value cannot be converted
                errors.append("[D2] row %d, %s, field %s: cannot read it from the source row: %s: %s"
                              % (i, _label(z), name, type(e).__name__, e))
                out.append(None)
                continue
            value, error = coerce(catalog[name], raw_value)
            if error:
                errors.append("[%s] row %d, %s, field %s: %s" % (error[0], i, _label(z), name, error[1]))
            out.append(value)
        records[z], first_row[z] = out, i
    if n_rows == 0 or (not records and not errors):
        errors.append("[D5] parse() returned no usable rows (%d rows, %d skipped keys)" % (n_rows, skipped))
    non_null = {name: sum(1 for vals in records.values() if vals[j] is not None) for j, name in enumerate(claims)}
    if records:
        for j, name in enumerate(claims):
            if non_null[name] == 0:
                errors.append("[D4] Field %r is NULL in every row: the source probably changed its header" % name)
            else:
                errors += _too_few_values(catalog[name], ((key, vals[j]) for key, vals in records.items()))
    if errors:
        lines = errors[:MAX_LISTED]
        if len(errors) > MAX_LISTED:
            lines.append("... and %d more" % (len(errors) - MAX_LISTED))
        raise ContractError("crawler %r: output contract failed: %d problem(s)\n  %s"
                            % (crawler.name, len(errors), "\n  ".join(lines)))
    stats = {"rows": len(records), "skipped_keys": skipped, "skipped_examples": skipped_examples,
             "non_null": non_null}
    return sorted(records.items()), stats


def write_csv(path: str, header: list[str], rows: Iterable[Sequence]) -> None:
    """
    UTF-8 without BOM, ``\\n`` line endings, written through ``.part`` + ``replace``.
    A cell: NULL -> empty, int -> str(), float -> repr() (round-trips exactly), str as is.
    """
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    part = path + ".part"
    with open(part, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(header)
        for row in rows:  # not a function per cell: this loop runs once per cell of the database
            writer.writerow(["" if v is None else repr(v) if v.__class__ is float else str(v) for v in row])
    replace(part, path)


def write_json(path: str, data: dict, sort_keys: bool = True) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    part = path + ".part"
    with open(part, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2, sort_keys=sort_keys)
        fh.write("\n")
    replace(part, path)


def output_paths(crawler: Crawler, out_dir: str) -> tuple[str, str]:
    return os.path.join(out_dir, crawler.name + ".csv"), os.path.join(out_dir, crawler.name + ".json")


def key_columns(crawler: Crawler) -> list[str]:
    return ["zipcode", "year"] if crawler.history else ["zipcode"]


def write_output(crawler: Crawler, records, meta: dict, out_dir: str) -> str:
    csv_path, json_path = output_paths(crawler, out_dir)
    write_csv(csv_path, key_columns(crawler) + list(crawler.fields),
              ((list(key) if isinstance(key, tuple) else [key]) + vals for key, vals in records))
    write_json(json_path, meta)
    return csv_path


def read_output(crawler: Crawler, catalog: dict[str, Field],
                out_dir: str) -> dict[Any, dict[str, Any]]:
    """
    ``{key: {field: value}}`` from ``<name>.csv`` (the key is the zipcode, or ``(zipcode, year)`` for a
    history crawler); checks it against the crawler's current claims (B1-B3).
    """
    csv_path, json_path = output_paths(crawler, out_dir)
    for p in (csv_path, json_path):
        if not os.path.exists(p):
            raise PipelineError("[B1] crawler output missing: %s; run: mise run crawler-%s" % (p, crawler.name))
    keys = key_columns(crawler)
    expected = keys + list(crawler.fields)
    names = list(crawler.fields)
    dtypes = [catalog[name].dtype for name in names]
    out = {}
    csv.field_size_limit(max(csv.field_size_limit(), MAX_CELL_CHARS))
    with open(csv_path, encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, [])
        if header != expected:
            raise ContractError('[B2] crawler output %s is stale: its header is "%s" but %s claims "%s"; run: mise run crawler-%s'
                                % (csv_path, ",".join(header), crawler.name, ",".join(crawler.fields), crawler.name))
        for line, row in enumerate(reader, start=2):
            key = None
            if len(row) == len(expected):  # an empty line is a row without cells
                key = row[0] if not crawler.history else (row[0], _year(row[1]))
            if key is None or not _is_written_zip(row[0]) or key in out or (crawler.history and key[1] is None):
                raise ContractError("[B3] %s line %d: not a valid row: %r" % (csv_path, line, row))
            cells = row[len(keys):]
            try:
                out[key] = {name: None if cell == "" else dtype(cell) for name, dtype, cell in zip(names, dtypes, cells)}
            except ValueError:
                name, dtype, cell = next((n, d, c) for n, d, c in zip(names, dtypes, cells) if not _converts(d, c))
                raise ContractError("[B3] %s line %d: %r is not a valid %s for field %s"
                                    % (csv_path, line, cell, dtype.__name__, name)) from None
    return out


def _is_written_zip(value: str) -> bool:
    """Same as ``normalize_zip(value) == value``, for the zipcodes this module wrote; cheaper on large outputs."""
    return len(value) == 5 and value.isdigit() and value not in ("00000", "99999")


def _converts(dtype: type, cell: str) -> bool:
    try:
        dtype(cell) if cell != "" else None
    except ValueError:
        return False
    return True


def read_meta(crawler: Crawler, out_dir: str) -> dict:
    with open(output_paths(crawler, out_dir)[1], encoding="utf-8") as fh:
        return json.load(fh)


def check_downloads(crawler: Crawler, meta: dict, out_dir: str) -> None:
    """B2: the output was made from the files the crawler declares now (a new year changes the URLs)."""
    made_from = {filename: entry.get("url") for filename, entry in meta.get("downloads", {}).items()}
    declared = {d.filename: d.url for d in crawler.downloads}
    changed = sorted(f for f in set(made_from) | set(declared) if made_from.get(f) != declared.get(f))
    if changed:
        raise ContractError("[B2] crawler output %s is stale: %s declares other downloads now (%s); run: mise run crawler-%s"
                            % (output_paths(crawler, out_dir)[0], crawler.name, ", ".join(changed), crawler.name))


def _claims(crawler: Crawler, catalog: dict[str, Field]) -> list[dict]:
    return [{"name": n, "dtype": catalog[n].dtype.__name__} for n in crawler.fields]


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def changes_between(old: Iterable[tuple[Any, Sequence]], new: dict[Any, Sequence], names: Sequence[str]) -> dict:
    """
    How the rows ``new`` differ from the rows ``old``, both as key and values in the order of ``names`` (the
    values of both as tuples, or of both as lists):

    - ``new``, ``gone``: the number of rows only in ``new``, and only in ``old``;
    - ``values``: for every name with changes, how many values of the other rows changed, the most first;
    - ``examples``: one change per such name, ``(key, before, after)``: the largest change of a number, or else
      (text, or from or to NULL) the change with the smallest key.

    ``old`` is read once, so it can be a generator over a large table.
    """
    changed, best, both, gone = collections.Counter(), {}, 0, 0
    for key, before in old:
        if key not in new:
            gone += 1
            continue
        both += 1
        after = new[key]
        if before == after:
            continue
        for name, x, y in zip(names, before, after):
            if x != y:
                changed[name] += 1
                size = abs(y - x) if _is_number(x) and _is_number(y) else -1
                if name not in best or size > best[name][0] or (size == best[name][0] and key < best[name][1]):
                    best[name] = (size, key, x, y)
    order = sorted((name for name in names if changed[name]), key=lambda name: -changed[name])
    return {"new": len(new) - both, "gone": gone, "values": {name: changed[name] for name in order},
            "examples": {name: best[name][1:] for name in order}}


def _changes(crawler: Crawler, catalog: dict[str, Field], records: Sequence[tuple], out_dir: str) -> dict | None:
    """How ``records`` differ from the output on disk (see ``changes_between``). None if there is no output of
    these Fields yet."""
    try:
        old = read_output(crawler, catalog, out_dir)
    except PipelineError:
        return None
    return changes_between(((key, tuple(row.values())) for key, row in old.items()),
                           {key: tuple(values) for key, values in records}, crawler.fields)


def _is_current(crawler: Crawler, catalog: dict[str, Field], downloads: dict, out_dir: str) -> bool:
    """Whether the output on disk was made from these very downloads, for the Fields claimed now."""
    if not all(os.path.exists(p) for p in output_paths(crawler, out_dir)):
        return False
    meta = read_meta(crawler, out_dir)
    return meta.get("downloads") == downloads and meta.get("fields") == _claims(crawler, catalog)


def run_crawler(crawler: Crawler, fields: Sequence[Field], paths: Paths,
                refresh: bool = False, force: bool = False) -> dict:
    """
    Fetch, parse, check and write one crawler. Returns a summary for the CLI. With ``refresh``, a crawler
    whose files did not change at the source is not run again: its output stays.
    """
    catalog = {f.name: f for f in fields}
    cached = fetch.manifest_entries(crawler, paths.cache_dir)
    files, requests = fetch.fetch_all(crawler, paths.cache_dir, refresh=refresh, force=force)
    downloads = fetch.manifest_entries(crawler, paths.cache_dir)
    summary = {"crawler": crawler.name, "requests": requests, "files": len(files), "ran": True,
               "downloaded": sum(1 for filename, entry in downloads.items() if cached.get(filename) != entry),
               "fetched": sorted({e.get("fetched_at_utc", "")[:10] for e in downloads.values()})}
    if refresh and not force and _is_current(crawler, catalog, downloads, paths.crawler_out_dir):
        meta = read_meta(crawler, paths.crawler_out_dir)
        return dict(summary, ran=False, rows=meta["rows"], skipped_keys=meta["skipped_keys"],
                    path=output_paths(crawler, paths.crawler_out_dir)[0])
    try:
        records, stats = check_rows(crawler, catalog, crawler.parse(files))
    except PipelineError:
        raise
    except Exception as e:  # a parser bug or a changed source format
        raise ContractError("crawler %r: parse() failed: %s: %s" % (crawler.name, type(e).__name__, e)) from e
    changes = _changes(crawler, catalog, records, paths.crawler_out_dir)
    meta = dict(stats, crawler=crawler.name, fields=_claims(crawler, catalog), downloads=downloads)
    path = write_output(crawler, records, meta, paths.crawler_out_dir)
    return dict(summary, rows=stats["rows"], skipped_keys=stats["skipped_keys"], path=path, changes=changes)
