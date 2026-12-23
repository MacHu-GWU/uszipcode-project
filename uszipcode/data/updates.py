# -*- coding: utf-8 -*-

"""
Is there anything new at the sources? ``updates`` asks their servers; it downloads
nothing, needs no key and changes nothing.

Two things can be new:

- **a later edition**: many sources put each year under its own URL, so the file in
  use never changes. For every ``Edition`` of a crawler, the URLs of the years after
  the one in use are asked for, up to this year (404: not published yet);
- **a changed file**: the server gives another ETag or date than at the download
  (the manifest of the cache has both).

A server may give neither, as the Census Data API and HUD do: then a changed file
cannot be seen, and the report says so. What to do with a finding is described in
``README.md``, "Update the data".
"""

from collections.abc import Callable, Sequence

from . import fetch
from .core import Crawler, DownloadError, Edition

NEW, CHANGED, GONE, NO_ANSWER = "NEW", "CHANGED", "GONE", "NO ANSWER"
LATEST, SAME, UNKNOWN, NOT_HERE = "latest", "same", "unknown", "not here"
#: the states in the order of the report: the first ones need somebody
STATES = (NEW, CHANGED, GONE, NO_ANSWER, LATEST, SAME, UNKNOWN, NOT_HERE)
TO_DO = (NEW, CHANGED, GONE)
#: said once after the names of the files in that state
EXPLAIN = {
    CHANGED: "the server has another file now",
    GONE: "no longer at the declared URL",
    SAME: "",
    UNKNOWN: "the server gives no date, so a change cannot be seen",
    NOT_HERE: "not downloaded on this computer yet",
}
MAX_NAMES = 3  # of files that need nobody


def _edition(edition: Edition, this_year: int, ask: Callable) -> list[tuple[str, str]]:
    published, found = [], []
    for year in range(edition.year + 1, this_year + 1):
        try:
            if ask(edition.url_of(year)) is not None:
                published.append(str(year))
        except DownloadError as e:
            found.append((NO_ANSWER, "%s: %s" % (edition.name, e)))
    if published:
        found.append((NEW, "%s: %s published, %d in use\n%s" % (
            edition.name, " and ".join(published) + (" are" if len(published) > 1 else " is"), edition.year,
            edition.url_of(int(published[-1])))))
    return found or [(LATEST, "%s: %d" % (edition.name, edition.year))]


def _file(d, entry: dict | None, ask: Callable) -> tuple[str, str]:
    if entry is None or entry.get("url") != d.url:
        return NOT_HERE, d.filename
    if not fetch.says_if_changed(entry):
        return UNKNOWN, d.filename
    try:
        now = ask(d.url)
    except DownloadError as e:
        return NO_ANSWER, "%s: %s" % (d.filename, e)
    if now is None:
        return GONE, d.filename
    return (SAME if fetch.is_same(entry, now) else CHANGED), d.filename


def find(crawler: Crawler, cache_dir: str, ask: Callable) -> dict[str, list[str]]:
    """``{state: [text, ...]}`` for the editions and the files of one crawler, in the order of ``STATES``."""
    manifest = fetch.load_manifest(fetch.crawler_cache_dir(crawler, cache_dir))
    found = [f for e in crawler.editions for f in _edition(e, fetch.utcnow().year, ask)]
    found += [_file(d, manifest.get(d.filename), ask) for d in crawler.downloads]
    return {state: texts for state in STATES if (texts := [text for s, text in found if s == state])}


def ask_once() -> Callable:
    """``fetch.ask`` with a memory: two crawlers may share a file or an edition."""
    answers = {}

    def ask(url: str) -> dict | None:
        if url not in answers:
            try:
                answers[url] = fetch.ask(url)
            except DownloadError as e:
                answers[url] = e
        if isinstance(answers[url], DownloadError):
            raise answers[url]
        return answers[url]
    return ask


def describe(crawler: Crawler, found: dict[str, list[str]]) -> str:
    """The findings of one crawler: one line per edition and per missing answer, and one per state of the files."""
    lines = [crawler.name]
    for state, texts in found.items():
        if state in EXPLAIN:
            names = ", ".join(texts) if state in TO_DO or len(texts) <= MAX_NAMES else "%d files" % len(texts)
            texts = [names + (": " + EXPLAIN[state] if EXPLAIN[state] else "")]
        for text in texts:
            lines.append("  %-9s  %s" % (state, text.replace("\n", "\n" + " " * 13)))
    return "\n".join(lines)


def summary(found: Sequence[tuple[Crawler, dict]]) -> str:
    """The last line of the report."""
    new = [c.name for c, states in found if any(s in states for s in TO_DO)]
    silent = [c.name for c, states in found if NO_ANSWER in states]
    text = ("Something new for %s: see \"Update the data\" in uszipcode/data/README.md." % ", ".join(new)
            if new else "Nothing new.")
    return text + (" No answer about %s: run it again later." % ", ".join(silent) if silent else "")
