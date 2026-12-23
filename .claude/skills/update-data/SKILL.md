---
name: update-data
description: Bring the uszipcode 3.0 database up to date with new editions of its official sources (Census Gazetteer, ACS, IRS SOI, TIGER/Line, HUD). Use it when somebody asks whether there is new data, wants a column, crawler or source updated to a newer year, or for the check once a quarter.
---

# Update the data

The commands are explained in `uszipcode/data/README.md`, in "Run", "Update the data" and "Verify the data". Work from the
root of the repository. In a new clone run `mise trust`, `mise install` and `mise run pipeline-setup` first.

1. **Ask what is new**: `mise run pipeline-updates`, or `mise run pipeline-updates -- NAME` for one crawler or Field. It downloads
   nothing. If nothing is new, say so and stop.
2. **Read what to expect**: the section "3. Updates" of every note `uszipcode/data/fields/*.md` that names this crawler in the table at
   its top. It says what to change and what should come out. Not every Field has a note yet.
3. **Change the year.** It is one constant per source, two for the ACS and the IRS: see the table in "Update the data" of the
   README. Change nothing else. Then run `mise run pipeline-check`.
4. **Run the crawler**: `mise run crawler-<name>`. It downloads the new file, checks it before it replaces the old output, and
   says what changed: new rows, gone rows, and the number of changed values of each Field. Compare this with step 2.
   - It stops with an ID in brackets such as `[D2]`: use the SKILL `fix-source`.
   - Much more or much less changed than expected: find out why before you go on.
5. **Compare with a second source**: `mise run pipeline-verify -- <name of the crawler>`. Its last line names the Fields that have none
   yet, or says that the whole crawler has none. If values of such a Field changed, look up three ZIPs in the new file in `data_pipeline/.cache/crawlers/<name>/`, compare
   them with `data_pipeline/output/crawlers/<name>.csv`, and say in the report that you did only that.
6. **Build and test**: `mise run pipeline-build`, `mise run pipeline-build -- --pk-set full`, `mise run pipeline-test`.
   - The build only joins the outputs of the crawlers and calculates the derived Fields. So nothing changes but what step 4 named and
     the Fields derived from it. To compare the whole database anyway, copy `data_pipeline/output/db_full.sqlite` before you build.
   - The first command also rewrites the committed files `data_pipeline/output/db_demo.csv` and `db_demo_coverage.json`: look at their
     `git diff`.
   - Change a test only if it fails because of the new edition, and say which and why. Sample rows of an older edition can stay.
7. **Update the documents**: add a row to the table of results at the end of the note. Search the README, the notes, `mise.toml` and the
   docstrings for the old year, and correct what is about the edition in use. What is about an earlier run or edition stays as it is.
   Then run `mise run pipeline-check` again: it finds wrong task names and broken links between our files. It does not open web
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
