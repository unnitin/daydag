#!/bin/zsh
# The launch gate for the end-of-day cost DM (scripts/day-cost.sh).
#
# launchd runs a copy of THIS from ~/.local/state/daydag (a bare launchd zsh
# cannot read ~/Documents) every hour from 20:07 to 23:07, every day - his own
# sessions run on weekends too. The gate opens the real run headless in
# "DayDAG Morning.app" with --day-cost, which morning.sh hands to
# scripts/day-cost.sh. Once a day's DM is posted the rest of the day stands
# down; a Mac asleep all evening skips the day (the month line carries it).
#
#   scripts/day-cost-gate.sh                    # what launchd runs (via its copy)
#   DAYDAG_GATE_DRY=1 scripts/day-cost-gate.sh  # print the decision, open nothing
#   DAYDAG_GATE_NOW=2112 ...                    # pretend it is 21:12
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
OPEN="${DAYDAG_GATE_OPEN:-2000}"
CLOSE="${DAYDAG_GATE_CLOSE:-2400}"
MAX="${DAYDAG_GATE_ATTEMPTS:-2}"
DAY="$(date +%F)"

say() { echo "== $(date '+%F %T %Z') day-cost gate: $*"; }   # launchd keeps stdout in runs/launchd.log

if (( NOW < OPEN || NOW >= CLOSE )); then
  say "outside the $OPEN-$CLOSE window - not running"
  exit 0
fi
if [[ -f "$RUNS/day-cost-$DAY.done" ]]; then
  say "today's DM went out ($(cat "$RUNS/day-cost-$DAY.done")) - standing down"
  exit 0
fi
for lock in "$STATE/sponsor-page.lock" "$STATE/morning.lock"; do
  if [[ -d "$lock" ]] && [[ -z "$(find "$lock" -maxdepth 0 -mmin +240 2>/dev/null)" ]]; then
    say "${lock:t} is held - the app is busy, standing down"
    exit 0
  fi
done
if [[ -z "$REPO" ]]; then
  say "no REPO in $ENV_FILE - run scripts/install-morning.sh"
  exit 1
fi
# Until the branch that adds the runner is checked out, morning.sh does not know
# --day-cost and would run a morning brief instead: stand down.
if [[ ! -f "$REPO/scripts/day-cost.sh" ]]; then
  say "no $REPO/scripts/day-cost.sh on the checked-out branch - standing down"
  exit 0
fi
if [[ ! -x "$APP/Contents/MacOS/daydag-morning" ]]; then
  say "no $APP - run scripts/install-morning.sh, then scripts/install-day-cost.sh"
  exit 1
fi
ATTEMPTS="$RUNS/day-cost-$DAY.attempts"
N=$(( $(cat "$ATTEMPTS" 2>/dev/null || echo 0) + 1 ))
if (( N > MAX )); then
  say "$MAX attempts today already - giving up until tomorrow"
  exit 0
fi
if [[ -n "${DAYDAG_GATE_DRY:-}" ]]; then
  say "dry: would open attempt $N headless in $APP -> $REPO/scripts/morning.sh --day-cost"
  exit 0
fi
echo "$N" >"$ATTEMPTS"
say "attempt $N -> $APP -> $REPO/scripts/morning.sh --day-cost (headless)"
exec /usr/bin/open -g -a "$APP" --args --day-cost
