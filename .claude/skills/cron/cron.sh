#!/bin/bash
# Run a Claude Code skill on a schedule with launchd (macOS).
#
#   cron.sh add --skill /standup [--args "TEXT"] [--name NAME] [--time HH:MM]
#               [--days DAYS] [--output FILE]
#   cron.sh list
#   cron.sh run NAME
#   cron.sh remove NAME
#
# DAYS: weekdays (default), daily, or a comma list such as mon,wed,fri.
# NAME defaults to the skill name without its plugin prefix.
# FILE is optional. Without it, the reply goes only to the log.
#
# One launchd agent per schedule in ~/Library/LaunchAgents. Each one runs
# run-claude-cron from this directory, through the stable ~/.claude/skills
# path, so an edit to the runner applies to every schedule.

set -euo pipefail

RUNNER="$HOME/.claude/skills/cron/run-claude-cron"
LOG_DIR="$HOME/.claude/cron"
LABEL_PREFIX="com.paullj.claude-cron"
AGENT_DIR="$HOME/Library/LaunchAgents"

usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; }
die() { echo "error: $*" >&2; exit 1; }

[ "$(uname -s)" = Darwin ] || die "only macOS (launchd) is supported"

plist_of() { echo "$AGENT_DIR/$LABEL_PREFIX.$1.plist"; }
label_of() { echo "$LABEL_PREFIX.$1"; }
loaded() { launchctl print "gui/$(id -u)/$(label_of "$1")" >/dev/null 2>&1; }
check_name() { [[ "$1" =~ ^[a-z0-9][a-z0-9-]*$ ]] || die "not a schedule name: '$1' (lowercase letters, digits and dashes)"; }
check_exists() { [ -f "$(plist_of "$1")" ] || die "no schedule named '$1' (see: cron.sh list)"; }

# Each value goes into plist XML. These characters break it, so refuse them
# instead of escaping them.
check_safe() {
    local what="$1" value="$2"
    case "$value" in
        *[\&\<\>\"]* | *$'\n'*) die "$what must not contain & < > \" or a newline: $value" ;;
    esac
}

# Prints the launchd weekday number for each day, e.g. "1" for Monday.
parse_days() {
    local spec="$1" day
    case "$spec" in
        weekdays) spec="mon,tue,wed,thu,fri" ;;
        daily) spec="mon,tue,wed,thu,fri,sat,sun" ;;
    esac
    IFS=',' read -r -a days <<<"$spec"
    [ "${#days[@]}" -gt 0 ] || die "--days is empty"
    for day in "${days[@]}"; do
        case "$day" in
            sun) echo 0 ;; mon) echo 1 ;; tue) echo 2 ;; wed) echo 3 ;;
            thu) echo 4 ;; fri) echo 5 ;; sat) echo 6 ;;
            *) die "unknown day '$day'; use weekdays, daily, or mon,tue,wed,thu,fri,sat,sun" ;;
        esac
    done
}

cmd_add() {
    local skill="" output="" name="" args="" time="08:00" days_spec="weekdays"
    while [ $# -gt 0 ]; do
        case "$1" in
            --skill|--output|--name|--args|--time|--days)
                [ $# -ge 2 ] || die "$1 needs a value"
                case "$1" in
                    --skill) skill="$2" ;; --output) output="$2" ;; --name) name="$2" ;;
                    --args) args="$2" ;; --time) time="$2" ;; --days) days_spec="$2" ;;
                esac
                shift 2 ;;
            *) usage >&2; die "unknown argument: $1" ;;
        esac
    done

    [ -n "$skill" ] || die "--skill is required, e.g. --skill /standup"
    [[ "$skill" =~ ^/[A-Za-z0-9:_-]+$ ]] || die "--skill must be a slash command such as /standup, got '$skill'"
    name="${name:-${skill##*:}}"
    name="${name#/}"
    check_name "$name"
    [[ "$time" =~ ^([01][0-9]|2[0-3]):([0-5][0-9])$ ]] || die "--time must be HH:MM (24h), got '$time'"
    local hour="$((10#${BASH_REMATCH[1]}))" minute="$((10#${BASH_REMATCH[2]}))"
    local day_numbers
    day_numbers="$(parse_days "$days_spec")"

    [ -x "$RUNNER" ] || die "runner not found at $RUNNER; stow the dotfiles first"
    local claude
    claude="$(command -v claude)" || die "claude is not on PATH"
    [[ "$claude" == /* ]] || die "claude was found through a relative PATH entry ($claude); use an absolute PATH"

    # The job runs outside your shell, so ~ and relative paths would not resolve.
    if [ -n "$output" ]; then
        case "$output" in \~/*) output="$HOME/${output#\~/}" ;; esac
        [[ "$output" == /* ]] || die "--output must be an absolute path or start with ~/, got '$output'"
    fi

    # Your PATH now, so tools from mise, ~/.local/bin or Homebrew (uv, gh, acli)
    # are found. Only absolute entries: an empty or relative entry would search
    # the job's working directory.
    local job_path entry
    local -a entries
    job_path="$(dirname "$claude")"
    IFS=: read -ra entries <<<"$PATH"
    for entry in "${entries[@]}" /opt/homebrew/bin /usr/local/bin /usr/bin /bin; do
        case "$entry" in
            /*) case ":$job_path:" in *":$entry:"*) ;; *) job_path+=":$entry" ;; esac ;;
        esac
    done

    check_safe "home directory" "$HOME"
    check_safe "--output" "$output"
    check_safe "--args" "$args"
    check_safe "PATH" "$job_path"

    mkdir -p "$LOG_DIR" "$AGENT_DIR"
    local plist label log calendar="" number
    plist="$(plist_of "$name")"
    label="$(label_of "$name")"
    log="$LOG_DIR/$name.log"
    while read -r number; do
        calendar+="    <dict><key>Weekday</key><integer>$number</integer><key>Hour</key><integer>$hour</integer><key>Minute</key><integer>$minute</integer></dict>"$'\n'
    done <<<"$day_numbers"

    cat >"$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$label</string>
  <key>ProgramArguments</key>
  <array>
    <string>$RUNNER</string>
  </array>
  <!-- Local time. If the Mac is asleep, launchd runs the job when it wakes. If it is off, the run is missed. -->
  <key>StartCalendarInterval</key>
  <array>
$calendar  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>$job_path</string>
    <key>HOME</key><string>$HOME</string>
    <key>SCHEDULE_NAME</key><string>$name</string>
    <key>SCHEDULE_SKILL</key><string>$skill</string>
    <key>SCHEDULE_ARGS</key><string>$args</string>
    <key>SCHEDULE_OUTPUT</key><string>$output</string>
    <key>SCHEDULE_TIME</key><string>$time</string>
    <key>SCHEDULE_DAYS</key><string>$days_spec</string>
  </dict>
  <key>StandardOutPath</key><string>$log</string>
  <key>StandardErrorPath</key><string>$log</string>
  <key>RunAtLoad</key><false/>
</dict>
</plist>
EOF
    plutil -lint "$plist" >/dev/null || die "written plist is not valid: $plist"
    # bootstrap fails if the job is already loaded, so unload an old copy first.
    if loaded "$name"; then
        launchctl bootout "gui/$(id -u)/$label"
    fi
    launchctl bootstrap "gui/$(id -u)" "$plist"

    cat <<EOF
scheduled '$name': $skill${args:+ $args}
  when:       $days_spec at $time
  appends to: ${output:-(nothing; the reply goes to the log)}
  log:        $log
  run now:    bash $0 run $name
EOF
}

env_of() {  # env_of NAME KEY -> value stored in the plist, or "" if it is not there
    plutil -extract "EnvironmentVariables.$2" raw -o - "$(plist_of "$1")" 2>/dev/null || true
}

schedule_names() {
    local file
    for file in "$AGENT_DIR/$LABEL_PREFIX".*.plist; do
        [ -e "$file" ] || continue
        file="${file##*/}"; file="${file#"$LABEL_PREFIX".}"; echo "${file%.plist}"
    done
}

cmd_list() {
    local name found=false output
    while read -r name; do
        [ -n "$name" ] || continue
        found=true
        output="$(env_of "$name" SCHEDULE_OUTPUT)"
        echo "$name: $(env_of "$name" SCHEDULE_SKILL) $(env_of "$name" SCHEDULE_ARGS)"
        echo "  when:       $(env_of "$name" SCHEDULE_DAYS) at $(env_of "$name" SCHEDULE_TIME)"
        echo "  appends to: ${output:-(nothing)}"
        echo "  log:        $LOG_DIR/$name.log"
        loaded "$name" || echo "  warning:    not loaded in launchd; add it again"
    done <<<"$(schedule_names)"
    [ "$found" = true ] || echo "no schedules"
}

cmd_run() {
    [ $# -eq 1 ] || die "usage: cron.sh run NAME"
    check_name "$1"
    check_exists "$1"
    launchctl kickstart "gui/$(id -u)/$(label_of "$1")"
    echo "started '$1'. Follow it with: tail -f $LOG_DIR/$1.log"
}

cmd_remove() {
    [ $# -eq 1 ] || die "usage: cron.sh remove NAME (see: cron.sh list)"
    check_name "$1"
    check_exists "$1"
    if loaded "$1"; then
        launchctl bootout "gui/$(id -u)/$(label_of "$1")"
    fi
    rm -f "$(plist_of "$1")"
    echo "removed '$1'. Its output file and log were not touched."
}

[ $# -ge 1 ] || { usage >&2; exit 1; }
command="$1"
shift
case "$command" in
    add) cmd_add "$@" ;;
    list) cmd_list ;;
    run) cmd_run "$@" ;;
    remove) cmd_remove "$@" ;;
    -h|--help|help) usage ;;
    *) usage >&2; die "unknown command: $command" ;;
esac
