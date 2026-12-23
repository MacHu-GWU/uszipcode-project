# -*- coding: utf-8 -*-

"""
Building blocks of the crawler registry. Nothing in this module does I/O.

- :class:`Field`: one column of the final database, and how to read it from a
  row of its source. Each Field lives in its own module in ``fields/``.
- :class:`Validator`: what a correct column of a Field looks like.
- :class:`Download`: one file a crawler fetches, optionally with a :class:`Secret`.
- :class:`Edition`: a source with one URL per year, to notice when the next year is published.
- :class:`Crawler`: one data source: its name, the Fields it claims, its downloads
  and a pure ``parse()`` function that turns the downloaded files into source rows.
- :class:`Reference`: a second official source of a Field, to verify what its crawler wrote.
- :class:`Paths`: where caches, crawler outputs and databases live.
- the errors raised by the pipeline, each with the exit code the CLI returns.
"""

import dataclasses
import math
import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

#: SQLite column type for each allowed Field dtype
SQL_TYPES = {int: "INTEGER", float: "REAL", str: "TEXT"}

#: a history Field ``x`` is the column ``x_by_year`` of the database: its values by year, as JSON text
HISTORY_SUFFIX = "_by_year"

#: ``db_<set>_simple.sqlite`` is the simple release: ``zipcode`` and the Fields marked ``simple``
SIMPLE_SUFFIX = "_simple"

#: one source row: {column of the source: raw value}. The source's own names, untouched.
SourceRow = Mapping[str, Any]


@dataclasses.dataclass(frozen=True)
class Validator:
    """
    What a correct column looks like: the limits of its values, and how many rows have one. ``crawl``
    applies it before it writes anything (rules D8 and D9), so a source that changed its unit, its
    special codes or its coverage stops the run and the previous output stays.

    Choose limits that every correct value meets and a broken column does not. They are not there to
    find an unusual ZIP.
    """

    low: float | None = None  # the smallest value allowed
    high: float | None = None  # the largest value allowed
    min_values: int = 0  # rows of the crawler output with a value, at least; of each year, for a history Field

    def problem(self, value) -> str | None:
        """Why ``value`` is outside the limits, else None."""
        if self.low is not None and value < self.low:
            return "%s is below %s, the lowest value its validator allows" % (value, self.low)
        if self.high is not None and value > self.high:
            return "%s is above %s, the highest value its validator allows" % (value, self.high)
        return None

    def __str__(self) -> str:
        parts = []
        if self.low is not None or self.high is not None:
            parts.append("%s to %s" % tuple("any" if v is None else format(v, ",") for v in (self.low, self.high)))
        if self.min_values:
            parts.append("at least %s values" % format(self.min_values, ","))
        return ", ".join(parts)


@dataclasses.dataclass(frozen=True)
class Field:
    """
    One column of the database. ``extract`` reads the value from a source row
    (None means no value). ``examples`` are ``(source row, expected value)`` pairs,
    run by the tests, so a module also shows what its source looks like.

    A derived Field names its ``inputs``: other Fields, earlier in the catalog. No
    crawler claims it; ``build`` computes it after the join, and its source row is
    ``{input: value}`` of the same PK.

    A ``compressed`` Field holds long text (a boundary). The crawler output and the CSV
    keep the text; the SQLite database stores it as a BLOB, ``zlib.compress`` of its UTF-8 bytes.

    A ``simple`` Field is also a column of the simple release, the small database with a
    part of the columns (the columns of the 2.x ``simple_zipcode`` table).

    The ``validator`` says what a correct column looks like. A Field without one is only checked
    for its type and for not being empty.
    """

    name: str
    dtype: type  # int | float | str
    description: str
    unit: str = ""
    extract: Callable[[SourceRow], Any] | None = None
    examples: tuple[tuple[dict, Any], ...] = ()
    inputs: tuple[str, ...] = ()
    compressed: bool = False
    simple: bool = False
    validator: Validator | None = None


def history_column(field: Field) -> str:
    """The database column of a history Field."""
    return field.name + HISTORY_SUFFIX


@dataclasses.dataclass(frozen=True)
class Secret:
    """An API key or token: read from an environment variable, else from a file in the home folder."""

    env: str  # e.g. "CENSUS_API_KEY"
    file: str  # e.g. "~/.census_key"
    signup_url: str
    query_param: str = ""  # sent as ?<query_param>=<secret>, or
    bearer: bool = False  # sent as "Authorization: Bearer <secret>"


@dataclasses.dataclass(frozen=True)
class Download:
    """One file a crawler downloads. The URL is public and never holds a secret."""

    filename: str  # cached as .cache/crawlers/<crawler>/<filename>
    url: str
    magic: bytes = b""  # required first bytes, so an HTML error page is never cached
    secret: Secret | None = None


@dataclasses.dataclass(frozen=True)
class Edition:
    """
    A source that puts every edition under its own URL, usually one per year. The file of ``year`` never says
    that there is a later one, so ``updates`` asks for the URLs of the years after it: they answer 404 until
    they are published. ``url`` holds ``{year}`` or ``{yy:02d}``; for ``year`` it is the beginning of the URL
    of one of the crawler's downloads (rule C9), so the two cannot drift apart.
    """

    name: str  # e.g. "Census Gazetteer"
    year: int  # the edition in use
    url: str

    def url_of(self, year: int) -> str:
        return self.url.format(year=year, yy=year % 100)


#: what ``Crawler.parse`` yields: (key in the source, source row)
Row = tuple[str, SourceRow]


@dataclasses.dataclass(frozen=True)
class Crawler:
    """
    One data source.

    ``parse`` receives ``{filename: local path}`` for every declared download and
    yields :data:`Row`. It never sees the PK set and never opens a URL: the
    framework downloads the files, once, before ``parse`` runs. It does not know
    the Fields either: each claimed Field reads its value from the source row.

    A history crawler (``history=True``) has one row per ZIP and year: each source
    row has a ``year`` column, and it claims Fields of ``HISTORY_FIELDS`` instead of
    ``FIELDS``. ``build`` folds the years of a ZIP into one JSON value per history Field.

    ``editions`` are its sources that publish a new file every year.
    """

    name: str  # kebab-case; the mise task is crawler-<name>
    fields: tuple[str, ...]  # the Fields this crawler claims, in output order
    downloads: tuple[Download, ...]
    parse: Callable[[dict[str, str]], Iterable[Row]]
    description: str = ""
    history: bool = False
    editions: tuple[Edition, ...] = ()


@dataclasses.dataclass(frozen=True)
class Reference:
    """
    A second official source of a Field, to ``verify`` the values its crawler wrote: always another file
    than those the crawler reads (rule V2). ``parse`` is like that of a :class:`Crawler`, with one row per
    ZIP, and ``values`` says how to read a value from such a row: ``{Field: extract}``, first the Field the
    Reference is for, then the Fields next to it if the source has them too (a margin of error).

    Two values agree if they differ by at most ``tolerance``, a share of the value of the Reference: 0 means
    equal, 0.01 within 1%. The Field passes if at least the share ``min_agreement`` agrees, of all ZIPs that
    have a value here or there.

    Some sources cannot give the value of a Field, only a limit for it: a point that must lie inside a box.
    The value of a Field named in ``at_most`` may not be above the value of the Reference, and that of a Field
    named in ``at_least`` not below it. ``tolerance`` is not used for them.

    No source has the value of some Fields at all: a boundary. ``measure`` says what is compared of such a
    value instead, ``{Field: function}``: its area, a number that the source has.

    A Reference can be for a derived Field too. Its value is computed from the outputs of the crawlers
    of its inputs, as ``build`` does it.

    ``module`` is the module of these Fields in ``fields/``, where it is not named after the first of them.
    """

    values: Mapping[str, Callable[[SourceRow], Any]]
    downloads: tuple[Download, ...]
    parse: Callable[[dict[str, str]], Iterable[Row]]
    description: str
    tolerance: float = 0.0
    min_agreement: float = 1.0
    at_most: tuple[str, ...] = ()
    at_least: tuple[str, ...] = ()
    measure: Mapping[str, Callable[[Any], float]] = dataclasses.field(default_factory=dict)
    module: str = ""

    @property
    def name(self) -> str:
        """The module of its Fields in ``fields/``; also the name of its own module in ``references/``."""
        return self.module or next(iter(self.values), "")


@dataclasses.dataclass(frozen=True)
class Paths:
    cache_dir: str  # raw downloads + manifest.json, one folder per crawler
    crawler_out_dir: str  # <crawler>.csv and <crawler>.json
    db_out_dir: str  # db_<pkset>.sqlite, _simple.sqlite, _coverage.json and, for a small PK set, .csv
    universe_csv: str  # the full PK set (output of zipcode_universe)
    mise_toml: str

    @classmethod
    def default(cls) -> "Paths":
        """The folders of the repository (see uszipcode/data/README.md).

        Downloads and outputs go to ``data_pipeline/`` at the repository root, not into the package.
        """
        repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        pipeline = os.path.join(repo, "data_pipeline")
        return cls(
            cache_dir=os.path.join(pipeline, ".cache", "crawlers"),
            crawler_out_dir=os.path.join(pipeline, "output", "crawlers"),
            db_out_dir=os.path.join(pipeline, "output"),
            universe_csv=os.path.join(pipeline, "output", "zipcode_universe.csv"),
            mise_toml=os.path.join(repo, "mise.toml"),
        )

    @classmethod
    def under(cls, root: str) -> "Paths":
        """Everything inside ``root`` (used by the tests)."""
        return cls(
            cache_dir=os.path.join(root, ".cache", "crawlers"),
            crawler_out_dir=os.path.join(root, "output", "crawlers"),
            db_out_dir=os.path.join(root, "output"),
            universe_csv=os.path.join(root, "output", "zipcode_universe.csv"),
            mise_toml=os.path.join(root, "mise.toml"),
        )


# ------------------------------------------------------------------------------------------- errors
class PipelineError(Exception):
    """An expected failure: the CLI prints the message (no traceback) and exits with ``exit_code``."""

    exit_code = 1


class RegistryError(PipelineError):
    exit_code = 2

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__(format_problems("registry check failed", self.problems))


class ContractError(PipelineError):
    exit_code = 2


class PkSetError(PipelineError):
    exit_code = 2


class DownloadError(PipelineError):
    exit_code = 1


def format_problems(title: str, problems: list[str], limit: int = 0) -> str:
    """``title: N problem(s)`` followed by numbered lines; continuation lines are indented."""
    shown = problems if not limit else problems[:limit]
    lines = ["%s: %d problem(s)" % (title, len(problems))]
    for i, p in enumerate(shown, start=1):
        first, *rest = p.split("\n")
        lines.append("  %d. %s" % (i, first))
        lines.extend("       " + r for r in rest)
    if limit and len(problems) > limit:
        lines.append("  ... and %d more" % (len(problems) - limit))
    return "\n".join(lines)


# ------------------------------------------------------------------------------------ value parsing
def parse_int(value) -> int | None:
    """``None`` / blank -> None, else ``int(value)`` (sources often send numbers as text)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return int(value)


def parse_float(value) -> float | None:
    """``None`` / blank -> None, else ``float(value)``."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return float(value)


def parse_count(value) -> int | None:
    """``None`` / blank -> None, else the whole number of ``"6320.0000"``: some sources write counts with decimals."""
    number = parse_float(value)
    return None if number is None else int(round(number))


def census_int(value) -> int | None:
    """Like ``parse_int``, but the Census "not available" codes (negative, e.g. -666666666) are None."""
    number = parse_int(value)
    return None if number is None or number < 0 else number


def census_float(value) -> float | None:
    """Like ``parse_float``, but the Census "not available" codes (negative, e.g. -666666666) are None."""
    number = parse_float(value)
    return None if number is None or number < 0 else number


def upper_text(value: str) -> str:
    return value.strip().upper()


def column(name: str, convert: Callable | None = None):
    """An ``extract`` function: one source column. A missing column is an error: the source changed."""
    def extract(row: SourceRow):
        return convert(row[name]) if convert else row[name]
    return extract


def field_names(*modules) -> tuple[str, ...]:
    """The names of the Fields of these ``fields/`` modules: what a crawler claims."""
    return tuple(field.name for module in modules for field in module.FIELDS)


def total(*names: str, convert: Callable = parse_int):
    """An ``extract`` function: the sum of several source columns; None if one of them is blank."""
    def extract(row: SourceRow):
        values = [convert(row[name]) for name in names]
        return None if any(v is None for v in values) else sum(values)
    return extract


def field_group(prefix: str, source: str, unit: str,
                buckets: Sequence[tuple[str, str, Sequence[str]]],
                convert: Callable = parse_int) -> tuple[Field, ...]:
    """
    The Fields of one distribution, one column per bucket ``(name, label, source columns)``.
    Each Field is named ``<prefix>_<name>`` and is the sum of its source columns;
    ``source`` names the table in the descriptions.
    """
    return tuple(
        Field(
            name="%s_%s" % (prefix, name),
            dtype=int,
            description="%s; %s (%s)" % (label, source, " + ".join(columns)),
            unit=unit,
            extract=total(*columns, convert=convert),
            examples=(({c: "2" for c in columns}, 2 * len(columns)), ({c: None for c in columns}, None)),
        )
        for name, label, columns in buckets
    )


def ratio(numerator: str, denominator: str, scale: float = 1, convert: Callable = parse_float,
          whole: bool = False):
    """
    An ``extract`` function: ``scale * numerator / denominator`` of two source columns; None if one
    is blank or the denominator is 0. ``whole`` rounds the result to an int.
    """
    def extract(row: SourceRow):
        top, bottom = convert(row[numerator]), convert(row[denominator])
        if top is None or not bottom:
            return None
        value = scale * top / bottom
        return int(round(value)) if whole else value
    return extract


#: mean radius of the Earth in miles (6,371.0088 km)
EARTH_RADIUS_MILES = 6371.0088 / 1.609344

#: a mile is 1,609.344 m
SQUARE_METERS_PER_SQUARE_MILE = 2589988.110336


def great_circle_miles(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """The distance in miles between two points given in degrees, along the great circle (haversine formula)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((phi2 - phi1) / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(min(1.0, a)))


def half_diagonal_miles(west: str, east: str, north: str, south: str, convert: Callable = parse_float):
    """
    An ``extract`` function: half the distance in miles between the south-west and the north-east
    corner of a box, given by four source columns in degrees; None if one of them is blank. It is the
    radius of the circle around the middle of the box that reaches its corners.
    """
    def extract(row: SourceRow):
        w, e, n, s = (convert(row[name]) for name in (west, east, north, south))
        if None in (w, e, n, s):
            return None
        return great_circle_miles(s, w, n, e) / 2
    return extract


def share_and_average_group(prefix: str, source: str, total: str, amount_scale: float,
                            buckets: Sequence[tuple[str, str, str, str]]) -> tuple[Field, ...]:
    """
    Two Fields per bucket ``(name, label, count column, amount column)``, for sources that give a count
    and an amount per category: ``<prefix>_<name>_share`` = count / ``total`` and
    ``<prefix>_<name>_average`` = amount x ``amount_scale`` / count, in whole units.
    """
    fields = []
    for name, label, count, amount in buckets:
        fields.append(Field(
            name="%s_%s_share" % (prefix, name),
            dtype=float,
            description="Share with %s, 0 to 1; %s (%s / %s)" % (label, source, count, total),
            unit="share",
            extract=ratio(count, total),
            examples=(({count: "30", total: "120"}, 0.25), ({count: "0", total: "0"}, None)),
        ))
        fields.append(Field(
            name="%s_%s_average" % (prefix, name),
            dtype=int,
            description="Average %s among those with it; %s (%s x %g / %s)" % (label, source, amount, amount_scale, count),
            unit="dollars",
            extract=ratio(amount, count, scale=amount_scale, whole=True),
            examples=(({amount: "37601", count: "870"}, int(round(37601 * amount_scale / 870))),
                      ({amount: "0", count: "0"}, None)),
        ))
    return tuple(fields)


def first_value(*names: str, convert: Callable | None = None):
    """An ``extract`` function for a fallback: the first non-blank value among these columns."""
    def extract(row: SourceRow):
        for name in names:
            value = row.get(name)
            if value is not None and not (isinstance(value, str) and not value.strip()):
                return convert(value) if convert else value
        return None
    return extract
