"""Behaviour tests for `standup.py check`, `show` and `write`, and for the config.

Run with: uv run --with pytest pytest
"""

from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

from standup_config import last_working_day, parse_day

SCRIPT = pathlib.Path(__file__).with_name("standup.py")
DAY = "2026-10-27"


@pytest.fixture
def home(tmp_path: pathlib.Path) -> pathlib.Path:
    found = tmp_path / "home"
    found.mkdir()
    (found / "history.jsonl").write_text("")
    bin_dir = found / "bin"
    bin_dir.mkdir()
    (bin_dir / "git").symlink_to(shutil.which("git") or "git")
    return found


@pytest.fixture
def vault(tmp_path: pathlib.Path) -> pathlib.Path:
    found = tmp_path / "vault"
    (found / ".obsidian").mkdir(parents=True)
    return found


def run(home: pathlib.Path, profile: str, *args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
    config = home / "standup.toml"
    config.write_text(profile)
    env = {
        **os.environ,
        "HOME": str(home),
        "CLAUDE_HISTORY": str(home / "history.jsonl"),
        "STANDUP_CONFIG": str(config),
        "PATH": str(home / "bin"),
    }
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], input=stdin, capture_output=True, text=True, env=env, check=False
    )


def profile(root: pathlib.Path, vault: pathlib.Path | None = None, extra: str = "") -> str:
    text = (
        "[profiles.work]\n"
        f"roots = [{json.dumps(str(root))}]\n"
        'authors = ["dev@example.com"]\n'
        "github = false\n"
        f"{extra}"
    )
    if vault:
        text += f'[profiles.work.output]\ntype = "obsidian"\nvault = {json.dumps(str(vault))}\n'
    return text


def test_check_passes_when_the_tools_are_there(home: pathlib.Path, tmp_path: pathlib.Path) -> None:
    result = run(home, profile(tmp_path), "check")

    assert result.returncode == 0, result.stderr
    assert "profile work: ready" in result.stdout


def test_check_stops_when_a_tool_is_missing(home: pathlib.Path, tmp_path: pathlib.Path) -> None:
    result = run(home, profile(tmp_path, extra='trackers = ["jira"]\n'), "check")

    assert result.returncode == 1
    assert "acli is not installed" in result.stderr


def test_the_ledger_stops_when_a_tool_is_missing(home: pathlib.Path, tmp_path: pathlib.Path) -> None:
    with_github = profile(tmp_path).replace("github = false", "github = true")

    result = run(home, with_github, "ledger", "--date", DAY)

    assert result.returncode == 1
    assert "gh is not installed" in result.stderr
    assert "LEDGER" not in result.stdout


@pytest.mark.parametrize("tracker", ["linear", "github-issues"])
def test_planned_trackers_are_not_supported_yet(
    home: pathlib.Path, tmp_path: pathlib.Path, tracker: str
) -> None:
    result = run(home, profile(tmp_path, extra=f'trackers = ["{tracker}"]\n'), "check")

    assert result.returncode == 1
    assert f"{tracker!r} is not supported yet" in result.stderr


def test_an_unknown_profile_is_an_error(home: pathlib.Path, tmp_path: pathlib.Path) -> None:
    result = run(home, profile(tmp_path), "check", "--profile", "personal")

    assert result.returncode == 1
    assert "no profile 'personal'" in result.stderr


def test_show_says_when_there_is_no_output(home: pathlib.Path, tmp_path: pathlib.Path) -> None:
    assert run(home, profile(tmp_path), "show", "--date", DAY).returncode == 5


def test_write_then_show_then_refuse_then_force(
    home: pathlib.Path, tmp_path: pathlib.Path, vault: pathlib.Path
) -> None:
    config = profile(tmp_path, vault)

    assert run(home, config, "show", "--date", DAY).returncode == 3

    written = run(home, config, "write", "--date", DAY, stdin="- ship: first\n")
    assert written.returncode == 0, written.stderr
    assert (vault / "2026-10-27.md").read_text() == "### Standup\n- ship: first\n"

    shown = run(home, config, "show", "--date", DAY)
    assert shown.returncode == 0
    assert "- ship: first" in shown.stdout

    refused = run(home, config, "write", "--date", DAY, stdin="- ship: second\n")
    assert refused.returncode == 4
    assert "first" in (vault / "2026-10-27.md").read_text()

    forced = run(home, config, "write", "--date", DAY, "--force", stdin="- ship: second\n")
    assert forced.returncode == 0
    assert (vault / "2026-10-27.md").read_text() == "### Standup\n- ship: second\n"


def test_write_refuses_an_empty_update(
    home: pathlib.Path, tmp_path: pathlib.Path, vault: pathlib.Path
) -> None:
    result = run(home, profile(tmp_path, vault), "write", "--date", DAY, stdin="  \n")

    assert result.returncode == 1
    assert not (vault / "2026-10-27.md").exists()


def test_day_words() -> None:
    monday = dt.date(2026, 10, 26)

    assert parse_day("today", monday) == monday
    assert parse_day("yesterday", monday) == dt.date(2026, 10, 25)
    assert parse_day("last-working-day", monday) == dt.date(2026, 10, 23)
    assert parse_day("2026-01-02", monday) == dt.date(2026, 1, 2)
    assert last_working_day(dt.date(2026, 10, 28)) == dt.date(2026, 10, 27)
