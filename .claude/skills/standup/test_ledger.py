"""Behaviour tests for `standup.py ledger`. Runs the real script against temp git repos.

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

SCRIPT = pathlib.Path(__file__).with_name("standup.py")
AUTHOR = "dev@example.com"
DAY = "2026-10-12"
LATER_DAY = "2026-10-20"


def git_env(home: pathlib.Path) -> dict[str, str]:
    return {
        **os.environ,
        # A temp HOME, so your global git config, gh and acli never leak in.
        "HOME": str(home),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Dev",
        "GIT_AUTHOR_EMAIL": AUTHOR,
        "GIT_COMMITTER_NAME": "Dev",
        "GIT_COMMITTER_EMAIL": AUTHOR,
    }


def git(repo: pathlib.Path, home: pathlib.Path, *args: str, when: str | None = None) -> None:
    env = git_env(home)
    if when:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{when}T12:00:00"
    subprocess.run(["git", "-C", str(repo), *args], env=env, check=True, capture_output=True)


def commit(repo: pathlib.Path, home: pathlib.Path, message: str, when: str) -> None:
    git(repo, home, "commit", "--allow-empty", "-m", message, when=when)


@pytest.fixture
def home(tmp_path: pathlib.Path) -> pathlib.Path:
    found = tmp_path / "home"
    found.mkdir()
    return found


@pytest.fixture
def work(tmp_path: pathlib.Path) -> pathlib.Path:
    """The work profile's root."""
    found = tmp_path / "work"
    found.mkdir()
    return found


@pytest.fixture
def repo(work: pathlib.Path, home: pathlib.Path) -> pathlib.Path:
    found = work / "service"
    found.mkdir()
    git(found, home, "init", "-q", "-b", "main")
    commit(found, home, "initial", "2026-10-01")
    return found


def write_history(home: pathlib.Path, day: str, *directories: pathlib.Path, text: str = "fix the thing") -> pathlib.Path:
    noon = dt.datetime.fromisoformat(f"{day}T12:00:00").timestamp() * 1000
    history = home / "history.jsonl"
    with history.open("w") as handle:
        for directory in directories:
            entry = {"display": text, "timestamp": noon, "project": str(directory)}
            handle.write(json.dumps(entry) + "\n")
    return history


def ledger(
    home: pathlib.Path,
    history: pathlib.Path,
    day: str,
    root: pathlib.Path,
    author: str | list[str] = AUTHOR,
    jira: bool = False,
    exclude: list[pathlib.Path] | None = None,
) -> str:
    config = home / "standup.toml"
    config.write_text(
        "[profiles.work]\n"
        f"roots = [{json.dumps(str(root))}]\n"
        f"exclude = {json.dumps([str(path) for path in exclude or []])}\n"
        f"authors = {json.dumps(author)}\n"
        "github = false\n"
        f"trackers = {json.dumps(['jira'] if jira else [])}\n"
    )
    # A PATH with only git (and a fake acli, if a test adds one) on it, so the
    # ledger never calls GitHub or Jira.
    bin_dir = home / "bin"
    bin_dir.mkdir(exist_ok=True)
    git_link = bin_dir / "git"
    if not git_link.exists():
        git_link.symlink_to(shutil.which("git") or "git")
    env = {
        **git_env(home),
        "CLAUDE_HISTORY": str(history),
        "STANDUP_CONFIG": str(config),
        "PATH": str(bin_dir),
    }
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "ledger", "--date", day],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def section(output: str, name: str) -> str:
    """The lines of one ledger section, without its header."""
    after = output.split(f"\n{name}", 1)[1]
    return after.split("\n\n", 1)[0].split("\n", 1)[1]


def test_finds_commits_on_a_branch_that_is_not_checked_out(
    repo: pathlib.Path, home: pathlib.Path, work: pathlib.Path
) -> None:
    git(repo, home, "checkout", "-q", "-b", "feat/work")
    commit(repo, home, "feature work", DAY)
    git(repo, home, "checkout", "-q", "main")

    output = ledger(home, write_history(home, DAY, repo), DAY, work)

    assert "feature work" in section(output, "COMMITS")


def test_commits_by_any_configured_author_are_found(
    repo: pathlib.Path, home: pathlib.Path, work: pathlib.Path
) -> None:
    env = {**git_env(home), "GIT_AUTHOR_EMAIL": "other@example.com"}
    env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{DAY}T12:00:00"
    subprocess.run(
        ["git", "-C", str(repo), "commit", "--allow-empty", "-m", "second identity"],
        env=env,
        check=True,
        capture_output=True,
    )
    commit(repo, home, "first identity", DAY)
    history = write_history(home, DAY, repo)

    both = section(ledger(home, history, DAY, work, [AUTHOR, "other@example.com"]), "COMMITS")
    one = section(ledger(home, history, DAY, work), "COMMITS")

    assert "first identity" in both
    assert "second identity" in both
    assert "second identity" not in one


def test_work_outside_the_profile_is_left_out(
    repo: pathlib.Path, home: pathlib.Path, work: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    personal = tmp_path / "personal"
    personal.mkdir()
    git(personal, home, "init", "-q", "-b", "main")
    commit(personal, home, "personal work", DAY)
    commit(repo, home, "work work", DAY)
    history = write_history(home, DAY, repo, personal)

    output = ledger(home, history, DAY, work)

    assert "work work" in section(output, "COMMITS")
    assert "personal work" not in section(output, "COMMITS")
    assert str(personal) not in section(output, "PROMPTS")


def test_an_excluded_directory_is_left_out(
    repo: pathlib.Path, home: pathlib.Path, work: pathlib.Path
) -> None:
    commit(repo, home, "private notes", DAY)

    output = ledger(home, write_history(home, DAY, repo), DAY, work, exclude=[repo])

    assert section(output, "COMMITS") == "  (none)"
    assert section(output, "PROMPTS") == "  (none)"


def test_a_rebased_commit_stays_on_the_day_it_was_authored(
    repo: pathlib.Path, home: pathlib.Path, work: pathlib.Path
) -> None:
    env = git_env(home)
    env["GIT_AUTHOR_DATE"] = f"{DAY}T12:00:00"
    env["GIT_COMMITTER_DATE"] = f"{LATER_DAY}T12:00:00"
    subprocess.run(
        ["git", "-C", str(repo), "commit", "--allow-empty", "-m", "old work"],
        env=env,
        check=True,
        capture_output=True,
    )

    on_day = ledger(home, write_history(home, DAY, repo), DAY, work)
    on_rebase_day = ledger(home, write_history(home, LATER_DAY, repo), LATER_DAY, work)

    assert "old work" in section(on_day, "COMMITS")
    assert "old work" not in section(on_rebase_day, "COMMITS")


def test_a_worktree_is_reported_under_its_repo_once(
    repo: pathlib.Path, home: pathlib.Path, work: pathlib.Path
) -> None:
    worktree = work / "wt-slug"
    git(repo, home, "worktree", "add", "-q", "-b", "feat/proj-42-thing", str(worktree))
    commit(worktree, home, "worktree work", DAY)

    output = ledger(home, write_history(home, DAY, repo, worktree), DAY, work)

    commits = section(output, "COMMITS")
    assert commits.count("worktree work") == 1
    assert "  service\n" in commits + "\n"
    assert "wt-slug" not in commits
    branches = section(output, "BRANCHES")
    assert "service  [main]" in branches
    assert "service (worktree wt-slug)  [feat/proj-42-thing]" in branches


def test_lower_case_ticket_keys_in_branches_are_found(
    repo: pathlib.Path, home: pathlib.Path, work: pathlib.Path
) -> None:
    git(repo, home, "checkout", "-q", "-b", "feat/proj-1234-thing")
    commit(repo, home, "feat(abc-7): work", DAY)

    tickets = section(ledger(home, write_history(home, DAY, repo), DAY, work), "TICKETS")

    assert "PROJ-1234" in tickets
    assert "ABC-7" in tickets


def test_lower_case_names_outside_a_commit_scope_are_not_ticket_keys(
    repo: pathlib.Path, home: pathlib.Path, work: pathlib.Path
) -> None:
    commit(repo, home, "feat: set the URL in demo-1", DAY)

    tickets = section(ledger(home, write_history(home, DAY, repo), DAY, work), "TICKETS")

    assert "DEMO-1" not in tickets


def test_lower_case_words_in_prompts_are_not_ticket_keys(
    repo: pathlib.Path, home: pathlib.Path, work: pathlib.Path
) -> None:
    history = write_history(home, DAY, repo, text="do step-1 then PROJ-9")

    tickets = section(ledger(home, history, DAY, work), "TICKETS")

    assert "PROJ-9" in tickets
    assert "STEP-1" not in tickets


def fake_acli(home: pathlib.Path, issues: list[dict]) -> None:
    """An `acli` on the test PATH that is logged in and knows only `issues`."""
    bin_dir = home / "bin"
    bin_dir.mkdir(exist_ok=True)
    script = bin_dir / "acli"
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        f"issues = {{i['key']: i for i in {issues!r}}}\n"
        "args = sys.argv[1:]\n"
        "if args[:3] == ['jira', 'auth', 'status']:\n"
        "    print('  Site: example.atlassian.net')\n"
        "elif args[:3] == ['jira', 'workitem', 'search']:\n"
        "    print('[]')\n"
        "elif args[:3] == ['jira', 'workitem', 'view'] and args[3] in issues:\n"
        "    print(json.dumps(issues[args[3]]))\n"
        "else:\n"
        "    sys.exit('Issue does not exist')\n"
    )
    script.chmod(0o755)


def test_ticket_keys_get_their_jira_summary(
    repo: pathlib.Path, home: pathlib.Path, work: pathlib.Path
) -> None:
    fake_acli(
        home,
        [{"key": "PROJ-9", "fields": {"summary": "add audit log", "status": {"name": "In Progress"}}}],
    )
    commit(repo, home, "feat: work for PROJ-9 and UTF-8", DAY)

    output = ledger(home, write_history(home, DAY, repo), DAY, work, jira=True)

    tickets = section(output, "TICKETS")
    assert "PROJ-9  [In Progress]  add audit log  https://example.atlassian.net/browse/PROJ-9" in tickets
    assert "UTF-8  (not found in Jira)" in tickets
