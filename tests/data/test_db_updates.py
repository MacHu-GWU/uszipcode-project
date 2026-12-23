# -*- coding: utf-8 -*-

"""
updates.py: later editions, changed files, and what the report says about servers that tell nothing.
"""

import datetime
import os

import pytest

from uszipcode.data import fetch, updates
from uszipcode.data.checks import crawlers_of, task_command
from uszipcode.data.cli import main
from uszipcode.data.core import Crawler, Download, Edition, Field, Paths, column, parse_int

from fakes import FakeOpener

FILE = "https://data.test/{year}/a.csv"
API = "https://api.test/data/{year}/acs"
OTHER = "https://data.test/b.csv"
BODY = b"zipcode,a\n10001,1\n20037,2\n"
THIS_YEAR = 2026


def _parse(files):
    return [("10001", {"a": "1", "b": "1", "c": "1", "h": "1", "year": 2024})]


def _field(name, inputs=()):
    return Field(name, int, "a number", extract=column(name if not inputs else inputs[0], parse_int), inputs=inputs)


FIELDS = [_field("a"), _field("b"), _field("c"), _field("sum", ("a", "c"))]
HISTORY_FIELDS = [_field("b")]


def _crawlers(file_year=2025, api_year=2024):
    return [
        Crawler("files", ("a",), (Download("a_%d.csv" % file_year, FILE.format(year=file_year), magic=b"zipcode"),
                                  Download("b.csv", OTHER, magic=b"zipcode")), _parse,
                editions=(Edition("Files", file_year, FILE),)),
        Crawler("api", ("b", "c"), (Download("api_%d.csv" % api_year, API.format(year=api_year) + "?get=B01", magic=b"zipcode"),),
                _parse, editions=(Edition("Survey", api_year, API),)),
        Crawler("api-history", ("b",), (Download("h.csv", API.format(year=api_year) + "?get=H01", magic=b"zipcode"),),
                lambda files: [("10001", {"b": "1", "year": 2024})], history=True, editions=(Edition("Survey", api_year, API),)),
    ]


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Everything downloaded once; the API gives no dates, and nothing is newer."""
    paths = Paths.under(str(tmp_path / "repo"))
    crawlers = _crawlers()
    os.makedirs(str(tmp_path / "repo"))
    with open(paths.mise_toml, "w", encoding="utf-8") as fh:
        fh.write("".join('[tasks.crawler-%s]\nrun = "%s"\n' % (c.name, task_command(c.name)) for c in crawlers))
    opener = FakeOpener({d.url: BODY for c in crawlers for d in c.downloads})
    opener.silent = {d.url for c in crawlers[1:] for d in c.downloads}
    monkeypatch.setattr(fetch, "urlopen", opener)
    monkeypatch.setattr(fetch, "utcnow", lambda: datetime.datetime(THIS_YEAR, 12, 22, tzinfo=datetime.timezone.utc))
    for c in crawlers:
        fetch.fetch_all(c, paths.cache_dir)
    del opener.calls[:]
    return paths, opener


def _run(paths, *argv, crawlers=None):
    return main(list(argv), FIELDS, crawlers or _crawlers(), paths=paths, history_fields=HISTORY_FIELDS)


def test_nothing_new(world, capsys):
    paths, opener = world
    assert _run(paths, "updates") == 0
    assert capsys.readouterr().out == (
        "files\n"
        "  latest     Files: 2025\n"
        "  same       a_2025.csv, b.csv\n"
        "api\n"
        "  latest     Survey: 2024\n"
        "  unknown    api_2024.csv: the server gives no date, so a change cannot be seen\n"
        "api-history\n"
        "  latest     Survey: 2024\n"
        "  unknown    h.csv: the server gives no date, so a change cannot be seen\n"
        "Nothing new.\n")
    # nothing is downloaded; each URL is asked for once; a server that gives no dates is not asked about its files
    assert opener.calls == []
    assert opener.asked == [FILE.format(year=2026), FILE.format(year=2025), OTHER,
                            API.format(year=2025), API.format(year=2026)]


def test_later_editions(world, capsys):
    paths, opener = world
    opener.served.update({FILE.format(year=2026): BODY, API.format(year=2025): b"", API.format(year=2026): b""})
    assert _run(paths, "updates") == 0
    out = capsys.readouterr().out
    assert "  NEW        Files: 2026 is published, 2025 in use\n             https://data.test/2026/a.csv\n" in out
    assert out.count("  NEW        Survey: 2025 and 2026 are published, 2024 in use\n             https://api.test/data/2026/acs\n") == 2
    assert out.endswith("Something new for files, api, api-history: see \"Update the data\" in uszipcode/data/README.md.\n")
    # once the crawlers use them, nothing is new; the new files are not here yet
    assert _run(paths, "updates", crawlers=_crawlers(2026, 2026)) == 0
    out = capsys.readouterr().out
    assert "latest     Files: 2026" in out and "same       b.csv" in out
    assert "not here   a_2026.csv: not downloaded on this computer yet" in out and out.endswith("Nothing new.\n")


def test_a_skipped_year_does_not_hide_the_next_one(world, capsys):
    paths, opener = world
    opener.served[API.format(year=2026)] = b""  # 2025 was never published
    assert _run(paths, "updates", "api") == 0
    assert "NEW        Survey: 2026 is published, 2024 in use" in capsys.readouterr().out


def test_changed_and_missing_files(world, capsys):
    paths, opener = world
    opener.etag = '"new"'
    del opener.served[OTHER]
    assert _run(paths, "updates", "files") == 0
    out = capsys.readouterr().out
    assert "  CHANGED    a_2025.csv: the server has another file now\n" in out
    assert "  GONE       b.csv: no longer at the declared URL\n" in out
    assert out.endswith("Something new for files: see \"Update the data\" in uszipcode/data/README.md.\n")


def test_no_answer_is_not_nothing_new(world, capsys):
    paths, opener = world
    opener.script[OTHER] = [("http", 503)] * 3
    assert _run(paths, "updates", "files") == 1  # not 0: the report is incomplete
    out = capsys.readouterr().out
    assert "  NO ANSWER  b.csv: no answer about https://data.test/b.csv (HTTP 503)\n" in out
    assert out.endswith("Nothing new. No answer about files: run it again later.\n")


def test_no_answer_about_one_year_does_not_hide_another(world):
    _, opener = world
    opener.served[API.format(year=2026)] = b""
    opener.served[API.format(year=2025)] = b""
    opener.script[API.format(year=2025)] = [("http", 403)]
    found = updates.find(_crawlers()[1], world[0].cache_dir, updates.ask_once())
    assert [state for state in found][:2] == ["NEW", "NO ANSWER"] and "2026 is published" in found["NEW"][0]


def test_a_fresh_clone(world, tmp_path, capsys):
    """Nothing is downloaded yet: a later edition is still found."""
    paths, opener = world
    opener.served[FILE.format(year=2026)] = BODY
    fresh = Paths.under(str(tmp_path / "clone"))
    found = updates.find(_crawlers()[0], fresh.cache_dir, updates.ask_once())
    assert list(found) == ["NEW", "not here"] and found["not here"] == ["a_2025.csv", "b.csv"]


def test_many_files_are_counted_not_listed():
    crawler = _crawlers()[0]
    text = updates.describe(crawler, {"CHANGED": list("abcd"), "same": list("abcd"), "unknown": list("abc")})
    assert text.splitlines()[1:] == ["  CHANGED    a, b, c, d: the server has another file now", "  same       4 files",
                                     "  unknown    a, b, c: the server gives no date, so a change cannot be seen"]


def test_names(world, capsys):
    paths, _ = world
    names = lambda name: [c.name for c in crawlers_of(name, FIELDS, _crawlers())]
    assert names("api") == ["api"] and names("a") == ["files"]
    assert names("b") == ["api", "api-history"]  # the Field and its history
    assert names("sum") == ["files", "api"]  # derived: the crawlers of its inputs
    assert names("nope") == []
    assert _run(paths, "updates", "b", "files", "c") == 0
    assert [line for line in capsys.readouterr().out.splitlines() if not line.startswith(" ")] \
        == ["api", "api-history", "files", "Nothing new."]
    assert _run(paths, "updates", "aip") == 2
    assert "unknown crawler or Field 'aip' (did you mean 'api'?)" in capsys.readouterr().err


def test_refresh_runs_only_what_changed(world, capsys):
    paths, opener = world
    assert _run(paths, "crawl", "files") == 0
    assert capsys.readouterr().out.count("\n") == 1  # the first run has nothing to compare with
    assert _run(paths, "crawl", "files", "--refresh") == 0
    assert capsys.readouterr().out.startswith("files: nothing changed at the source (2 request(s)), so nothing to run; 1 rows stay in ")
    assert opener.calls == []
    opener.etag = '"new"'
    assert _run(paths, "crawl", "files", "--refresh") == 0
    out = capsys.readouterr().out
    assert "files: 2 file(s) (2 downloaded now with 4 request(s)), 1 rows" in out and out.endswith("\n  the same values as before\n")
    assert len(opener.calls) == 2
