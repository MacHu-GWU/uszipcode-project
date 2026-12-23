# -*- coding: utf-8 -*-

"""
``land_area_in_sqmi``. Claimed by ``zip-basics``.

Every ZCTA has a land area: 33,791 of them, from 0.001 to 13,680 square miles (99557 in Alaska). The upper
limit is above that, but below the area of 99557 in km2 (35,431), acres or m2, so another unit does not pass.
"""

from ..core import Field, Validator, column, parse_float

FIELDS = (
    Field(
        name="land_area_in_sqmi",
        dtype=float,
        simple=True,
        description="Land area of the ZCTA (Census Gazetteer ALAND_SQMI)",
        unit="sq mi",
        extract=column("ALAND_SQMI", parse_float),
        validator=Validator(low=0, high=20000, min_values=33000),
        examples=(({"ALAND_SQMI": "0.624"}, 0.624), ({"ALAND_SQMI": ""}, None)),
    ),
)
