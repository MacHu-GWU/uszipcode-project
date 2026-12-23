# -*- coding: utf-8 -*-

"""
files.py: a finished file takes the place of the old one, also if another program has it open for a moment.
"""

import os
import pathlib

import pytest

from uszipcode.data import files
from uszipcode.data.core import PipelineError


@pytest.fixture
def pair(tmp_path):
    part, path = tmp_path / "a.csv.part", tmp_path / "a.csv"
    part.write_text("new", encoding="utf-8")
    path.write_text("old", encoding="utf-8")
    return str(part), str(path)


def test_the_new_file_replaces_the_old_one(pair, monkeypatch):
    monkeypatch.setattr(files, "sleep", None)  # no wait
    part, path = pair
    files.replace(part, path)
    assert pathlib.Path(path).read_text(encoding="utf-8") == "new" and not os.path.exists(part)


def test_another_program_reads_the_old_file_for_a_moment(pair, monkeypatch):
    """A real reader: Windows refuses the rename until it is closed; other systems do not mind."""
    part, path = pair
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            reader.close()
    monkeypatch.setattr(files, "sleep", sleep)
    with open(path, encoding="utf-8") as reader:
        files.replace(part, path)
    assert pathlib.Path(path).read_text(encoding="utf-8") == "new"
    assert waits == (list(files.WAITS_S[:2]) if os.name == "nt" else [])


def test_a_file_that_stays_open_is_an_error(pair, monkeypatch):
    waits = []

    def locked(src, dst):
        raise PermissionError(13, "Access is denied")
    monkeypatch.setattr(files, "sleep", waits.append)
    monkeypatch.setattr(os, "replace", locked)
    with pytest.raises(PipelineError, match=r"^cannot replace .*a\.csv: close programs that have it open .* and run again$"):
        files.replace(*pair)
    assert waits == list(files.WAITS_S) and sum(waits) < 10
    assert all(os.path.exists(p) for p in pair)  # nothing is lost
