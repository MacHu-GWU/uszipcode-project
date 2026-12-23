# -*- coding: utf-8 -*-

"""
documents.py: the notes of the Fields, the SKILLs and the READMEs match the code (rules N1-N4), and
each rule fails on its own example.
"""

import os
import re

import pytest

from uszipcode.data import documents, fields
from uszipcode.data.checks import complete_modules, field_modules, task_names
from uszipcode.data.cli import main
from uszipcode.data.core import Paths, Validator
from uszipcode.data.crawlers import CRAWLERS
from uszipcode.data.fields import FIELDS, history
from uszipcode.data.fields.history import HISTORY_FIELDS
from uszipcode.data.references import REFERENCES

MISE = Paths.default().mise_toml
ROOT = os.path.dirname(MISE)

NOTE = "# x\n\n## 1. Definition\n\n## 2. Crawler\n\n## 3. Updates\n\n## 4. Verification\n"
SKILL = "---\nname: do-it\ndescription: Does it. Use it when it must be done.\n---\n\n# Do it\n"


def test_the_real_documents_match_the_code():
    assert documents.check(ROOT, task_names(MISE)) == []


def test_the_real_documents_are_found():
    found = documents.find(ROOT)
    assert {"uszipcode/data/README.md", "data_pipeline/README.md"} < set(found)
    assert {p.split("/")[-2] for p in found if p.endswith("SKILL.md")} == {"add-field", "fix-source", "update-data"}
    assert documents.noted(ROOT) == {"bounds", "land_area_in_sqmi", "median_household_income", "polygon", "radius_in_miles"}


@pytest.mark.parametrize("name", sorted(documents.noted(ROOT)))
def test_a_note_has_the_limits_of_the_code(name):
    """The numbers of the validators and of the reference are in the note too: change both together."""
    path, = [p for p in documents.find(ROOT) if p.endswith("/%s.md" % name)]
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        note = fh.read()
    for field in field_modules((fields, history))[name]:
        for limit in (field.validator.low, field.validator.high, field.validator.min_values):
            assert limit is None or _has_number(note, format(limit, ",")), (field.name, limit)  # a text has no limits
    for reference in REFERENCES:
        if reference.name == name and reference.tolerance:
            for share in (reference.min_agreement, reference.tolerance):
                assert _has_number(note, "%g%%" % (100 * share)), (name, share)


def _has_number(text, number):
    """As a number of its own: "5%" is not in "87.15%", and "0" not in "200"."""
    return re.search(r"(?<![\d.,])%s(?!\d|[.,]\d)" % re.escape(number), text) is not None


def test_a_number_of_its_own():
    assert _has_number("allows 0 to 200 miles.", "0") and _has_number("at least 33,000 values", "33,000")
    assert _has_number("within 1%: the", "1%") and _has_number("(90%)", "90%")
    assert not _has_number("87.15% agree", "5%") and not _has_number("up to 200", "0") and not _has_number("33,000", "33")
    assert not _has_number("at 1,000 of them", "000") and not _has_number("0.03%", "3%")


@pytest.fixture
def repo(tmp_path):
    """``repo({path: text})`` writes a small repository and returns the problems of its documents."""
    def _repo(files, tasks=frozenset({"pipeline-check"})):
        for path, text in files.items():
            (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / path).write_text(text, encoding="utf-8")
        return documents.check(str(tmp_path), tasks)
    return _repo


F, S = "uszipcode/data/fields/", ".claude/skills/do-it/SKILL.md"


def test_a_good_note_and_a_good_skill(repo):
    assert repo({F + "x.py": "", F + "x.md": NOTE + "\n[module](x.py) [part](x.py#L3) [web](https://a.test/b_(c)) `mise run pipeline-check`",
                 F + "history/y.py": "", F + "history/y.md": NOTE + "\n[x](../x.md)", S: SKILL}) == []


@pytest.mark.parametrize("files, problem", [
    ({F + "x.md": NOTE}, "[N1] uszipcode/data/fields/x.md: there is no module of that name next to it"),
    ({F + "x.py": "", F + "x.md": NOTE.replace("## 3. Updates\n\n", "")},
     "[N2] uszipcode/data/fields/x.md: a note has these four sections, in this order: ## 1. Definition, ## 2. Crawler,"),
    ({F + "x.py": "", F + "x.md": NOTE + "\n## 5. More\n"}, "[N2] uszipcode/data/fields/x.md: a note has these four"),
    ({S: SKILL.replace("name: do-it", "name: do_it")}, "[N1] .claude/skills/do-it/SKILL.md: its name is 'do_it': use the name of its folder, 'do-it'."),
    ({S: SKILL.replace("description", "about")}, "[N2] .claude/skills/do-it/SKILL.md: it has no description"),
    ({S: "# Do it\n"}, "[N1] .claude/skills/do-it/SKILL.md: its name is None"),
    ({"uszipcode/data/README.md": "[gone](crawlers/gone.py#L1)"},
     "[N3] uszipcode/data/README.md: the link to crawlers/gone.py leads nowhere: correct it."),
    ({S: SKILL + "\nRun `mise run pipeline-chek -- x`."},
     "[N4] .claude/skills/do-it/SKILL.md: there is no mise task 'pipeline-chek': correct the name."),
])
def test_each_rule(repo, files, problem):
    problems = repo(files)
    assert any(p.startswith(problem) for p in problems), problems


def test_what_is_not_a_link_or_a_task(repo):
    assert repo({"data_pipeline/README.md": "```\n[a](b) mise\n```\n`mise run crawler-<name>` `mise run` [top](#top)\n"}) == []
    assert repo({"data_pipeline/README.md": "`mise run no-such-task`"}, tasks=None) == []  # mise.toml cannot be read (M0)


def test_check_reports_a_stale_document(tmp_path, capsys):
    paths = Paths.under(str(tmp_path))
    with open(MISE, encoding="utf-8") as fh:
        (tmp_path / "mise.toml").write_text(fh.read(), encoding="utf-8")
    kw = dict(paths=paths, history_fields=HISTORY_FIELDS, packages=(fields, history), references=REFERENCES)
    assert main(["check"], FIELDS, CRAWLERS, **kw) == 0
    assert capsys.readouterr().out.endswith("Field modules with a validator, a second source and a note: 0 of 52.\n")
    (tmp_path / "data_pipeline").mkdir()
    (tmp_path / "data_pipeline" / "README.md").write_text("[gone](gone.md)", encoding="utf-8")
    assert main(["check"], FIELDS, CRAWLERS, **kw) == 2
    assert "[N3] data_pipeline/README.md: the link to gone.md leads nowhere" in capsys.readouterr().err


def test_a_complete_field_has_every_part():
    modules = field_modules((fields, history))
    noted = documents.noted(ROOT)
    assert complete_modules(modules, REFERENCES, noted) \
        == ["land_area_in_sqmi", "bounds", "radius_in_miles", "median_household_income", "polygon"]
    assert len(modules["median_household_income"]) == 4  # the two columns and their history
    assert len(modules["bounds"]) == 4  # one module, one note and one second source for the four edges
    assert complete_modules(modules, REFERENCES[:1], noted) == ["land_area_in_sqmi"]
    assert complete_modules(modules, REFERENCES, set()) == []
    assert all(isinstance(f.validator, Validator) for name in noted for f in modules[name])
