---
name: update-data
description: Bring the uszipcode 3.0 database up to date with new editions of its official sources (Census Gazetteer, ACS, IRS SOI, TIGER/Line, HUD). Use it when somebody asks whether there is new data, wants a column, crawler or source updated to a newer year, or for the check once a quarter.
---

# Update the data

The commands are explained in `uszipcode/data/README.md`, in "Run", "Update the data" and "Verify the data". Work from the
root of the repository. In a new clone run `mise trust`, `mise install` and `mise run pipeline-setup` first.

1. **Ask what is new**: `mise run pipeline-updates`, or `mise run pipeline-updates -- NAME` for one crawler or Field. It downloads
   nothing. If nothing is new, say so and stop.
2. **Read what to expect**: the row of this source in the table "The updates so far" in "Update the data" of the README. It says
   what the last new edition changed; a source without a row was never updated here. Some Fields have a note,
   `uszipcode/data/fields/<name>.md`, with the crawler in the table at its top: read its section "3. Updates" too.
3. **Change the year.** It is one constant per source, two for the ACS and the IRS: see the table in "Update the data" of the
   README. Change nothing else. Then run `mise run pipeline-check`.
4. **Run the crawler**: `mise run crawler-<name>`. It downloads the new file, checks it before it replaces the old output, and
   says what changed: new rows, gone rows, the number of changed values of each Field, and the largest change of each with its
   ZIP. Compare this with step 2.
   - It stops with an ID in brackets such as `[D2]`: use the SKILL `fix-source`.
   - Much more or much less changed than expected, or a change that is too large to be a correction: find out why before you
     go on.
   - More requests than downloaded files is normal for a large file: a connection that broke was continued.
5. **Compare with a second source**: `mise run pipeline-verify -- <name of the crawler>`. It names the Fields that have no second
   source yet; nothing is compared for them, and that is no failure. If values of such a Field changed, look yourself at the
   ZIPs that step 4 named, and say in the report that you did only that:
   - a text file (the Gazetteer, the IRS and ZBP files; some are inside a zip): find the row of the ZIP in the new file in
     `data_pipeline/.cache/crawlers/<name>/` and compare it with `data_pipeline/output/crawlers/<name>.csv`;
   - the TIGER/Line shapefile cannot be read as text: see instead that the point of the ZIP (`lat`, `lng` in
     `data_pipeline/output/crawlers/zip-basics.csv`) lies inside its new box (`bounds_*`).
6. **Build and test**: `mise run pipeline-build`, `mise run pipeline-build -- --pk-set full`, `mise run pipeline-test`.
   - Each build says how the database differs from the one it replaces, in the same way as the crawler. Only the Fields of
     step 4 and those derived from them may be named (`population_density` from the land area, `radius_in_miles` from the
     `bounds_*`). Another column changed: find out why before you go on.
   - The first command also rewrites the committed files `data_pipeline/output/db_demo.csv` and `db_demo_coverage.json`: look at their
     `git diff`.
   - Change a test only if it fails because of the new edition, and say which and why. Sample rows of an older edition can stay.
7. **Update the documents**:
   - Add a row to the table "The updates so far" in the README, with what steps 4 to 6 said. If a Field has a note, add a row to
     the table of results at its end too.
   - Add the new edition to the table of editions above it. The date of its file is `last_modified` in
     `data_pipeline/.cache/crawlers/<name>/manifest.json`.
   - Search the README, the notes, `mise.toml`, the crawler and the modules of its Fields for the old year, and correct what is
     about the edition in use. A sentence that names its own date or edition is the record of that run: it stays as it is.
   - Run `mise run pipeline-check` again: it finds wrong task names and broken links between our files. It does not open web
     links: open those you changed.
8. **Report**: which source went from which edition to which, what changed, the result of the verification, and what was not updated
   or not verified.

Rules:

- Only official sources of the U.S. government.
- Never raise a limit or lower the needed agreement only to make a run pass. If the source really changed, write the
  reason into the module and the note.
- Never print, log or commit an API key.
- One source at a time, each in its own commit, so that a surprise can be traced to one change.
- Do not commit or push unless you were asked to.
