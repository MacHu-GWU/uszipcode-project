# -*- coding: utf-8 -*-

"""
The references: a second official source for the values of a Field, one module per Field.
``REFERENCES`` is the registry; ``verify`` compares them with the outputs of the crawlers.

A module has the name of the module of its Fields in ``fields/`` and defines ``REFERENCE``:
the file it downloads, a ``parse()`` with one row per ZIP, how to read the value from a row,
and how exact the agreement must be. It imports only ``..core`` and ``..crawlers`` (for the
year in use).
"""

from . import bounds, land_area_in_sqmi, median_household_income, polygon, radius_in_miles

#: every module of this folder, in the order of the catalog; ``check`` fails if one is left out (rule L1)
MODULES = (land_area_in_sqmi, bounds, radius_in_miles, median_household_income, polygon)

REFERENCES = [m.REFERENCE for m in MODULES]
