# -*- coding: utf-8 -*-

"""
The four ``bounds_*``, from the Census Gazetteer ZCTA file of the same year as the boundaries (1 MB, no key). It has
the internal point of every ZCTA, which the Census Bureau puts inside the ZCTA. So every point lies in its box.

A point is not an edge, so the values are not compared for being equal: the west and the south edge of a box
are at most the longitude and the latitude of its point, the east and the north edge at least.

With the box of another ZCTA (rows that were mixed up), or with longitude and latitude the wrong way round,
thousands of points lie outside. A box that is too large still holds its point: this does not find it.
"""

from ..core import Download, Reference, column, parse_float
from ..crawlers import zcta_geometry, zip_basics

YEAR = zcta_geometry.TIGER_YEAR
URL = zip_basics.ZCTAS.url_of(YEAR)  # the file of zip-basics, of the year of the boundaries
FILENAME = URL.rsplit("/", 1)[-1]


def parse(files):
    for row in zip_basics.read_gazetteer(files[FILENAME])[1]:
        yield row["GEOID"], row


LONGITUDE, LATITUDE = column("INTPTLONG", parse_float), column("INTPTLAT", parse_float)

REFERENCE = Reference(
    module="bounds",
    values={"bounds_west": LONGITUDE, "bounds_east": LONGITUDE, "bounds_north": LATITUDE, "bounds_south": LATITUDE},
    at_most=("bounds_west", "bounds_south"),
    at_least=("bounds_east", "bounds_north"),
    downloads=(Download(FILENAME, URL, magic=b"PK\x03\x04"),),
    parse=parse,
    description="%d Census Gazetteer, the internal point of each ZCTA, %s" % (YEAR, URL),
)
