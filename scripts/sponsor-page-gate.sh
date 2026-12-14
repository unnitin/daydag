#!/bin/zsh
# The launch gate for the day-before progress site refresh (the progress-site
# skill).
#
# launchd runs a copy of THIS from ~/.local/state/daydag (a bare launchd zsh
# cannot read ~/Documents) every 30 minutes from 07:13 to 12:43, on weekdays. The
# gate opens the real run headless in "DayDAG Morning.app" with --sponsor-page,
# which morning.sh hands to scripts/sponsor-page.sh. The run first applies his
# answers to yesterday's big changes, if any wait, then asks the calendar whether
# the day two working days ahead holds a meeting w/ the Sponsor (or the 1:1's
# two-week cadence day) and stops at once if not. Once a day's run has finished,
# the rest of the day stands down; a failed run is retried, three attempts at most.
#
#   scripts/sponsor-page-gate.sh                        # what launchd runs (via its copy)
#   DAYDAG_GATE_DRY=1 scripts/sponsor-page-gate.sh      # print the decision, open nothing
#   DAYDAG_GATE_NOW=0812 ...                            # pretend it is 08:12
set -u
STATE="$HOME/.local/state/daydag"
ENV_FILE="$STATE/morning.env"   # REPO=, written by install-morning.sh
[[ -f "$ENV_FILE" ]] && source "$ENV_FILE"
REPO="${REPO:-}"
APP="$STATE/DayDAG Morning.app"
RUNS="$STATE/runs"
mkdir -p "$RUNS"
if [[ -n "${DAYDAG_GATE_NOW:-}" ]]; then
  NOW=$((10#$DAYDAG_GATE_NOW))
else
  NOW=$((10#$(date +%H) * 100 + 10#$(date +%M)))
fi
OPEN="${DAYDAG_GATE_OPEN:-700}"
CLOSE="${DAYDAG_GATE_CLOSE:-1300}"
MAX="${DAYDAG_GATE_ATTEMPTS:-3}"
DAY="$(date +%F)"   # today: the marker's key (the runner works out the call day)

say() { echo "== $(date '+%F %T %Z') sponsor-page gate: $*"; }   # launchd keeps stdout in runs/launchd.log

if (( $(date +%u) > 5 )) && [[ -z "${DAYDAG_GATE_NOW:-}" ]]; then
  say "weekend - not running"
  exit 0
fi
if (( NOW < OPEN || NOW >= CLOSE )); then
  say "outside the $OPEN-$CLOSE window - not running"
  exit 0
fi
if [[ -f "$RUNS/sponsor-page-$DAY.done" ]]; then
  say "today's run finished ($(cat "$RUNS/sponsor-page-$DAY.done")) - standing down"
  exit 0
fi
for lock in "$STATE/sponsor-page.lock" "$STATE/morning.lock"; do
  if [[ -d "$lock" ]] && [[ -z "$(find "$lock" -maxdepth 0 -mmin +240 2>/dev/null)" ]]; then
    say "${lock:t} is held - a run is in progress, standing down"
    exit 0
  fi
done
if [[ -z "$REPO" ]]; then
  say "no REPO in $ENV_FILE - run scripts/install-morning.sh"
  exit 1
fi
# Until the branch that adds the runner is checked out, morning.sh does not know
# --sponsor-page and would run a morning brief instead: stand down.
if [[ ! -f "$REPO/scripts/sponsor-page.sh" ]]; then
  say "no $REPO/scripts/sponsor-page.sh on the checked-out branch - standing down"
  exit 0
fi
if [[ ! -x "$APP/Contents/MacOS/daydag-morning" ]]; then
  say "no $APP - run scripts/install-morning.sh, then scripts/install-sponsor-page.sh"
  exit 1
fi
ATTEMPTS="$RUNS/sponsor-page-$DAY.attempts"
N=$(( $(cat "$ATTEMPTS" 2>/dev/null || echo 0) + 1 ))
if (( N > MAX )); then
  say "$MAX attempts today already - giving up until tomorrow"
  exit 0
fi
if [[ -n "${DAYDAG_GATE_DRY:-}" ]]; then
  say "dry: would open attempt $N headless in $APP -> $REPO/scripts/morning.sh --sponsor-page (run day $DAY)"
  exit 0
fi
echo "$N" >"$ATTEMPTS"
say "attempt $N -> $APP -> $REPO/scripts/morning.sh --sponsor-page (run day $DAY, headless)"
exec /usr/bin/open -g -a "$APP" --args --sponsor-page
