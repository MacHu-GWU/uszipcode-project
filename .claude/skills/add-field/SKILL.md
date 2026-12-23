---
name: add-field
description: Add a column (a Field) to the uszipcode 3.0 database, from a source the pipeline reads already or from a new one, or complete an existing Field with a validator, a second source and a note. Use it when somebody asks for a new column, statistic or data source, or wants a Field documented and verified.
---

# Add a Field, or complete one

A complete Field has four parts: a definition with a validator, a crawler, a way to notice updates, and a second source to verify
it. Five are complete, copy from them: `land_area_in_sqmi`, `median_household_income`, `bounds` (four columns in one module),
`radius_in_miles` (derived, no crawler) and `polygon` (a text). The steps for the code are in "Add a column" of
`uszipcode/data/README.md`; this is the whole way.

1. **Is it there already?** `mise run pipeline-check` prints every column, and at the end which Fields are complete.
2. **Choose the source** and look at it before writing code: an official source of the U.S. government, one file (or a few) for the
   whole country, by ZIP or ZCTA. Never one request per ZIP. Look up three ZIPs by hand. Tell the user the source, the
   table and the column, what a value means and what it does not mean.
3. **Definition**: `uszipcode/data/fields/<field>.py`, with the examples of real rows. For the validator look at all values the source
   has, in all years you can get: choose limits that every correct value meets, and that another unit or a new code breaks.
   Write where the limits come from into the module. A group of columns (one distribution) is one module. A text has no
   limits, only a number of values; a derived Field has limits and no number of values.
4. **Crawler**: claim the Field in the crawler of that source, or write a new one with an `Edition` if there is a file per year.
   Run `mise run pipeline-check` until it passes, then the crawler, and look at the number of values, the lowest and the highest.
5. **Second source**: `uszipcode/data/references/<field>.py`, with the name of the module of step 3. It must be another file than the
   crawler reads, as independent as possible. If no other file has the value, one may have a limit for it, as the point of a ZCTA
   is for the edges of its box: see `at_most` and `at_least` in `references/bounds.py`. If no source can have the value (a
   boundary), compare a number that follows from it: see `measure` in `references/polygon.py`. A derived Field is compared like
   any other: see `references/radius_in_miles.py`.
   Run `mise run pipeline-verify -- <field>`. Choose `tolerance` and `min_agreement` from what you see, and explain the rest: why do the
   others differ? Then let the module read a wrong column of its file for a moment and see that the task fails. Write into the
   note what the comparison cannot find. If there is no second source, say so in the note.
6. **Note**: `uszipcode/data/fields/<field>.md`, with the same four sections as `land_area_in_sqmi.md` and the table of results at the
   end. Write what the code does not say: what a value means, why it can be missing, what went wrong once, what to expect from
   the next edition. Keep it to one page, and give every number the edition it is about.
7. **Tests**: `mise run pipeline-test`. A new `parse()` needs a test with a few real rows, also with a row that must be skipped.
8. **Build**: `mise run pipeline-build` and `mise run pipeline-build -- --pk-set full`. Check that the other columns did not change, and add
   the new one to the tables of the README.

Rules:

- A Field module knows nothing but the names of its source columns; a crawler never reads a value; no other module names a
  Field or a source. `tests/data/test_db_structure.py` fails otherwise.
- NULL means "no value". Never write 0 or an empty text instead, and never estimate a value.
- Never print, log or commit an API key.
- Do not commit or push unless you were asked to.
