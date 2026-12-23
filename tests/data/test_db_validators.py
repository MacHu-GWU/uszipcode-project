# -*- coding: utf-8 -*-

"""
Validators: the limits of a value (D8) and the number of values (D9), and what the validators of the real
Fields catch when a source changes. The last part breaks a source on purpose, one way at a time.
"""

import dataclasses

import pytest

from uszipcode.data import build as build_mod
from uszipcode.data.core import ContractError, Crawler, Download, Field, Validator, column, parse_float, parse_int
from uszipcode.data.crawl import check_rows, coerce
from uszipcode.data.fields import FIELDS
from uszipcode.data.fields.history import HISTORY_FIELDS

DOWNLOADS = (Download("a.csv", "https://data.test/a.csv"),)


def _check(field, rows, history=False):
    crawler = Crawler("src", (field.name,), DOWNLOADS, lambda files: [], history=history)
    return check_rows(crawler, {field.name: field}, rows)


def _error(field, rows, history=False) -> str:
    with pytest.raises(ContractError) as e:
        _check(field, rows, history)
    return str(e.value)


def _zips(n):
    return ["%05d" % (10001 + i) for i in range(n)]


@pytest.mark.parametrize("validator, inside, outside", [
    (Validator(low=1), (1, 10 ** 9), (0, -1)),
    (Validator(high=5), (5, -3), (6,)),
    (Validator(low=1, high=5), (1, 3, 5), (0, 6)),
    (Validator(min_values=5), (-1, 0, 10 ** 9), ()),  # no limits
])
def test_limits_are_inclusive(validator, inside, outside):
    field = Field("n", int, "a count", extract=column("n"), validator=validator)
    for value in inside:
        assert coerce(field, value) == (value, None)
    for value in outside:
        assert coerce(field, value)[1][0] == "D8"
    assert coerce(field, None) == (None, None)  # NULL is never outside


def test_the_text_of_a_validator():
    assert str(Validator(low=2499, high=250001, min_values=29000)) == "2,499 to 250,001, at least 29,000 values"
    assert str(Validator(low=0)) == "0 to any" and str(Validator(min_values=3)) == "at least 3 values"


def test_rule_d8_names_the_row_and_the_limit():
    field = Field("x", float, "a share", extract=column("x", parse_float), validator=Validator(low=0, high=1))
    message = _error(field, [("10001", {"x": "0.5"}), ("20037", {"x": "50"}), ("20013", {"x": "-0.1"})])
    assert "[D8] row 2, zipcode 20037, field x: 50.0 is above 1, the highest value its validator allows" in message
    assert "[D8] row 3, zipcode 20013, field x: -0.1 is below 0, the lowest value its validator allows" in message


def test_a_column_that_is_outside_everywhere_is_not_called_null():
    field = Field("n", int, "a count", extract=column("n", parse_int), validator=Validator(high=5))
    message = _error(field, [("10001", {"n": "6"}), ("20037", {"n": "7"})])
    assert "2 problem(s)" in message and "[D8]" in message and "[D4]" not in message


def test_rule_d9():
    field = Field("n", int, "a count", extract=column("n", parse_int), validator=Validator(min_values=3))
    rows = [(z, {"n": "1"}) for z in _zips(3)] + [("20037", {"n": ""})]
    assert _check(field, rows)[1]["non_null"] == {"n": 3}
    assert ("[D9] Field 'n' has 2 values, but its validator expects at least 3: the source may be incomplete"
            in _error(field, rows[1:]))
    # NULL in every row is rule D4 alone
    message = _error(field, [(z, {"n": ""}) for z in _zips(4)])
    assert "[D4]" in message and "[D9]" not in message


def test_rule_d9_holds_for_every_year_of_a_history_field():
    field = Field("n", int, "a count", extract=column("n", parse_int), validator=Validator(min_values=3))
    rows = [(z, {"year": y, "n": "1"}) for y in (2011, 2012) for z in _zips(3)]
    assert len(_check(field, rows, history=True)[0]) == 6
    empty_year = rows + [(z, {"year": 2013, "n": ""}) for z in _zips(3)]  # 6 values in all, none of 2013
    message = _error(field, empty_year[1:], history=True)
    assert "[D9] Field 'n' has 2 values of 2011, but its validator expects at least 3" in message
    assert "[D9] Field 'n' has 0 values of 2013, but its validator expects at least 3" in message
    assert "2012" not in message


def test_a_derived_field_keeps_its_limits():
    """``build`` computes derived Fields with the same check; its rule is B4."""
    fields = [Field("a", int, "A", extract=column("a")),
              Field("twice", int, "2 x a", inputs=("a",), extract=lambda row: 2 * row["a"], validator=Validator(high=10))]
    rows = [["10001", 5, None]]
    build_mod.derive(rows, fields)
    assert rows == [["10001", 5, 10]]
    with pytest.raises(ContractError) as e:
        build_mod.derive([["10001", 6, None]], fields)
    assert "[B4] derived Field twice, zipcode 10001: 12 is above 10, the highest value its validator allows" in str(e.value)


# ------------------------------------------------------------------ the two demo Fields, on broken sources
LAND = next(f for f in FIELDS if f.name == "land_area_in_sqmi")
INCOME = next(f for f in FIELDS if f.name == "median_household_income")
INCOME_BY_YEAR = next(f for f in HISTORY_FIELDS if f.name == "median_household_income")

# the largest ZCTA (99557), a big one and a small one, in square miles; the source has 33,791 rows
LARGEST_SQMI = (13680.095, 8050.538, 0.624)


def _land_rows(factor=1.0, n=33791):
    return [(z, {"ALAND_SQMI": repr(LARGEST_SQMI[i % 3] * factor)}) for i, z in enumerate(_zips(n))]


def test_land_area_passes_as_the_source_is_today():
    records, stats = _check(LAND, _land_rows())
    assert len(records) == stats["non_null"]["land_area_in_sqmi"] == 33791


@pytest.mark.parametrize("unit, factor", [("km2", 2.589988), ("acres", 640), ("m2", 2589988.11)])
def test_land_area_in_another_unit_is_stopped(unit, factor):
    assert "[D8]" in _error(LAND, _land_rows(factor))


def test_half_a_land_area_file_is_stopped():
    assert "[D9] Field 'land_area_in_sqmi' has 16,895 values, but its validator expects at least 33,000" \
        in _error(LAND, _land_rows(n=16895))


def _income_rows(*values, n=30547, **extra):
    """``n`` ordinary values, plus these."""
    cells = list(values) + ["72067"] * (n - len(values))
    return [(z, dict(extra, B19013_001E=cell)) for z, cell in zip(_zips(n), cells)]


def test_median_income_passes_with_its_lowest_and_highest_code():
    records, _ = _check(INCOME, _income_rows("2499", "250001", "-666666666"))
    assert [v[0] for _, v in records[:4]] == [2499, 250001, None, 72067]


@pytest.mark.parametrize("change, value", [
    ("thousands of dollars", "72"), ("a new code for no value", "0"), ("a new top code", "300001"),
])
def test_median_income_with_another_meaning_is_stopped(change, value):
    assert "[D8]" in _error(INCOME, _income_rows(value))


def test_median_income_of_only_a_part_of_the_country_is_stopped():
    assert "[D9]" in _error(INCOME, _income_rows(n=5000))


def test_the_history_has_the_limits_of_the_field():
    assert INCOME_BY_YEAR.validator == INCOME.validator
    row = {"B19013_001E": "300001"}
    small = dataclasses.replace(INCOME_BY_YEAR, validator=dataclasses.replace(INCOME_BY_YEAR.validator, min_values=1))
    assert "[D8]" in _error(small, [("10001", dict(row, year=2025))], history=True)


# ------------------------------------------------------------------------------ the boxes, on broken sources
BOUNDS = {f.name: f for f in FIELDS if f.name.startswith("bounds_")}
EDGES = {"bounds_west": "Xmin", "bounds_east": "Xmax", "bounds_north": "Ymax", "bounds_south": "Ymin"}
# real boxes (Xmin, Xmax, Ymax, Ymin) of the ZCTAs at the four ends of the country: 99546 on Adak, 96950 on Saipan,
# 99723 in Utqiagvik and 96799 in American Samoa; and 20037 in Washington. The source has 33,791 rows
BOXES = ((-176.696692, -176.545781, 51.959619, 51.810493), (145.689571, 145.830505, 15.290081, 15.091875),
         (-156.924498, -156.595824, 71.341324, 71.230282), (-171.092834, -169.418925, -11.0451, -14.373776),
         (-77.064696, -77.04624, 38.910414, 38.87131))


def _box_rows(name, change=lambda box: box, n=33791):
    """The source rows for one edge: the real boxes again and again, each one changed by ``change``."""
    at = ("Xmin", "Xmax", "Ymax", "Ymin").index(EDGES[name])
    return [(z, {EDGES[name]: change(BOXES[i % len(BOXES)])[at]}) for i, z in enumerate(_zips(n))]


@pytest.mark.parametrize("name", sorted(BOUNDS))
def test_the_boxes_at_the_ends_of_the_country_pass(name):
    assert _check(BOUNDS[name], _box_rows(name))[1]["non_null"][name] == 33791


@pytest.mark.parametrize("name", ["bounds_north", "bounds_south"])
def test_a_longitude_as_a_latitude_is_stopped(name):
    """No ZCTA lies between 64.5 degrees west and 144.6 east, so no longitude is a possible latitude. A latitude
    passes as a longitude: that is for the second source to find."""
    message = _error(BOUNDS[name], _box_rows(name, lambda box: (box[3], box[2], box[1], box[0])))
    assert "33791 problem(s)" in message and "[D8]" in message  # every row: also those of Guam and Saipan, east of Greenwich
    turned = [(z, {EDGES[other]: row[EDGES[name]]}) for other in ("bounds_west",) for z, row in _box_rows(name)]
    assert len(_check(BOUNDS["bounds_west"], turned)[0]) == 33791


@pytest.mark.parametrize("name", sorted(BOUNDS))
def test_boxes_in_meters_are_stopped(name):
    assert "[D8]" in _error(BOUNDS[name], _box_rows(name, lambda box: tuple(111319.49 * degrees for degrees in box)))


def test_half_a_file_of_boxes_is_stopped():
    assert "[D9] Field 'bounds_west' has 16,895 values, but its validator expects at least 33,000" \
        in _error(BOUNDS["bounds_west"], _box_rows("bounds_west", n=16895))


# ---------------------------------------------------------------- the polygon and the radius, when broken
POLYGON = next(f for f in FIELDS if f.name == "polygon")
RADIUS = next(f for f in FIELDS if f.name == "radius_in_miles")
SQUARE = '{"type":"Polygon","coordinates":[[[-77.0,38.9],[-76.9,38.9],[-76.9,39.0],[-77.0,39.0],[-77.0,38.9]]]}'
# real boxes (west, east, north, south) and their radius: 38503 has the smallest; 99503 in Anchorage the largest, its box
# reaches 8.4 degrees to the west; 20037 in Washington
RADII = (("38503", -85.506141, -85.505345, 36.16353, 36.162813, 0.033), ("99503", -158.255469, -149.85886, 62.087915, 61.172534, 141.304),
         ("20037", -77.064696, -77.04624, 38.910414, 38.87131, 1.439))


def _polygon_rows(n=33791, without=0):
    """The source rows of the boundary file; the first ``without`` records have no shape."""
    return [(z, {"geometry": None if i < without else SQUARE}) for i, z in enumerate(_zips(n))]


def test_every_zcta_has_a_polygon():
    assert _check(POLYGON, _polygon_rows())[1]["non_null"]["polygon"] == 33791
    assert (POLYGON.validator.low, POLYGON.validator.high) == (None, None)  # a text has no limits


def test_half_a_file_of_polygons_is_stopped():
    assert "[D9] Field 'polygon' has 16,895 values, but its validator expects at least 33,000" \
        in _error(POLYGON, _polygon_rows(n=16895))


def test_many_records_without_a_shape_are_stopped():
    assert _check(POLYGON, _polygon_rows(without=791))[1]["non_null"]["polygon"] == 33000
    assert "[D9] Field 'polygon' has 32,999 values" in _error(POLYGON, _polygon_rows(without=792))


def _derive_radius(field=RADIUS):
    catalog = [*BOUNDS.values(), field]
    rows = [[z, *(dict(zip(("bounds_west", "bounds_east", "bounds_north", "bounds_south"), box))[f.name] for f in catalog[:4]), None]
            for z, *box, _ in RADII]
    build_mod.derive(rows, catalog)
    return {row[0]: row[-1] for row in rows}


def test_the_smallest_and_the_largest_radius_pass():
    radii = _derive_radius()
    assert {z: round(radii[z], 3) for z in radii} == {z: miles for z, *_, miles in RADII}
    # a derived Field has as many values as the PK set of a build: no number of values
    assert (RADIUS.validator.low, RADIUS.validator.high, RADIUS.validator.min_values) == (0, 200, 0)


@pytest.mark.parametrize("unit, factor, stopped", [
    ("kilometers", 1.609344, ["99503"]), ("meters", 1609.344, ["99503", "20037"]), ("feet", 5280, ["99503", "20037"])])
def test_a_radius_in_another_unit_stops_the_build(unit, factor, stopped):
    """In kilometers only the largest radii are above the limit, so a small PK set is built without a stop. The
    smallest radius is below the limit in meters and in feet too: 54 m, 176 feet."""
    other = dataclasses.replace(RADIUS, extract=lambda row: factor * RADIUS.extract(row))
    with pytest.raises(ContractError) as e:
        _derive_radius(other)
    lines = str(e.value).splitlines()[1:]
    assert [line.split("zipcode ")[1][:5] for line in lines] == stopped
    assert all("[B4] derived Field radius_in_miles" in line and line.endswith("is above 200, the highest value its validator allows")
               for line in lines)


def test_the_whole_diagonal_as_the_radius_stops_the_build():
    twice = dataclasses.replace(RADIUS, extract=lambda row: 2 * RADIUS.extract(row))
    with pytest.raises(ContractError, match="zipcode 99503: 282.6"):
        _derive_radius(twice)
