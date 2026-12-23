# -*- coding: utf-8 -*-

"""
census-acs5-history: a few ACS 5-year estimates for every vintage from 2011, for the
history columns. One Census Data API call per vintage (about 2 MB each), with the same
free key as ``census-dhc``. The API has no ZCTA data in the 5-year files before 2011.
A source row is one row of one vintage, with ``year`` set to that vintage.

``LAST_YEAR`` must follow ``census_acs5.YEAR`` (a test compares them).
"""

import json

from ..core import Crawler, Download, Edition, field_names
from ..keys import CENSUS_KEY
from ..fields.history import acs_population, median_household_income, median_home_value, median_rent

FIRST_YEAR, LAST_YEAR = 2011, 2024
DATASET = "https://api.census.gov/data/{year}/acs/acs5"  # answers 404 until the vintage is published
URL = DATASET + "?get={variables}&for=zip%20code%20tabulation%20area:*"
KEY_COLUMN = "zip code tabulation area"
VARIABLES = ("B01003_001E", "B01003_001M", "B19013_001E", "B19013_001M",
             "B25077_001E", "B25077_001M", "B25064_001E", "B25064_001M")
YEARS = tuple(range(FIRST_YEAR, LAST_YEAR + 1))


def filename(year: int) -> str:
    return "acs5_%d_zcta_history.json" % year


def parse(files):
    for year in YEARS:
        with open(files[filename(year)], encoding="utf-8") as fh:
            header, *records = json.load(fh)
        i_key = header.index(KEY_COLUMN)
        for record in records:
            yield record[i_key], dict(zip(header, record), year=year)


CRAWLER = Crawler(
    name="census-acs5-history",
    fields=field_names(acs_population, median_household_income, median_home_value, median_rent),
    downloads=tuple(Download(filename(year), URL.format(year=year, variables=",".join(VARIABLES)),
                             magic=b"[[", secret=CENSUS_KEY) for year in YEARS),
    parse=parse,
    description="ACS 5-year %d-%d -> population, median income, home value and rent by year" % (FIRST_YEAR, LAST_YEAR),
    history=True,
    editions=(Edition("American Community Survey 5-year", LAST_YEAR, DATASET),),
)
