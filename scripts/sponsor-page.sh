#!/bin/zsh
# The refresh of the Data & AI progress website and the Sponsor 1:1 backpocket
# (the progress-site skill), headless, two working days before a meeting w/ the
# Sponsor, and the next morning the answers he gave to its big changes. The job keeps the sponsor-page
# name it was installed under, so the launchd label and the logs carry on.
#
# launchd runs a copy of scripts/sponsor-page-gate.sh every morning; the gate
# opens "DayDAG Morning.app" with --sponsor-page, and morning.sh hands that to
# this script, so the run holds the app's grant - the same reason the morning
# runs through the app (USAGE.md).
#
#   scripts/sponsor-page.sh                    # the real thing: (A) apply his answers to a build that
#                                              # asked yesterday, draft the email if offline; (B) is
#                                              # there a meeting w/ the Sponsor two working days out,
#                                              # declined or not, or the 1:1's cadence day? build,
#                                              # publish the small changes while private, DM the big ones
#   DAYDAG_POST=no scripts/sponsor-page.sh     # dry run: finds the call and lists what would change; writes nothing
#   DAYDAG_SPONSOR_DAY=2026-12-31 scripts/sponsor-page.sh
#                                              # prep for that day's call instead of two working days out
#   scripts/sponsor-page.sh --probe            # can this machine run it? (.env keys, directory, claude)
#
# Every run appends to ~/.local/state/daydag/runs/sponsor-page-<run day>.log and
# builds in ~/.local/state/daydag/runs/site-<call day>/.
set -eu
cd "${0:A:h}/.."

STATE="$HOME/.local/state/daydag"
RUNS="$STATE/runs"
EVENTS="$STATE/events.db"
POST="${DAYDAG_POST:-yes}"
CLAUDE="${DAYDAG_CLAUDE:-$(command -v claude || echo "$HOME/.local/bin/claude")}"
mkdir -p "$RUNS"

envval() { sed -n "s/^$1=//p" .env 2>/dev/null | head -1 | sed -e "s/^['\"]//" -e "s/['\"]\$//"; }
SITE="$(envval PROGRESS_SITE)"
SITE_DIR="$(envval PROGRESS_SITE_DIR)"
SITE_DIR="${SITE_DIR/#\~/$HOME}"
BACKPOCKET="$(envval SPONSOR_BACKPOCKET_DOC)"
PRINCIPAL="$(envval SLACK_USER_PRINCIPAL)"

if [[ "${1:-}" == "--probe" ]]; then
  for key in PROGRESS_SITE PROGRESS_SITE_DIR SPONSOR_BACKPOCKET_DOC SLACK_USER_PRINCIPAL; do
    if [[ -n "$(envval $key)" ]]; then echo "$key: ok"; else echo "$key: missing from .env (see .env.example)"; fi
  done
  if [[ -f "$SITE_DIR/index.html" ]]; then echo "site source: ok"; else echo "site source: no index.html in PROGRESS_SITE_DIR"; fi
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

if [[ -z "$SITE" || -z "$SITE_DIR" || -z "$BACKPOCKET" ]]; then
  echo "no PROGRESS_SITE / PROGRESS_SITE_DIR / SPONSOR_BACKPOCKET_DOC in .env - see .env.example" >&2
  exit 1
fi

# The call day: two working days ahead (Thursday for a Tuesday run, Monday for a
# Thursday run), unless named. The build folder is keyed on it; the log and the
# marker on today, since one run day can answer one build and start another.
TODAY="$(date +%F)"
if [[ -n "${DAYDAG_SPONSOR_DAY:-}" ]]; then
  DAY="$DAYDAG_SPONSOR_DAY"
else
  i=0; n=0
  while (( n < 2 )); do
    i=$((i + 1))
    if (( $(date -v+${i}d +%u) <= 5 )); then n=$((n + 1)); fi
  done
  DAY="$(date -v+${i}d +%F)"
fi
LOG="$RUNS/sponsor-page-$TODAY.log"
DONE="$RUNS/sponsor-page-$TODAY.done"
BUILD="$RUNS/site-$DAY"

# Builds that asked him about big changes and wait for his answer: proposals.md
# written, no proposals.done yet, and the call not past.
waiting=()
for f in "$RUNS"/site-*/proposals.md(N); do
  d="${${f:h}:t#site-}"
  if [[ "$d" < "$TODAY" || -f "${f:h}/proposals.done" ]]; then continue; fi
  waiting+=("${f:h}")
done
CHECK=".claude/skills/progress-site/scripts/site-check.sh"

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

# Reads, the fact-check agents, and the writes the prompt allows: edits to the
# staged build only, the publish (which the skill allows only while the site is
# private to him), the backpocket through the Docs connector's `update` (never
# `batch`, which can create a doc), one Gmail draft, and one Slack message that
# the prompt restricts to his DM. Each repo script is allowed by its relative and
# its absolute path.
REPO="$PWD"
both() { local runner="$1" rel="$2"; print -rl -- "Bash($runner $rel:*)" "Bash($runner $REPO/$rel:*)"; }
allowed=(
  Read Glob Grep ToolSearch Agent
  "Bash(.venv/bin/python -m daydag.people:*)" "Bash(.venv/bin/python -m daydag.style show:*)"
  "Bash(.venv/bin/python -m daydag.cost bill:*)"
  "Bash(gh api:*)" "Bash(gh issue list:*)" "Bash(gh issue view:*)" "Bash(gh pr list:*)" "Bash(gh pr view:*)"
  "Bash(ls:*)" "Bash(date -r:*)" "Bash(diff:*)" "Bash(sips -Z:*)"
  ${(f)"$(both zsh $CHECK)"}
  mcp__claude_ai_Google_Calendar__list_events mcp__claude_ai_Google_Calendar__get_event
  mcp__claude_ai_Gmail__search_threads mcp__claude_ai_Gmail__get_thread mcp__claude_ai_Gmail__get_message
  mcp__claude_ai_Gmail__list_drafts
  mcp__claude_ai_Slack__slack_search_public_and_private mcp__claude_ai_Slack__slack_read_thread
  mcp__claude_ai_Slack__slack_read_channel mcp__claude_ai_Slack__slack_read_user_profile
  mcp__claude_ai_Atlassian__searchJiraIssuesUsingJql mcp__claude_ai_Atlassian__getJiraIssue
  mcp__claude_ai_Google_Drive__read_file_content mcp__claude_ai_Google_Drive__search_files
  mcp__claude_ai_Google_Drive__get_file_metadata
  mcp__claude_ai_Google_Sheets__get_values mcp__claude_ai_Google_Sheets__get_spreadsheet
  mcp__claude_ai_Slack__slack_search_channels
  mcp__claude_ai_Notion__notion-search mcp__claude_ai_Notion__notion-fetch
  mcp__claude_ai_Notion__notion-query-meeting-notes
  mcp__claude_ai_Claude_Docs__guide mcp__claude_ai_Claude_Docs__read
  mcp__claude-artifacts__get_artifact mcp__claude-artifacts__read_comments
  mcp__elastic__platform_core_execute_esql mcp__elastic__observability_get_services
)
if [[ "$POST" == "yes" ]]; then
  allowed+=(
    "Edit(~/.local/state/daydag/runs/site-$DAY/**)" "Write(~/.local/state/daydag/runs/site-$DAY/**)"
    mcp__claude-artifacts__publish_files
    mcp__claude_ai_Claude_Docs__update mcp__claude_ai_Gmail__create_draft mcp__claude_ai_Slack__slack_send_message
  )
  for w in "${waiting[@]}"; do
    allowed+=("Edit(~/.local/state/daydag/runs/${w:t}/**)" "Write(~/.local/state/daydag/runs/${w:t}/**)")
  done
  DELIVER_A="For each build waiting below: read proposals.md (its first line is the branch and the call), then read the DM thread recorded in its dm.txt (slack_read_thread, that channel and ts) for the principal's reply - 'go 1 3', 'go all' or 'no'. Stage the source afresh into that build's folder ('zsh $CHECK stage $SITE_DIR/index.html <folder>'), apply only the items he approved, check, publish and promote as in part B. No reply: apply nothing and say so. Offline branch: create the Gmail draft now (step 7). Post one DM (step 8, the answer form), then Write <folder>/proposals.done listing the items applied."
  DELIVER_B="Run steps 1 to 8 as the skill says. Build only in $BUILD: first run 'zsh $CHECK stage $SITE_DIR/index.html $BUILD', edit $BUILD/index.html, check it with 'zsh $CHECK check $BUILD/index.html $BUILD'. Apply the small changes only (step 4). Write every big change to $BUILD/proposals.md, numbered, each as before -> after with its source, under a first line naming the branch and the call; never apply one. Fact-check with four fresh general-purpose agents per references/fact-check.md (the fourth reviews as the Sponsor from $SITE_DIR/sponsor-persona.md), then one new agent for the fixes. New lines for the persona go to $BUILD/persona-additions.md, never into $SITE_DIR. Publish $BUILD/publish/index.html only if get_artifact says read is owner and no 'wrong' is open; after a publish run 'zsh $CHECK promote $BUILD/index.html $SITE_DIR/index.html'. Otherwise publish nothing and list the staged changes in the DM. Offline branch: with no big change, create the one Gmail draft to the Sponsor now and never send it; with big changes, the draft waits for tomorrow's run and his answer. Edit the backpocket in place. Post per step 8 to the principal's DM only - the Slack channel id is $PRINCIPAL - and nowhere else; then Write the message's channel and ts to $BUILD/dm.txt. Create no docs."
else
  DELIVER_A="DRY RUN: for each build waiting below, read its proposals.md and dm.txt and the DM thread, and print what you would apply and whether you would draft the email. Write, publish, draft and post nothing."
  DELIVER_B="DRY RUN: run steps 1 to 4 only: write nothing, publish nothing, draft nothing, post nothing. Print the trigger (which meeting, its guests, or the cadence day), the branch with each side's responseStatus, the small changes you would publish, the big changes you would ask about, numbered, and the DM you would have posted."
fi
if (( ${#waiting} )); then
  WAITING="Builds waiting for his answer: ${(j:, :)waiting}."
else
  WAITING="No build is waiting for his answer: skip part A."
fi

PROMPT="Run the progress-site skill unattended, following .claude/skills/progress-site/SKILL.md and the 'Unattended, two working days ahead' rules under its 'Two ways it runs'.
Today is $(date '+%a %d %b %Y'). Do two parts, in this order.
A. Answers. $WAITING $DELIVER_A
B. The call day is $DAY, two working days ahead. Query the calendar for that one day only, and keep events the principal declined (step 1). It triggers a build when it holds an instance of the 1:1 series, or any meeting of five guests or fewer with both the principal and the Sponsor, or when it is the 1:1 series' cadence day (its last instance + 14 days) with no instance on it. Nothing triggers, or $BUILD already holds a dm.txt: print the RESULT line for part B and stop.
The website artifact: $SITE. Its source: $SITE_DIR/index.html (read only; builds happen in the run folders). The backpocket: $BACKPOCKET.
$DELIVER_B
Never send anything to anyone but the principal's own DM: the email stays a draft. Never ask a question: what needs him goes under 'needs you'. Never share the site or the backpocket.
Headless, nobody can approve a command, so: one command per Bash call, with literal paths; no shell variables, \$(...), loops, ';', '&&' or pipes. Read files with Read, not cat.
End with exactly one line, the last of your output, starting 'RESULT: ' and then the parts joined by ' + ': part A one of 'no answers waiting' | 'answers applied for <call day>' | 'offline: email drafted for <call day>'; part B one of 'nothing on $DAY' | 'site built for $DAY, <n> big changes asked' | 'offline: email drafted for $DAY' | 'dry run'. Or 'failed: <part, step and why>'."

if [[ -n "${DAYDAG_SHOW_ALLOWED:-}" ]]; then print -rl -- "${allowed[@]}"; exit 0; fi   # debug: the allowlist this run would get
rc=0
{
  echo "== $(date '+%F %T %Z') sponsor-page for $DAY (post: $POST)"
  .venv/bin/python -m daydag.repos sync --log "$EVENTS" || echo "repos: refresh failed (exit $?)"
  # A known session id, so the stats step can find and measure this run.
  SESSION=$(uuidgen | tr '[:upper:]' '[:lower:]')
  "$CLAUDE" -p "$PROMPT" --session-id "$SESSION" --max-turns 300 --output-format text \
    --add-dir "$SITE_DIR" "$RUNS" --allowedTools "${allowed[@]}" </dev/null || rc=$?
  # Minutes, model calls, tokens and tools as a `run_stats` row; never fails the run.
  .venv/bin/python -m daydag.transcript stats --session "$SESSION" --loop progress-site \
    --log "$EVENTS" --sent-with mcp__claude_ai_Slack__slack_send_message \
    || echo "stats: not measured (exit $?)"
  echo "== $(date '+%F %T %Z') done (exit $rc)"
} >>"$LOG" 2>&1

# The day is done unless the run failed; a failure is retried at the next slot.
result="$(grep -E '^RESULT: ' "$LOG" | tail -1 || true)"
if [[ "$POST" == "yes" && -n "$result" && "$result" != "RESULT: failed"* ]]; then
  echo "$result" >"$DONE"
fi
exit $rc
