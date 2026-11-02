"""Gather one day of Claude Code, git, GitHub and Jira activity as plain text.

Reads Claude Code's prompt history (every prompt you typed, with its working
directory and timestamp) and reports that day's commits and working-tree state
for the repos involved, your pull requests and reviews (from `gh`), the Jira
tickets you moved or created (from `acli`), and the ticket keys mentioned in
all of these. Only work under the profile's roots is reported. Summarises
nothing and writes nothing: the model does the summarising, this just
supplies facts.
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable
from typing import Any, TypeVar

from standup_config import Profile

HISTORY = pathlib.Path(
    os.environ.get("CLAUDE_HISTORY", pathlib.Path.home() / ".claude" / "history.jsonl")
).expanduser()
PROMPT_WIDTH = 200
TICKET_KEY = re.compile(r"\b[A-Z][A-Z0-9]{1,9}-[0-9]+\b")
# Branch names and conventional-commit scopes often use lower case
# (feat/proj-1234, feat(proj-1234): ...). Other text keeps the strict pattern,
# because lower case there matches words and names like step-1 or demo-1.
LOOSE_TICKET_KEY = re.compile(r"\b[A-Za-z][A-Za-z0-9]{1,9}-[0-9]+\b")
COMMIT_SCOPE = re.compile(r"^[a-z]+\(([^)]*)\)!?:")

T = TypeVar("T")
R = TypeVar("R")


def in_parallel(fn: Callable[[T], R], items: Iterable[T]) -> list[R]:
    items = list(items)
    if not items:
        return []
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        return list(pool.map(fn, items))


def warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def git(repo: pathlib.Path, *args: str, may_fail: bool = False) -> str:
    """Output of a git command, or "" if it failed.

    A failure is logged unless `may_fail` is set, so a broken repo is not
    silently reported as a repo with no commits.
    """
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        if not may_fail:
            warn(
                f"`git {' '.join(args)}` failed in {repo} "
                f"(exit {result.returncode}): {result.stderr.strip()}"
            )
        return ""
    return result.stdout.strip()


def day_bounds(day: dt.date) -> tuple[float, float]:
    start = dt.datetime.combine(day, dt.time.min)
    return start.timestamp() * 1000, (start + dt.timedelta(days=1)).timestamp() * 1000


def is_bare_slash_command(text: str) -> bool:
    return text.startswith("/") and " " not in text.strip()


def read_prompts(day: dt.date, profile: Profile) -> dict[str, list[tuple[str, str]]]:
    """Prompts typed on `day` in the profile's directories, by directory, as (HH:MM, text)."""
    if not HISTORY.exists():
        warn(f"no prompt history at {HISTORY}")
        return {}

    start_ms, end_ms = day_bounds(day)
    by_dir: dict[str, list[tuple[str, str]]] = {}
    unreadable = 0

    with HISTORY.open() as handle:
        for line in handle:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                unreadable += 1  # history is append-only; a torn final line is normal
                continue

            stamp = entry.get("timestamp", 0)
            if not start_ms <= stamp < end_ms:
                continue

            directory = entry.get("project")
            if not directory or not profile.owns(pathlib.Path(directory)):
                continue

            text = " ".join((entry.get("display") or "").split())
            if not text or is_bare_slash_command(text):
                continue

            clock = dt.datetime.fromtimestamp(stamp / 1000).strftime("%H:%M")
            by_dir.setdefault(directory, []).append((clock, text))

    if unreadable:
        warn(f"skipped {unreadable} unreadable line(s) in {HISTORY}")
    return by_dir


def shorten(text: str) -> str:
    return text if len(text) <= PROMPT_WIDTH else text[:PROMPT_WIDTH] + "..."


def checkout(path: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path] | None:
    """(repo, worktree) that `path` is in, or None if it is not in a repo.

    `repo` is the main checkout, which every worktree of a repo shares, so a
    repo used from several worktrees is reported once. `worktree` is the
    checkout that `path` is in, for its branch and uncommitted files.
    """
    # Many prompt directories are not repos (home, notes), so failure is expected.
    worktree = git(path, "rev-parse", "--show-toplevel", may_fail=True)
    if not worktree:
        return None
    # Relative (".git") in a main checkout, absolute in a linked worktree.
    common = (path / git(path, "rev-parse", "--git-common-dir")).resolve()
    # A submodule's common dir is under the superproject's .git/modules, so
    # its parent is not a checkout. Use the worktree itself in that case.
    repo = common.parent if common.name == ".git" else pathlib.Path(worktree)
    return repo, pathlib.Path(worktree)


def day_commits(
    repo: pathlib.Path, day: dt.date, authors: Iterable[str]
) -> tuple[pathlib.Path, list[str]]:
    """Your commits authored on `day`, on any local or remote-tracking branch.

    `--since` filters on the committer date, which a rebase or amend resets.
    A commit is never committed before it is authored, so `--since` is a safe
    first filter, but the day itself is checked on the author date (`%at`).
    Otherwise a rebase moves old commits onto the day of the rebase.
    Git matches a commit if any one of the `--author` patterns matches.
    """
    start_ms, end_ms = day_bounds(day)
    log = git(
        repo,
        "log",
        "--branches",
        "--remotes",
        f"--since={day.isoformat()} 00:00",
        *(f"--author={author}" for author in authors),
        "--pretty=format:%at %h %s",
    )
    found = []
    for line in log.splitlines():
        stamp, _, commit = line.partition(" ")
        if commit and start_ms <= int(stamp) * 1000 < end_ms:
            found.append(commit)
    return repo, found


def repo_state(repo: pathlib.Path) -> tuple[pathlib.Path, str, int]:
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    dirty = len([line for line in git(repo, "status", "--porcelain").splitlines() if line])
    return repo, branch, dirty


def candidate_repos(worked_in: set[pathlib.Path], profile: Profile) -> set[pathlib.Path]:
    """Repos you used Claude in, plus every repo that is a root or a child of a root."""
    repos = set(worked_in)
    for root in profile.roots:
        if not root.is_dir():
            warn(f"root {root} is not a directory")
            continue
        children = [root] if (root / ".git").exists() else []
        children += [git_dir.parent for git_dir in root.glob("*/.git")]
        # A child can be a worktree of another repo, so resolve each one to its repo.
        repos.update(repo for repo, _ in filter(None, in_parallel(checkout, children)))
    return {repo for repo in repos if profile.owns(repo)}


def run_json(command: list[str], skipped: str, lines: bool = False) -> Any:
    """Parsed JSON output of `command`, or None if it failed.

    With `lines`, the output is one JSON value on each line and a list is
    returned. A failure is logged with `skipped`, the section it empties.
    """
    if shutil.which(command[0]) is None:
        warn(f"{command[0]} is not installed; {skipped} skipped")
        return None

    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        warn(
            f"`{' '.join(command)}` failed (exit {result.returncode}): "
            f"{result.stderr.strip()}; {skipped} skipped"
        )
        return None

    try:
        if lines:
            return [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        warn(f"{command[0]} returned invalid JSON ({error}); {skipped} skipped")
        return None


def search_prs(profile: Profile, *filters: str) -> list[dict] | None:
    """Your pull requests matching `filters`, or None if `gh` cannot answer."""
    command = [
        "gh",
        "search",
        "prs",
        "--author=@me",
        *(f"--owner={owner}" for owner in profile.github_owners),
        *filters,
        "--limit=50",
        "--json=url,title,repository,isDraft",
    ]
    return run_json(command, "pull requests")


REVIEW_EVENT_FIELDS = (
    '.[] | select(.type == "PullRequestReviewEvent" or .type == "PullRequestReviewCommentEvent")'
    " | {created_at, type, repo: .repo.name, number: .payload.pull_request.number,"
    " state: .payload.review.state}"
)


def utc_ms(stamp: str) -> float:
    """Milliseconds since the epoch for a GitHub timestamp such as 2026-10-21T13:27:54Z."""
    return dt.datetime.fromisoformat(stamp).timestamp() * 1000


def review_state(events: list[dict]) -> str:
    states = {event["state"] for event in events if event["type"] == "PullRequestReviewEvent"}
    if "approved" in states:
        return "approved"
    if "changes_requested" in states:
        return "changes requested"
    if states:
        return "commented"
    # Comments in a review that is still pending appear in the feed before the review.
    return "review comments, review not submitted"


def day_reviews(day: dt.date, profile: Profile) -> list[dict] | None:
    """Pull requests by other people that you reviewed or commented on during `day`.

    From your GitHub events feed, which reaches back about 90 days. The feed
    leaves out titles and authors, so each PR is looked up once.
    """
    login = run_json(["gh", "api", "user", "--jq", ".login | tojson"], "reviews")
    if login is None:
        return None
    events = run_json(
        [
            "gh",
            "api",
            f"users/{login}/events?per_page=100",
            "--paginate",
            "--jq",
            REVIEW_EVENT_FIELDS,
        ],
        "reviews",
        lines=True,
    )
    if events is None:
        return None

    owners = {owner.lower() for owner in profile.github_owners}
    start_ms, end_ms = day_bounds(day)
    by_pr: dict[tuple[str, int], list[dict]] = {}
    for event in events:
        if owners and event["repo"].split("/", 1)[0].lower() not in owners:
            continue
        if start_ms <= utc_ms(event["created_at"]) < end_ms:
            by_pr.setdefault((event["repo"], event["number"]), []).append(event)

    def look_up(pr: tuple[str, int]) -> dict | None:
        repo, number = pr
        return run_json(
            [
                "gh",
                "api",
                f"repos/{repo}/pulls/{number}",
                "--jq",
                "{title, url: .html_url, author: .user.login}",
            ],
            f"review of {repo}#{number}",
        )

    reviews = []
    for (repo, number), details in zip(by_pr, in_parallel(look_up, by_pr)):
        if details is None or details["author"] == login:
            continue  # your own PRs are in PULL REQUESTS already
        reviews.append(
            {
                **details,
                "repository": {"name": repo.split("/", 1)[-1]},
                "state": review_state(by_pr[(repo, number)]),
            }
        )
    return reviews


def describe_pr(pr: dict) -> str:
    repo = pr.get("repository", {}).get("name", "?")
    number = pr["url"].rstrip("/").rsplit("/", 1)[-1]
    draft = "[draft] " if pr.get("isDraft") else ""
    return f"{repo}#{number}  {draft}{pr['title']}  {pr['url']}"


def jira_issue(issue: dict) -> dict:
    return {
        "key": issue["key"],
        "summary": issue["fields"]["summary"],
        "status": issue["fields"]["status"]["name"],
    }


def day_jira_tickets(day: dt.date, profile: Profile) -> list[dict] | None:
    """Jira tickets that you moved to another status, or created, during `day`.

    Uses the Atlassian CLI (`acli`), which searches all projects at once.
    `jira_projects` limits the search. `updatedBy(currentUser(), ...)` would
    also find edits and comments, but Jira rejects currentUser() inside it.
    """
    start, end = day.isoformat(), (day + dt.timedelta(days=1)).isoformat()
    jql = (
        f'(status CHANGED BY currentUser() DURING ("{start}", "{end}") '
        f'OR (reporter = currentUser() AND created >= "{start}" AND created < "{end}"))'
    )
    if profile.jira_projects:
        jql += f" AND project in ({', '.join(profile.jira_projects)})"
    command = [
        "acli", "jira", "workitem", "search",
        "--jql", jql, "--fields", "key,summary,status", "--json", "--paginate",
    ]  # fmt: skip
    issues = run_json(command, "Jira tickets")
    if issues is None:
        return None
    return sorted((jira_issue(issue) for issue in issues), key=lambda issue: issue["key"])


def ticket_summaries(keys: list[str]) -> dict[str, dict]:
    """Summary and status of each of `keys` that Jira knows.

    Each key is looked up by itself: `acli` fails a whole `key in (...)` search
    when one key does not exist (for example `UTF-8`). A key that is missing
    from the result is not a ticket, or you cannot see it.
    """

    def look_up(key: str) -> dict | None:
        result = subprocess.run(
            ["acli", "jira", "workitem", "view", key, "--fields", "summary,status", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return None
        try:
            return jira_issue({**json.loads(result.stdout), "key": key})
        except (json.JSONDecodeError, KeyError, TypeError):
            return None

    return {issue["key"]: issue for issue in filter(None, in_parallel(look_up, keys))}


def jira_base_url(profile: Profile) -> str | None:
    """`jira_url` from the profile, else the site that `acli` is logged in to, else None."""
    if profile.jira_url:
        return profile.jira_url
    if shutil.which("acli") is None:
        return None
    result = subprocess.run(
        ["acli", "jira", "auth", "status"], capture_output=True, text=True, check=False
    )
    found = re.search(r"^\s*Site:\s*(\S+)", result.stdout, re.MULTILINE)
    return f"https://{found.group(1).rstrip('/')}" if found else None


def print_ledger(profile: Profile, day: dt.date) -> None:
    prompts = read_prompts(day, profile)
    prompt_dirs = {pathlib.Path(directory) for directory in prompts}

    # Each repo you worked in, with the checkouts (main or worktrees) you used.
    worktrees: dict[pathlib.Path, set[pathlib.Path]] = {}
    for repo, worktree in filter(None, in_parallel(checkout, prompt_dirs)):
        worktrees.setdefault(repo, set()).add(worktree)
    worked_in = set(worktrees)
    repos = candidate_repos(worked_in, profile)
    worked_in &= repos

    commits = {
        repo: found
        for repo, found in in_parallel(lambda r: day_commits(r, day, profile.authors), repos)
        if found
    }

    # Only stat repos worth reporting: you worked there, or you committed there.
    touched = sorted(worked_in | set(commits), key=lambda r: r.name)
    checkouts = [
        (repo, worktree) for repo in touched for worktree in sorted(worktrees.get(repo) or {repo})
    ]
    states = {
        worktree: (branch, dirty)
        for worktree, branch, dirty in in_parallel(repo_state, [w for _, w in checkouts])
    }

    merged = opened = still_open = reviews = None
    if profile.github:
        # GitHub's search dates are UTC, so a PR merged late in the evening can
        # land on the next day.
        merged = search_prs(profile, f"--merged-at={day.isoformat()}")
        opened = search_prs(profile, f"--created={day.isoformat()}")
        still_open = search_prs(profile, "--state=open")
        reviews = day_reviews(day, profile)

    use_jira = "jira" in profile.trackers
    jira_tickets = day_jira_tickets(day, profile) if use_jira else None

    # Commit lines are "<hash> <subject>"; drop the hash to find the scope.
    subjects = [c.partition(" ")[2] for found in commits.values() for c in found]
    prs = (merged or []) + (opened or []) + (still_open or []) + (reviews or [])
    subjects += [pr["title"] for pr in prs]
    texts = [text for lines in prompts.values() for _, text in lines] + subjects
    loose = [branch for branch, _ in states.values()]
    loose += [scope.group(1) for text in subjects if (scope := COMMIT_SCOPE.match(text))]
    keys = {key for text in texts for key in TICKET_KEY.findall(text)}
    keys |= {issue["key"] for issue in jira_tickets or []}
    keys |= {key.upper() for text in loose for key in LOOSE_TICKET_KEY.findall(text)}
    tickets = sorted(keys)

    summaries: dict[str, dict] = {}
    jira = None
    if use_jira:
        jira = jira_base_url(profile)
        # Tickets from the JIRA section already have a summary; look up the rest.
        summaries = {issue["key"]: issue for issue in jira_tickets or []}
        summaries |= ticket_summaries([key for key in tickets if key not in summaries])

    print(f"LEDGER {day.isoformat()}  (profile: {profile.name}; author: {', '.join(profile.authors)})")

    print("\nPROMPTS")
    if not prompts:
        print("  (none)")
    for directory, lines in sorted(prompts.items(), key=lambda kv: -len(kv[1])):
        noun = "prompt" if len(lines) == 1 else "prompts"
        print(f"  {directory}  ({len(lines)} {noun})")
        for clock, text in lines:
            print(f"    {clock}  {shorten(text)}")

    print("\nCOMMITS")
    if not commits:
        print("  (none)")
    for repo in sorted(commits, key=lambda r: r.name):
        print(f"  {repo.name}")
        for commit in commits[repo]:
            print(f"    {commit}")

    print(f"\nBRANCHES  (current state, not as of {day.isoformat()})")
    if not checkouts:
        print("  (none)")
    for repo, worktree in checkouts:
        branch, dirty = states[worktree]
        state = f"{dirty} uncommitted file(s)" if dirty else "clean"
        where = repo.name if worktree == repo else f"{repo.name} (worktree {worktree.name})"
        print(f"  {where}  [{branch}]  {state}")

    print("\nPULL REQUESTS")
    if not profile.github:
        print("  (off in this profile)")
    elif merged is None and opened is None and still_open is None:
        print("  (unavailable: see warnings)")
    sections = (
        (f"merged on {day.isoformat()}", merged),
        (f"opened on {day.isoformat()}", opened),
        (f"open now (current state, not as of {day.isoformat()})", still_open),
    )
    for label, found in sections:
        if found is None:
            continue
        print(f"  {label}")
        if not found:
            print("    (none)")
        for pr in found:
            print(f"    {describe_pr(pr)}")

    print(f"\nREVIEWS  (PRs by other people that you reviewed on {day.isoformat()})")
    if not profile.github:
        print("  (off in this profile)")
    elif reviews is None:
        print("  (unavailable: see warnings)")
    elif not reviews:
        print("  (none)")
    for review in reviews or []:
        print(f"  [{review['state']}]  {describe_pr(review)}")

    print(f"\nJIRA  (tickets that you moved or created on {day.isoformat()}; status is now)")
    if not use_jira:
        print("  (off in this profile)")
    elif jira_tickets is None:
        print("  (unavailable: see warnings)")
    elif not jira_tickets:
        print("  (none)")
    for issue in jira_tickets or []:
        print(f"  {issue['key']}  [{issue['status']}]  {issue['summary']}")

    print("\nTICKETS  (keys seen in prompts, commits, branches, PR titles and JIRA)")
    if not tickets:
        print("  (none)")
    for key in tickets:
        if not use_jira:
            about = ""
        elif key in summaries:
            about = f"  [{summaries[key]['status']}]  {summaries[key]['summary']}"
        else:
            about = "  (not found in Jira)"
        print(f"  {key}{about}  {jira}/browse/{key}" if jira else f"  {key}{about}")
