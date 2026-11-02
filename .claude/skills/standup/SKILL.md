---
name: standup
description: Write or show your standup update for a day from Claude Code prompt history, git activity, GitHub pull requests and Jira, with links to tickets and PRs. Has work and personal profiles, and saves the update in the Obsidian daily note. Use for "/standup", "write my standup", "what did I do yesterday", "what did I work on today", or before a daily standup.
argument-hint: "[profile] [today|yesterday|last-working-day|YYYY-MM-DD] [auto]"
allowed-tools:
  - Bash(uv run --script ${CLAUDE_SKILL_DIR}/standup.py *)
---

# Standup

This skill writes the update that you read out at your daily standup. The update tells your team what you did on one day, in commit style (`ship: …`, `debug: …`, `sync: …`), and what blocked you. It contains links to the tickets and pull requests, so that your team can open them.

The facts come from data that is already on your computer, on GitHub and in Jira:

- The prompts that you typed into Claude Code.
- Your git commits and branches.
- Your pull requests and reviews, from the GitHub CLI (`gh`).
- Your Jira tickets, from the Atlassian CLI (`acli`).

Each profile (for example `work` and `personal`) has its own directories, sources and output. Work in one profile does not show in the update of another profile.

## Arguments

`/standup [profile] [day] [auto]`. All words are optional:

| Word | Meaning | Default |
|---|---|---|
| profile | A profile name from the config, for example `work` or `personal` | `default_profile` in the config |
| day | `today`, `yesterday`, `last-working-day` or `YYYY-MM-DD` | `today` |
| `auto` | A scheduled run with nobody watching. Ask no questions. Write the update if it is not written yet. Never overwrite | Not set: interactive |

If the first word is not a day word, a date or `auto`, it is the profile. Give the day word to the script as it is. The script calculates the date.

In the commands below, `<PROFILE>` is the profile and `<DAY>` is the day. If the user gives no profile, leave out `--profile <PROFILE>`.

## Steps

Run each command in this section by itself, exactly as shown. Do not join commands with `;`, `&&` or `|`. The permission rules allow only these exact commands, so a joined command is refused.

### 1. Check the tools

```bash
uv run --script ${CLAUDE_SKILL_DIR}/standup.py check --profile <PROFILE>
```

If the exit code is not 0, show the errors to the user and stop. Do not try to fix them, and do not write an update without the facts. If `uv` is not found, tell the user to install `uv`, then stop.

### 2. Look for an update that is already written

```bash
uv run --script ${CLAUDE_SKILL_DIR}/standup.py show --profile <PROFILE> --date <DAY>
```

| Exit code | Meaning | Next |
|---|---|---|
| 0 | The update is written. The output shows the note and the update | Show the update to the user. In `auto` mode, reply `already written: <note>` and stop. Else, ask the user with AskUserQuestion: keep it, or write it again and overwrite it. If the user keeps it, stop |
| 3 | Not written yet | Go to step 3 |
| 5 | The profile has no output | Go to step 3. The update shows in chat only |

### 3. Get the facts

Always run the ledger. Do not write the update from memory or from the current conversation. The ledger also finds work from other sessions and other repos.

```bash
uv run --script ${CLAUDE_SKILL_DIR}/standup.py ledger --profile <PROFILE> --date <DAY>
```

The first line shows the date and the profile that the ledger used. The ledger prints these sections:

| Section | Contents |
|---|---|
| `PROMPTS` | Each prompt typed on that day in the profile's directories, grouped by directory, with the time |
| `COMMITS` | Your commits authored on that day, on all local and remote-tracking branches, grouped by repo |
| `BRANCHES` | The branch and the number of uncommitted files in each repo, and in each worktree that you used. This is the state now, not on that day |
| `PULL REQUESTS` | Your PRs merged on that day, your PRs opened on that day, and all your PRs that are open now, with URLs |
| `REVIEWS` | PRs by other people that you reviewed or commented on that day, with your review state and URLs |
| `JIRA` | Jira tickets that you moved to another status or created that day, with their status now |
| `TICKETS` | Ticket keys found in prompts, commits, branches, PR titles and `JIRA`, with the summary and status from Jira, and URLs. A key that Jira does not know shows `(not found in Jira)` |

A section shows `(off in this profile)` when the profile does not use that source.

The ledger groups each prompt under the directory where Claude Code started, not the directory where the work occurred. If a session starts in a parent directory and is then used in a repo below it, the prompts are not linked to that repo.

If `PROMPTS`, `COMMITS`, the merged PRs, the opened PRs, `REVIEWS` and `JIRA` all show `(none)` or are off, tell the user that there is no recorded activity for that day. Then stop. Do not invent work. Do not write to the note.

### 4. Write the update

Write the update for a standup audience. Report only what occurred on that day. Write one line for each thread of work, in commit style: the type and a colon in bold (`**ship:**`), **what the work is and what changed, in plain words**, then the links.

The reader is a team member who did not see your day. They must understand the work from the line alone, and click a link to comment. A PR number, a ticket key or a commit hash alone tells them nothing.

```markdown
- **ship:** API docs moved into the docs repo, so all RFCs and ADRs are in one place. [docs#91](https://github.com/…/pull/91)
- **write:** ADR to merge the docs repos; took the status field out of the template, because the PR state already shows it. Commit `a1b2c3d`
- **review:** audit log RFC, proposed a separate event stream so the rollup stays off the critical path. [docs#100](https://github.com/…/pull/100), [PROJ-456](https://…/browse/PROJ-456)
- **debug:** jobs stuck in the queue after a worker restart, cause not found yet. [PROJ-123](https://…/browse/PROJ-123)
- **learn:** whether the cache layer can be removed; possible, but high risk
- **blocked:** staging deploy needs a firewall change from another team
```

Not this. It is a record of numbers, not an update:

```markdown
- work: backend PROJ-789 e4f5a6b 7c8d9e0 audit log in Postgres, RFC PR #98 updated
```

These are the usual types. If more than one type fits, use the first one in the table. If no type fits, use another short word in lower case, for example `support`, `oncall` or `release`:

| Type | Use for | Usual evidence |
|---|---|---|
| `blocked` | Something that stops the work | A prompt, commit or PR that says what blocks the work. Unfinished work is not a blocker: use `work` and say that it is not finished |
| `fix` | A bug or incident that you fixed | A commit or PR, usually with a `fix` prefix |
| `ship` | Work that you merged, released or deployed | A merged PR, or a release or deploy commit |
| `work` | Something that you built, changed or worked on, not merged or finished yet: code, config, reports, tooling | Commits, PRs, uncommitted files or prompts |
| `debug` | A failure or incident that you investigated, with no fix yet | Prompts about errors, logs or traces |
| `review` | A PR, RFC or design from another person that you reviewed | `REVIEWS`, or prompts |
| `write` | An RFC, ADR, document, runbook or tickets that you wrote | Commits to docs, or prompts |
| `plan` | Planning: roadmap, OKRs, ticket breakdown, priorities, delivery plans | Prompts |
| `hire` | Interviews and take-home reviews | Prompts |
| `sync` | A meeting or a discussion with other persons | Only prompts that clearly mention a meeting. The ledger cannot see your calendar |
| `learn` | Research to understand something, with no output | Prompts only |

Rules:

- **Write at most 8 lines.** On a quiet day, 1 or 2 lines are correct. One line for each thread of work, not one for each prompt. Use the prompt count to find where the time went. Put the lines in the order of time spent, with `blocked` lines last.
- **Write the type in lower case and in bold, with the colon inside the bold**: `**ship:**`. Start each line with `- ` so that markdown shows one line for each item.
- **Write about the work, not about the prompts.** "review: shared-table question on the service boundaries RFC" is correct. "Asked whether five services sharing a table is a smell" is not correct.
- **Say what, then the result.** Name the feature, the change or the decision. Use the PR titles and the ticket summaries in the ledger to find the words. Then give the result or your position in a few words: what changed, what you proposed, what is left.
- **Give commit hashes only when there is no PR** for the work. When there is a PR, the PR link replaces the hashes. Put each hash in backticks, at the end of the line: ``Commits `3f219580`, `ccaabb99` ``.
- **Link each Jira ticket and GitHub PR that a line is about**, at the end of the line. Your team uses the links to open the work. Use markdown links, and use only the URLs that the ledger prints:
  - For a Jira ticket: `[PROJ-123](https://…/browse/PROJ-123)`. If the `TICKETS` section has no URL, write the key only.
  - For a GitHub PR: `[api#885](https://github.com/…/pull/885)`.
  - Do not make a URL yourself.
- **Put reviews together.** Many reviews can be one line, for example `**review:** approved [repo#45](…) and [repo#190](…), commented on RFC [docs#90](…)`. Give a review its own line only when it took a large part of the day, for example many prompts about it.
- **Mention an open PR only if it is related to work on that day.** The ledger lists all your open PRs. Most of them are not related to that day.
- **For a date in the past, do not use `BRANCHES` or the open PRs as facts about that day.** They show the state now. A PR opened after that day is not work of that day.
- **Ignore a ticket key that is not a ticket**, for example `UTF-8` or `SHA-256`. `TICKETS` shows `(not found in Jira)` for these.
- **After the type, start with what the work is**, not with a link. Start with the repo name only when it helps the reader to place the work.
- **Use facts.** A commit or a merged PR is a fact. A prompt is only an intention. `fix` and `ship` need a commit or a PR. If the work has prompts and no commits, use `work` and say that it is not finished or not committed, or use `debug`, `learn` or another type that needs only prompts.
- **Say when work is not finished**, at the end of the line: "not finished", "PR open" or "cause not found yet".
- Keep each item to one line, at most about 40 words before the links. Do not use emoji or filler text such as "worked on various tasks".

### 5. Show the update

In `auto` mode, do step 6 first. Write the update to the note before you give the final reply. A run that replies first stops, and the update is lost.

Show the update as markdown, so that the user can copy it. In `auto` mode, the final reply is the update only, with no other text, and it comes after step 6.

### 6. Write the update to the note

Do this step only if step 2 gave exit code 0 or 3.

- In `auto` mode, write the update without a question. This step is required: the run is not finished until the `write` command gives exit code 0 or 4.
- In interactive mode, if step 2 gave exit code 3, ask the user with AskUserQuestion if they want to write the update to the note. If they say no, stop.
- If the user chose to overwrite in step 2, add `--force`. Never add `--force` in `auto` mode.

```bash
uv run --script ${CLAUDE_SKILL_DIR}/standup.py write --profile <PROFILE> --date <DAY> <<'EOF'
- **ship:** first item
EOF
```

If the exit code is 4, the update was written by another run after step 2. Tell the user, and do not overwrite it unless they ask.

## Output: the Obsidian daily note

The update goes into the daily note of that day, under the profile's heading (default `### Standup`). The script finds the note the same way as Obsidian does: from the folder, the date format and the template in `<vault>/.obsidian/daily-notes.json`. If the note does not exist, the script creates it from the daily notes template, then adds the section at the end. Writing changes only that one section. The rest of the note stays the same.

## Configuration

The config file is `~/.claude/standup.toml`. The `STANDUP_CONFIG` environment variable overrides the path.

```toml
default_profile = "work"

[profiles.work]
roots = ["~/Projects/acme"]            # prompts and repos under these directories
authors = ["you@example.com"]          # default: git config --global user.email
github = true                          # PRs and reviews, from gh
github_owners = ["acme"]               # only PRs and reviews in these owners' repos
trackers = ["jira"]                    # jira; linear and github-issues are not supported yet
jira_projects = ["PROJ"]               # default: all projects

[profiles.work.output]
type = "obsidian"                      # or "none"
vault = "~/notes"
heading = "### Standup"
```

| Key | Default | Use |
|---|---|---|
| `roots` | Required | Directories that hold the profile's work. Prompts from these directories, and repos that are a root or a child of a root, are included |
| `exclude` | `[]` | Directories under a root that are not part of the profile, for example a notes repo |
| `authors` | `git config --global user.email` | The commits that are yours. One email, or a list when you commit with more than one identity |
| `github` | `true` | Read PRs and reviews from `gh` |
| `github_owners` | `[]`: all owners | Only PRs and reviews in repos of these GitHub users or organizations |
| `trackers` | `[]` | Issue trackers to read. `jira` works. `linear` and `github-issues` give an error, because they are not supported yet |
| `jira_url` | The site in `acli jira auth status` | The base URL for ticket links |
| `jira_projects` | `[]`: all projects | The Jira projects to search for tickets that you moved or created |
| `output.type` | `none` | `obsidian` writes to the daily note. `none` shows the update in chat only |
| `output.vault` | Required for `obsidian` | The Obsidian vault directory |
| `output.heading` | `### Standup` | The heading of the standup section in the note. Use a different heading for each profile that writes to the same vault |

## Run it every morning

Use the `/cron` skill. For example: "run `/standup work last-working-day auto` every weekday at 08:00". In `auto` mode, the skill writes the update into the note itself, so the schedule needs no output file.

## Privacy

The ledger reads `~/.claude/history.jsonl`. This file contains each prompt that you typed. Only prompts from the profile's `roots`, and not from its `exclude` directories, go into the ledger. Some prompts can contain passwords, customer names or incident details. Check the update before you send it to other persons.

## Requirements

`check` stops the skill when one of these is missing:

- `uv` on `PATH`. It runs the script with Python 3.12 or later. Only the standard library is used.
- `git` on `PATH`.
- Claude Code prompt history at `~/.claude/history.jsonl`.
- If `github = true`: the GitHub CLI (`gh`), logged in with `gh auth login`.
- If `trackers` contains `jira`: the Atlassian CLI (`acli`), logged in with `acli jira auth login`.
- If `output.type = "obsidian"`: a vault directory that contains `.obsidian`.

## Tests

```bash
uv run --with pytest pytest ${CLAUDE_SKILL_DIR}
```
