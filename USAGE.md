# Using DayDAG

## The one thing to understand

**Python cannot call an MCP connector. The agent can.** So a loop runs in two
halves with the fetch in between:

```
plan(loop)              ->  the bounded queries        [python]
                            the agent runs them        [MCP]
render(loop, payloads)  ->  the push                   [python]
```

That is why there is no `daydag run` that does everything, and why a plain
`crontab` entry cannot work — it would produce a brief with every source empty
and four "couldn't check" lines. **The thing that runs a loop is an agent
session**, not a script.

## Day to day

Open Claude Code in this repo and say what you want:

> run my morning

The `daily-loops` skill does the three steps for you: gets the plan, runs each
query over the connectors, shapes the results, renders the push. You read it in
the terminal. Nothing is sent anywhere.

That is the whole interface. `SKILL.md` maps the other phrasings ("wrap up",
"chase").

### Expenses

Each forwarded receipt becomes a draft reimbursement in Rippling Spend, with
vendor, amount, date and category filled by Rippling; you add the memo and
the report and press Submit. Say what you want:

> file my receipts for the LA trip          (or: what's not in rippling yet)

The `expenses` skill first builds the trip from your calendar (flights, the
hotel, the dinner that explains a ride), then plans the Gmail searches, runs
them, drops Uber's charge summaries and tip duplicates, places each receipt
against the trip, and prints a numbered list with a permalink per row. Only
what the trip places inside it goes with `go all`; the rest waits for a
number. Nothing is sent until you answer with a go:

> go 1            (the first time: one receipt, then check Spend > Receipts)
> go all          (the rest, once the first one has landed)

Then:

> did they land                                (Rippling's replies, with the draft links)

A statement line is never forwarded: Ramp needs the receipt. Amex, DoorDash
and the like send nothing to the work mailbox, so
a receipt that lives in another account has to reach Gmail first (a filter
that forwards it to work is the simplest route).

The forward is a connector write (`mcp__claude_ai_Gmail__forward`); Claude
Code asks for permission on it unless you allow it once in
`.claude/settings.local.json`. The `expensed` label cannot be applied from
here (the Gmail connector has no label-write scope), so the event log is the
"already filed" guard. The reasoning and what was verified about Rippling
live in `reference/rippling-expenses.md`.

## What actually works today

| Ask | Status |
|---|---|
| "run my morning" | **runs, but is rewritten before sending.** Run against real data repeatedly and the notes-gap section matches hand-checked ground truth, but the render is 23,000 to 59,000 characters against Slack's 5,000 per message, so every brief since 21 Sep was rewritten by hand (#185). |
| "wrap up" | **runs**, including the Friday planning-outcome section, which never rendered before [#95](https://github.com/unnitin/daydag/issues/95). Exercised against real payloads rather than a live Friday. |
| "prep me for X" | **works.** Names a meeting or a person, searches 7 days, and asks which one when the name matches several. |
| "prep tomorrow's calls" / `prep-ahead` | **runs**, new in [#171](https://github.com/unnitin/daydag/issues/171). Evening, with the wrap: preps the next working day's calls that match `## Prep rules` in `DayDAG/Watchlist.md`. Checked against Monday 9/28's real calendar; not yet run end to end. |
| "ingest", "chase", "what shipped" | **run**, newly wired in [#95](https://github.com/unnitin/daydag/issues/95). `chase` reads `State.md`; `ship` needs a Pulse built from the mirrors: pass `--mirrors` (and `--log`, so the cursors persist). |
| "file my receipts" | **runs**, new 2026-10-15 (`expenses` skill). Uber parsed against his real mail; the forward to Rippling's receipts inbox is unverified until the first one is seen landing, so the first run sends one and checks. |

All seven loops the skill advertises are now reachable. One — the morning — has
been checked against real data end to end; the rest have run,
which is not the same thing.

## One-time setup

```sh
uv venv && uv pip install -e ".[dev]"
cp .env.example .env        # then fill in the real ids
```

`.env` is gitignored and holds every real identifier. The repo is public;
nothing real belongs in it. `pytest tests/test_config.py -k every_reference` checks that every `${VAR}`
the repo references actually resolves against your `.env`.

You also need the connectors reachable from Claude Code — Slack, Gmail,
Calendar, Notion. The vault and `gh` are direct.

## Memory: pass `--log`, or it forgets

The differentiator — *"these meetings produced no notes"* — only works across
days if runs share an event log. Without `--log` each run starts blank, reports
nothing, and **says nothing about it**, because an empty section is omitted
rather than labelled.

```sh
--log ~/.local/state/daydag/events.db
```

Outside the vault, deliberately: the vault is plaintext on every synced device,
and iCloud corrupts a SQLite WAL touched from two machines. Anything sensitive
goes to the log, never the vault.

`render ingest --write-state` additionally files the sweep's action items to
the chase list in `DayDAG/State.md` in the vault; notes gaps are in the morning
DM only. Hand-edit it freely — it is an input,
re-read before every loop, and your edits win over derived state. The write
is atomic and a compare-and-swap: an edit you make while a run is assembling
wins and the run says it could not write, and an iCloud-evicted `State.md` is
refused rather than replaced.

## Running the halves by hand

Only needed for debugging or a backfill:

```sh
python -m daydag.run plan morning                    # queries, as JSON
echo "$PAYLOADS" | python -m daydag.run render morning --log ~/.local/state/daydag/events.db
```

`render` reads the payloads from stdin as one JSON object keyed by source. Two
encodings bite, and both fail quietly in the direction of saying *less*:

- **`vault: null`** means the weekly note does not exist. `""` means it exists
  and is empty, and renders nothing at all. Omitting the key means you could
  not reach the vault. `vault` is this week's note only; any other note the
  plan names (next week's, for the Friday wrap) goes under
  `vault_notes` keyed by path, `null` for one that does not exist.
- **`notes_attached`** on a calendar record is the notes-gap signal. Set it
  from `usp=meet_tnfm_calendar` in an attachment's `fileUrl` — not the
  attachment title, which is localized, and not "has an attachment", which
  catches series-level recordings.

`SKILL.md` carries the full shaping contract. Get it wrong and the loop
degrades rather than lying, but it degrades silently.

## The morning fits one message

`render morning` prints a DM of at most 4,500 characters (the pulse's own
"could not fetch" notices are never cut, so a long watchlist of dead mirrors
could pass it) and, on a heavy day, a
line `--- thread ---` followed by one reply holding the overnight, shipping and
gave-up rows the DM cut (#185). Post the two parts as they are - the skill says
how. What was cut, and where it lives, is one line in the event log
(`morning_fit`), also printed to stderr when stderr is a terminal. In a
scheduled run the fit prints nothing to stderr, so the summary cannot end up in
the post. (A pulse that fails to build under `--mirrors` still reports only on
stderr, with no line in the DM - a gap older than this budget.) The summary
reads:

```
morning push: 2,707 chars; cut owed 112 -> DayDAG/State.md; watch 41 -> DayDAG/State.md; ...
```

To see what a "+N more" line hides, render the same payloads unfitted in the
terminal. It writes nothing a later brief reads - no run-log row, no remembered
meetings, no State.md write, no cursors stored, no gave-up title marked as said
- so the next fitted run still names what it cut. Pass the same log, or the
remembered no-notes and gave-up rows are missing; shipping also needs
`--mirrors`, which still fetches (add `--prefetched` right after a
`daydag.repos sync` to read the mirrors as they are):

```sh
python -m daydag.run render morning --payloads payloads.json \
    --log ~/.local/state/daydag/events.db --full
```

## Prepping a meeting you name

```sh
python -m daydag.run plan  prep --for "finance x data"
echo "$PAYLOADS" | python -m daydag.run render prep --for "finance x data"
```

Match a title phrase, or a person as they appear on the invite. Searches the
next **7 days** - a bi-weekly 1:1 that last ran on Monday is not found until its
next instance comes inside the window.

**It asks rather than guessing when a name matches more than one meeting**, and
that is the normal case rather than the edge:

```
prep: "rowan" matches 4 meetings - which one?
  Wed 16 Sep 11:30  D&T Program Review
  Thu 17 Sep 13:00  Rowan / Nitin 1-1
  Thu 17 Sep 14:00  Pod Steering (AIM)
  Fri 18 Sep 10:00  CMG Label Partner's Summit
```

Narrow it with words from the title - `"rowan / nitin"` - rather than hoping it
picks right. Prep for the wrong meeting is worse than none: you read it, trust
it, and walk into the other one cold.

Naming a meeting skips the "is this worth prepping unprompted" gate, so a
standup you ask about is a standup you get prepped. Without `--for`, `prep`
takes the next meeting that passes the gate. Either way it runs when you run
it: nothing ever scheduled the 30-minute ping SPEC 3.2 describes, and the code
written for one is retired (tag `pre-retirement`).

## Prepping tomorrow's important calls

Which calls, and how, is **rows you edit** in `DayDAG/Watchlist.md`, not code:

```markdown
## Prep rules

- title: Pod Steering · deck · day before
- attendee: cfo, sponsor · past-notes · day before
- attendee: ceo · past-notes+ideas · day before
```

`title:` words must all be in the meeting title; `attendee:` is a people
directory key, matched against required, non-declined invitees (an optional
invitee is not in the call). Recipes: `deck`, `past-notes`, `ideas`, joined
with `+`. Lead: `day before` or `N days before`, in working days, so Friday
evening preps Monday. Fields split on `·` only - titles carry `|`. A row that
does not parse is one warning line in the push; no section at all means the
seed rules above are used, and the push says so.

```sh
python -m daydag.run plan prep-ahead                                 # the calendar day
python -m daydag.run plan prep-ahead --calendar cal.json --log DB    # the reads per call
python -m daydag.run render prep-ahead --log DB < payloads.json
```

Payloads: `{"calendar": [...], "prep_ahead": {"<event id>": {"notes": [...],
"deck": [...], "slack": [...], "points": [...], "ideas": [...]}}}` - each read's
`put_under` names its key. `ideas` render only for a rule that asks for them,
labelled as suggestions; a deck that would not open is one line.
## How DayDAG is doing

```sh
python -m daydag.soak report --log ~/.local/state/daydag/events.db    # --days N, --day YYYY-MM-DD
```

```
daydag, last 14 days (sat 5 dec to fri 18 dec)
morning: posted 5 of 10 working days
  tue 15 dec: 1 try, exit 1 - Claude Code is still loading your organization's settings...
  wed 16 dec: 3 tries, no log (see runs/launchd.log)
sponsor-page: finished 1 of 5 working days
  last, mon 14 dec: RESULT: no answers waiting + nothing on 2026-12-16
loops rendered: morning 5
  not run: eod (last tue 17 nov) · prep (last tue 6 oct) · ...
```

It records nothing of its own. A morning counts as posted when `soak shipped`
wrote that day's row; a scheduled job's day is read from the files its gate and
script left in `~/.local/state/daydag/runs/` (attempts, the log's exit line and
last line, the progress site's `RESULT:`); loop use is the run log's rows. A job
is counted from the first day it left a file, and today only once it has tried.

This replaced the five-day soak gate (#13), an edit counter that passed on
paper while 9 of its 10 days were rewritten by hand (#185). Its `note` and
`folded` commands retired on 2026-12-18; the rows they wrote stay in the log.

## People: what it knows about who

Two config values used to carry everything the system knew about people, and
both were unset - so `has_external` and `has_leadership` always said no, and
meetings with outside parties got no prep at all. Now there is a directory:

```sh
LOG=~/.local/state/daydag/events.db
python -m daydag.people add vp-data --log $LOG --email a@b.com --slack-id U... \
    --name "..." --title "VP Data Engineering" --dm D... --group C... --leadership
python -m daydag.people show vp-data --log $LOG
python -m daydag.people list         --log $LOG
```

It **learns from meetings that have happened**: the morning, wrap and prep loops
add the people in each seeded meeting once it is over, count how often you meet
them, and remember when. It never invents a title from a meeting. **What you
state outranks what it infers** - correct an entry and no later run un-learns
it, and a correction made after someone was already observed folds the observed
entry into the role you named.

Today `prep` reads leadership from here (unioned with `PREP_LEADERSHIP`); the
morning brief still reads the `.env` list until #119.

The Slack roster and the per-person DM/group ids that used to be `.env` keys
live here now. `.env` keeps only the principal's id, because that has to be
known before any lookup can run. Everything in the directory stays in the event
log - outside the vault, outside this public repo.

## What it will not do

- **Drafts, not sends.** Autonomous output goes to one place: the principal's
  own Slack DM. Anything addressed to anyone else is a draft that waits for an explicit
  go, per message.
- **Jira is read-only by construction** — the token carries `read:jira-work`,
  so there is no transition, comment or assignment path at all.
- **Vault writes are additive or proposed diffs.** Never a wholesale rewrite.
- **Only the morning runs on a schedule** (below). Every other run is one you
  asked for.

## The scheduled morning

The morning brief runs itself at 06:43 on weekdays: a launchd job on this Mac
starts one headless Claude Code run (`scripts/morning.sh`), which plans,
fetches over your claude.ai connectors, renders, and posts to your DM - the
message, and the thread reply when there is one. It can post only to your DM,
and records the day as shipped only when the post is byte-for-byte what
render printed. Only the morning is scheduled (your call, 2026-10-12); the
other loops stay on demand.

Since 2026-12-19 the run is fetch-and-post only. Render reads the connector
results from the run's own transcript (`--session`), so the model no longer
retypes them into a payloads file, and the run is on Sonnet
(`DAYDAG_MORNING_MODEL=opus` puts it back). Each run, and each progress-site
run, leaves a `run_stats` row - minutes, model calls, tokens, tool calls and
failures, and whether the post matched what render printed:

```sh
python -m daydag.transcript report --log ~/.local/state/daydag/events.db
```

```sh
scripts/install-morning.sh             # install or update the 06:43 weekday job
scripts/install-morning.sh --remove    # take it off
DAYDAG_POST=no scripts/morning.sh      # a dry run now: renders, posts nothing
```

Since 2026-11-21 the brief also has a shipping section: what landed on every
`Watchlist.md` repo since the last brief, three lines in the DM and the rest in
the thread, each titled by its PR and linked to the commit on GitHub. The shell
refreshes the mirrors first (`daydag.repos sync`); the render then reads them
with `--mirrors --prefetched` instead of fetching them all a second time. Each
repo's read position moves when the brief renders, so a dry run uses up that
window just as a real run does - the next real brief starts from the dry run.

launchd does not call `morning.sh` itself: a bare launchd shell cannot read
`~/Documents` or iCloud Drive. It runs a copy of `scripts/morning-gate.sh` from
`~/.local/state/daydag` every 15 minutes between 06:43 and 09:58, and the gate
opens the real run headless - in "DayDAG Morning.app", a faceless app the
installer builds beside the gate from `scripts/morning-launcher.c` - only when
the Mac is awake in that window and today's brief has not shipped. So a Mac
asleep at 06:43 gets the brief at the first slot after it wakes, never at night
(2026-10-15's ran at 23:08 under the old job; 10/16 and 10/19 never ran), and a
failing run stops after three tries. A lock older than three hours counts as a
dead run. No sudo and no scheduled wake are involved. `DAYDAG_GATE_DRY=1
scripts/morning-gate.sh` prints the decision it would make.

The app exists for one reason: macOS attributes a file access to the process it
holds responsible, and keys the grant to that process. The app runs `morning.sh`
as its child and waits, so the grant it asks for - Documents folder and iCloud
Drive, two prompts the installer triggers with a probe run while you are at the
keyboard - covers the whole morning, every morning, with no window. Until
2026-10-28 the gate opened the run in a terminal app instead, borrowing its
grant; the terminal spawned no shell while the screen was locked (10/22, 10/23
and 10/28 all ran hours late) and closing its window killed the run. If the
probe reports `denied`, allow the app under System Settings > Privacy &
Security > Files and Folders and rerun the installer; `scripts/morning.sh
--probe` runs the same checks by hand.

Each run appends to `~/.local/state/daydag/runs/morning-<date>.log`, with the
payloads it fetched beside it; the gate's and the app's own lines go to
`runs/launchd.log`. It runs on this machine, not in the cloud, because it reads
your vault and the event log, which only this machine has.

## The day-before progress site

The Data & AI progress website (`PROGRESS_SITE` in `.env`, its one-file source in
`PROGRESS_SITE_DIR`) and the private backpocket for the bi-weekly Sponsor 1:1
(`SPONSOR_BACKPOCKET_DOC`, a Claude Doc) refresh themselves two working days before
each meeting with the Sponsor, and every two weeks when there is none.
The site is one read for the Sponsor and the executives you share it with: Home (a
pyramid summary), Progress (each area's goal, what the team moved and what you did,
last two weeks, with a Gantt per area from Jira, GitHub, Slack and production), How
it fits together, the interactive Business plan, and Sources. It is the only
way the Sponsor is updated: the one-page table, the progress deck and their skills
were deprecated on 2026-12-12, and nothing reads them.

Every weekday morning a launchd job asks the calendar whether the day **two working
days ahead** (Thursday for a Tuesday run) holds a meeting with the Sponsor: the 1:1
series, **including an instance you declined** (found by its recurring id, so a
moved, retitled or widened instance still counts), or any meeting of five guests or
fewer with both of you. It also triggers on the 1:1's two-week cadence day when the
series has no instance there, so the update goes out every two weeks regardless.
Nothing: the run stops after that one read and posts nothing. Otherwise it builds the
next version of the site on a staged copy (`runs/site-<call day>/`), checks it, has
four fresh agents fact-check it (the fourth reads it as the Sponsor), and applies
the **small changes** (counts, dates, new evidence, sources) to that staged copy.
**Big changes** (a headline figure moving more than 10%, a new risk, a goal or date
changing, a lever added or dropped, anything structural) are not applied: the DM
lists them numbered and you reply in its thread `go 1 3`, `go all` or `no`. The next
morning's run reads your reply and applies what you approved to the staged copy.

**Each build has a note in the vault**, `DayDAG/Proposals/progress-site/<call
day>.md`, linked from the DM: the call, a status (`asked` while a big change waits
for you, `ready`, `blocked` when a check fails, `published`), the small changes
already in with their sources, the big changes as unticked tasks, the fact-check
counts and a log. Ticking a big change in Obsidian is a go too; a reply in the DM
thread wins over ticks. The build itself (the HTML, screenshots, rendered text)
stays in `~/.local/state/daydag/runs/site-<call day>/`; the note names it. The
runner may write the vault only in that one folder.

**The unattended run never publishes.** The artifact tools come from the interactive
client, so `claude -p` cannot see who can open the site or publish it; the runner's
allowlist holds none of them, and `tests/test_sponsor_page.py` keeps it that way.
To publish, open Claude in this repo and say **"publish the site"**: the session
takes the newest build note that is `ready` (or still `asked`), applies any answer waiting,
carries in anything you changed in the source since the build, checks the live
version and the site's comments, publishes, and promotes the build over the
source. When the meeting is not happening (you or the Sponsor declined, it was
cancelled, or it is a cadence day with no meeting), that session also writes one
**Gmail draft** to the Sponsor, so it matches what is live. It is never sent for you.
Skip the session and readers keep the last published version.

```sh
scripts/install-sponsor-page.sh             # install (after install-morning.sh) and probe
scripts/install-sponsor-page.sh --remove    # take it off
scripts/sponsor-page.sh --probe             # .env keys, site source, directory, claude
DAYDAG_POST=no scripts/sponsor-page.sh      # a dry run now for two working days out: the trigger, branch and changes, writes nothing
DAYDAG_SPONSOR_DAY=2026-12-31 scripts/sponsor-page.sh   # prep a named day's call
zsh .claude/skills/progress-site/scripts/site-check.sh check <index.html> <folder>   # the checks, by hand
```

It reuses "DayDAG Morning.app" and its grant: the gate
(`scripts/sponsor-page-gate.sh`, copied to `~/.local/state/daydag`) opens the app
with `--sponsor-page`, and `morning.sh` hands that to `scripts/sponsor-page.sh`.
Slots run every 30 minutes from 07:13 to 12:43, on weekdays; a finished run writes
`runs/sponsor-page-<run day>.done` and the rest of the day stands down, and a failed
run is retried up to three times. The gate stands down while the checked-out branch
has no `scripts/sponsor-page.sh`. The run's allowlist: read-only connectors, the
`Agent` tool for the fact-checkers, `site-check.sh`, edits inside the day's build
folder and any build waiting for your answer, edits in the vault's
`DayDAG/Proposals/progress-site/` only, the Docs connector's `update` for the backpocket,
and one Slack write that the prompt restricts to your DM. No artifact tool and no
`create_draft`: publishing and the email belong to the session. By hand
any day: `/progress-site`. Log: `runs/sponsor-page-<run day>.log`.

## What it cost today

One DM a day, in the evening: what DayDAG's Claude Code sessions used, priced at
API list prices. The scheduled runs (by job, from their `run_stats` rows), your
own sessions in the repo folder (by model), and the month so far:

```
daydag today (fri 18 dec): $47.20 at api prices
- scheduled: $0.86 - morning $0.85 (sonnet), day-cost $0.01 (haiku)
- your sessions: $46.34 - 6 sessions, opus $40.10, fable $6.24
- dec so far: $812.40
```

API prices are what the same tokens would cost on the API; a seat plan does not
bill per token, so read it as a comparison between days, models and plans, not
an invoice. `daydag.usage` reads the transcripts Claude Code keeps under
`~/.claude/projects` for the repo's folder and calls nothing. A model missing
from its price table (`usage.PRICES`) is counted and named, never guessed.

```sh
scripts/install-day-cost.sh             # install (after install-morning.sh); prints today so far
scripts/install-day-cost.sh --remove    # take it off
DAYDAG_POST=no scripts/day-cost.sh      # today's message in runs/day-cost-<day>.log, posts nothing
python -m daydag.usage day --folder ~/Documents/repos/daydag --log ~/.local/state/daydag/events.db
python -m daydag.usage day --date 2026-12-14 --folder ~/Documents/repos/daydag   # another day
```

It reuses "DayDAG Morning.app" and its grant: the gate (`scripts/day-cost-gate.sh`,
copied to `~/.local/state/daydag`) opens the app with `--day-cost` hourly from 20:07
to 23:07, every day, and stops once `runs/day-cost-<day>.done` exists. A Mac asleep
all evening skips the day; the next month line still counts it. The post is a
Haiku run allowed one tool, the Slack send, to your DM; each posted day is kept as a
`day_cost` row, since Claude Code deletes transcripts after 30 days.

## Honest status

The foundations are solid and heavily tested. The wiring is where the bugs are:
every defect found by actually running the loops was a case of a module being
carefully right while the runner collapsed it — the plan ignoring its own loop
([#94](https://github.com/unnitin/daydag/issues/94)), the overnight window
unbounded above ([#96](https://github.com/unnitin/daydag/issues/96)), a
three-state vault contract the runner could only express two of
([#97](https://github.com/unnitin/daydag/issues/97)). None were visible to
~1000 passing tests.

Treat output as a draft to check, not a report to trust, until a loop has run
against live data on days you can verify yourself.
