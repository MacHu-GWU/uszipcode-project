# -*- coding: utf-8 -*-

"""
``bounds_west``, ``bounds_east``, ``bounds_north``, ``bounds_south``: the bounding box
of the ZCTA. Claimed by ``zcta-geometry``.

The box is the one each record of the TIGER/Line shapefile carries (``Xmin``, ``Xmax``,
``Ymin``, ``Ymax`` in the shapefile specification), so it covers the full-resolution
boundary, water included. A ZCTA that crosses the 180th meridian would have
``bounds_west`` > ``bounds_east`` (none does in the 2020 ZCTAs).

Every ZCTA has a box: 33,791 of them. The limits are those of the country. A longitude is between -180 and 180.
The ZCTAs lie between American Samoa (96799, from 14.4 degrees south) and the north coast of Alaska (99723, to
71.3 north), so a latitude is between -15 and 72. No ZCTA lies between 64.5 degrees west and 144.6 east: a
longitude in a latitude column does not pass, and neither do coordinates in meters.
"""

from ..core import Field, Validator, column, parse_float

SOURCE = "Census TIGER/Line ZCTA file, full-resolution boundary"  # no year: the edition is one constant in the crawler
LONGITUDE = Validator(low=-180, high=180, min_values=33000)
LATITUDE = Validator(low=-15, high=72, min_values=33000)

FIELDS = (
    Field(
        name="bounds_west",
        dtype=float,
        simple=True,
        description="West edge (smallest longitude) of the ZCTA bounding box; %s (Xmin)" % SOURCE,
        unit="degrees",
        extract=column("Xmin", parse_float),
        validator=LONGITUDE,
        examples=(({"Xmin": -77.064696}, -77.064696), ({"Xmin": None}, None)),
    ),
    Field(
        name="bounds_east",
        dtype=float,
        simple=True,
        description="East edge (largest longitude) of the ZCTA bounding box; %s (Xmax)" % SOURCE,
        unit="degrees",
        extract=column("Xmax", parse_float),
        validator=LONGITUDE,
        examples=(({"Xmax": -77.04624}, -77.04624), ({"Xmax": None}, None)),
    ),
    Field(
        name="bounds_north",
        dtype=float,
        simple=True,
        description="North edge (largest latitude) of the ZCTA bounding box; %s (Ymax)" % SOURCE,
        unit="degrees",
        extract=column("Ymax", parse_float),
        validator=LATITUDE,
        examples=(({"Ymax": 38.910414}, 38.910414), ({"Ymax": None}, None)),
    ),
    Field(
        name="bounds_south",
        dtype=float,
        simple=True,
        description="South edge (smallest latitude) of the ZCTA bounding box; %s (Ymin)" % SOURCE,
        unit="degrees",
        extract=column("Ymin", parse_float),
        validator=LATITUDE,
        examples=(({"Ymin": 38.87131}, 38.87131), ({"Ymin": None}, None)),
    ),
)
