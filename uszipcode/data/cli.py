# -*- coding: utf-8 -*-

"""
Command line of the database step (run from the repository root)::

    python -m uszipcode.data check
    python -m uszipcode.data crawl NAME [--refresh] [--force]
    python -m uszipcode.data crawl --all [--refresh] [--force]
    python -m uszipcode.data updates [NAME ...]
    python -m uszipcode.data verify [NAME ...]
    python -m uszipcode.data build [--pk-set demo|full|PATH]

The mise tasks in ``mise.toml`` call these commands; ``mise run crawler-<name>``
runs ``crawl <name>``. Exit codes: 0 success, 2 registry / contract / PK-set /
verification problems, 1 download and file problems. Expected errors print no
traceback.

This module knows no Field and no crawler: ``__main__.py`` passes them in.
"""

import argparse
import difflib
import os
import sys
from collections.abc import Sequence

from . import build as build_mod
from . import documents, updates
from . import verify as verify_mod
from .checks import (
    complete_modules, crawlers_of, describe, field_modules, require_valid, task_names, unlisted_modules, validate,
)
from .core import HISTORY_SUFFIX, Paths, PipelineError, RegistryError
from .crawl import run_crawler


MAX_NAMED = 12  # Fields named in one line


def _rel(path: str) -> str:
    try:
        return os.path.relpath(path)
    except ValueError:  # another drive on Windows
        return path


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m uszipcode.data",
                                description="Crawler registry of the uszipcode 3.0 database.")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="check the Field catalog, the claims and the mise tasks; print the catalog")
    c = sub.add_parser("crawl", help="run one crawler (or --all): download once, parse, write its output")
    c.add_argument("name", nargs="?", help="crawler name, e.g. census-dhc")
    c.add_argument("--all", action="store_true", help="run every crawler, one after another")
    c.add_argument("--refresh", action="store_true",
                   help="ask the servers first; download and run only if a file changed (or its server does not say)")
    c.add_argument("--force", action="store_true", help="with --refresh: download everything again, without asking")
    u = sub.add_parser("updates", help="ask the servers whether there is something new; downloads nothing")
    u.add_argument("names", nargs="*", metavar="NAME", help="crawlers or Fields (default: every crawler)")
    v = sub.add_parser("verify", help="compare the crawler outputs with a second official source")
    v.add_argument("names", nargs="*", metavar="NAME", help="crawlers or Fields (default: every Field with a reference)")
    b = sub.add_parser("build", help="join every crawler output onto a PK set")
    b.add_argument("--pk-set", default="demo", help="demo (default), full, or the path of a CSV with a zipcode column")
    return p


def _crawl_line(s: dict) -> str:
    if not s["ran"]:
        return "%s: nothing changed at the source (%d request(s)), so nothing to run; %d rows stay in %s" % (
            s["crawler"], s["requests"], s["rows"], _rel(s["path"]))
    if s["requests"]:
        how = "downloaded now, %d request(s)" % s["requests"]
    else:
        how = "cached %s, 0 requests; add -- --refresh to look for changed files" % ", ".join(s["fetched"])
    line = "%s: %d file(s) (%s), %d rows, %d skipped keys -> %s" % (
        s["crawler"], s["files"], how, s["rows"], s["skipped_keys"], _rel(s["path"]))
    return line + ("\n  " + _changes(s["changes"]) if s["changes"] is not None else "")


def _named(fields: Sequence[str]) -> str:
    """The Fields for one line: only the first ones if there are many."""
    more = len(fields) - MAX_NAMED
    return ", ".join([*fields[:MAX_NAMED], "and %d more Fields" % more] if more > 0 else fields)


def _changes(changes: dict) -> str:
    """What the run changed in the output, in one line."""
    if not any(changes.values()):
        return "the same values as before"
    return "changed: %s new rows, %s gone; values changed in the other rows: %s" % (
        format(changes["new"], ","), format(changes["gone"], ","),
        _named(["%s %s" % (name, format(n, ",")) for name, n in changes["values"].items()]) or "none")


def _unknown(what: str, name: str, options: Sequence[str]) -> str:
    close = difflib.get_close_matches(name, options, n=1)
    return "unknown %s %r%s" % (what, name, " (did you mean %r?)" % close[0] if close else "")


def _references_of(name: str, crawlers, references) -> list:
    """The references for a name: those with values for the Field, or for a Field that the crawler fills."""
    names = {name}.union(*(c.fields for c in crawlers if c.name == name))
    return [r for r in references if names & set(r.values)]


def main(argv: list[str], fields, crawlers, paths: Paths | None = None,
         packages: Sequence = (), history_fields=(), references=()) -> int:
    """
    ``packages``: the Python packages of the Fields, crawlers and references, for rule L1 of ``check``.
    ``history_fields``: the catalog of the history Fields, claimed by the history crawlers.
    ``references``: the second sources that ``verify`` compares with.
    """
    paths = Paths.default() if paths is None else paths
    args = _parser().parse_args(argv)
    history = [c for c in crawlers if c.history]
    try:
        if args.command == "check":
            problems = validate(fields, crawlers, paths.mise_toml, history_fields, references)
            for package in packages:
                problems += unlisted_modules(package)
            root = os.path.dirname(paths.mise_toml)
            problems += documents.check(root, task_names(paths.mise_toml))
            if problems:
                raise RegistryError(problems)
            n_derived = sum(1 for f in fields if f.inputs)
            print("%d Fields, %d crawlers, every Field claimed once%s, mise tasks match."
                  % (len(fields), len(crawlers), " or derived (%d)" % n_derived if n_derived else ""))
            print(describe(fields, [c for c in crawlers if not c.history]))
            if history:
                print("History: %d Fields from %d history crawlers; each is a JSON column <field>%s of the database."
                      % (len(history_fields), len(history), HISTORY_SUFFIX))
                print(describe(history_fields, history))
            simple = [f.name for f in fields if f.simple]
            if simple:
                print("Simple release: zipcode and %d of the %d Fields: %s." % (len(simple), len(fields), ", ".join(simple)))
            modules = field_modules(packages)
            if modules:
                complete = complete_modules(modules, references, documents.noted(root))
                print("Field modules with a validator, a second source and a note: %d of %d%s."
                      % (len(complete), len(modules), ": " + ", ".join(complete) if complete else ""))
            return 0
        if args.command == "crawl":
            if bool(args.name) == bool(args.all):
                print("crawl needs exactly one of NAME or --all", file=sys.stderr)
                return 2
            require_valid(fields, crawlers, paths.mise_toml, history_fields)
            if args.all:
                selected = list(crawlers)
            else:
                by_name = {c.name: c for c in crawlers}
                if args.name not in by_name:
                    print("%s; known: %s" % (_unknown("crawler", args.name, list(by_name)), ", ".join(sorted(by_name))),
                          file=sys.stderr)
                    return 2
                selected = [by_name[args.name]]
            if args.force and not args.refresh:
                print("--force only has an effect together with --refresh", file=sys.stderr)
            for crawler in selected:
                summary = run_crawler(crawler, history_fields if crawler.history else fields, paths,
                                      refresh=args.refresh, force=args.force)
                print(_crawl_line(summary), flush=True)
            return 0
        if args.command == "updates":
            require_valid(fields, crawlers, paths.mise_toml, history_fields)
            selected = [] if args.names else list(crawlers)
            for name in args.names:
                found = crawlers_of(name, fields, crawlers)
                if not found:
                    names = [c.name for c in crawlers] + [f.name for f in (*fields, *history_fields)]
                    print(_unknown("crawler or Field", name, names) + "; `check` lists them", file=sys.stderr)
                    return 2
                selected += [c for c in found if c not in selected]
            ask, report = updates.ask_once(), []
            for crawler in selected:
                report.append((crawler, updates.find(crawler, paths.cache_dir, ask)))
                print(updates.describe(*report[-1]), flush=True)
            print(updates.summary(report))
            return 1 if any(updates.NO_ANSWER in found for _, found in report) else 0
        if args.command == "verify":
            require_valid(fields, crawlers, paths.mise_toml, history_fields, references)
            selected = [] if args.names else list(references)
            for name in args.names:
                found = _references_of(name, crawlers, references)
                if not found:
                    known = [c.name for c in crawlers] + [f.name for f in (*fields, *history_fields)]
                    print("no reference for %s yet: see \"Verify the data\" in uszipcode/data/README.md" % name
                          if name in known else _unknown("crawler or Field", name, known) + "; `check` lists them",
                          file=sys.stderr)
                    return 2
                selected += [r for r in found if r not in selected]
            passed = True
            for reference in selected:
                results = verify_mod.verify(reference, fields, history_fields, crawlers, paths)
                print(verify_mod.describe(reference, results), flush=True)
                passed = passed and all(r.passed for r in results)
            for crawler in (c for c in crawlers if c.name in args.names):
                rest = [name for name in crawler.fields if not any(name in r.values for r in selected)]
                if rest:
                    print("%s: no second source yet for %s" % (crawler.name, _named(rest)))
            return 0 if passed else 2
        if args.command == "build":
            coverage = build_mod.build(fields, crawlers, paths, pk_set=args.pk_set, history_fields=history_fields)
            print(build_mod.describe_coverage(coverage))
            written = list(coverage["files"].values()) + [coverage["files"]["sqlite"][:-len(".sqlite")] + "_coverage.json"]
            print("wrote %s and %s" % (", ".join(_rel(p) for p in written[:-1]), _rel(written[-1])))
            return 0
    except PipelineError as e:
        print(str(e), file=sys.stderr)
        return e.exit_code
    return 2  # pragma: no cover
