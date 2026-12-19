#!/bin/zsh
# The scheduled morning brief (#25, the morning only - his call, 2026-10-12).
#
# One headless Claude Code run: plan, fetch over his claude.ai connectors,
# render, post to HIS DM. Not a bare cron of `daydag.run` - that cannot reach
# a connector and would post a brief with every source empty (USAGE.md).
# launchd runs it on weekday mornings through scripts/morning-gate.sh and
# "DayDAG Morning.app" (no window; see USAGE.md "The scheduled morning").
#
#   scripts/morning.sh                 # the real thing: posts to his DM
#   DAYDAG_POST=no scripts/morning.sh  # a dry run: renders, posts nothing
#   scripts/morning.sh --probe         # can this process read the repo, the
#                                      # vault, the log, and reach claude?
#                                      # answers in ~/.local/state/daydag/morning.probe
#
# Every run appends to ~/.local/state/daydag/runs/morning-<date>.log.
set -eu
cd "${0:A:h}/.."

# The same app also carries the day-before progress site (scripts/sponsor-page-gate.sh):
# it holds this app's grant too, so no second app needs granting. exec keeps it the
# app's child.
if [[ "${1:-}" == "--sponsor-page" ]]; then shift; exec /bin/zsh scripts/sponsor-page.sh "$@"; fi
# And the end-of-day cost DM (scripts/day-cost-gate.sh), under the same grant.
if [[ "${1:-}" == "--day-cost" ]]; then shift; exec /bin/zsh scripts/day-cost.sh "$@"; fi

STATE="$HOME/.local/state/daydag"
DAY=$(date +%F)
RUNS="$STATE/runs"
mkdir -p "$RUNS"
LOG="$RUNS/morning-$DAY.log"
EVENTS="$STATE/events.db"
POST="${DAYDAG_POST:-yes}"
CLAUDE="${DAYDAG_CLAUDE:-$(command -v claude || echo "$HOME/.local/bin/claude")}"
# Sonnet, not the Opus default: once render reads the results from the run's
# own transcript, the morning is a fetch-and-post job with no judgement in it
# (2026-12-19). DAYDAG_MORNING_MODEL=opus puts it back without an edit.
MODEL="${DAYDAG_MORNING_MODEL:-sonnet}"

# The probe behind install-morning.sh: the same reads a morning makes, from the
# same process, so a privacy prompt comes now and not at 06:43. Writes its
# answers to a file because an app opened by launchd has no terminal to print to.
if [[ "${1:-}" == "--probe" ]]; then
  PROBE="$STATE/morning.probe"
  {
    echo "repo: ok ($PWD)"
    VAULT=$(sed -n 's/^VAULT_ROOT=//p' .env 2>/dev/null | sed -e "s/^['\"]//" -e "s/['\"]\$//")
    if [[ -z "$VAULT" ]]; then echo "vault: failed (no VAULT_ROOT in .env)"
    elif ls "$VAULT/DayDAG" >/dev/null 2>&1; then echo "vault: ok ($VAULT)"
    else echo "vault: denied ($VAULT)"; fi
    if .venv/bin/python -m daydag.run plan morning --log "$EVENTS" >/dev/null 2>&1; then echo "plan: ok"
    else echo "plan: failed (.venv/bin/python -m daydag.run plan morning)"; fi
    if out=$("$CLAUDE" -p "reply with the single word ok" --model "$MODEL" --max-turns 1 --output-format text </dev/null 2>&1); then
      echo "claude: ok ($(printf '%s' "$out" | tr '\n' ' ' | head -c 40))"
    else
      echo "claude: failed ($(printf '%s' "$out" | tr '\n' ' ' | head -c 160))"
    fi
  } >"$PROBE" 2>&1
  exit 0
fi

# The session id is chosen here so the render can find this run's transcript,
# and the stats step after it can measure the run (daydag.transcript).
SESSION=$(uuidgen | tr '[:upper:]' '[:lower:]')
# Given in the prompt, so the run opens no file to learn where to post.
PRINCIPAL=$(sed -n 's/^SLACK_USER_PRINCIPAL=//p' .env 2>/dev/null | tr -d "'\"")

if [[ "$POST" == "yes" ]]; then
  DELIVER="Post what render printed: everything above the line '--- thread ---' verbatim as ONE Slack message to channel $PRINCIPAL (his DM), and everything below it, if any, as ONE reply in that message's thread (thread_ts from the first post's link). Never compose, trim or reorder either part, and post nothing if render printed nothing. Then, only if both posts are byte-for-byte what render printed, run: .venv/bin/python -m daydag.soak shipped --log $EVENTS"
  SEND=(mcp__claude_ai_Slack__slack_send_message)
else
  DELIVER="This is a DRY RUN: do NOT post or send anything anywhere. Print what render printed."
  SEND=()
fi

# The reads the plan asks for, and the list the run loads them from: named
# here so the model loads them in one ToolSearch instead of guessing names
# (the 2026-12-19 dry run asked for two tools that do not exist). No
# get_thread: the plan reads sent mail one message at a time.
READS=(
  mcp__claude_ai_Google_Calendar__list_events
  mcp__claude_ai_Gmail__search_threads mcp__claude_ai_Gmail__get_message
  mcp__claude_ai_Slack__slack_search_public_and_private mcp__claude_ai_Slack__slack_read_thread
  mcp__claude_ai_Slack__slack_read_channel
)
LOAD="select:${(j:,:)READS}${SEND:+,${(j:,:)SEND}}"

# Four steps and nothing else. The run used to read the whole daily-loops skill
# and State.md, then retype every result into a payloads file: 40-80 model calls
# and 125k-180k output tokens a morning (2026-12-19). Render now reads the
# results from this session's own transcript, so the agent fetches and posts.
PROMPT="Run DayDAG's morning brief unattended, in exactly these four steps. Open no file: the two commands read everything they need.
1. Run: .venv/bin/python -m daydag.run plan morning --log $EVENTS
2. Load the connector tools in one call: ToolSearch with query $LOAD. Then make every call the plan lists, exactly as each step says (Slack searches: keywords, filters, sort, sort_dir and after go in the search tool's own fields). Read every page a step allows: follow a Slack search's cursor up to the step's max_pages, and a Gmail search's nextPageToken to the end. The steps are independent, so make calls of different steps in the same turn. Do not copy, summarise or save any result: render reads them from this session's own transcript. A call that fails: leave it, never guess.
3. Run: .venv/bin/python -m daydag.run render morning --session $SESSION --log $EVENTS --mirrors --prefetched
4. $DELIVER
Never send anything to anyone but the principal's own DM. End with one line: posted, dry run, or failed and why."

# One morning at a time, and one post a day. On 2026-10-14 launchd's catch-up
# run, a dry run and a hand-run session overlapped, raced on the payloads file,
# and the hand-run one posted first: a second post would have duplicated it.
LOCK="$STATE/morning.lock"
# A morning never takes three hours. A lock that old is left over from a run
# that died without its trap, and would block every morning after it.
if [[ -d "$LOCK" ]] && [[ -n "$(find "$LOCK" -maxdepth 0 -mmin +180 2>/dev/null)" ]]; then
  echo "== $(date '+%F %T %Z') removing a stale lock from $(date -r "$LOCK" '+%F %T')" >>"$LOG"
  rmdir "$LOCK" 2>/dev/null || true
fi
if ! mkdir "$LOCK" 2>/dev/null; then
  echo "== $(date '+%F %T %Z') another morning run holds $LOCK - standing down" >>"$LOG"
  exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
if [[ "$POST" == "yes" ]] && [[ -f "$EVENTS" ]] && [[ "$(sqlite3 "$EVENTS" \
    "select count(*) from events where kind = 'soak_shipped' and payload like '%\"$DAY\"%'" \
    2>/dev/null || echo 0)" != "0" ]]; then
  echo "== $(date '+%F %T %Z') today's brief already shipped - not posting it twice" >>"$LOG"
  exit 0
fi

rc=0
{
  echo "== $(date '+%F %T %Z') morning (post: $POST)"
  # Every local copy of a watched repo first (daydag.repos): the shell runs it,
  # so the headless run needs no permission for it, and a failure never stops
  # the brief. The render's --mirrors (his call, 2026-11-21) then reads these
  # mirrors for the brief's shipping section, and --prefetched stops it
  # fetching them all again (run.MIRRORS_FRESH_FOR). It moves each repo's read position, so a
  # DAYDAG_POST=no dry run uses up that window the same way a real one does.
  .venv/bin/python -m daydag.repos sync --log "$EVENTS" || echo "repos: refresh failed (exit $?)"
  # Then DayDAG/Proposals/ (daydag.proposals): a note left loose goes to its
  # kind's folder, a note whose status says applied, superseded or expired goes
  # to Archive/proposals/. The shell runs it too, so it needs no permission and
  # never stops the brief; a dry run only says what it would move.
  if [[ "$POST" == "yes" ]]; then
    .venv/bin/python -m daydag.proposals file || echo "proposals: filing failed (exit $?)"
  else
    .venv/bin/python -m daydag.proposals file --dry-run || echo "proposals: filing failed (exit $?)"
  fi
  # stdin from /dev/null: headless, there is no terminal to wait on, and a
  # `claude -p` given a closed pipe reads it as an empty prompt and moves on.
  # No Read and no Write: nothing in the four steps opens or writes a file, and
  # the old run spent most of its time writing payloads it no longer needs.
  "$CLAUDE" -p "$PROMPT" --session-id "$SESSION" --model "$MODEL" --max-turns 40 \
    --output-format text --allowedTools \
    "Bash(.venv/bin/python -m daydag.run:*)" "Bash(.venv/bin/python -m daydag.soak:*)" \
    ToolSearch "${READS[@]}" "${SEND[@]}" </dev/null || rc=$?
  # What the run cost - minutes, model calls, tokens, tools, and whether what
  # it posted is byte-for-byte what render printed - as a `run_stats` row
  # (`python -m daydag.transcript report` lists them). Never fails the run.
  # The send tool comes from SEND, the job's one allowlist: the package names none.
  sent_with=(); for tool in "${SEND[@]}"; do sent_with+=(--sent-with "$tool"); done
  .venv/bin/python -m daydag.transcript stats --session "$SESSION" --loop morning \
    --log "$EVENTS" "${sent_with[@]}" || echo "stats: not measured (exit $?)"
  echo "== $(date '+%F %T %Z') done (exit $rc)"
} >>"$LOG" 2>&1
exit $rc
