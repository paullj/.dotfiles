"""Read and write the standup section of an Obsidian daily note.

The note for a day is found the way Obsidian finds it: from the folder, the
date format and the template in `.obsidian/daily-notes.json`. The standup is
one section of that note, under a heading such as `### Standup`. Writing
replaces that section only. The rest of the note does not change.
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib
import re

# Obsidian's defaults when daily-notes.json is missing or leaves a key out.
DEFAULT_FORMAT = "YYYY-MM-DD"

# Moment.js tokens that daily note names use, longest first so that `YYYY`
# is not read as two `YY`. Text in [brackets] is literal.
MOMENT_TOKEN = re.compile(r"\[[^\]]*\]|YYYY|YY|MMMM|MMM|MM|M|DDDD|DD|D|dddd|ddd|dd|HH|mm|ss")


def moment(day: dt.datetime, fmt: str) -> str:
    def token(match: re.Match[str]) -> str:
        text = match.group(0)
        if text.startswith("["):
            return text[1:-1]
        return {
            "YYYY": f"{day.year:04d}",
            "YY": f"{day.year % 100:02d}",
            "MMMM": day.strftime("%B"),
            "MMM": day.strftime("%b"),
            "MM": f"{day.month:02d}",
            "M": str(day.month),
            "DDDD": f"{day.timetuple().tm_yday:03d}",
            "DD": f"{day.day:02d}",
            "D": str(day.day),
            "dddd": day.strftime("%A"),
            "ddd": day.strftime("%a"),
            "dd": day.strftime("%a")[:2],
            "HH": f"{day.hour:02d}",
            "mm": f"{day.minute:02d}",
            "ss": f"{day.second:02d}",
        }[text]

    return MOMENT_TOKEN.sub(token, fmt)


def daily_settings(vault: pathlib.Path) -> dict:
    settings = vault / ".obsidian" / "daily-notes.json"
    if not settings.exists():
        return {}
    return json.loads(settings.read_text())


def note_path(vault: pathlib.Path, day: dt.date) -> pathlib.Path:
    settings = daily_settings(vault)
    name = moment(dt.datetime.combine(day, dt.time()), settings.get("format") or DEFAULT_FORMAT)
    return vault / (settings.get("folder") or "") / f"{name}.md"


def new_note(vault: pathlib.Path, day: dt.date) -> str:
    """Text of a new daily note for `day`, from the daily notes template if there is one."""
    template = daily_settings(vault).get("template")
    if not template:
        return ""
    path = vault / template
    path = path if path.suffix == ".md" else path.with_name(path.name + ".md")
    if not path.exists():
        return ""

    when = dt.datetime.combine(day, dt.datetime.now().time())
    title = note_path(vault, day).stem

    def variable(match: re.Match[str]) -> str:
        name, fmt = match.group(1), match.group(2)
        if name == "title":
            return title
        if name == "time":
            return moment(when, fmt or "HH:mm")
        return moment(when, fmt or "YYYY-MM-DD")

    return re.sub(r"\{\{\s*(date|time|title)(?::([^}]*))?\s*\}\}", variable, path.read_text())


def normal(line: str) -> str:
    return " ".join(line.split())


def heading_level(line: str) -> int:
    found = re.match(r"^(#{1,6})\s", line)
    return len(found.group(1)) if found else 0


def find_section(lines: list[str], heading: str) -> tuple[int, int] | None:
    """(heading line, end line) of the section under `heading`, or None.

    The section ends at the next heading of the same or a higher level.
    """
    level = heading_level(heading)
    for start, line in enumerate(lines):
        if normal(line) == normal(heading):
            end = start + 1
            while end < len(lines) and not 0 < heading_level(lines[end]) <= level:
                end += 1
            return start, end
    return None


def read_section(text: str, heading: str) -> str | None:
    """The text under `heading`, or None if the note has no such section or it is empty."""
    lines = text.splitlines()
    found = find_section(lines, heading)
    if found is None:
        return None
    body = "\n".join(lines[found[0] + 1 : found[1]]).strip()
    return body or None


def write_section(text: str, heading: str, body: str) -> str:
    """`text` with the section under `heading` set to `body`, added at the end if missing."""
    lines = text.splitlines()
    section = [heading, body.strip(), ""]
    found = find_section(lines, heading)
    if found is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ([""] if lines else []) + section
    else:
        lines[found[0] : found[1]] = section
    return "\n".join(lines).rstrip("\n") + "\n"
