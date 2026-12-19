#!/bin/zsh
# The end-of-day cost DM (his ask, 2026-12-19): what DayDAG's Claude Code
# sessions used today at API prices - the scheduled runs, his own sessions in
# the repo folder, the month so far - as one message to HIS DM.
#
# The numbers are worked out here, by daydag.usage reading the transcripts on
# this Mac; the headless run only posts them. It runs on Haiku with one write,
# the Slack send, so the post costs a fraction of a cent.
#
#   scripts/day-cost.sh                  # the real thing: posts to his DM
#   DAYDAG_POST=no scripts/day-cost.sh   # print the message, post nothing
#
# launchd opens it through scripts/day-cost-gate.sh and "DayDAG Morning.app"
# (morning.sh --day-cost), as it does the progress site.
set -eu
cd "${0:A:h}/.."

STATE="$HOME/.local/state/daydag"
DAY=$(date +%F)
RUNS="$STATE/runs"
mkdir -p "$RUNS"
LOG="$RUNS/day-cost-$DAY.log"
EVENTS="$STATE/events.db"
POST="${DAYDAG_POST:-yes}"
CLAUDE="${DAYDAG_CLAUDE:-$(command -v claude || echo "$HOME/.local/bin/claude")}"
MODEL="${DAYDAG_COST_MODEL:-haiku}"
DONE="$RUNS/day-cost-$DAY.done"
SEND=(mcp__claude_ai_Slack__slack_send_message)

{
  echo "== $(date '+%F %T %Z') day cost (post: $POST)"
  # Recorded only when it is posted, so a dry run leaves no `day_cost` row.
  record=()
  [[ "$POST" == "yes" ]] && record=(--record)
  if ! TEXT=$(.venv/bin/python -m daydag.usage day --folder "$PWD" --log "$EVENTS" "${record[@]}"); then
    echo "usage: failed - nothing posted"
    exit 1
  fi
  echo "$TEXT"
  if [[ "$POST" != "yes" ]]; then
    echo "dry run: not posted"
    exit 0
  fi
  PRINCIPAL=$(sed -n 's/^SLACK_USER_PRINCIPAL=//p' .env 2>/dev/null | tr -d "'\"")
  if [[ -z "$PRINCIPAL" ]]; then
    echo "no SLACK_USER_PRINCIPAL in .env - nothing posted"
    exit 1
  fi
  PROMPT="Post one Slack message and do nothing else. Load the tool with ToolSearch, query select:${SEND[1]}. Then send the text between the two marker lines below, verbatim and whole, as ONE message to channel $PRINCIPAL (the principal's own DM) - never anywhere else, never edited. End with one line: posted, or failed and why.
--- text ---
$TEXT
--- end ---"
  # A known session id, so the post itself is measured and shows under
  # "scheduled" in tomorrow's line instead of as one of his sessions.
  SESSION=$(uuidgen | tr '[:upper:]' '[:lower:]')
  rc=0
  "$CLAUDE" -p "$PROMPT" --session-id "$SESSION" --model "$MODEL" --max-turns 6 \
    --output-format text --allowedTools ToolSearch "${SEND[@]}" </dev/null || rc=$?
  .venv/bin/python -m daydag.transcript stats --session "$SESSION" --loop day-cost \
    --log "$EVENTS" --sent-with "${SEND[1]}" || echo "stats: not measured (exit $?)"
  if (( rc == 0 )); then
    date '+%F %T %Z' >"$DONE"
  else
    echo "claude: exit $rc - not marked done, the gate tries again"
  fi
  exit $rc
} >>"$LOG" 2>&1
