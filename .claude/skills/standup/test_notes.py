"""Tests for the Obsidian daily note: the path, the template and the standup section.

Run with: uv run --with pytest pytest
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib

import pytest

import notes

DAY = dt.date(2026, 10, 27)
HEADING = "### Standup"


@pytest.fixture
def vault(tmp_path: pathlib.Path) -> pathlib.Path:
    (tmp_path / ".obsidian").mkdir()
    (tmp_path / ".obsidian" / "daily-notes.json").write_text(
        json.dumps({"format": "YYYY/MM.DD ddd", "folder": "daily", "template": "templates/daily template"})
    )
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "daily template.md").write_text(
        '---\ncreated: "{{date}}"\n---\n### Notes\n - \n###  Tasks\n- [ ]\n'
    )
    return tmp_path


def test_the_note_path_follows_the_obsidian_settings(vault: pathlib.Path) -> None:
    assert notes.note_path(vault, DAY) == vault / "daily" / "2026" / "10.27 Tue.md"


def test_the_note_path_uses_obsidian_defaults_without_settings(tmp_path: pathlib.Path) -> None:
    assert notes.note_path(tmp_path, DAY) == tmp_path / "2026-10-27.md"


def test_bracketed_text_in_the_format_is_literal() -> None:
    assert notes.moment(dt.datetime(2026, 10, 27), "[Week of] YYYY-MM-DD") == "Week of 2026-10-27"


def test_a_new_note_fills_the_template(vault: pathlib.Path) -> None:
    text = notes.new_note(vault, DAY)

    assert 'created: "2026-10-27"' in text
    assert "### Notes" in text


def test_writing_adds_the_section_at_the_end_and_keeps_the_rest(vault: pathlib.Path) -> None:
    text = notes.new_note(vault, DAY)

    written = notes.write_section(text, HEADING, "- ship: thing")

    assert written.startswith(text.rstrip("\n"))
    assert written.endswith("### Standup\n- ship: thing\n")
    assert notes.read_section(written, HEADING) == "- ship: thing"


def test_overwriting_replaces_only_the_section() -> None:
    text = "### Notes\n- a\n### Standup\n- old\n\n###  Tasks\n- [ ] b\n"

    written = notes.write_section(text, HEADING, "- new")

    assert notes.read_section(written, HEADING) == "- new"
    assert "- old" not in written
    assert "### Notes\n- a\n" in written
    assert written.endswith("###  Tasks\n- [ ] b\n")


def test_a_deeper_heading_stays_inside_the_section() -> None:
    text = "### Standup\n- a\n#### detail\n- b\n### Next\n"

    assert notes.read_section(text, HEADING) == "- a\n#### detail\n- b"


def test_a_missing_or_empty_section_is_not_written() -> None:
    assert notes.read_section("### Notes\n- a\n", HEADING) is None
    assert notes.read_section("### Standup\n\n### Notes\n", HEADING) is None


def test_each_profile_heading_is_its_own_section() -> None:
    text = notes.write_section("", "### Standup", "- work")
    text = notes.write_section(text, "### Standup (personal)", "- personal")

    assert notes.read_section(text, "### Standup") == "- work"
    assert notes.read_section(text, "### Standup (personal)") == "- personal"
