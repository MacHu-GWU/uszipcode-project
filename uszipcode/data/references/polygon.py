# -*- coding: utf-8 -*-

"""
``polygon``, from the Census Gazetteer ZCTA file of 2021 (1 MB, no key): the land and the water area of every ZCTA.

No source has the boundary a second time, so a measure of it is compared: the area that the polygon covers on
the ellipsoid, with the land and water area of the ZCTA.

The boundary file is of 2020 and has no later edition. The Gazetteer of 2021 is the first with the ZCTAs of the
2020 census (that of 2020 still has those of 2010), so ``YEAR`` does not follow the crawler: nothing here changes.

Nine of ten areas are within 1%. The others are not wrong. On a coast the polygon ends at the shore, while the
Gazetteer counts the sea that belongs to the ZCTA as water; and the line of a ZCTA below one square mile, drawn
for a map at 1:500,000, changes its area by more than 1%. With the polygon of another ZCTA (rows that were mixed
up) next to none agree, and with a hole counted as land or a part left out fewer than nine of ten. A polygon in
the wrong place with the same area is not found.
"""

import json
import math

from ..core import SQUARE_METERS_PER_SQUARE_MILE, Download, Reference
from ..crawlers import zip_basics

YEAR = 2021
URL = zip_basics.ZCTAS.url_of(YEAR)  # the file of zip-basics, of the first year with these ZCTAs
FILENAME = URL.rsplit("/", 1)[-1]

#: GRS80, the ellipsoid of the coordinates (NAD83): its semi-major axis in meters and its eccentricity
A, E = 6378137.0, math.sqrt(0.00669438002290)


def parse(files):
    for row in zip_basics.read_gazetteer(files[FILENAME])[1]:
        yield row["GEOID"], row


def _q(latitude: float) -> float:
    """The area on the ellipsoid between the equator and a latitude, for one radian of longitude, is ``A * A / 2`` times this."""
    s = math.sin(math.radians(latitude))
    return (1 - E * E) * (s / (1 - E * E * s * s) - math.log((1 - E * s) / (1 + E * s)) / (2 * E))


def _ring_area(ring) -> float:
    """Square meters inside a ring of ``[longitude, latitude]`` points."""
    q = [_q(y) for _, y in ring]
    total = sum(math.radians(ring[i + 1][0] - ring[i][0]) * (q[i] + q[i + 1]) for i in range(len(ring) - 1))
    return abs(total) * A * A / 4


def area_in_sqmi(geojson: str) -> float:
    """The area of a GeoJSON Polygon or MultiPolygon in square miles: its outer rings without their holes."""
    geometry = json.loads(geojson)
    if geometry["type"] not in ("Polygon", "MultiPolygon"):
        raise ValueError("a %s is not a Polygon or MultiPolygon" % geometry["type"])
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    square_meters = sum(_ring_area(rings[0]) - sum(map(_ring_area, rings[1:])) for rings in polygons)
    return round(square_meters / SQUARE_METERS_PER_SQUARE_MILE, 6)


def land_and_water(row):
    """``ALAND`` and ``AWATER`` are square meters."""
    return round((int(row["ALAND"]) + int(row["AWATER"])) / SQUARE_METERS_PER_SQUARE_MILE, 6)


REFERENCE = Reference(
    values={"polygon": land_and_water},
    measure={"polygon": area_in_sqmi},
    downloads=(Download(FILENAME, URL, magic=b"PK\x03\x04"),),
    parse=parse,
    description="%d Census Gazetteer, the land and water area of each ZCTA, %s" % (YEAR, URL),
    tolerance=0.01,
    min_agreement=0.9,
)
