---
name: fix-source
description: Find out why a crawler, the update check, the verification or the build of the uszipcode 3.0 data pipeline fails, and fix it. Use it when a source changed (new column names, another unit, a moved file, missing rows), when a pipeline command stops with an ID such as [D2] or [B2], or when pipeline-updates says GONE or CHANGED.
---

# Fix a source that changed

Nothing is lost: a crawler checks everything before it writes, so its previous output is still there. All messages with an ID are
explained in "Checks" of `uszipcode/data/README.md`.

1. **Read the whole message.** It names the crawler, the row, the ZIP and the Field.
2. **Find the cause:**

   | Message | Usual cause | Where to look |
   |---|---|---|
   | HTTP 404, `GONE` | the file moved | the web page of the source, linked in the README table of crawlers |
   | HTTP 401 or 403 | a wrong or missing key | "Run" in the README. Ask the user for a new key file; never ask for the key itself |
   | the file does not start with the expected bytes | an HTML page came instead of the file, or a new format | open the URL in a browser |
   | D2 | a column was renamed or removed, or a cell holds a new code | the header of the cached file |
   | D4, D5 | the column is there but empty, or the key column changed | the first rows of the cached file |
   | D1 | the source has more than one row per ZIP now | the rows of the ZIP in the message |
   | D8 | another unit, or a new special code | the documentation of the source |
   | D9 | a part of the country is missing | the number of rows, compared with the last edition |
   | B1, B2 | the crawler was not run after a change | run the `mise run` command in the message |
   | `cannot replace ...` | another program has the file open (Excel, DB Browser) | close it and run the command again |
   | `FAILED` of `pipeline-verify` | wrong column, wrong year or shifted rows; or the second source changed | section 4 of the note of the Field |

3. **Look at the raw file** in `data_pipeline/.cache/crawlers/<name>/`, at the URL and date in `manifest.json` next to it, and at
   the docstring of the crawler, which says what the file looked like. Never edit a cached file.
4. **Fix it in one place.** The form of the file (separator, header, key) belongs to `parse()` in `uszipcode/data/crawlers/`. The meaning of a
   column (its name, its codes, its unit) belongs to the Field in `uszipcode/data/fields/`. The modules directly in
   `uszipcode/data/` know no source: if you want to change one of them, look for another way first.
5. **Keep the evidence**: put a few real rows of the new file into a test in `tests/data/`, so that the old and the new form are covered.
6. **Check it**: `mise run pipeline-test`, the crawler, then `mise run pipeline-verify -- <name of the crawler>`.
7. **Write it down**: add the change to the pitfalls in section 2 of the note `uszipcode/data/fields/<field>.md`, so that
   the next person does not have to find it again.

Rules:

- A validator that stops the run is not the problem, it found the problem. Change a limit only if the source documents the
  new value, and write the reason into the module.
- Never fill in values by hand, and never replace an official source with an unofficial one.
- If the source no longer offers the data, do not guess: tell the user what is gone and which official source comes closest.
