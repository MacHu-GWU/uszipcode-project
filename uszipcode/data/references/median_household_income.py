# -*- coding: utf-8 -*-

"""
``median_household_income`` and its margin of error, from the ACS Summary File: table B19013 as one text file for
all geographies of the country (18 MB, no key). The crawlers read the same estimates from the Census Data API, in
another format and with other column names, so every value must be equal.
"""

import csv

from ..core import Download, Reference, census_int, column
from ..crawlers import census_acs5

YEAR = census_acs5.YEAR
FILENAME = "acsdt5y%d-b19013.dat" % YEAR
URL = "https://www2.census.gov/programs-surveys/acs/summary_file/%d/table-based-SF/data/5YRData/%s" % (YEAR, FILENAME)
#: GEO_ID of a 2020 ZCTA: summary level 860, then Z200US and the code
ZCTA_PREFIX = "860Z200US"


def parse(files):
    with open(files[FILENAME], encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh, delimiter="|"):
            if row["GEO_ID"].startswith(ZCTA_PREFIX):
                yield row["GEO_ID"][len(ZCTA_PREFIX):], row


REFERENCE = Reference(
    values={
        "median_household_income": column("B19013_E001", census_int),
        "median_household_income_moe": column("B19013_M001", census_int),
    },
    downloads=(Download(FILENAME, URL, magic=b"GEO_ID|"),),
    parse=parse,
    description="ACS Summary File %d-%d, table B19013, %s" % (YEAR - 4, YEAR, URL),
)
