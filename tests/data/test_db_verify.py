# -*- coding: utf-8 -*-

"""
verify.py and references/: the comparison with a second official source, what it notices that the
validators cannot, and the real references on real rows of their files.
"""

import csv
import dataclasses
import io
import os
import zipfile

import pytest

from uszipcode.data import fetch, verify
from uszipcode.data.checks import task_command
from uszipcode.data.cli import main
from uszipcode.data.core import Crawler, Download, Field, Paths, Reference, column, parse_float, parse_int
from uszipcode.data.crawlers import CRAWLERS, census_acs5, zcta_geometry
from uszipcode.data.references import REFERENCES, bounds, land_area_in_sqmi, median_household_income

from fakes import FakeOpener

SOURCE, HISTORY, SECOND = "https://data.test/a.csv", "https://data.test/h.csv", "https://other.test/b.txt"

FIELDS = [Field("income", int, "a number", extract=column("inc", parse_int)),
          Field("other", int, "a number", extract=column("oth", parse_int))]
HISTORY_FIELDS = [Field("income", int, "a number by year", extract=column("inc", parse_int))]


def _csv_rows(filename):
    def parse(files):
        with open(files[filename], encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                yield row["zip"], row
    return parse


CRAWLERS_ = [
    Crawler("src", ("income", "other"), (Download("a.csv", SOURCE),), _csv_rows("a.csv")),
    Crawler("src-history", ("income",), (Download("h.csv", HISTORY),), _csv_rows("h.csv"), history=True),
]
REFERENCE = Reference({"income": column("x", parse_int)}, (Download("b.txt", SECOND),), _csv_rows("b.txt"), "the second file")

GOOD = {
    SOURCE: b"zip,inc,oth\n00601,100,1\n10001,2000,1\n20037,30000,1\n99557,,1\n",
    HISTORY: b"zip,year,inc\n00601,2023,1\n00601,2024,100\n10001,2024,2000\n20037,2024,30000\n",
    SECOND: b"zip,x\n00601,100\n10001,2000\n20037,30000\n99557,\n",
}


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """``run(served, reference)``: crawl, then verify; returns ``(exit code, stdout, stderr)`` of verify."""
    paths = Paths.under(str(tmp_path))
    with open(paths.mise_toml, "w", encoding="utf-8") as fh:
        fh.write("".join('[tasks.crawler-%s]\nrun = "%s"\n' % (c.name, task_command(c.name)) for c in CRAWLERS_))

    def _run(served=GOOD, reference=REFERENCE, names=(), crawl=True, crawlers=CRAWLERS_):
        monkeypatch.setattr(fetch, "urlopen", FakeOpener(served))
        call = lambda *argv, crawlers=crawlers: main(list(argv), FIELDS, crawlers, paths=paths,
                                                     history_fields=HISTORY_FIELDS, references=[reference])
        if crawl:
            assert call("crawl", "--all", crawlers=CRAWLERS_) == 0
        capsys.readouterr()
        code = call("verify", *names)
        return (code, *capsys.readouterr())
    return _run


def test_every_value_agrees(run):
    code, out, _ = run()
    assert code == 0
    assert out == ("OK     income (src): 3 of 3 ZIPs agree, 100.00%; needed: 100.00%\n"  # 99557 has no value on both sides
                   "OK     income_by_year, 2024 (src-history): 3 of 3 ZIPs agree, 100.00%; needed: 100.00%\n"
                   "       compared with: the second file\n")


def test_values_one_row_off_are_found(run):
    """Every value has the right type and size: the checks of ``crawl`` accept it."""
    code, out, _ = run(dict(GOOD, **{SOURCE: b"zip,inc,oth\n00601,2000,1\n10001,30000,1\n20037,100,1\n"}))
    assert code == 2
    assert out.startswith("FAILED income (src): 0 of 3 ZIPs agree, 0.00%; needed: 100.00%\n"
                          "       largest differences, here / there: 00601 2000 / 100; 10001 30000 / 2000; 20037 100 / 30000\n"
                          "OK     income_by_year, 2024")


def test_a_value_on_one_side_only_is_a_difference(run):
    served = dict(GOOD, **{SOURCE: b"zip,inc,oth\n00601,100,1\n10001,,1\n20037,30000,1\n99557,7,1\n"})
    code, out, _ = run(served)
    assert code == 2
    assert "FAILED income (src): 2 of 4 ZIPs agree, 50.00%" in out
    assert "10001 no value / 2000; 99557 7 / no value" in out


def test_tolerance_and_needed_agreement(run):
    served = dict(GOOD, **{SECOND: b"zip,x\n00601,101\n10001,2020\n20037,45000\n"})
    code, out, _ = run(served, dataclasses.replace(REFERENCE, tolerance=0.01, min_agreement=0.6))
    assert code == 0
    assert "OK     income (src): 2 of 3 ZIPs agree within 1%, 66.66%; needed: 60.00%" in out
    assert "largest differences, here / there: 20037 30000 / 45000\n" in out
    assert run(served, dataclasses.replace(REFERENCE, tolerance=0.01, min_agreement=0.7), crawl=False)[0] == 2


def test_the_output_must_be_there_and_up_to_date(run):
    code, _, err = run(crawl=False)
    assert code == 1 and "[B1] crawler output missing" in err and "mise run crawler-src" in err
    assert run()[0] == 0
    # the crawler declares the file of the next year, but was not run
    newer = [dataclasses.replace(CRAWLERS_[0], downloads=(Download("a2.csv", "https://data.test/a2.csv"),)), CRAWLERS_[1]]
    code, out, err = run(crawl=False, crawlers=newer)
    assert code == 2 and out == "" and "[B2] crawler output" in err and "run: mise run crawler-src" in err


def test_a_second_source_that_changed_is_an_error_not_a_difference(run):
    code, out, err = run(dict(GOOD, **{SECOND: b"zip,y\n00601,100\n"}))
    assert code == 2 and out == ""
    assert "crawler 'verify-income': output contract failed" in err and "KeyError: 'x'" in err


def test_names(run):
    assert run(names=["income"])[1].count("income (src)") == 1
    assert run(names=["src", "income", "src-history"], crawl=False)[1].count("income (src)") == 1  # each reference once
    # a crawler has Fields without a second source too: say so, or they seem to be verified
    assert run(names=["src"], crawl=False)[1].endswith("src: no second source yet for other\n")
    assert "no second source" not in run(names=["income", "src-history"], crawl=False)[1]
    # nothing to compare with is said, and it is not a failed comparison
    assert run(names=["other"], crawl=False) == (0, "other: no second source yet; nothing was compared\n", "")
    for_other = dataclasses.replace(REFERENCE, values={"other": column("x", parse_int)})
    assert run(names=["src-history"], reference=for_other, crawl=False) \
        == (0, "src-history: no second source yet for income; nothing was compared\n", "")
    code, _, err = run(names=["incme"], crawl=False)
    assert code == 2 and "unknown crawler or Field 'incme' (did you mean 'income'?)" in err


def test_a_second_source_can_give_a_limit_instead_of_the_value(run):
    """A point for the edges of a box: an edge is not equal to it, but on one side of it."""
    limits = dataclasses.replace(REFERENCE, values={"income": column("x", parse_int), "other": column("x", parse_int)},
                                 at_most=("income",), at_least=("other",))
    served = dict(GOOD, **{SECOND: b"zip,x\n00601,100\n10001,2500\n20037,1\n99557,\n"})
    code, out, _ = run(served, limits)
    assert code == 2
    assert out.split("\n") == [
        # 100 and 2,000 are at most 100 and 2,500; 30,000 is not at most 1
        "FAILED income (src): 2 of 3 ZIPs are at most the value there, 66.66%; needed: 100.00%",
        "       largest differences, here / there: 20037 30000 / 1",
        # every ZIP has 1 here: at least 1, but not at least 100 or 2,500; 99557 has no limit there
        "FAILED other (src): 1 of 4 ZIPs are at least the value there, 25.00%; needed: 100.00%",
        "       largest differences, here / there: 99557 1 / no value; 10001 1 / 2500; 00601 1 / 100",
        "FAILED income_by_year, 2024 (src-history): 2 of 3 ZIPs are at most the value there, 66.66%; needed: 100.00%",
        "       largest differences, here / there: 20037 30000 / 1",
        "       compared with: the second file", ""]


def test_a_value_that_is_its_limit_passes(run):
    code, out, _ = run(reference=dataclasses.replace(REFERENCE, at_most=("income",)))
    assert code == 0 and out.startswith("OK     income (src): 3 of 3 ZIPs are at most the value there, 100.00%; needed: 100.00%\n")


@pytest.mark.parametrize("here, there, limit, fits", [
    (-77.06, -77.05, verify.AT_MOST, True), (-77.05, -77.05, verify.AT_MOST, True), (-77.04, -77.05, verify.AT_MOST, False),
    (-77.04, -77.05, verify.AT_LEAST, True), (-77.05, -77.05, verify.AT_LEAST, True), (-77.06, -77.05, verify.AT_LEAST, False),
    (None, 1, verify.AT_MOST, False), (1, None, verify.AT_LEAST, False),
])
def test_a_value_and_its_limit(here, there, limit, fits):
    assert verify.agree(here, there, 0.5, limit) is fits  # the tolerance is for equal values only


def test_which_fields_have_a_limit():
    assert [verify.limit_of(bounds.REFERENCE, name) for name in ("bounds_west", "bounds_east", "bounds_north", "bounds_south")] \
        == [verify.AT_MOST, verify.AT_LEAST, verify.AT_LEAST, verify.AT_MOST]
    assert verify.limit_of(land_area_in_sqmi.REFERENCE, "land_area_in_sqmi") == ""


@pytest.mark.parametrize("here, there, tolerance, same", [
    (100, 100, 0, True), (100, 101, 0, False), (0.561, 0.561, 0, True),
    (99, 100, 0.01, True), (98.9, 100, 0.01, False), (101, 100, 0.01, True),
    (0, 0, 0.01, True), (0.001, 0, 0.01, False),  # 1% of nothing is nothing
    (None, 5, 0.01, False), (5, None, 0.01, False), ("AK", "AK", 0, True), ("AK", "AL", 0, False),
])
def test_agree(here, there, tolerance, same):
    assert verify.agree(here, there, tolerance) is same


def test_the_largest_differences_come_first():
    here = {"10001": 100, "10002": 50, "10003": None, "10004": 2, "10005": 7, "10006": None}
    there = {"10001": 101, "10002": 100, "10003": 9, "10004": 1, "10005": 7, "10006": None}
    compared, differences = verify.compare(here, there, 0)
    assert compared == 5
    assert differences == (("10003", None, 9), ("10004", 2, 1), ("10002", 50, 100), ("10001", 100, 101))


def test_a_percentage_is_never_rounded_up():
    assert [verify._percent(x) for x in (1, 30546 / 30547, 0.98, 0)] == ["100.00%", "99.99%", "98.00%", "0.00%"]


def test_nothing_to_compare_does_not_pass():
    assert not verify.Result("income", "src", 0, (), 1.0).passed


# ------------------------------------------------------------------------------- the real references
def _zipped(name, text):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr(name, text)
    return buffer.getvalue()


#: real rows of the 2026 Gazetteer ZCTA file, and of that of 2023, which had tabs and a padded last cell in every line
#: (the empty line is not real)
GAZETTEER = ("GEOID|GEOIDFQ|ALAND|AWATER|ALAND_SQMI|AWATER_SQMI|INTPTLAT|INTPTLONG\n"
             "00601|860Z200US00601|166744424|795116|64.38|0.307|18.180621|-66.749931\n"
             "10001|860Z200US10001|1616221|0|0.624|0.|40.750649|-73.997298\n"
             "20037|860Z200US20037|1896194|597668|0.732|0.231|38.892459|-77.053811\n")
GAZETTEER_2023 = ("GEOID\tALAND\tAWATER\tALAND_SQMI\tAWATER_SQMI\tINTPTLAT\tINTPTLONG" + " " * 130 + "\n"
                  "00601\t166848592\t798613\t64.421\t0.308\t18.180555\t-66.749961" + " " * 144 + "\n"
                  "\n"
                  "20037\t1896195\t597667\t0.732\t0.231\t38.892459\t-77.053811" + " " * 147 + "\n")
#: real rows of the two files, including the country, a state and a part of a county without a ZCTA
B19013 = ("GEO_ID|B19013_E001|B19013_M001\n0100000US|80734|166\n0400000US01|63999|399\n"
          "860Z200US00601|19454|1546\n860Z200US10001|129852|25244\n860Z200US20037|111153|17933\n"
          "860Z200US00501|-666666666|-222222222\n")
RELATIONSHIP = (
    "\ufeffOID_ZCTA5_20|GEOID_ZCTA5_20|NAMELSAD_ZCTA5_20|AREALAND_ZCTA5_20|AREAWATER_ZCTA5_20|GEOID_COUNTY_20\n"
    "||||||10001\n"
    "221704258467553|00601|ZCTA5 00601|166847909|799292|72001\n"
    "221704258467553|00601|ZCTA5 00601|166847909|799292|72141\n"
    "221704257862338|10001|ZCTA5 10001|1615692|0|36061\n"
    "221704257714738|20037|ZCTA5 20037|1896195|597667|11001\n")
SAMPLES = {"median_household_income": B19013.encode("utf-8"), "land_area_in_sqmi": RELATIONSHIP.encode("utf-8"),
           "bounds": _zipped("2026_Gaz_zcta_national.txt", GAZETTEER)}


def _sample_values(reference, tmp_path, sample=None):
    download, = reference.downloads
    path = tmp_path / download.filename
    path.write_bytes(sample or SAMPLES[reference.name])
    assert path.read_bytes().startswith(download.magic)
    rows = list(reference.parse({download.filename: str(path)}))
    assert len({z for z, _ in rows}) == len(rows)
    return {name: {z: extract(row) for z, row in rows} for name, extract in reference.values.items()}


def test_the_values_of_the_real_references(tmp_path):
    values = _sample_values(median_household_income.REFERENCE, tmp_path)
    assert values == {
        "median_household_income": {"00601": 19454, "10001": 129852, "20037": 111153, "00501": None},
        "median_household_income_moe": {"00601": 1546, "10001": 25244, "20037": 17933, "00501": None}}
    assert _sample_values(land_area_in_sqmi.REFERENCE, tmp_path) == {
        "land_area_in_sqmi": {"00601": 64.42, "10001": 0.624, "20037": 0.732}}
    # the point of a ZCTA is the limit for all four edges of its box
    lng, lat = {"00601": -66.749931, "10001": -73.997298, "20037": -77.053811}, {"00601": 18.180621, "10001": 40.750649, "20037": 38.892459}
    assert _sample_values(bounds.REFERENCE, tmp_path) \
        == {"bounds_west": lng, "bounds_east": lng, "bounds_north": lat, "bounds_south": lat}
    older = _sample_values(bounds.REFERENCE, tmp_path, _zipped("2023_Gaz_zcta_national.txt", GAZETTEER_2023))
    assert (older["bounds_west"], older["bounds_south"]) \
        == ({"00601": -66.749961, "20037": -77.053811}, {"00601": 18.180555, "20037": 38.892459})
    rows = dict(bounds.parse({bounds.FILENAME: str(tmp_path / bounds.FILENAME)}))
    assert rows["20037"] == {"GEOID": "20037", "ALAND": "1896195", "AWATER": "597667", "ALAND_SQMI": "0.732",
                             "AWATER_SQMI": "0.231", "INTPTLAT": "38.892459", "INTPTLONG": "-77.053811"}


@pytest.mark.parametrize("reference", REFERENCES, ids=lambda r: r.name)
def test_the_committed_demo_database_agrees(reference, tmp_path):
    demo = os.path.join(os.path.dirname(Paths.default().mise_toml), "data_pipeline", "output", "db_demo.csv")
    with open(demo, encoding="utf-8", newline="") as fh:
        rows = {row["zipcode"]: row for row in csv.DictReader(fh)}
    for name, values in _sample_values(reference, tmp_path).items():
        compared = [z for z in rows if values.get(z) is not None]
        assert len(compared) >= 2, name
        for z in compared:
            assert verify.agree(parse_float(rows[z][name]), values[z], reference.tolerance, verify.limit_of(reference, name)), (name, z)


def test_the_income_reference_follows_the_vintage_of_the_crawler():
    url = median_household_income.REFERENCE.downloads[0].url
    assert url.endswith("/summary_file/%d/table-based-SF/data/5YRData/acsdt5y%d-b19013.dat" % (census_acs5.YEAR, census_acs5.YEAR))


def test_the_bounds_reference_follows_the_edition_of_the_crawler():
    """The point of a ZCTA is the internal point of TIGER/Line of that year, so it lies in the box of that year."""
    year = zcta_geometry.TIGER_YEAR
    assert bounds.REFERENCE.downloads[0].url.endswith("/%d_Gazetteer/%d_Gaz_zcta_national.zip" % (year, year))


@pytest.mark.parametrize("reference", REFERENCES, ids=lambda r: r.name)
def test_a_reference_is_never_a_file_of_the_crawler_of_its_fields(reference):
    """Rule V2, on the real references. The file of another crawler is another source: the points for the boxes."""
    own = {d.url for c in CRAWLERS if set(c.fields) & set(reference.values) for d in c.downloads}
    assert own and not own & {d.url for d in reference.downloads}
