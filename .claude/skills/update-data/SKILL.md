---
name: update-data
description: Bring the uszipcode 3.0 database up to date with new editions of its official sources (Census Gazetteer, ACS, IRS SOI, TIGER/Line, HUD). Use it when somebody asks whether there is new data, wants a column, crawler or source updated to a newer year, or for the check once a quarter.
---

# Update the data

The commands are explained in `uszipcode/data/README.md`, in "Run", "Update the data" and "Verify the data". Work from the
root of the repository. In a new clone run `mise trust`, `mise install` and `mise run pipeline-setup` first.

1. **Ask what is new**: `mise run pipeline-updates`, or `mise run pipeline-updates -- NAME` for one crawler or Field. It downloads
   nothing. If nothing is new, say so and stop.
2. **Read what to expect.** For every Field that the source fills, look for a note `uszipcode/data/fields/<field>.md`. Its section
   "3. Updates" says what to change and what should come out. Not every Field has a note yet.
3. **Change the year.** It is one constant per source, two for the ACS and the IRS: see the table in "Update the data" of the
   README. Change nothing else. Then run `mise run pipeline-check`.
4. **Run the crawler**: `mise run crawler-<name>`. It downloads the new file, checks it before it replaces the old output, and
   says what changed: new rows, gone rows, and the number of changed values of each Field. Compare this with step 2.
   - It stops with an ID in brackets such as `[D2]`: use the SKILL `fix-source`.
   - Much more or much less changed than expected: find out why before you go on.
5. **Compare with a second source**: `mise run pipeline-verify -- <name of the crawler>`. "No reference yet" means that no Field of
   this crawler can be verified this way. Then compare a few ZIPs with the website of the source, and say that you did only that.
6. **Build and test**: `mise run pipeline-build`, `mise run pipeline-build -- --pk-set full`, `mise run pipeline-test`. The first one
   also rewrites the committed files `data_pipeline/output/db_demo.csv` and `db_demo_coverage.json`: look at their `git diff`.
   A test that holds the old year or old values needs the new ones. Say which tests you changed, and why.
7. **Update the documents**: search the README, the notes, `mise.toml` and the docstrings for the old year, and correct what is about the
   edition in use: links, numbers of values, results of the verification. A sentence about an earlier run keeps its date and its
   numbers. Then run `mise run pipeline-check` again: it finds broken links and wrong task names.
8. **Report**: which source went from which edition to which, what changed, the result of the verification, and what was not updated.

Rules:

- Only official sources of the U.S. government.
- Never raise a limit or lower the needed agreement only to make a run pass. If the source really changed, write the
  reason into the module and the note.
- Never print, log or commit an API key.
- One source at a time, each in its own commit, so that a surprise can be traced to one change.
- Do not commit or push unless you were asked to.
