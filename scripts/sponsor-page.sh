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
#                                              # check and stage it, DM the big ones. Never publishes:
#                                              # `claude -p` has no artifact tools, so a session does
#   DAYDAG_POST=no scripts/sponsor-page.sh     # dry run: finds the call and lists what would change; writes nothing
#   DAYDAG_SPONSOR_DAY=2026-12-31 scripts/sponsor-page.sh
#                                              # prep for that day's call instead of two working days out
#   scripts/sponsor-page.sh --probe            # can this machine run it? (.env keys, directory, claude)
#
# Every run appends to ~/.local/state/daydag/runs/sponsor-page-<run day>.log and
# builds in ~/.local/state/daydag/runs/site-<call day>/. Each build's record - its
# status, the small changes in, the big ones waiting for his go, the fact-check -
# is a note in the vault, DayDAG/Proposals/progress-site/<call day>.md, which he
# reads and ticks in Obsidian.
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
VAULT="$(envval VAULT_ROOT)"
VAULT="${VAULT/#\~/$HOME}"
PROPOSALS="$VAULT/DayDAG/Proposals/progress-site"

if [[ "${1:-}" == "--probe" ]]; then
  for key in PROGRESS_SITE PROGRESS_SITE_DIR SPONSOR_BACKPOCKET_DOC SLACK_USER_PRINCIPAL VAULT_ROOT; do
    if [[ -n "$(envval $key)" ]]; then echo "$key: ok"; else echo "$key: missing from .env (see .env.example)"; fi
  done
  if [[ -f "$SITE_DIR/index.html" ]]; then echo "site source: ok"; else echo "site source: no index.html in PROGRESS_SITE_DIR"; fi
  if mkdir -p "$PROPOSALS" 2>/dev/null && [[ -w "$PROPOSALS" ]]; then
    echo "build notes: ok (vault DayDAG/Proposals/progress-site)"
  else
    echo "build notes: denied ($PROPOSALS)"
  fi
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

if [[ -z "$SITE" || -z "$SITE_DIR" || -z "$BACKPOCKET" || -z "$VAULT" ]]; then
  echo "no PROGRESS_SITE / PROGRESS_SITE_DIR / SPONSOR_BACKPOCKET_DOC / VAULT_ROOT in .env - see .env.example" >&2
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
NOTE="$PROPOSALS/$DAY.md"
NOTE_LINK="obsidian://open?vault=${${VAULT:t}// /%20}&file=DayDAG%2FProposals%2Fprogress-site%2F$DAY"

# Builds that asked him about big changes and wait for his answer: a note whose
# status is `asked`, for a call not past. The note names its run folder (build:).
waiting=()
for f in "$PROPOSALS"/*.md(N); do
  d="${f:t:r}"
  if [[ "$d" < "$TODAY" ]] || ! grep -q '^status: asked' "$f"; then continue; fi
  waiting+=("$f")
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
# staged build and to the build notes' vault folder only, the backpocket through the Docs connector's `update` (never
# `batch`, which can create a doc), and one Slack message that the prompt
# restricts to his DM. No tool of the claude-artifacts server: those come
# from the interactive client, not from `claude mcp`, so a headless run has none,
# and publishing belongs to a session ("publish the site"). No Gmail draft either:
# the session drafts it when it publishes, so it matches what is live.
# tests/test_sponsor_page.py fails if either comes back. Each repo script is
# allowed by its relative and its absolute path.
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
  mcp__elastic__platform_core_execute_esql mcp__elastic__observability_get_services
)
if [[ "$POST" == "yes" ]]; then
  allowed+=(
    "Edit(~/.local/state/daydag/runs/site-$DAY/**)" "Write(~/.local/state/daydag/runs/site-$DAY/**)"
    "Edit(${PROPOSALS/#$HOME/~}/**)"
    mcp__claude_ai_Claude_Docs__update mcp__claude_ai_Slack__slack_send_message
  )
  for w in "${waiting[@]}"; do
    allowed+=("Edit(~/.local/state/daydag/runs/site-${w:t:r}/**)" "Write(~/.local/state/daydag/runs/site-${w:t:r}/**)")
  done
  DELIVER_A="For each build note waiting below: read it (its build: line is the run folder, its dm: line the DM), then his answer - his reply in that DM's thread (slack_read_thread), 'go 1 3', 'go all' or 'no', and the ticks on the note's big changes; a thread reply wins over ticks. Apply only the items he approved to the run folder's index.html (it already holds the small changes; never re-stage it, and leave index.orig.html alone: it is the session's base for the diff), and check it with 'zsh $CHECK check <folder>/index.html <folder>'. No answer: apply nothing and say so. Then edit the note in place: status ready (or blocked, naming why), the items applied ticked, a Log line, updated. Publish nothing and draft nothing: the session that publishes does both. Post one DM (step 8, the answer form) with the note's link."
  DELIVER_B="Run steps 1 to 8 as the skill says. Build only in $BUILD: first run 'zsh $CHECK stage $SITE_DIR/index.html $BUILD', edit $BUILD/index.html, check it with 'zsh $CHECK check $BUILD/index.html $BUILD'. Apply the small changes only (step 4); never apply a big one. Fact-check with four fresh general-purpose agents per references/fact-check.md (the fourth reviews as the Sponsor from $SITE_DIR/sponsor-persona.md), then one new agent for the fixes. New lines for the persona go to $BUILD/persona-additions.md, never into $SITE_DIR. Skip step 2's items 1 and 2 (the artifact tools are not here) and say so in the run log. Publish nothing and promote nothing. Write the build's note at $NOTE in the skill's format (its 'build's note' rules): status asked when a big change waits, else ready, or blocked when a check fails or a 'wrong' stays open; build: $BUILD/; the small changes in, the big changes numbered as unticked tasks, the fact-check counts, a Log line. Offline branch: draft no email; the DM says the session that publishes drafts it. The DM carries the note's link, $NOTE_LINK, and ends 'to publish: open claude in daydag, say publish the site'. Edit the backpocket in place. Post per step 8 to the principal's DM only - the Slack channel id is $PRINCIPAL - and nowhere else; then add the message's permalink to the note's frontmatter as dm:. Create no docs."
else
  DELIVER_A="DRY RUN: for each build note waiting below, read it, its DM thread and its ticks, and print what you would apply. Write and post nothing."
  DELIVER_B="DRY RUN: run steps 1 to 4 only: write nothing, post nothing. Print the trigger (which meeting, its guests, or the cadence day), the branch with each side's responseStatus, the small changes you would stage, the big changes you would ask about, numbered, and the DM you would have posted."
fi
if (( ${#waiting} )); then
  WAITING="Builds waiting for his answer: ${(j:, :)waiting}."
else
  WAITING="No build is waiting for his answer: skip part A."
fi

PROMPT="Run the progress-site skill unattended, following .claude/skills/progress-site/SKILL.md and the 'Unattended, two working days ahead' rules under its 'Two ways it runs'.
Today is $(date '+%a %d %b %Y'). Do two parts, in this order.
A. Answers. $WAITING $DELIVER_A
B. The call day is $DAY, two working days ahead. Query the calendar for that one day only, and keep events the principal declined (step 1). It triggers a build when it holds an instance of the 1:1 series, or any meeting of five guests or fewer with both the principal and the Sponsor, or when it is the 1:1 series' cadence day (its last instance + 14 days) with no instance on it. Nothing triggers, or $NOTE already has a dm: line: print the RESULT line for part B and stop.
The website artifact: $SITE. Its source: $SITE_DIR/index.html (read only; builds happen in the run folders). The backpocket: $BACKPOCKET.
$DELIVER_B
Never send anything to anyone but the principal's own DM. Never publish the site. Never ask a question: what needs him goes under 'needs you'. Never share the site or the backpocket.
Headless, nobody can approve a command, so: one command per Bash call, with literal paths; no shell variables, \$(...), loops, ';', '&&' or pipes. Read files with Read, not cat.
End with exactly one line, the last of your output, starting 'RESULT: ' and then the parts joined by ' + ': part A one of 'no answers waiting' | 'answers staged for <call day>, ready to publish'; part B one of 'nothing on $DAY' | 'site staged for $DAY, <n> big changes asked' | 'dry run'. Or 'failed: <part, step and why>'."

if [[ -n "${DAYDAG_SHOW_ALLOWED:-}" ]]; then print -rl -- "${allowed[@]}"; exit 0; fi   # debug: the allowlist this run would get
if [[ "$POST" == "yes" ]]; then mkdir -p "$PROPOSALS"; fi
rc=0
{
  echo "== $(date '+%F %T %Z') sponsor-page for $DAY (post: $POST)"
  .venv/bin/python -m daydag.repos sync --log "$EVENTS" || echo "repos: refresh failed (exit $?)"
  # A known session id, so the stats step can find and measure this run.
  SESSION=$(uuidgen | tr '[:upper:]' '[:lower:]')
  "$CLAUDE" -p "$PROMPT" --session-id "$SESSION" --max-turns 300 --output-format text \
    --add-dir "$SITE_DIR" "$RUNS" "$PROPOSALS" --allowedTools "${allowed[@]}" </dev/null || rc=$?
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
