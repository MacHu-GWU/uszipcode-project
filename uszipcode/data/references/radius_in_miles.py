# -*- coding: utf-8 -*-

"""
``radius_in_miles``, from the Census Gazetteer ZCTA file of the same year as the boundaries (1 MB, no key): the land
and the water area of every ZCTA.

No source has this radius: ``build`` computes it from the box. But the circle with this radius around the middle of
the box holds the whole ZCTA, so it is at least as large as the ZCTA. The radius is at least that of a circle with
the area of the ZCTA, land and water.

Half the radius, a radius in degrees, or that of another ZCTA (rows that were mixed up) is below this limit for
many ZCTAs. A radius that is too large is not found: that is for the validator, and only far above the largest.
"""

import math

from ..core import SQUARE_METERS_PER_SQUARE_MILE, Download, Reference
from ..crawlers import zcta_geometry, zip_basics

YEAR = zcta_geometry.TIGER_YEAR
URL = zip_basics.ZCTAS.url_of(YEAR)  # the file of zip-basics, of the year of the boundaries
FILENAME = URL.rsplit("/", 1)[-1]


def parse(files):
    for row in zip_basics.read_gazetteer(files[FILENAME])[1]:
        yield row["GEOID"], row


def least_radius(row):
    """The radius in miles of the circle with the area of the ZCTA: ``ALAND`` and ``AWATER`` are square meters."""
    square_miles = (int(row["ALAND"]) + int(row["AWATER"])) / SQUARE_METERS_PER_SQUARE_MILE
    return round(math.sqrt(square_miles / math.pi), 6)


REFERENCE = Reference(
    values={"radius_in_miles": least_radius},
    at_least=("radius_in_miles",),
    downloads=(Download(FILENAME, URL, magic=b"PK\x03\x04"),),
    parse=parse,
    description="%d Census Gazetteer, the radius of a circle with the land and water area of each ZCTA, %s" % (YEAR, URL),
)
