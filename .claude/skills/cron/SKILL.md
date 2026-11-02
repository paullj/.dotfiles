---
name: cron
description: Run a Claude Code skill on a schedule on this Mac (launchd), for example /standup every weekday at 08:00. Use for "/cron", or when the user asks to run a skill every day, every weekday or every Monday, "on a schedule" or "every morning", or wants to list, run now or remove a scheduled skill. Not for cloud routines, which use the built-in /schedule.
argument-hint: "[what to run, and when] | list | run NAME | remove NAME"
allowed-tools:
  - Bash(bash ${CLAUDE_SKILL_DIR}/cron.sh list)
---

# Cron

This skill runs a Claude Code skill at a fixed time on this Mac, with nobody watching. It uses launchd. The final reply of each run goes to a log. If the user gives an output file, the reply is also appended to that file.

Use this skill, not the built-in `/schedule`, when the skill needs files on this Mac: for example Claude Code prompt history, git repos, local tools or the Obsidian vault. Cloud routines from `/schedule` cannot see these files.

## Add a schedule

### 1. Get the details from the user

| Detail | Flag | Default |
|---|---|---|
| The skill, as a slash command, for example `/standup` | `--skill` | None. Ask for it |
| The arguments for the skill | `--args` | None |
| The time, as 24-hour `HH:MM`, in local time | `--time` | `08:00` |
| The days: `weekdays`, `daily`, or a list such as `mon,wed,fri` | `--days` | `weekdays` |
| A name for the schedule | `--name` | The skill name without the plugin prefix |
| A file that gets each reply | `--output` | None: the reply goes to the log only |

Use one name for each schedule. If you add a schedule with a name that exists, the new schedule replaces the old one. For two schedules of the same skill, for example two standup profiles, give each one a name: `standup-work` and `standup-personal`.

The arguments are fixed text. The job gives the same arguments on each run. If the skill needs a date, give words such as `yesterday` or `last-working-day`, not a fixed date.

For `/standup`, add `auto` to the arguments, and give no `--output`. In `auto` mode, the standup skill asks no questions and writes the update into the Obsidian daily note itself. Use `last-working-day` on weekday schedules, so that the Monday run reports Friday:

```bash
bash ${CLAUDE_SKILL_DIR}/cron.sh add --skill /standup --name standup-work --args "work last-working-day auto" --time 08:00 --days weekdays
```

### 2. Add the schedule

Run `cron.sh add` with the details. The user must approve the command, because it changes their launchd agents.

The job keeps the `PATH` that the user has when the schedule is added, so that tools such as `uv`, `gh` and `acli` from mise or Homebrew are found. If the user installs a tool in a new directory later, add the schedule again. The script prints the log file and a command that runs the job now.

### 3. Tell the user what happens

Tell the user:

- When the job runs, and where the result goes.
- If the Mac is asleep at that time, the job runs when the Mac wakes. If the Mac is off, the run does not occur.
- They can run the job now with `cron.sh run <name>`, and follow it in the log.

## List, run now or remove

```bash
bash ${CLAUDE_SKILL_DIR}/cron.sh list
bash ${CLAUDE_SKILL_DIR}/cron.sh run <name>
bash ${CLAUDE_SKILL_DIR}/cron.sh remove <name>
```

`remove` does not delete the output file or the log.

## What a scheduled run can do

A scheduled run has limited permissions:

- It uses the `dontAsk` permission mode. This mode denies each tool call that is not approved before the run starts. Auto mode in the user's settings does not apply.
- It adds no tools. The scheduled skill loads, and its own `allowed-tools` frontmatter gives its permissions. A skill that has no `allowed-tools` can use only the tools that need no approval, for example reading files.
- It cannot load a second skill. A skill that calls other skills does not work on a schedule.
- The allow rules in the user's own Claude Code settings also apply.
- It loads no MCP servers, because a server that asks for input stops the run. A skill that needs an MCP server does not work on a schedule.
- It cannot ask questions. A skill that needs an answer from the user must have a mode with no questions, such as `/standup … auto`.

Before you add a schedule, read the skill's `allowed-tools`:

- If the skill clearly needs more, for example an MCP server, tell the user that the scheduled run will fail.
- If `allowed-tools` contains `Bash` with no command in brackets, the skill allows all shell commands. The scheduled run is then not limited. Tell the user this before you add the schedule, and let them decide.

## Sign-in

By default, a job uses the user's interactive Claude Code login. That login can expire while nobody is there to refresh it, and the run then fails with `OAuth session expired and could not be refreshed`. To prevent this, the user makes a long-lived token once. Tell the user to run these commands themselves, because the token is a secret:

```bash
claude setup-token
mkdir -p ~/.config/claude-cron
pbpaste > ~/.config/claude-cron/oauth-token   # after copying the token that setup-token prints
chmod 600 ~/.config/claude-cron/oauth-token
```

`run-claude-cron` reads the token from that file for each run. The file is not in the dotfiles repo. The token is valid for one year.

## Output and log

The log is `~/.claude/cron/<name>.log`. Each run adds the prompt, the reply and the exit code.

With `--output`, each run also adds one entry at the end of that file. The text already in the file does not change:

```markdown
## 2026-10-21 08:00

<the skill's final reply>
```

If Claude fails or gives an empty reply, nothing is appended. The error goes to the log.

## Files

- `cron.sh` adds, lists, runs and removes schedules. Each schedule is one launchd agent, `~/Library/LaunchAgents/com.paullj.claude-cron.<name>.plist`.
- `run-claude-cron` runs one skill with `claude -p`. Each agent runs it through `~/.claude/skills/cron/`, so an edit to it applies to all schedules.
