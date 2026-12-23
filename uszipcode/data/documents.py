# -*- coding: utf-8 -*-

"""
The documents that belong to the code: a note per Field module (``fields/<name>.md``), the
SKILLs (``.claude/skills/<name>/SKILL.md``) and the READMEs of the pipeline.

Code moves on and documents stay behind, so ``check`` compares what a program can compare:

- N1: a note has the name of the module next to it, a SKILL the name of its folder;
- N2: a note has the four parts of a Field, a SKILL says when to use it;
- N3: every relative link leads to a file;
- N4: every ``mise run <task>`` is a task of ``mise.toml``.
"""

import glob
import os
import re

#: from the root of the repository
PATTERNS = ("uszipcode/data/**/*.md", "data_pipeline/*.md", ".claude/skills/*/SKILL.md")
README, SKILL = "README.md", "SKILL.md"
NOTE_PARTS = ("## 1. Definition", "## 2. Crawler", "## 3. Updates", "## 4. Verification")
LINK = re.compile(r"\]\(([^()\s#]+)(?:#[^()\s]*)?\)")
TASK = re.compile(r"mise run ([a-z0-9][a-z0-9-]*[a-z0-9])(?![a-z0-9<-])")
CODE_BLOCK = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)


def find(root: str) -> list[str]:
    """The documents, as paths from ``root`` with forward slashes."""
    return sorted({p.replace(os.sep, "/") for pattern in PATTERNS for p in glob.glob(pattern, root_dir=root, recursive=True)})


def _note(root: str, path: str, text: str) -> list[str]:
    problems = []
    if not os.path.isfile(os.path.join(root, path[:-len(".md")] + ".py")):
        problems.append("[N1] %s: there is no module of that name next to it: rename the note or remove it." % path)
    parts = tuple(line.rstrip() for line in text.splitlines() if line.startswith("## "))
    if parts != NOTE_PARTS:
        problems.append("[N2] %s: a note has these four sections, in this order: %s." % (path, ", ".join(NOTE_PARTS)))
    return problems


def _skill(path: str, text: str) -> list[str]:
    header = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL)
    values = dict(re.findall(r"^(name|description): *(\S.*)$", header.group(1), re.MULTILINE)) if header else {}
    problems, folder = [], path.split("/")[-2]
    if values.get("name") != folder:
        problems.append("[N1] %s: its name is %r: use the name of its folder, %r." % (path, values.get("name"), folder))
    if not values.get("description"):
        problems.append("[N2] %s: it has no description: say what it does and when to use it." % path)
    return problems


def check(root: str, tasks: set[str] | None) -> list[str]:
    """Every problem of the documents under ``root``; ``tasks`` are the names of the mise tasks (None: unknown)."""
    problems = []
    for path in find(root):
        with open(os.path.join(root, path), encoding="utf-8") as fh:
            text = fh.read()
        name = path.rsplit("/", 1)[-1]
        if name == SKILL:
            problems += _skill(path, text)
        elif name != README:
            problems += _note(root, path, text)
        folder = os.path.dirname(os.path.join(root, path))
        for target in dict.fromkeys(LINK.findall(CODE_BLOCK.sub("", text))):
            if "://" not in target and not os.path.exists(os.path.join(folder, target)):
                problems.append("[N3] %s: the link to %s leads nowhere: correct it." % (path, target))
        for task in dict.fromkeys(TASK.findall(text)):
            if tasks is not None and task not in tasks:
                problems.append("[N4] %s: there is no mise task %r: correct the name." % (path, task))
    return problems


def noted(root: str) -> set[str]:
    """The names of the Field modules that have a note."""
    return {p.rsplit("/", 1)[-1][:-len(".md")] for p in find(root) if not p.endswith((README, SKILL))}
