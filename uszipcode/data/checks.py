# -*- coding: utf-8 -*-

"""
The checks that tie the Field catalog, the crawlers and ``mise.toml`` together.

``validate()`` collects every problem instead of stopping at the first one. Each
problem is one sentence ``[ID] what is wrong: how to fix it``. Importing a module
validates nothing; ``check``, ``crawl`` and ``build`` call ``require_valid()`` first.

Rules: F1-F11 Fields, C1-C9 crawlers, K1-K5 claims (every Field claimed exactly
once, or derived from earlier Fields), V1-V3 references, M0-M2 mise tasks (every
crawler has ``crawler-<name>`` and vice versa), L1 (every module of ``fields/``,
``crawlers/`` and ``references/`` is listed in its ``MODULES``).
"""

import collections
import difflib
import os
import pkgutil
import re
import urllib.parse
from collections.abc import Iterable, Sequence

from .core import Crawler, Download, Field, Reference, RegistryError, SQL_TYPES, history_column

MAIN_CATALOG, HISTORY_CATALOG = "FIELDS", "HISTORY_FIELDS"
MAIN_KEY, HISTORY_KEY = ("zipcode",), ("zipcode", "year")
TASK_PREFIX = "crawler-"
MAX_DOWNLOADS = 100
SQLITE_MAX_COLUMNS = 2000  # the default SQLITE_MAX_COLUMN, including the zipcode column
FIELD_NAME = re.compile(r"^[a-z][a-z0-9_]{0,59}$")
CRAWLER_NAME = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
FILENAME = re.compile(r"^[A-Za-z0-9._-]{1,60}$")
SECRET_PARAMS = {"key", "token", "api_key", "apikey", "access_token"}


def task_command(name: str) -> str:
    """The command a ``crawler-<name>`` mise task must run."""
    return "python -m uszipcode.data crawl " + name


def task_block(name: str) -> str:
    return '[tasks.%s%s]\nrun = "%s"' % (TASK_PREFIX, name, task_command(name))


def owners(crawlers: Sequence[Crawler]) -> dict[str, str]:
    """Field name -> name of the crawler that claims it."""
    return {f: c.name for c in crawlers for f in c.fields}


def crawlers_of(name: str, fields: Sequence[Field], crawlers: Sequence[Crawler]) -> list[Crawler]:
    """
    The crawlers behind a name: the crawler itself, or those that fill a Field. A Field may have a history
    with the same name, and a derived Field has the crawlers of its inputs.
    """
    found = [c for c in crawlers if c.name == name or name in c.fields]
    for source in (i for f in fields if f.name == name for i in f.inputs):
        found += [c for c in crawlers_of(source, fields, crawlers) if c not in found]
    return found


def _did_you_mean(word: str, options: Iterable[str]) -> str:
    close = difflib.get_close_matches(word, list(options), n=1)
    return " (did you mean %r?)" % close[0] if close else ""


def _check_fields(fields: Sequence[Field], catalog: str = MAIN_CATALOG) -> list[str]:
    problems, seen = [], set()
    key = HISTORY_KEY if catalog == HISTORY_CATALOG else MAIN_KEY
    for f in fields:
        if not FIELD_NAME.match(f.name or ""):
            problems.append("[F1] Field name %r is not snake_case (a-z, 0-9, _; starts with a letter): rename it." % f.name)
        if f.name in key:
            problems.append("[F2] Field name %r is reserved for the primary key: rename the Field." % f.name)
        if f.name in seen:
            problems.append("[F3] Field %r is defined twice in %s: keep one." % (f.name, catalog))
        seen.add(f.name)
        if f.dtype not in SQL_TYPES:
            problems.append("[F4] Field %r has dtype %s: use int, float or str." % (f.name, getattr(f.dtype, "__name__", f.dtype)))
        if not (f.description or "").strip():
            problems.append('[F5] Field %r has an empty description: describe it (say "ZCTA" for Census values).' % f.name)
        if not callable(f.extract):
            problems.append("[F6] Field %r has no extract function: say how to read it from a source row." % f.name)
        if f.inputs and catalog == HISTORY_CATALOG:
            problems.append("[K5] Field %r of %s is derived: derived Fields belong to FIELDS." % (f.name, catalog))
        if f.compressed and (f.dtype is not str or catalog == HISTORY_CATALOG):
            problems.append("[F8] Field %r is compressed: only a str Field of FIELDS can be compressed." % f.name)
        if f.simple and catalog == HISTORY_CATALOG:
            problems.append("[F10] History Field %r is marked simple: the simple release has only Fields of FIELDS." % f.name)
        problems += ["[F11] The validator of Field %r %s." % (f.name, p) for p in _validator_problems(f)]
    return problems


def _validator_problems(field: Field) -> list[str]:
    v = field.validator
    if v is None:
        return []
    problems = []
    if (v.low, v.high) != (None, None) and field.dtype not in (int, float):
        problems.append("has limits: only an int or float Field can have them")
    if v.low is not None and v.high is not None and v.low > v.high:
        problems.append("allows no value: low %s is above high %s" % (v.low, v.high))
    if v.min_values and field.inputs:
        problems.append("has min_values: a derived Field has as many values as the PK set of a build allows")
    return problems


def _check_columns(fields: Sequence[Field], history_fields: Sequence[Field]) -> list[str]:
    """The database has one table: ``zipcode``, the Fields, and one column per history Field."""
    problems = []
    names = {f.name for f in fields}
    for f in history_fields:
        if history_column(f) in names:
            problems.append("[F9] History Field %r is the column %r of the database, which is also a Field of FIELDS: "
                            "rename one." % (f.name, history_column(f)))
    columns = len(MAIN_KEY) + len(fields) + len(history_fields)
    if columns > SQLITE_MAX_COLUMNS:
        problems.append("[F7] The database would have %d columns (zipcode, %d Fields, %d history Fields), "
                        "but SQLite allows %d: remove Fields." % (columns, len(fields), len(history_fields), SQLITE_MAX_COLUMNS))
    return problems


def _check_downloads(owner: str, downloads: Sequence[Download]) -> list[str]:
    """C5-C7, for the files of a crawler and those of a reference."""
    problems = []
    filenames = collections.Counter(d.filename for d in downloads)
    for d in downloads:
        if not FILENAME.match(d.filename or ""):
            problems.append("[C5] %s: download filename %r must be 1-60 characters of A-Z a-z 0-9 . _ -." % (owner, d.filename))
    for fn, n in filenames.items():
        if n > 1:
            problems.append("[C5] %s: download filename %r is used %d times: filenames must be unique." % (owner, fn, n))
    for d in downloads:
        parts = urllib.parse.urlsplit(d.url or "")
        if parts.scheme != "https":
            problems.append("[C6] %s: URL %s must start with https://." % (owner, d.url))
        params = {k.lower() for k, _ in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)}
        leaked = sorted(params & SECRET_PARAMS)
        if leaked:
            problems.append("[C6] %s: URL %s has a %s parameter: put the secret in Download.secret, never in the URL."
                            % (owner, d.url, "/".join(leaked)))
        s = d.secret
        if s is not None:
            if bool(s.query_param) == bool(s.bearer):
                problems.append("[C7] %s: the Secret of %r must set exactly one of query_param or bearer." % (owner, d.filename))
            if not (s.file or "").startswith("~/"):
                problems.append("[C7] %s: the Secret file %r must be in the home folder (start with ~/)." % (owner, s.file))
    return problems


def _check_crawlers(crawlers: Sequence[Crawler]) -> list[str]:
    problems = []
    names = collections.Counter(c.name for c in crawlers)
    for name, n in names.items():
        if n > 1:
            problems.append("[C2] Crawler name %r is used %d times: names must be unique." % (name, n))
    url_users = collections.defaultdict(list)
    for c in crawlers:
        if not CRAWLER_NAME.match(c.name or "") or len(c.name) > 30:
            problems.append("[C1] Crawler name %r is not kebab-case (a-z, 0-9, single dashes, at most 30 characters): rename it." % c.name)
        if not c.fields:
            problems.append("[C3] Crawler %r claims no Fields: add at least one." % c.name)
        if not (1 <= len(c.downloads) <= MAX_DOWNLOADS):
            problems.append("[C4] Crawler %r declares %d downloads (allowed 1 to %d): a crawler downloads whole files, never one request per ZIP."
                            % (c.name, len(c.downloads), MAX_DOWNLOADS))
        problems += _check_downloads("Crawler %r" % c.name, c.downloads)
        for d in c.downloads:
            url_users[d.url].append(c)
        for e in c.editions:
            if not any(d.url.startswith(e.url_of(e.year)) for d in c.downloads):
                problems.append("[C9] Crawler %r: no download is the edition %d of %r (%s): give the edition and the download the same year and URL."
                                % (c.name, e.year, e.name, e.url_of(e.year)))
            if e.url_of(e.year) == e.url_of(e.year + 1):
                problems.append("[C9] Crawler %r: the URL of %r is the same for every year: write {year} or {yy:02d} in it." % (c.name, e.name))
    for url, users in url_users.items():
        names = sorted({c.name for c in users})
        # a history crawler cannot claim Fields of the main table, so it may download a file of one other crawler too
        pair = len(names) == 2 and len({c.history for c in users}) == 2
        if len(names) > 1 and not pair:
            problems.append("[C8] URL %s is downloaded by both %s: one source, one crawler." % (url, " and ".join(repr(n) for n in names)))
    return problems


def _check_claims(fields: Sequence[Field], crawlers: Sequence[Crawler],
                  catalog_name: str = MAIN_CATALOG) -> list[str]:
    problems = []
    catalog = [f.name for f in fields]
    known = set(catalog)
    derived = {f.name: f for f in fields if f.inputs}
    kind = "history crawler" if catalog_name == HISTORY_CATALOG else "crawler"
    claims = collections.defaultdict(list)
    for c in crawlers:
        for name in c.fields:
            if name in known:
                claims[name].append(c.name)
            else:
                problems.append("[K1] Crawler %r claims %r, which is not in %s%s: add the Field's module to fields/ or fix the name."
                                % (c.name, name, catalog_name, _did_you_mean(name, catalog)))
    for name in dict.fromkeys(catalog):  # catalog order, without duplicates
        claimants = claims.get(name, [])
        if name in derived:
            if claimants:
                problems.append("[K4] Field %r is derived from %s: no crawler may claim it (%s does)."
                                % (name, ", ".join(derived[name].inputs), ", ".join(claimants)))
        elif len(claimants) > 1:
            problems.append("[K2] Field %r is claimed %d times (%s): exactly one crawler may claim it."
                            % (name, len(claimants), ", ".join(claimants)))
        elif not claimants:
            problems.append("[K3] Field %r is not claimed by any %s: add it to one %s's fields." % (name, kind, kind))
    if catalog_name == MAIN_CATALOG:
        for i, f in enumerate(fields):
            earlier = catalog[:i]
            for name in f.inputs:
                if name not in earlier:
                    problems.append("[K5] Field %r is derived from %r, which is not a Field before it in FIELDS%s: "
                                    "derive only from earlier Fields." % (f.name, name, _did_you_mean(name, earlier)))
    return problems


def _check_references(references: Sequence[Reference], crawlers: Sequence[Crawler],
                      fields: Sequence[Field] = ()) -> list[str]:
    problems = []
    known = [*owners(crawlers), *(f.name for f in fields if f.inputs)]
    for r in references:
        for name in r.values:
            if name not in known:
                problems.append("[V1] Reference %r has values for %r, which no crawler fills and which is not derived%s: "
                                "fix the name." % (r.name, name, _did_you_mean(name, known)))
        # of a derived Field: the files of the crawlers of its inputs
        own = {d.url for name in r.values for c in crawlers_of(name, fields, crawlers) for d in c.downloads}
        problems += ["[V2] Reference %r downloads %s, which the crawler reads too: a file cannot verify itself, use another source."
                     % (r.name, d.url) for d in r.downloads if d.url in own]
        if not (r.values and r.downloads and 0 <= r.tolerance < 1 and 0 < r.min_agreement <= 1):
            problems.append("[V3] Reference %r needs values, downloads, a tolerance from 0 to below 1 and a min_agreement above 0 up to 1."
                            % r.name)
        limits = (*r.at_most, *r.at_least)
        for name in dict.fromkeys(limits):
            if name not in r.values or limits.count(name) > 1:
                problems.append("[V3] Reference %r names a limit (at_most, at_least) for %r: a limit is for a Field of its values, "
                                "and a Field has one." % (r.name, name))
        problems += ["[V3] Reference %r names a measure for %r: a measure is for a Field of its values." % (r.name, name)
                     for name in r.measure if name not in r.values]
        problems += _check_downloads("Reference %r" % r.name, r.downloads)
    return problems


def _load_toml(path: str):
    try:
        import tomllib  # Python 3.11+
    except ImportError:  # pragma: no cover
        return None, "[M0] mise.toml cannot be checked: Python 3.11 or newer is needed (tomllib)."
    if not os.path.exists(path):
        return None, "[M0] mise.toml not found at %s: create it (see uszipcode/data/README.md)." % path
    try:
        with open(path, "rb") as fh:
            return tomllib.load(fh), None
    except tomllib.TOMLDecodeError as e:
        return None, "[M0] mise.toml is not valid TOML: %s" % e


def task_names(mise_toml: str) -> set[str] | None:
    """The names of the mise tasks; None if the file cannot be read (M0)."""
    data, _ = _load_toml(mise_toml)
    return None if data is None else set(data.get("tasks", {}))


def _check_mise(crawlers: Sequence[Crawler], mise_toml: str) -> list[str]:
    data, problem = _load_toml(mise_toml)
    if problem:
        return [problem]
    tasks = data.get("tasks", {}) if isinstance(data, dict) else {}
    problems = []
    names = [c.name for c in crawlers]
    for name in dict.fromkeys(names):
        task = tasks.get(TASK_PREFIX + name)
        if task is None:
            problems.append("[M1] Crawler %r has no mise task: add to mise.toml\n%s" % (name, task_block(name)))
            continue
        run = task if isinstance(task, str) else task.get("run") if isinstance(task, dict) else None
        if run != task_command(name):
            problems.append('[M1] mise task %r runs %r: expected "%s".' % (TASK_PREFIX + name, run, task_command(name)))
    for task_name in tasks:
        if task_name.startswith(TASK_PREFIX) and task_name[len(TASK_PREFIX):] not in names:
            problems.append("[M2] mise task %r has no crawler named %r%s: remove the task or register the crawler."
                            % (task_name, task_name[len(TASK_PREFIX):], _did_you_mean(task_name[len(TASK_PREFIX):], names)))
    return problems


def validate(fields: Sequence[Field], crawlers: Sequence[Crawler], mise_toml: str | None,
             history_fields: Sequence[Field] = (), references: Sequence[Reference] = ()) -> list[str]:
    """
    Every problem of the catalogs, the crawlers, the claims, the references and (unless ``mise_toml`` is None)
    the mise tasks. History crawlers claim from ``history_fields``, the other crawlers from ``fields``.
    """
    main = [c for c in crawlers if not c.history]
    history = [c for c in crawlers if c.history]
    problems = _check_fields(fields)
    if history_fields or history:
        problems += _check_fields(history_fields, HISTORY_CATALOG)
    problems += _check_columns(fields, history_fields)
    problems += _check_crawlers(crawlers) + _check_claims(fields, main)
    if history_fields or history:
        problems += _check_claims(history_fields, history, HISTORY_CATALOG)
    problems += _check_references(references, crawlers, fields)
    if mise_toml is not None:
        problems += _check_mise(crawlers, mise_toml)
    return problems


def require_valid(fields, crawlers, mise_toml, history_fields=(), references=()) -> None:
    problems = validate(fields, crawlers, mise_toml, history_fields, references)
    if problems:
        raise RegistryError(problems)


def field_modules(packages: Sequence) -> dict[str, list[Field]]:
    """``{name of the module: its Fields}`` of the Field packages; a Field and its history share a name."""
    modules = collections.defaultdict(list)
    for module in (m for package in packages for m in package.MODULES if hasattr(m, "FIELDS")):
        modules[module.__name__.rsplit(".", 1)[-1]] += module.FIELDS
    return dict(modules)


def complete_modules(modules: dict[str, list[Field]], references: Sequence[Reference], noted: set[str]) -> list[str]:
    """The Field modules with all parts: a validator for each Field, a second source and a note."""
    verified = {r.name for r in references}
    return [name for name, fields in modules.items()
            if name in noted and name in verified and all(f.validator for f in fields)]


def unlisted_modules(package) -> list[str]:
    """A module left out of its package's ``MODULES`` would silently not exist: rule L1."""
    folder = package.__name__.rsplit(".", 1)[-1]
    listed = {m.__name__.rsplit(".", 1)[-1] for m in package.MODULES}
    return ["[L1] %s/%s.py is not listed in MODULES in %s/__init__.py: add it." % (folder, name, folder)
            for _, name, is_package in pkgutil.iter_modules(package.__path__) if name not in listed and not is_package]


def describe(fields: Sequence[Field], crawlers: Sequence[Crawler]) -> str:
    """The Field catalog as a table: name, type, unit, claiming crawler, validator (blank: none)."""
    owner = owners(crawlers)
    rows = [("field", "type", "unit", "crawler", "validator")]
    rows += [(f.name, f.dtype.__name__ + (" (zlib)" if f.compressed else ""), f.unit or "-",
              "derived" if f.inputs else owner.get(f.name, "-"), str(f.validator or "")) for f in fields]
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    return "\n".join("  " + "  ".join(cell.ljust(w) for cell, w in zip(r, widths)).rstrip() for r in rows)
