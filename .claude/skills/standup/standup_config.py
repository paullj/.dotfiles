"""Profiles for the standup skill, read from ~/.claude/standup.toml.

Each profile says which directories hold its work, which sources to read and
where the update goes. A run uses one profile: the one named on the command
line, else `default_profile`.
"""

from __future__ import annotations

import datetime as dt
import os
import pathlib
import subprocess
import tomllib
from dataclasses import dataclass

CONFIG_PATH = pathlib.Path(
    os.environ.get("STANDUP_CONFIG", pathlib.Path.home() / ".claude" / "standup.toml")
).expanduser()

TRACKERS = {"jira"}
# Accepted in the config so that a profile can name them, but not read yet.
PLANNED_TRACKERS = {"linear", "github-issues"}
OUTPUTS = {"none", "obsidian"}

PROFILE_KEYS = {
    "roots",
    "exclude",
    "authors",
    "github",
    "github_owners",
    "trackers",
    "jira_url",
    "jira_projects",
    "output",
}
OUTPUT_KEYS = {"type", "vault", "heading"}


class ConfigError(Exception):
    """The config file is missing, not valid, or asks for something unsupported."""


@dataclass(frozen=True)
class Output:
    kind: str  # "none" or "obsidian"
    vault: pathlib.Path | None
    heading: str


@dataclass(frozen=True)
class Profile:
    name: str
    # Prompts and repos under these directories belong to the profile.
    roots: tuple[pathlib.Path, ...]
    # Directories under a root that do not belong to it, for example a notes repo.
    exclude: tuple[pathlib.Path, ...]
    authors: tuple[str, ...]
    github: bool
    github_owners: tuple[str, ...]
    trackers: tuple[str, ...]
    jira_url: str | None
    jira_projects: tuple[str, ...]
    output: Output

    def owns(self, path: pathlib.Path) -> bool:
        path = path.resolve()
        inside = any(path.is_relative_to(root) for root in self.roots)
        return inside and not any(path.is_relative_to(skip) for skip in self.exclude)


def expand(path: str) -> pathlib.Path:
    return pathlib.Path(path).expanduser().resolve()


def strings(profile: str, key: str, value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return tuple(value)
    raise ConfigError(f"profiles.{profile}.{key} must be a string or a list of strings")


def git_email() -> str:
    result = subprocess.run(
        ["git", "config", "--global", "user.email"], capture_output=True, text=True, check=False
    )
    email = result.stdout.strip()
    if not email:
        raise ConfigError(
            "cannot find your git identity: set `git config --global user.email`, "
            f"or set `authors` in the profile in {CONFIG_PATH}"
        )
    return email


def parse_output(profile: str, raw: object) -> Output:
    if raw is None:
        return Output("none", None, "")
    if not isinstance(raw, dict):
        raise ConfigError(f"profiles.{profile}.output must be a table")
    unknown = set(raw) - OUTPUT_KEYS
    if unknown:
        raise ConfigError(f"profiles.{profile}.output has unknown key(s): {', '.join(sorted(unknown))}")

    kind = raw.get("type", "none")
    if kind not in OUTPUTS:
        raise ConfigError(
            f"profiles.{profile}.output.type must be one of {', '.join(sorted(OUTPUTS))}, got {kind!r}"
        )
    if kind == "none":
        return Output("none", None, "")
    if not isinstance(raw.get("vault"), str):
        raise ConfigError(f"profiles.{profile}.output.vault is required for type = \"obsidian\"")
    heading = raw.get("heading", "### Standup")
    if not isinstance(heading, str) or not heading.startswith("#"):
        raise ConfigError(f"profiles.{profile}.output.heading must be a markdown heading, e.g. \"### Standup\"")
    return Output(kind, expand(raw["vault"]), heading.strip())


def parse_profile(name: str, raw: object) -> Profile:
    if not isinstance(raw, dict):
        raise ConfigError(f"profiles.{name} must be a table")
    unknown = set(raw) - PROFILE_KEYS
    if unknown:
        raise ConfigError(f"profiles.{name} has unknown key(s): {', '.join(sorted(unknown))}")

    roots = strings(name, "roots", raw.get("roots", []))
    if not roots:
        raise ConfigError(f"profiles.{name}.roots is required: the directories that hold this work")

    trackers = strings(name, "trackers", raw.get("trackers", []))
    for tracker in trackers:
        if tracker in PLANNED_TRACKERS:
            raise ConfigError(f"profiles.{name}.trackers: {tracker!r} is not supported yet")
        if tracker not in TRACKERS:
            known = ", ".join(sorted(TRACKERS | PLANNED_TRACKERS))
            raise ConfigError(f"profiles.{name}.trackers: unknown tracker {tracker!r}; use one of {known}")

    github = raw.get("github", True)
    if not isinstance(github, bool):
        raise ConfigError(f"profiles.{name}.github must be true or false")
    jira_url = raw.get("jira_url")
    if jira_url is not None and not isinstance(jira_url, str):
        raise ConfigError(f"profiles.{name}.jira_url must be a string")

    authors = strings(name, "authors", raw["authors"]) if "authors" in raw else (git_email(),)

    return Profile(
        name=name,
        roots=tuple(expand(root) for root in roots),
        exclude=tuple(expand(path) for path in strings(name, "exclude", raw.get("exclude", []))),
        authors=authors,
        github=github,
        github_owners=strings(name, "github_owners", raw.get("github_owners", [])),
        trackers=trackers,
        jira_url=jira_url.rstrip("/") if jira_url else None,
        jira_projects=strings(name, "jira_projects", raw.get("jira_projects", [])),
        output=parse_output(name, raw.get("output")),
    )


def read_config() -> dict:
    if not CONFIG_PATH.exists():
        raise ConfigError(f"no config file at {CONFIG_PATH}; see the Configuration section of SKILL.md")
    try:
        config = tomllib.loads(CONFIG_PATH.read_text())
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{CONFIG_PATH} is not valid TOML: {error}") from error
    if not isinstance(config.get("profiles"), dict) or not config["profiles"]:
        raise ConfigError(f"{CONFIG_PATH} has no [profiles.<name>] table")
    return config


def profile_names() -> list[str]:
    return sorted(read_config()["profiles"])


def load_profile(name: str | None) -> Profile:
    config = read_config()
    profiles = config["profiles"]
    name = name or config.get("default_profile")
    if not name:
        if len(profiles) != 1:
            raise ConfigError(f"give a profile ({', '.join(sorted(profiles))}) or set default_profile")
        name = next(iter(profiles))
    if name not in profiles:
        raise ConfigError(f"no profile {name!r} in {CONFIG_PATH}; profiles: {', '.join(sorted(profiles))}")
    return parse_profile(name, profiles[name])


def last_working_day(today: dt.date) -> dt.date:
    """The weekday before `today`: on a Monday, the Friday before."""
    day = today - dt.timedelta(days=1)
    while day.weekday() >= 5:  # Saturday or Sunday
        day -= dt.timedelta(days=1)
    return day


def parse_day(value: str, today: dt.date | None = None) -> dt.date:
    """today, yesterday, last-working-day, or YYYY-MM-DD."""
    today = today or dt.date.today()
    words = {
        "today": today,
        "yesterday": today - dt.timedelta(days=1),
        "last-working-day": last_working_day(today),
    }
    if value in words:
        return words[value]
    try:
        return dt.date.fromisoformat(value)
    except ValueError as error:
        raise ConfigError(
            f"date must be today, yesterday, last-working-day or YYYY-MM-DD, got {value!r}"
        ) from error
