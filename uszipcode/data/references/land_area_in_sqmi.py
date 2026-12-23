# -*- coding: utf-8 -*-

"""
``land_area_in_sqmi``, from the relationship file of the 2020 Census between ZCTAs and counties (7 MB, no key). It
gives the land area of every ZCTA in square meters.

The ZCTAs are those of the crawler, but the areas are of 2020. The Census corrects water and land every year, so
nearly all of the areas are within 1%, not all. In another unit, or one row off, none or few are.
"""

import csv

from ..core import Download, Reference

FILENAME = "tab20_zcta520_county20_natl.txt"
URL = "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/" + FILENAME
SQUARE_METERS_PER_SQUARE_MILE = 2589988.110336


def parse(files):
    seen = set()
    with open(files[FILENAME], encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh, delimiter="|"):
            zcta = row["GEOID_ZCTA5_20"]
            # one row per ZCTA and county, each with the area of the whole ZCTA; blank: a part of a county without a ZCTA
            if zcta and zcta not in seen:
                seen.add(zcta)
                yield zcta, row


def square_miles(row):
    return round(int(row["AREALAND_ZCTA5_20"]) / SQUARE_METERS_PER_SQUARE_MILE, 3)  # as the Gazetteer writes it


REFERENCE = Reference(
    values={"land_area_in_sqmi": square_miles},
    downloads=(Download(FILENAME, URL, magic=b"\xef\xbb\xbfOID_ZCTA5_20|"),),
    parse=parse,
    description="2020 Census relationship file, ZCTA to county, %s" % URL,
    tolerance=0.01,
    min_agreement=0.98,
)
