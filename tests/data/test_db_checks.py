# -*- coding: utf-8 -*-

"""
The checks: every rule F1-F11, C1-C9, K1-K5, V1-V3 and M0-M2 fails on its own example,
and the real registry passes.
"""

import dataclasses

import pytest

from uszipcode.data import crawlers, fields
from uszipcode.data.checks import require_valid, task_command, validate
from uszipcode.data.cli import main
from uszipcode.data.core import (
    Crawler, Download, Edition, Field, Paths, Reference, RegistryError, Secret, Validator, column,
)
from uszipcode.data.crawlers import CRAWLERS
from uszipcode.data.fields import FIELDS, history
from uszipcode.data.fields.history import HISTORY_FIELDS
from uszipcode.data.references import REFERENCES


def test_real_registry_is_valid():
    assert validate(FIELDS, CRAWLERS, Paths.default().mise_toml, HISTORY_FIELDS, REFERENCES) == []


def test_check_prints_the_catalog(capsys):
    assert main(["check"], FIELDS, CRAWLERS, packages=(fields, history, crawlers), history_fields=HISTORY_FIELDS) == 0
    out = capsys.readouterr().out
    n_derived = sum(1 for f in FIELDS if f.inputs)
    assert out.startswith("%d Fields, %d crawlers, every Field claimed once or derived (%d), mise tasks match."
                          % (len(FIELDS), len(CRAWLERS), n_derived))
    for f in FIELDS:
        assert any(line.split()[:2] == [f.name, f.dtype.__name__] for line in out.splitlines())
    assert "population" in out and "census-dhc" in out and "zcta-geometry" in out
    assert ("History: %d Fields from 3 history crawlers; each is a JSON column <field>_by_year of the database."
            % len(HISTORY_FIELDS)) in out
    assert any(line.split()[:3] == ["polygon", "str", "(zlib)"] for line in out.splitlines())
    assert any(line.split()[0] == "land_area_in_sqmi" and line.endswith("  0 to 20,000, at least 33,000 values")
               for line in out.splitlines() if line.strip())
    assert "Simple release: zipcode and 20 of the %d Fields: zipcode_type, major_city, state, county, lat, " % len(FIELDS) in out
    assert any(line.split()[:2] == ["census_population", "int"] and line.split()[-1] == "census-decennial"
               for line in out.splitlines())


#: the columns of the 2.x ``simple_zipcode`` table (``AbstractSimpleZipcode`` in uszipcode/model.py), without ``zipcode``
SIMPLE_2X = (
    "zipcode_type", "major_city", "post_office_city", "common_city_list", "county", "state", "lat", "lng",
    "timezone", "radius_in_miles", "area_code_list", "population", "population_density",
    "land_area_in_sqmi", "water_area_in_sqmi", "housing_units", "occupied_housing_units",
    "median_home_value", "median_household_income", "bounds_west", "bounds_east", "bounds_north", "bounds_south",
)
#: 2.x simple columns that are not Fields (decision 17 of the README)
SIMPLE_2X_MISSING = ("post_office_city", "common_city_list", "area_code_list")


def test_the_simple_fields_are_the_2x_simple_columns():
    names = {f.name for f in FIELDS}
    assert sorted(set(SIMPLE_2X) - names) == sorted(SIMPLE_2X_MISSING)  # one of them became a Field: mark it simple
    assert sorted(f.name for f in FIELDS if f.simple) == sorted(set(SIMPLE_2X) & names)
    assert not any(f.simple for f in HISTORY_FIELDS)


# ------------------------------------------------------------------------------- one rule at a time
def _parse(files):
    return []


def _field(name, dtype=int, description="a number", extract=column("x")):
    return Field(name, dtype, description, extract=extract)


def _download(name="a.csv", url=None, **kw):
    return Download(name, url or "https://data.test/" + name, **kw)


def _crawler(name="src-a", fields=("a", "b"), downloads=None):
    return Crawler(name, tuple(fields), tuple(downloads if downloads is not None else (_download(name + ".csv"),)), _parse)


BASE_FIELDS = (_field("a"), _field("b", float))
SECRET = dict(env="FAKE_KEY", file="~/.fake_key", signup_url="https://signup.test/")


def _mise(names):
    return "".join('[tasks.crawler-%s]\nrun = "%s"\n' % (n, task_command(n)) for n in names)


# rule id, expected text, Fields, crawlers, mise.toml text (None: tasks for every crawler)
CASES = [
    ("F1", "Field name 'Pop' is not snake_case", BASE_FIELDS + (_field("Pop"),),
     [_crawler(fields=("a", "b", "Pop"))], None),
    ("F2", "Field name 'zipcode' is reserved for the primary key", BASE_FIELDS + (_field("zipcode", str),),
     [_crawler(fields=("a", "b", "zipcode"))], None),
    ("F3", "Field 'a' is defined twice in FIELDS: keep one.", BASE_FIELDS + (_field("a"),),
     [_crawler()], None),
    ("F4", "Field 'c' has dtype bool: use int, float or str.", BASE_FIELDS + (_field("c", bool),),
     [_crawler(fields=("a", "b", "c"))], None),
    ("F5", "Field 'c' has an empty description", BASE_FIELDS + (_field("c", int, "  "),),
     [_crawler(fields=("a", "b", "c"))], None),
    ("F6", "Field 'c' has no extract function: say how to read it from a source row.",
     BASE_FIELDS + (_field("c", extract=None),), [_crawler(fields=("a", "b", "c"))], None),
    ("F7", "The database would have 2001 columns (zipcode, 2000 Fields, 0 history Fields), but SQLite allows 2000",
     tuple(_field("f%d" % i) for i in range(2000)), [_crawler(fields=tuple("f%d" % i for i in range(2000)))], None),
    ("F8", "Field 'c' is compressed: only a str Field of FIELDS can be compressed.",
     BASE_FIELDS + (dataclasses.replace(_field("c"), compressed=True),), [_crawler(fields=("a", "b", "c"))], None),
    ("F11", "The validator of Field 'c' has limits: only an int or float Field can have them.",
     BASE_FIELDS + (dataclasses.replace(_field("c", str), validator=Validator(low=1)),),
     [_crawler(fields=("a", "b", "c"))], None),
    ("F11", "The validator of Field 'c' allows no value: low 9 is above high 1.",
     BASE_FIELDS + (dataclasses.replace(_field("c"), validator=Validator(low=9, high=1)),),
     [_crawler(fields=("a", "b", "c"))], None),
    ("F11", "The validator of Field 'c' has min_values: a derived Field has as many values as the PK set of a build allows.",
     BASE_FIELDS + (Field("c", float, "a per b", extract=column("a"), inputs=("a", "b"), validator=Validator(min_values=5)),),
     [_crawler()], None),
    ("C1", "Crawler name 'Src_A' is not kebab-case", BASE_FIELDS, [_crawler("Src_A")], None),
    ("C1", "Crawler name '%s' is not kebab-case" % ("a" * 31), BASE_FIELDS, [_crawler("a" * 31)], None),
    ("C2", "Crawler name 'src-a' is used 2 times: names must be unique.", BASE_FIELDS,
     [_crawler(fields=("a",)), _crawler(fields=("b",), downloads=(_download("b.csv"),))], None),
    ("C3", "Crawler 'src-b' claims no Fields: add at least one.", BASE_FIELDS,
     [_crawler(), _crawler("src-b", fields=())], None),
    ("C4", "Crawler 'src-a' declares 0 downloads (allowed 1 to 100): a crawler downloads whole files, never one request per ZIP.",
     BASE_FIELDS, [_crawler(downloads=())], None),
    ("C4", "Crawler 'src-a' declares 101 downloads", BASE_FIELDS,
     [_crawler(downloads=[_download("f%d.csv" % i) for i in range(101)])], None),
    ("C5", "download filename 'a b.csv' must be 1-60 characters", BASE_FIELDS,
     [_crawler(downloads=(_download("a b.csv", "https://data.test/ab.csv"),))], None),
    ("C5", "download filename 'a.csv' is used 2 times", BASE_FIELDS,
     [_crawler(downloads=(_download("a.csv"), _download("a.csv", "https://data.test/other.csv")))], None),
    ("C6", "URL http://data.test/a.csv must start with https://.", BASE_FIELDS,
     [_crawler(downloads=(_download("a.csv", "http://data.test/a.csv"),))], None),
    ("C6", "has a api_key parameter: put the secret in Download.secret", BASE_FIELDS,
     [_crawler(downloads=(_download("a.csv", "https://data.test/a.csv?get=x&api_key=123"),))], None),
    ("C7", "must set exactly one of query_param or bearer", BASE_FIELDS,
     [_crawler(downloads=(_download(secret=Secret(**SECRET, query_param="key", bearer=True)),))], None),
    ("C7", "must set exactly one of query_param or bearer", BASE_FIELDS,
     [_crawler(downloads=(_download(secret=Secret(**SECRET)),))], None),
    ("C7", "the Secret file '/etc/key' must be in the home folder", BASE_FIELDS,
     [_crawler(downloads=(_download(secret=Secret(**dict(SECRET, file="/etc/key"), bearer=True)),))], None),
    ("C8", "URL https://data.test/a.csv is downloaded by both 'src-a' and 'src-b': one source, one crawler.", BASE_FIELDS,
     [_crawler(fields=("a",), downloads=(_download("a.csv"),)),
      _crawler("src-b", fields=("b",), downloads=(_download("a.csv"),))], None),
    ("C9", "Crawler 'src-a': no download is the edition 2026 of 'A' (https://data.test/2026/a.csv): give the edition "
           "and the download the same year and URL.", BASE_FIELDS,
     [dataclasses.replace(_crawler(downloads=(_download("a.csv", "https://data.test/2025/a.csv"),)),
                          editions=(Edition("A", 2026, "https://data.test/{year}/a.csv"),))], None),
    ("C9", "Crawler 'src-a': the URL of 'A' is the same for every year: write {year} or {yy:02d} in it.", BASE_FIELDS,
     [dataclasses.replace(_crawler(downloads=(_download("a.csv"),)),
                          editions=(Edition("A", 2026, "https://data.test/a.csv"),))], None),
    ("K1", "Crawler 'src-a' claims 'populaton', which is not in FIELDS (did you mean 'population'?)",
     (_field("population"),), [_crawler(fields=("populaton", "population"))], None),
    ("K2", "Field 'a' is claimed 2 times (src-a, src-b): exactly one crawler may claim it.", BASE_FIELDS,
     [_crawler(), _crawler("src-b", fields=("a",))], None),
    ("K3", "Field 'c' is not claimed by any crawler: add it to one crawler's fields.",
     BASE_FIELDS + (_field("c", str),), [_crawler()], None),
    ("K4", "Field 'c' is derived from a, b: no crawler may claim it (src-a does).",
     BASE_FIELDS + (Field("c", float, "a per b", extract=column("a"), inputs=("a", "b")),),
     [_crawler(fields=("a", "b", "c"))], None),
    ("K5", "Field 'c' is derived from 'bb', which is not a Field before it in FIELDS (did you mean 'b'?)",
     BASE_FIELDS + (Field("c", float, "a per b", extract=column("a"), inputs=("a", "bb")),), [_crawler()], None),
    ("K5", "Field 'c' is derived from 'd', which is not a Field before it in FIELDS",
     BASE_FIELDS + (Field("c", float, "c from d", extract=column("d"), inputs=("d",)), _field("d")),
     [_crawler(fields=("a", "b", "d"))], None),
    ("M0", "mise.toml not found at", BASE_FIELDS, [_crawler()], "<missing>"),
    ("M0", "mise.toml is not valid TOML", BASE_FIELDS, [_crawler()], "[tasks.crawler-src-a\n"),
    ("M1", "Crawler 'src-a' has no mise task: add to mise.toml\n[tasks.crawler-src-a]\nrun = \"%s\"" % task_command("src-a"),
     BASE_FIELDS, [_crawler()], "[tasks.pipeline-check]\nrun = \"x\"\n"),
    ("M1", "mise task 'crawler-src-a' runs 'python -m uszipcode.data crawl src_a': expected \"%s\"." % task_command("src-a"),
     BASE_FIELDS, [_crawler()], '[tasks.crawler-src-a]\nrun = "python -m uszipcode.data crawl src_a"\n'),
    ("M2", "mise task 'crawler-old' has no crawler named 'old': remove the task or register the crawler.",
     BASE_FIELDS, [_crawler()], _mise(["src-a", "old"])),
]


@pytest.mark.parametrize("rule, text, fields, crawlers, mise", CASES, ids=["%s-%d" % (c[0], i) for i, c in enumerate(CASES)])
def test_each_rule(tmp_path, rule, text, fields, crawlers, mise):
    path = tmp_path / "mise.toml"
    if mise != "<missing>":
        path.write_text(_mise([c.name for c in crawlers]) if mise is None else mise, encoding="utf-8")
    problems = validate(list(fields), crawlers, str(path))
    assert any(p.startswith("[%s] " % rule) and text in p for p in problems), problems


def test_the_valid_base_has_no_problem(tmp_path):
    path = tmp_path / "mise.toml"
    path.write_text(_mise(["src-a"]), encoding="utf-8")
    assert validate(list(BASE_FIELDS), [_crawler()], str(path)) == []
    assert validate(list(BASE_FIELDS), [_crawler()], None) == []  # mise.toml not checked
    derived = Field("c", float, "a per b", extract=column("a"), inputs=("a", "b"))
    assert validate(list(BASE_FIELDS) + [derived], [_crawler()], str(path)) == []  # claimed by no crawler


def test_all_problems_are_reported_together(tmp_path):
    path = tmp_path / "mise.toml"
    path.write_text("", encoding="utf-8")
    with pytest.raises(RegistryError) as e:
        require_valid(list(BASE_FIELDS) + [_field("housing_units")], [_crawler()], str(path))
    assert [p[:4] for p in e.value.problems] == ["[K3]", "[M1]"]
    assert str(e.value).splitlines() == [
        "registry check failed: 2 problem(s)",
        "  1. [K3] Field 'housing_units' is not claimed by any crawler: add it to one crawler's fields.",
        "  2. [M1] Crawler 'src-a' has no mise task: add to mise.toml",
        "       [tasks.crawler-src-a]",
        '       run = "python -m uszipcode.data crawl src-a"',
    ]


def test_check_fails_with_exit_code_2(tmp_path, capsys):
    paths = dataclasses.replace(Paths.under(str(tmp_path)), mise_toml=str(tmp_path / "mise.toml"))
    (tmp_path / "mise.toml").write_text(_mise([c.name for c in CRAWLERS[:-1]]), encoding="utf-8")
    kw = dict(paths=paths, history_fields=HISTORY_FIELDS)
    assert main(["check"], FIELDS, CRAWLERS, **kw) == 2
    err = capsys.readouterr().err
    assert "registry check failed: 1 problem(s)" in err and "[M1] Crawler '%s' has no mise task" % CRAWLERS[-1].name in err
    assert main(["crawl", CRAWLERS[-1].name], FIELDS, CRAWLERS, **kw) == 2  # crawl and build check first
    assert main(["build"], FIELDS, CRAWLERS, **kw) == 2


def _reference(name="a", url="https://other.test/b.csv", **kw):
    return Reference({name: column("x")}, (_download("b.csv", url),), _parse, "a second source", **kw)


@pytest.mark.parametrize("reference, rule, text", [
    (_reference("aa"), "V1",
     "Reference 'aa' has values for 'aa', which no crawler fills and which is not derived (did you mean 'a'?): fix the name."),
    (_reference(url="https://data.test/src-a.csv"), "V2",
     "Reference 'a' downloads https://data.test/src-a.csv, which the crawler reads too: a file cannot verify itself"),
    (_reference(tolerance=-0.1), "V3", "Reference 'a' needs values, downloads, a tolerance from 0 to below 1"),
    (_reference(min_agreement=0), "V3", "and a min_agreement above 0 up to 1."),
    (Reference({"a": column("x")}, (), _parse, "a second source"), "V3", "Reference 'a' needs values, downloads"),
    (Reference({}, (_download("b.csv"),), _parse, "a second source"), "V3", "Reference '' needs values, downloads"),
    (_reference(at_least=("b",)), "V3",
     "Reference 'a' names a limit (at_most, at_least) for 'b': a limit is for a Field of its values, and a Field has one."),
    (_reference(at_most=("a",), at_least=("a",)), "V3", "Reference 'a' names a limit (at_most, at_least) for 'a': "),
    (_reference(measure={"b": abs}), "V3", "Reference 'a' names a measure for 'b': a measure is for a Field of its values."),
    (_reference(url="http://other.test/b.csv"), "C6", "Reference 'a': URL http://other.test/b.csv must start with https://."),
])
def test_reference_rules(reference, rule, text):
    assert validate(BASE_FIELDS, [_crawler()], None, references=[_reference()]) == []
    problems = validate(BASE_FIELDS, [_crawler()], None, references=[reference])
    assert any(p.startswith("[%s] " % rule) and text in p for p in problems), problems


def test_a_reference_can_give_a_limit_and_have_the_name_of_a_group():
    assert validate(BASE_FIELDS, [_crawler()], None, references=[_reference(at_most=("a",), module="group")]) == []
    assert _reference().name == "a" and _reference(module="group").name == "group"


def test_a_reference_can_compare_a_measure_and_be_for_a_derived_field():
    assert validate(BASE_FIELDS, [_crawler()], None, references=[_reference(measure={"a": abs})]) == []
    fields = BASE_FIELDS + (Field("d", float, "b per a", extract=column("b"), inputs=("a", "b")),)
    assert validate(fields, [_crawler()], None, references=[_reference("d")]) == []
    # the file of the crawler of its inputs cannot verify it (V2), and "e" is neither filled nor derived (V1)
    problems = validate(fields, [_crawler()], None, references=[_reference("d", url="https://data.test/src-a.csv"), _reference("e")])
    assert [p[:4] for p in problems] == ["[V2]", "[V1]"]
    assert "Reference 'd' downloads https://data.test/src-a.csv, which the crawler reads too" in problems[0]
    assert "Reference 'e' has values for 'e', which no crawler fills and which is not derived: fix the name." in problems[1]


# --------------------------------------------------------------------------------------- history table
def _history_crawler(name="hist-a", fields=("h",)):
    return Crawler(name, tuple(fields), (_download(name + ".csv"),), _parse, history=True)


@pytest.mark.parametrize("history_fields, crawlers, rule, text", [
    ((_field("h"),), [_history_crawler(fields=("a",))], "K1",
     "Crawler 'hist-a' claims 'a', which is not in HISTORY_FIELDS"),
    ((_field("h"), _field("g")), [_history_crawler()], "K3",
     "Field 'g' is not claimed by any history crawler: add it to one history crawler's fields."),
    ((_field("h"), _field("year")), [_history_crawler(fields=("h", "year"))], "F2",
     "Field name 'year' is reserved for the primary key"),
    ((_field("h"), Field("g", float, "h per h", extract=column("h"), inputs=("h",))), [_history_crawler()], "K5",
     "Field 'g' of HISTORY_FIELDS is derived: derived Fields belong to FIELDS."),
    ((dataclasses.replace(_field("h", str), compressed=True),), [_history_crawler()], "F8",
     "Field 'h' is compressed: only a str Field of FIELDS can be compressed."),
    ((dataclasses.replace(_field("h"), simple=True),), [_history_crawler()], "F10",
     "History Field 'h' is marked simple: the simple release has only Fields of FIELDS."),
])
def test_history_rules(tmp_path, history_fields, crawlers, rule, text):
    path = tmp_path / "mise.toml"
    path.write_text(_mise(["src-a"] + [c.name for c in crawlers]), encoding="utf-8")
    problems = validate(list(BASE_FIELDS), [_crawler()] + crawlers, str(path), list(history_fields))
    assert any(p.startswith("[%s] " % rule) and text in p for p in problems), problems


def test_a_history_crawler_may_download_a_file_of_one_other_crawler(tmp_path):
    shared = _download("a.csv")
    main_crawler = _crawler(downloads=(shared,))
    history_crawler = Crawler("hist-a", ("h",), (shared, _download("b.csv")), _parse, history=True)
    path = tmp_path / "mise.toml"
    path.write_text(_mise(["src-a", "hist-a", "hist-b", "src-b"]), encoding="utf-8")
    fields, history_fields = list(BASE_FIELDS) + [_field("c")], [_field("h"), _field("g")]

    problems = validate(list(BASE_FIELDS), [main_crawler, history_crawler], str(path), history_fields[:1])
    assert not [p for p in problems if not p.startswith("[M")], problems  # the mise tasks are for the cases below
    # two history crawlers, two main crawlers, or three crawlers: one source, one crawler
    second_history = Crawler("hist-b", ("g",), (shared,), _parse, history=True)
    second_main = _crawler("src-b", fields=("c",), downloads=(shared,))
    for crawlers, names in (([_crawler(), history_crawler, second_history], "'hist-a' and 'hist-b'"),
                            ([main_crawler, second_main, _history_crawler()], "'src-a' and 'src-b'"),
                            ([main_crawler, second_main, history_crawler], "'hist-a' and 'src-a' and 'src-b'")):
        problems = validate(fields, crawlers, str(path), history_fields)
        assert ("[C8] URL https://data.test/a.csv is downloaded by both %s: one source, one crawler." % names) in problems


def test_a_history_column_may_not_have_the_name_of_a_field(tmp_path):
    path = tmp_path / "mise.toml"
    path.write_text(_mise(["src-a", "hist-a"]), encoding="utf-8")
    fields = [_field("a"), _field("a_by_year")]
    problems = validate(fields, [_crawler(fields=("a", "a_by_year")), _history_crawler(fields=("a",))], str(path),
                        [_field("a")])
    assert problems == ["[F9] History Field 'a' is the column 'a_by_year' of the database, which is also a Field "
                        "of FIELDS: rename one."]


def test_history_fields_count_towards_the_column_limit(tmp_path):
    path = tmp_path / "mise.toml"
    path.write_text(_mise(["src-a", "hist-a"]), encoding="utf-8")
    names = tuple("h%d" % i for i in range(1998))
    problems = validate(list(BASE_FIELDS), [_crawler(), _history_crawler(fields=names)], str(path),
                        [_field(n) for n in names])
    assert problems == ["[F7] The database would have 2001 columns (zipcode, 2 Fields, 1998 history Fields), "
                        "but SQLite allows 2000: remove Fields."]


def test_a_field_name_may_be_in_both_catalogs(tmp_path):
    path = tmp_path / "mise.toml"
    path.write_text(_mise(["src-a", "hist-a"]), encoding="utf-8")
    assert validate(list(BASE_FIELDS), [_crawler(), _history_crawler(fields=("a",))], str(path), [_field("a")]) == []


def test_task_command():
    assert task_command("census-dhc") == "python -m uszipcode.data crawl census-dhc"
