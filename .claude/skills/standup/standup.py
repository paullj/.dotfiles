#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Facts and storage for the standup skill.

  standup.py check  [--profile P]               tools and config are ready, else exit 1
  standup.py ledger [--profile P] --date D      print the day's facts
  standup.py show   [--profile P] --date D      print the written update
  standup.py write  [--profile P] --date D [--force] < update

D is today, yesterday, last-working-day or YYYY-MM-DD.

Exit codes: 0 ok, 1 error, 3 not written yet, 4 already written, 5 no output set.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys

import ledger
import notes
from standup_config import CONFIG_PATH, ConfigError, Profile, load_profile, parse_day, profile_names

NOT_WRITTEN = 3
ALREADY_WRITTEN = 4
NO_OUTPUT = 5


def problems(profile: Profile) -> list[str]:
    """Each reason that the profile cannot run on this computer now."""
    found = []

    def needs(tool: str, why: str, *probe: str) -> None:
        if shutil.which(tool) is None:
            found.append(f"{tool} is not installed; {why} needs it")
            return
        if probe:
            result = subprocess.run([tool, *probe], capture_output=True, text=True, check=False)
            if result.returncode != 0:
                found.append(f"`{tool} {' '.join(probe)}` failed; log in first ({why} needs it)")

    needs("git", "commits")
    if not ledger.HISTORY.exists():
        found.append(f"no Claude Code prompt history at {ledger.HISTORY}")
    for root in profile.roots:
        if not root.is_dir():
            found.append(f"root {root} is not a directory")
    if profile.github:
        needs("gh", "github = true", "auth", "status")
    if "jira" in profile.trackers:
        needs("acli", "trackers = [\"jira\"]", "jira", "auth", "status")
    if profile.output.kind == "obsidian":
        vault = profile.output.vault
        if vault is None or not (vault / ".obsidian").is_dir():
            found.append(f"output.vault {vault} is not an Obsidian vault (no .obsidian directory)")
    return found


def ready(profile: Profile) -> bool:
    """True if the profile can run. Else print each problem to stderr."""
    found = problems(profile)
    for problem in found:
        print(f"error: {problem}", file=sys.stderr)
    return not found


def cmd_check(profile: Profile, _: argparse.Namespace) -> int:
    if not ready(profile):
        return 1
    output = profile.output
    where = f"{output.vault} under {output.heading!r}" if output.kind == "obsidian" else "none"
    print(f"profile {profile.name}: ready")
    print(f"  roots:    {', '.join(map(str, profile.roots))}")
    print(f"  sources:  git, prompts{', github' if profile.github else ''}"
          f"{''.join(', ' + t for t in profile.trackers)}")  # fmt: skip
    print(f"  output:   {where}")
    print(f"  profiles: {', '.join(profile_names())}")
    return 0


def cmd_ledger(profile: Profile, args: argparse.Namespace) -> int:
    if not ready(profile):
        return 1
    ledger.print_ledger(profile, parse_day(args.date))
    return 0


def cmd_show(profile: Profile, args: argparse.Namespace) -> int:
    output = profile.output
    if output.kind == "none" or output.vault is None:
        print(f"profile {profile.name} has no output set")
        return NO_OUTPUT
    path = notes.note_path(output.vault, parse_day(args.date))
    body = notes.read_section(path.read_text(), output.heading) if path.exists() else None
    if body is None:
        print(f"not written yet: {path}")
        return NOT_WRITTEN
    print(f"written in {path}\n\n{body}")
    return 0


def cmd_write(profile: Profile, args: argparse.Namespace) -> int:
    output = profile.output
    if output.kind == "none" or output.vault is None:
        print(f"error: profile {profile.name} has no output set; nothing written", file=sys.stderr)
        return NO_OUTPUT
    if not ready(profile):
        return 1
    body = sys.stdin.read().strip()
    if not body:
        print("error: no update on stdin; refusing to write an empty section", file=sys.stderr)
        return 1

    day = parse_day(args.date)
    path = notes.note_path(output.vault, day)
    text = path.read_text() if path.exists() else notes.new_note(output.vault, day)
    if notes.read_section(text, output.heading) is not None and not args.force:
        print(f"error: already written in {path}; give --force to overwrite", file=sys.stderr)
        return ALREADY_WRITTEN

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(notes.write_section(text, output.heading, body))
    print(f"wrote {output.heading!r} in {path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Facts and storage for the standup skill.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, needs_date in (("check", False), ("ledger", True), ("show", True), ("write", True)):
        command = commands.add_parser(name)
        command.add_argument("--profile", help=f"a profile in {CONFIG_PATH}; default: default_profile")
        if needs_date:
            command.add_argument("--date", required=True, help="today, yesterday, last-working-day or YYYY-MM-DD")
        if name == "write":
            command.add_argument("--force", action="store_true", help="overwrite an update already written")
    args = parser.parse_args()

    run = {"check": cmd_check, "ledger": cmd_ledger, "show": cmd_show, "write": cmd_write}
    try:
        return run[args.command](load_profile(args.profile), args)
    except ConfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
