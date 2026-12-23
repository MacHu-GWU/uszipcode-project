# -*- coding: utf-8 -*-

"""
``median_household_income`` and its margin of error. Claimed by ``census-acs5``.

The Census writes a median below $2,500 as 2499 and one above $250,000 as 250001: in all 14
vintages from 2011 to 2024 these are the lowest and the highest value, so they are the limits. The vintage
with the fewest values has 30,547 (30,414 margins of error); the largest margin of error is 553,144.
"""

from ..core import Field, Validator, census_int, column

FIELDS = (
    Field(
        name="median_household_income",
        dtype=int,
        simple=True,
        description="Median household income in the ZCTA, latest ACS 5-year table B19013 (B19013_001E)",
        unit="dollars",
        extract=column("B19013_001E", census_int),
        validator=Validator(low=2499, high=250001, min_values=29000),
        examples=(({"B19013_001E": "98917"}, 98917), ({"B19013_001E": "-666666666"}, None)),
    ),
    Field(
        name="median_household_income_moe",
        dtype=int,
        description="Margin of error (90%) of median_household_income (B19013_001M)",
        unit="dollars",
        extract=column("B19013_001M", census_int),
        validator=Validator(low=0, high=1000000, min_values=29000),
        examples=(({"B19013_001M": "13066"}, 13066), ({"B19013_001M": "-222222222"}, None)),
    ),
)
