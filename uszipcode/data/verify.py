# -*- coding: utf-8 -*-

"""
Are the values right? ``verify`` compares, ZIP by ZIP, what a crawler wrote with a second
official source: the ``Reference`` of the Field, in ``references/``.

The checks of ``crawl`` find a broken column (another unit, half a file). They cannot find a
wrong one: the next column of the table, last year's file, or values one row off all have
the right type and size. A second source can.

A history Field is compared in its latest year: a Reference has one value per ZIP.

Where the second source has no value for a Field but a limit (a point for the edge of a box), the
value here must be on the right side of it.
"""

import dataclasses
from collections.abc import Mapping, Sequence

from . import fetch
from .core import Crawler, Field, Paths, Reference, history_column
from .crawl import check_downloads, check_rows, read_meta, read_output

CACHE_PREFIX = "verify-"
MAX_LISTED = 5
AT_MOST, AT_LEAST = "at most", "at least"  # the value here, compared with a limit there


@dataclasses.dataclass(frozen=True)
class Result:
    """One column of the database compared with its reference."""

    column: str
    crawler: str
    compared: int  # ZIPs with a value here or there
    differences: tuple[tuple, ...]  # (zipcode, value here, value there) of those that do not agree, the largest first
    min_agreement: float
    limit: str = ""  # AT_MOST or AT_LEAST where the value there is a limit, not the value

    @property
    def agreement(self) -> float:
        return 1 - len(self.differences) / self.compared if self.compared else 0.0

    @property
    def passed(self) -> bool:
        return self.agreement >= self.min_agreement


def limit_of(reference: Reference, name: str) -> str:
    """``AT_MOST`` or ``AT_LEAST`` if the Reference has a limit for this Field, "" if it has the value itself."""
    return AT_MOST if name in reference.at_most else AT_LEAST if name in reference.at_least else ""


def agree(here, there, tolerance: float, limit: str = "") -> bool:
    """Whether the value here fits the value there: the same within ``tolerance``, or on the right side of a limit."""
    if here is None or there is None:
        return False
    if limit:
        return here <= there if limit == AT_MOST else here >= there
    return here == there or (tolerance > 0 and abs(here - there) <= tolerance * abs(there))


def _size(difference: tuple) -> tuple:
    """Sorts the differences: first a value on one side only, then by the difference as a share of the reference."""
    zipcode, here, there = difference
    if here is None or there is None or not isinstance(there, (int, float)):
        return 0, 0, zipcode
    return 1, -abs(here - there) / (abs(there) or 1), zipcode


def compare(here: Mapping, there: Mapping, tolerance: float, limit: str = "") -> tuple[int, tuple]:
    """``(ZIPs compared, differences)`` of two ``{zipcode: value}``; a ZIP without a value on both sides is left out."""
    zipcodes = [z for z in here.keys() | there.keys() if not (here.get(z) is None and there.get(z) is None)]
    different = ((z, here.get(z), there.get(z)) for z in zipcodes if not agree(here.get(z), there.get(z), tolerance, limit))
    return len(zipcodes), tuple(sorted(different, key=_size))


def _reference_values(reference: Reference, catalog: Mapping[str, Field], cache_dir: str) -> dict[str, dict]:
    """``{Field: {zipcode: value}}`` of the second source: downloaded, parsed and checked like that of a crawler."""
    source = Crawler(CACHE_PREFIX + reference.name, tuple(reference.values), reference.downloads, reference.parse)
    files, _ = fetch.fetch_all(source, cache_dir)
    fields = {name: dataclasses.replace(catalog[name], extract=extract, validator=None)
              for name, extract in reference.values.items()}
    records, _ = check_rows(source, fields, reference.parse(files))
    return {name: {z: values[i] for z, values in records} for i, name in enumerate(reference.values)}


def _output_values(crawler: Crawler, catalog: Mapping[str, Field], out_dir: str) -> tuple[dict[str, dict], int | None]:
    """``({Field: {zipcode: value}}, year)`` of the output of a crawler, which must be up to date (B1-B3)."""
    rows = read_output(crawler, catalog, out_dir)
    check_downloads(crawler, read_meta(crawler, out_dir), out_dir)
    year = max((y for _, y in rows), default=None) if crawler.history else None
    if crawler.history:
        rows = {z: row for (z, y), row in rows.items() if y == year}
    return {name: {z: row[name] for z, row in rows.items()} for name in crawler.fields}, year


def verify(reference: Reference, fields: Sequence[Field], history_fields: Sequence[Field],
           crawlers: Sequence[Crawler], paths: Paths) -> list[Result]:
    """Compare every column that ``reference`` has values for: those of the table, then those of its history."""
    catalogs = {False: {f.name: f for f in fields}, True: {f.name: f for f in history_fields}}
    there = _reference_values(reference, {**catalogs[True], **catalogs[False]}, paths.cache_dir)
    results = []
    for crawler in sorted(crawlers, key=lambda c: c.history):
        names = [name for name in reference.values if name in crawler.fields]
        if not names:
            continue
        catalog = catalogs[crawler.history]
        here, year = _output_values(crawler, catalog, paths.crawler_out_dir)
        for name in names:
            limit = limit_of(reference, name)
            compared, differences = compare(here[name], there[name], reference.tolerance, limit)
            column = "%s, %d" % (history_column(catalog[name]), year) if crawler.history else name
            results.append(Result(column, crawler.name, compared, differences, reference.min_agreement, limit))
    return results


def _percent(share: float) -> str:
    """Rounded down, so that 99.999% does not read as 100%."""
    return "%.2f%%" % (int(share * 10000 + 1e-9) / 100)


def _value(value) -> str:
    return "no value" if value is None else str(value)


def describe(reference: Reference, results: Sequence[Result]) -> str:
    """The report for one Reference."""
    within = " within %g%%" % (100 * reference.tolerance) if reference.tolerance else ""
    lines = []
    for r in results:
        fit = "are %s the value there" % r.limit if r.limit else "agree" + within
        lines.append("%-6s %s (%s): %s of %s ZIPs %s, %s; needed: %s" % (
            "OK" if r.passed else "FAILED", r.column, r.crawler, format(r.compared - len(r.differences), ","),
            format(r.compared, ","), fit, _percent(r.agreement), _percent(r.min_agreement)))
        if r.differences:
            lines.append("       largest differences, here / there: " + "; ".join(
                "%s %s / %s" % (z, _value(here), _value(there)) for z, here, there in r.differences[:MAX_LISTED]))
    lines.append("       compared with: %s" % reference.description)
    return "\n".join(lines)
