#!/bin/zsh
# The day-before refresh of the Sponsor 1:1 page and its backpocket (the
# sponsor-one-pager skill), headless.
#
# launchd runs a copy of scripts/sponsor-page-gate.sh every morning; the gate
# opens "DayDAG Morning.app" with --sponsor-page, and morning.sh hands that to
# this script, so the run holds the app's grant - the same reason the morning and
# the weekend progress deck run through the app (USAGE.md).
#
#   scripts/sponsor-page.sh                    # the real thing: is there a Sponsor 1:1 tomorrow?
#                                              # if so, refresh the page and backpocket, DM him
#   DAYDAG_POST=no scripts/sponsor-page.sh     # dry run: hunts and lists what would change; writes nothing
#   DAYDAG_SPONSOR_DAY=2026-12-31 scripts/sponsor-page.sh
#                                              # prep for that day's call instead of tomorrow's
#   scripts/sponsor-page.sh --probe            # can this machine run it? (.env keys, directory, claude)
#
# Every run appends to ~/.local/state/daydag/runs/sponsor-page-<call day>.log.
set -eu
cd "${0:A:h}/.."

STATE="$HOME/.local/state/daydag"
RUNS="$STATE/runs"
EVENTS="$STATE/events.db"
POST="${DAYDAG_POST:-yes}"
CLAUDE="${DAYDAG_CLAUDE:-$(command -v claude || echo "$HOME/.local/bin/claude")}"
mkdir -p "$RUNS"

envval() { sed -n "s/^$1=//p" .env 2>/dev/null | head -1 | sed -e "s/^['\"]//" -e "s/['\"]\$//"; }
PAGE="$(envval SPONSOR_PAGE_DOC)"
BACKPOCKET="$(envval SPONSOR_BACKPOCKET_DOC)"
PRINCIPAL="$(envval SLACK_USER_PRINCIPAL)"
DECK="$(envval PROGRESS_DECK)"
DECK="${DECK/#\~/$HOME}"

if [[ "${1:-}" == "--probe" ]]; then
  for key in SPONSOR_PAGE_DOC SPONSOR_BACKPOCKET_DOC SLACK_USER_PRINCIPAL PROGRESS_DECK; do
    if [[ -n "$(envval $key)" ]]; then echo "$key: ok"; else echo "$key: missing from .env (see .env.example)"; fi
  done
  if .venv/bin/python -m daydag.people show sponsor --log "$EVENTS" 2>/dev/null | grep -q "emails.*@"; then
    echo "sponsor email: ok"
  else
    echo "sponsor email: failed (.venv/bin/python -m daydag.people set sponsor --email <addr> --log $EVENTS)"
  fi
  if out=$("$CLAUDE" -p "reply with the single word ok" --max-turns 1 --output-format text </dev/null 2>&1); then
    echo "claude: ok ($(printf '%s' "$out" | tr '\n' ' ' | head -c 40))"
  else
    echo "claude: failed ($(printf '%s' "$out" | tr '\n' ' ' | head -c 160))"
  fi
  exit 0
fi

if [[ -z "$PAGE" || -z "$BACKPOCKET" ]]; then
  echo "no SPONSOR_PAGE_DOC / SPONSOR_BACKPOCKET_DOC in .env - see .env.example" >&2
  exit 1
fi

# The call day: tomorrow, unless named. The log and the marker are keyed on it.
DAY="${DAYDAG_SPONSOR_DAY:-$(date -v+1d +%F)}"
LOG="$RUNS/sponsor-page-$DAY.log"
DONE="$RUNS/sponsor-page-$DAY.done"

LOCK="$STATE/sponsor-page.lock"
if [[ -d "$LOCK" ]] && [[ -n "$(find "$LOCK" -maxdepth 0 -mmin +240 2>/dev/null)" ]]; then
  echo "== $(date '+%F %T %Z') removing a stale lock from $(date -r "$LOCK" '+%F %T')" >>"$LOG"
  rmdir "$LOCK" 2>/dev/null || true
fi
if ! mkdir "$LOCK" 2>/dev/null; then
  echo "== $(date '+%F %T %Z') another sponsor-page run holds $LOCK - standing down" >>"$LOG"
  exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

# Reads only, plus three writes: the two docs through the Docs connector's
# `update` (never `batch`, which can create a doc), and one Slack message that
# the prompt restricts to his DM. Each repo script is allowed by its relative and
# its absolute path, as in progress-deck.sh.
REPO="$PWD"
both() { local runner="$1" rel="$2"; print -rl -- "Bash($runner $rel:*)" "Bash($runner $REPO/$rel:*)"; }
allowed=(
  Read Glob Grep ToolSearch
  "Bash(.venv/bin/python -m daydag.people:*)" "Bash(.venv/bin/python -m daydag.style show:*)"
  "Bash(.venv/bin/python -m daydag.cost bill:*)"
  "Bash(gh api:*)" "Bash(ls:*)"
  ${(f)"$(both bash .claude/skills/consulting-slides/scripts/nextver.sh)"}
  ${(f)"$(both python3 .claude/skills/slide-review/scripts/outline.py)"}
  mcp__claude_ai_Google_Calendar__list_events mcp__claude_ai_Google_Calendar__get_event
  mcp__claude_ai_Gmail__search_threads mcp__claude_ai_Gmail__get_thread mcp__claude_ai_Gmail__get_message
  mcp__claude_ai_Slack__slack_search_public_and_private mcp__claude_ai_Slack__slack_read_thread
  mcp__claude_ai_Slack__slack_read_channel mcp__claude_ai_Slack__slack_read_user_profile
  mcp__claude_ai_Atlassian__searchJiraIssuesUsingJql mcp__claude_ai_Atlassian__getJiraIssue
  mcp__claude_ai_Google_Drive__read_file_content mcp__claude_ai_Google_Drive__search_files
  mcp__claude_ai_Google_Drive__get_file_metadata
  mcp__claude_ai_Notion__notion-search mcp__claude_ai_Notion__notion-fetch
  mcp__claude_ai_Notion__notion-query-meeting-notes
  mcp__claude_ai_Claude_Docs__guide mcp__claude_ai_Claude_Docs__read
  mcp__claude-artifacts__get_artifact
)
if [[ "$POST" == "yes" ]]; then
  allowed+=(mcp__claude_ai_Claude_Docs__update mcp__claude_ai_Slack__slack_send_message)
  DELIVER="Run steps 1 to 6 as the skill's 'Unattended' section says. Post per step 6 to the principal's DM only - the Slack channel id is $PRINCIPAL - and nowhere else; create no drafts and no docs."
else
  DELIVER="This is a DRY RUN. Run steps 1 to 3 only: write no doc, post nothing. Print the cells that would change and the DM you would have posted."
fi

PROMPT="Run the sponsor-one-pager skill unattended, following .claude/skills/sponsor-one-pager/SKILL.md and its 'Unattended' section.
Today is $(date '+%a %d %b %Y'). The call day is $DAY: first query the calendar for that one day only. If it holds no 1:1 with the Sponsor (the skill's step 1 test, by attendees), stop there and print the RESULT line; do nothing else.
The page: $PAGE. The backpocket: $BACKPOCKET. The progress deck: $DECK.
$DELIVER
Never send anything to anyone but the principal's own DM. Never ask a question: what needs him goes under 'needs you'. Never share either doc.
Headless, nobody can approve a command, so: one command per Bash call, with literal paths; no shell variables, \$(...), loops, ';', '&&' or pipes. Read files with Read, not cat.
End with exactly one line, the last of your output, starting 'RESULT: ' and then one of: 'no 1:1 on $DAY' | 'page refreshed for the $DAY 1:1' | 'page staged for your go (shared) for the $DAY 1:1' | 'dry run' | 'failed: <step and why>'."

if [[ -n "${DAYDAG_SHOW_ALLOWED:-}" ]]; then print -rl -- "${allowed[@]}"; exit 0; fi   # debug: the allowlist this run would get
rc=0
{
  echo "== $(date '+%F %T %Z') sponsor-page for $DAY (post: $POST)"
  .venv/bin/python -m daydag.repos sync --log "$EVENTS" || echo "repos: refresh failed (exit $?)"
  "$CLAUDE" -p "$PROMPT" --max-turns 200 --output-format text \
    --add-dir "${DECK:h}" "$RUNS" --allowedTools "${allowed[@]}" </dev/null || rc=$?
  echo "== $(date '+%F %T %Z') done (exit $rc)"
} >>"$LOG" 2>&1

# The day is done unless the run failed; a failure is retried at the next slot.
result="$(grep -E '^RESULT: ' "$LOG" | tail -1 || true)"
if [[ "$POST" == "yes" && -n "$result" && "$result" != "RESULT: failed"* ]]; then
  echo "$result" >"$DONE"
fi
exit $rc
