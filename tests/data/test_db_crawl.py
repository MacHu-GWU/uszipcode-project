# -*- coding: utf-8 -*-

"""
crawl.py: the output contract (D1-D7; for D8 and D9 see test_db_validators.py), the crawler output
files and run_crawler().
"""

import dataclasses
import os

import pytest

from uszipcode.data import fetch
from uszipcode.data.cli import _changes, _crawl_line
from uszipcode.data.core import ContractError, Crawler, Download, Field, Paths, column, parse_int
from uszipcode.data.crawl import changes_between, check_rows, read_meta, read_output, run_crawler, write_output

from fakes import FakeOpener


def _get(name):
    return lambda row: row.get(name)


FIELDS = [Field("n", int, "a count", extract=_get("n")), Field("x", float, "a share", extract=_get("x")),
          Field("s", str, "a name", extract=_get("s"))]
CATALOG = {f.name: f for f in FIELDS}
URL = "https://data.test/src.csv"


def _crawler(parse=lambda files: [], name="src"):
    return Crawler(name, ("n", "x", "s"), (Download("src.csv", URL),), parse)


def _check(rows):
    return check_rows(_crawler(), CATALOG, rows)


def _error(rows) -> str:
    with pytest.raises(ContractError) as e:
        _check(rows)
    return str(e.value)


GOOD = ("10001", {"n": 1, "x": 0.5, "s": "a"})


@pytest.mark.parametrize("rule, rows, text", [
    ("D1", [GOOD, ("10001", {"n": 2})], "zipcode 10001 appears again (first at row 1)"),
    ("D1", [("501", {"n": 1, "x": 1.0, "s": "a"}), ("00501", {"n": 2})], "zipcode 00501 appears again"),
    ("D3", [GOOD, ("20037", {"n": "12"})], "row 2, zipcode 20037, field n: '12' is not an int"),
    ("D4", [("10001", {"n": 1, "x": 0.5}), ("20037", {"n": 2, "s": " "})], "Field 's' is NULL in every row"),
    ("D5", [], "parse() returned no usable rows (0 rows, 0 skipped keys)"),
    ("D5", [("00000", {"n": 1}), ("ABC", {"n": 2})], "parse() returned no usable rows (2 rows, 2 skipped keys)"),
    ("D6", [GOOD, ("20037", {"x": float("nan")})], "field x: nan is not a finite number"),
    ("D6", [GOOD, ("20037", {"x": float("inf")})], "field x: inf is not a finite number"),
])
def test_each_rule(rule, rows, text):
    message = _error(rows)
    assert message.startswith("crawler 'src': output contract failed:")
    assert any(line.strip().startswith("[%s]" % rule) and text in line for line in message.splitlines()), message


@pytest.mark.parametrize("row, text", [
    ({"other": "5"}, "KeyError: 'P1_001N'"),  # the source renamed the column
    ({"P1_001N": "abc"}, "ValueError: invalid literal"),  # the value cannot be converted
])
def test_rule_d2_a_field_cannot_read_its_value(row, text):
    field = Field("n", int, "a count", extract=column("P1_001N", parse_int))
    crawler = Crawler("src", ("n",), (Download("src.csv", URL),), lambda files: [])
    with pytest.raises(ContractError) as e:
        check_rows(crawler, {"n": field}, [("20037", row)])
    assert "[D2] row 1, zipcode 20037, field n: cannot read it from the source row: " + text in str(e.value)


def test_source_rows_may_have_other_columns():
    records, _ = _check([("10001", {"n": 1, "x": 0.5, "s": "a", "NAME": "ignored", "P2_001N": "9"})])
    assert records == [("10001", [1, 0.5, "a"])]


def test_first_20_errors_are_listed():
    rows = [GOOD] + [("%05d" % (20000 + i), {"n": "bad"}) for i in range(21)]
    lines = _error(rows).splitlines()
    assert lines[0] == "crawler 'src': output contract failed: 21 problem(s)"
    assert len(lines) == 1 + 20 + 1 and lines[-1].strip() == "... and 1 more"


def test_keys_are_normalized_and_non_zips_skipped():
    records, stats = _check([("501", {"n": 1}), (" 20037 ", {"n": 2}), ("00000", {"n": 3}), ("ABC", {"n": 4}),
                             ("10001", {"x": 1.5, "s": "b"})])
    assert [z for z, _ in records] == ["00501", "10001", "20037"]
    assert stats["skipped_keys"] == 2 and stats["skipped_examples"] == ["00000", "ABC"]
    assert stats["rows"] == 3 and stats["non_null"] == {"n": 2, "x": 1, "s": 1}


@pytest.mark.parametrize("value", [True, "3", 3.0])
def test_int_rejects_bool_str_and_float(value):
    assert "[D3]" in _error([GOOD, ("20037", {"n": value})])


@pytest.mark.parametrize("field, value", [("x", "0.5"), ("x", False), ("s", 3)])
def test_float_and_str_types(field, value):
    assert "[D3]" in _error([GOOD, ("20037", {field: value})])


def test_output_files_are_exact_and_stable(tmp_path):
    rows = [("20037", {"n": 0, "x": 3, "s": "  b "}), ("10001", {"n": None, "x": 0.1, "s": "a"}),
            ("501", {"n": 7, "x": None, "s": "c,d"})]
    records, stats = _check(rows)
    assert records == [("00501", [7, None, "c,d"]), ("10001", [None, 0.1, "a"]), ("20037", [0, 3.0, "b"])]
    out = str(tmp_path / "out")
    path = write_output(_crawler(), records, dict(stats, crawler="src"), out)
    with open(path, "rb") as fh:
        first = fh.read()
    # NULL is an empty cell, 0 stays 0, an int in a float Field is written 3.0, no BOM, \n endings
    assert first == b'zipcode,n,x,s\n00501,7,,"c,d"\n10001,,0.1,a\n20037,0,3.0,b\n'
    write_output(_crawler(), records, dict(stats, crawler="src"), out)
    with open(path, "rb") as fh:
        assert fh.read() == first
    assert read_output(_crawler(), CATALOG, out) == {
        "00501": {"n": 7, "x": None, "s": "c,d"}, "10001": {"n": None, "x": 0.1, "s": "a"},
        "20037": {"n": 0, "x": 3.0, "s": "b"}}
    assert read_meta(_crawler(), out)["non_null"] == {"n": 2, "x": 2, "s": 3}
    assert sorted(os.listdir(out)) == ["src.csv", "src.json"]


def test_a_long_text_value_reads_back(tmp_path):
    """A boundary as GeoJSON can be far longer than the 131,072 characters the csv module allows by default."""
    long = '{"type":"Polygon","coordinates":[[%s]]}' % ",".join(["[-77.064696,38.87131]"] * 20000)
    records, stats = _check([("20037", {"n": 1, "x": 0.5, "s": long})])
    out = str(tmp_path / "out")
    write_output(_crawler(), records, dict(stats, crawler="src"), out)
    assert len(long) > 131072 and read_output(_crawler(), CATALOG, out)["20037"]["s"] == long


def _history_crawler():
    return Crawler("hist", ("n",), (Download("h.csv", "https://data.test/h.csv"),), lambda files: [], history=True)


def test_history_rows_are_keyed_by_zipcode_and_year(tmp_path):
    rows = [("20037", {"year": 2012, "n": 2}), ("20037", {"year": "2011", "n": 1}), ("501", {"year": 2011, "n": 3}),
            ("00000", {"year": 2011, "n": 4})]
    records, stats = check_rows(_history_crawler(), CATALOG, rows)
    assert records == [(("00501", 2011), [3]), (("20037", 2011), [1]), (("20037", 2012), [2])]
    assert stats["rows"] == 3 and stats["skipped_keys"] == 1
    out = str(tmp_path / "out")
    path = write_output(_history_crawler(), records, dict(stats, crawler="hist"), out)
    with open(path, "rb") as fh:
        assert fh.read() == b"zipcode,year,n\n00501,2011,3\n20037,2011,1\n20037,2012,2\n"
    assert read_output(_history_crawler(), CATALOG, out) == {
        ("00501", 2011): {"n": 3}, ("20037", 2011): {"n": 1}, ("20037", 2012): {"n": 2}}


@pytest.mark.parametrize("rows, text", [
    ([("20037", {"n": 1})], "[D7] row 1, zipcode 20037: a history source row needs a year, got None"),
    ([("20037", {"year": "20x1", "n": 1})], "[D7] row 1, zipcode 20037: a history source row needs a year, got '20x1'"),
    ([("20037", {"year": 1850, "n": 1})], "[D7] row 1, zipcode 20037: a history source row needs a year, got 1850"),
    ([("20037", {"year": 2011, "n": 1}), ("20037", {"year": 2011, "n": 2})],
     "[D1] row 2: zipcode 20037, year 2011 appears again (first at row 1)"),
])
def test_history_rules(rows, text):
    with pytest.raises(ContractError) as e:
        check_rows(_history_crawler(), CATALOG, rows)
    assert text in str(e.value)


def _read(path) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def _parse_ok(files):
    yield "10001", {"n": 1, "x": 0.5, "s": "a"}
    yield "20037", {"n": 2, "x": None, "s": "b"}


def _parse_bad(files):
    yield "10001", {"n": "1"}


def _parse_crash(files):
    raise KeyError("P1_001N")


def test_a_run_says_what_it_changed(tmp_path, monkeypatch):
    paths = Paths.under(str(tmp_path))
    monkeypatch.setattr(fetch, "urlopen", FakeOpener({URL: b"anything"}))

    def changes(*rows, crawler=_crawler(), fields=FIELDS):
        return run_crawler(dataclasses.replace(crawler, parse=lambda files: rows), fields, paths)["changes"]

    row = {"n": 1, "x": 0.5, "s": "a"}
    first = [("10001", row), ("10002", row), ("10003", row)]
    assert changes(*first) is None  # nothing to compare with
    assert changes(*first) == {"new": 0, "gone": 0, "values": {}, "examples": {}}
    # 10001 is gone and 10004 is new; a value that became NULL has changed too; the most changed Field first
    assert changes(("10002", dict(row, n=2, s="b")), ("10003", dict(row, n=None)), ("10004", row)) \
        == {"new": 1, "gone": 1, "values": {"n": 2, "s": 1},
            "examples": {"n": ("10002", 1, 2), "s": ("10002", "a", "b")}}
    changed = changes(("10002", {"n": 9, "x": 9, "s": "z"}), ("10003", dict(row, n=None)), ("10004", row))
    assert list(changed["values"]) == ["n", "x", "s"]  # as often: in the order of the columns
    assert changed["examples"] == {"n": ("10002", 2, 9), "x": ("10002", 0.5, 9.0), "s": ("10002", "b", "z")}
    # other Fields are claimed now: the old output cannot be compared
    fewer = Crawler("src", ("n", "s"), (Download("src.csv", URL),), _parse_ok)
    assert changes(("10002", row), crawler=fewer) is None
    # a history crawler has one row per ZIP and year
    history = dataclasses.replace(_crawler(name="src-history"), history=True)
    rows = [("10001", dict(row, year=2023)), ("10001", dict(row, year=2024))]
    assert changes(*rows, crawler=history) is None
    assert changes(rows[0], ("10001", dict(row, year=2024, x=0.7)), ("10001", dict(row, year=2025)), crawler=history) \
        == {"new": 1, "gone": 0, "values": {"x": 1}, "examples": {"x": (("10001", 2024), 0.5, 0.7)}}


def test_the_example_of_a_change_is_the_largest_one():
    """Whoever reads "2,028 values changed" asks next by how much: the report names the largest change itself."""
    old = {"10001": (1, "a", True), "10002": (5, "a", True), "10003": (None, "a", True), "10004": (7, "a", True),
           "10009": (0, "a", True)}
    new = {"10001": (2, "a", True), "10002": (9, "b", True), "10003": (4, "c", False), "10004": (3, "a", True),
           "10005": (1, "a", True)}
    expected = {"new": 1, "gone": 1, "values": {"n": 4, "s": 2, "b": 1},
                # n: 10002 and 10004 changed by 4, the smaller key is named; a text or a flag has no size
                "examples": {"n": ("10002", 5, 9), "s": ("10002", "a", "b"), "b": ("10003", True, False)}}
    assert changes_between(iter(old.items()), new, ("n", "s", "b")) == expected
    assert changes_between(reversed(old.items()), new, ("n", "s", "b")) == expected  # whatever the order of the rows
    # from or to NULL is the example only if no number changed into another number
    assert changes_between([("10001", [None]), ("10002", [3])], {"10001": [8], "10002": [None]}, ("n",))["examples"] \
        == {"n": ("10001", None, 8)}


def test_the_line_about_the_changes():
    assert _changes({"new": 0, "gone": 0, "values": {}, "examples": {}}) == "the same values as before"
    assert _changes({"new": 1200, "gone": 0, "values": {}, "examples": {}}) \
        == "changed: 1,200 new rows, 0 gone; values changed in the other rows: none"
    many = {"f%02d" % i: 5000 - i for i in range(15)}
    lines = _changes({"new": 0, "gone": 3, "values": many, "examples": {name: ("10001", 1.5, 2) for name in many}})
    assert lines.split("\n") == [
        "changed: 0 new rows, 3 gone; values changed in the other rows: "
        + ", ".join("f%02d %s" % (i, format(5000 - i, ",")) for i in range(12)) + ", and 3 more Fields",
        "  the largest change of each (of a text, the first): " + "; ".join("f%02d 10001: 1.5 -> 2" % i for i in range(12))]
    # the key of a history row, no value, and a text too long for a line
    assert _changes({"new": 0, "gone": 0, "values": {"s": 1}, "examples": {"s": (("10001", 2024), None, "x" * 50)}}) \
        .endswith("\n  the largest change of each (of a text, the first): s 10001 2024: NULL -> " + "x" * 40 + "...")
    # two databases can have other columns
    assert _changes({"new": 0, "gone": 0, "values": {}, "examples": {}, "columns": {"new": [], "gone": []}}) \
        == "the same values as before"
    assert _changes({"new": 0, "gone": 1, "values": {}, "examples": {}, "columns": {"new": ["a", "b"], "gone": []}}) \
        == ("changed: 0 new rows, 1 gone; values changed in the other rows: none"
            "\n  columns not compared: 2 new (a, b), 0 gone (none)")


def test_the_line_about_the_downloads():
    """A large file can need several requests, and the other files can come from the cache: the line says both."""
    summary = {"crawler": "src", "ran": True, "files": 2, "requests": 2, "downloaded": 1, "fetched": ["2026-11-09", "2026-12-23"],
               "rows": 3, "skipped_keys": 0, "path": "src.csv", "changes": None}
    assert _crawl_line(summary) \
        == "src: 2 file(s) (1 downloaded now with 2 request(s), 1 from the cache), 3 rows, 0 skipped keys -> src.csv"
    assert _crawl_line(dict(summary, downloaded=2)) \
        == "src: 2 file(s) (2 downloaded now with 2 request(s)), 3 rows, 0 skipped keys -> src.csv"
    assert _crawl_line(dict(summary, downloaded=0, requests=0)) == (
        "src: 2 file(s) (cached 2026-11-09, 2026-12-23, 0 requests; add -- --refresh to look for changed files), "
        "3 rows, 0 skipped keys -> src.csv")


def test_run_crawler_writes_output_and_keeps_it_on_failure(tmp_path, monkeypatch):
    paths = Paths.under(str(tmp_path))
    opener = FakeOpener({URL: b"anything"})
    monkeypatch.setattr(fetch, "urlopen", opener)
    summary = run_crawler(_crawler(_parse_ok), FIELDS, paths)
    assert (summary["crawler"], summary["requests"], summary["files"], summary["rows"]) == ("src", 1, 1, 2)
    assert summary["downloaded"] == 1
    csv_path = os.path.join(paths.crawler_out_dir, "src.csv")
    with open(csv_path, "rb") as fh:
        good = fh.read()
    meta = read_meta(_crawler(), paths.crawler_out_dir)
    assert meta["fields"] == [{"name": "n", "dtype": "int"}, {"name": "x", "dtype": "float"}, {"name": "s", "dtype": "str"}]
    assert meta["downloads"]["src.csv"]["url"] == URL
    assert set(meta) == {"crawler", "fields", "rows", "skipped_keys", "skipped_examples", "non_null", "downloads"}

    with pytest.raises(ContractError) as e:
        run_crawler(_crawler(_parse_bad), FIELDS, paths)
    assert "[D3]" in str(e.value)
    with pytest.raises(ContractError) as e:
        run_crawler(_crawler(_parse_crash), FIELDS, paths)
    assert "crawler 'src': parse() failed: KeyError: 'P1_001N'" in str(e.value)
    with open(csv_path, "rb") as fh:
        assert fh.read() == good
    assert len(opener.calls) == 1  # the failed runs used the cache

    # the first run has nothing to compare with; the same rows again are no change
    summary = run_crawler(_crawler(_parse_ok), FIELDS, paths)
    assert summary["changes"] == {"new": 0, "gone": 0, "values": {}, "examples": {}}
    assert (summary["downloaded"], summary["requests"]) == (0, 0)  # from the cache

    # nothing changed at the source: the parser does not run again (this one would crash)
    summary = run_crawler(_crawler(_parse_crash), FIELDS, paths, refresh=True)
    assert (summary["ran"], summary["requests"], summary["rows"]) == (False, 1, 2) and len(opener.calls) == 1
    assert _read(csv_path) == good
    # ... unless a Field has another type now, or the file did change
    with pytest.raises(ContractError):
        run_crawler(_crawler(_parse_crash), [Field("n", float, "a count", extract=_get("n"))] + FIELDS[1:], paths, refresh=True)
    opener.etag = '"new"'
    with pytest.raises(ContractError):
        run_crawler(_crawler(_parse_crash), FIELDS, paths, refresh=True)
    assert len(opener.calls) == 2 and _read(csv_path) == good
    assert run_crawler(_crawler(_parse_ok), FIELDS, paths, refresh=True)["ran"]  # the output is older than the file

    # same cache, same output bytes (no run timestamp in the files)
    json_path = os.path.join(paths.crawler_out_dir, "src.json")
    with open(json_path, "rb") as fh:
        meta_bytes = fh.read()
    run_crawler(_crawler(_parse_ok), FIELDS, paths)
    with open(json_path, "rb") as fh:
        assert fh.read() == meta_bytes
