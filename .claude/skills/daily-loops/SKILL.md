---
name: daily-loops
description: "Run a DayDAG loop for Nitin - morning brief, EOD wrap, Sunday week-ahead, meeting-note ingestion, open-loop chase, engineering pulse - or an on-demand command (sweep / prep / find / draft / status / ship / sprint / done / add / snooze). Use for \"run my morning\", \"what's owed to me\", \"ingest today's notes\", \"chase\", \"what shipped\", \"wrap up the day\", \"week ahead\". Do NOT use for the Friday planning + progress ritual (that's weekly-planning-and-progress) or the private VP feedback log (that's weekly-feedback-scan)."
daydag:
  writes:
    # The DayDAG/ vault folder and the event log. Everything else is read or
    # drafted into - see the ownership table in ARCHITECTURE.md. In particular
    # `vault:Fact Base/Workstreams.md` stays weekly-planning's until the
    # custody cut (#37); claiming it here is a one-writer failure, by design.
    #
    # Artifacts, not surfaces: the DM to Nitin is a destination `route()`
    # reasons about, not a thing with one owner, so it is not listed here.
    # A trailing `/` marks a folder - the registry matches ids exactly, so it
    # is the folder's id and not the id of any file inside it.
    - vault:DayDAG/README.md
    - vault:DayDAG/State.md
    - vault:DayDAG/Decisions.md
    - vault:DayDAG/Proposals/
    - vault:DayDAG/Archive/
    - local:event-log
  reads: [slack, gmail, calendar, obsidian, notion, github, jira, drive, databricks]
  consumes: [plan.week-ahead, progress.weekly]
  emits: [evidence.pulse, evidence.slack, evidence.meetings]
  # ingest: every 30 min 07:00-19:00 PT, idempotent on the gmail message id (#168)
  schedule: "weekdays 06:45, 12:15, 16:30, ingest every 30m 07:00-19:00; sun 17:30"
  sensitivity: shared
---

# DayDAG - the loop between the Fridays

You are running one DayDAG loop for Nitin (SVP Data & AI). The weekly routines own
the artifacts; you own **the day**: open loops, meetings that produced no notes, repo
and board state, and one Slack DM that carries all of it.

Everything below is instruction. The reasoning lives at the **repo root**, not beside
this file: `SPEC.md` (what each loop does), `ARCHITECTURE.md` (who owns what) and
`reference/connector-audit.md` · `reference/vault-recipes.md` ·
`reference/goals-and-progress.md`. Read the section you need; don't re-derive it.

## Before anything else

First, **refresh the local repos** (his call, 2026-11-20: every daily and weekly
recap updates them first): `.venv/bin/python -m daydag.repos sync --log
~/.local/state/daydag/events.db`. It fetches DayDAG's mirror of every `Watchlist.md`
repo, clones any new one, and fast-forwards his clean working copies under
`WORKTREE_DIRS`. It moves no pulse cursor, and a repo it cannot fetch is one line,
never a stall. The scheduled morning already ran it before Claude started
(`scripts/morning.sh`), so skip it there.

1. **Re-read state.** `${VAULT_ROOT}/DayDAG/State.md` (chase list, watch items,
   snoozes, open notes-gaps), `Decisions.md` (anything Nitin answered in place since
   the last run - a hand edit is an event and it **wins** over derived state), and
   `Watchlist.md` (repos, Jira projects, channels). His edits are the input, not
   noise to reconcile away.
2. **Say which loop you are running and for what date.** Loops read the same
   sources; the date window is what separates them.
3. **Check what is actually reachable.** In Claude Code the vault and `gh` are
   direct; Slack / Gmail / Calendar / Notion need MCP servers configured. A source
   you cannot reach is one line in the output ("couldn't check jira"), never a stall
   and never a guess.

## How to run one: plan, fetch, render

The rules below are not yours to re-derive - they are code, tested, in
`src/daydag/`. Run the loop through it rather than by hand, or you are
reimplementing the ledger and the bounds from prose every morning.

```sh
python -m daydag.run plan morning            # what to fetch, already bounded
#   ... you run those queries over MCP ...
python -m daydag.run render morning < payloads.json   # the push text
python -m daydag.run render morning --payloads payloads.json   # same, from a file
python -m daydag.run render morning --session <session id>     # from this run's own transcript - the scheduled morning
```

`--session` (or `--transcript <path>`) builds the payloads from the tool results
Claude Code already wrote into the session's transcript (`daydag.transcript`), so
nothing is copied: make the plan's calls, then render. It shapes calendar, the
Slack searches, Gmail, the weekly note and the closure reads; a step it cannot
shape, or one nothing answered, is left out and renders as "couldn't check". A
`--payloads` file given as well fills or overrides keys.

**Posting the morning (#185).** `render morning` fits the brief to one Slack
message. Render once and post what it printed: everything ABOVE the line
`--- thread ---` verbatim as the DM to the principal, and everything BELOW it,
when there is a below, as ONE reply in that DM's thread (`thread_ts` from the
link the first post returns). Never compose, trim, merge, reorder or "tidy"
either part - a "+N more ... (DayDAG/State.md)" line is the budget saying where
the rest lives, and it is the line he can open. Post nothing if render printed
nothing; if the reply fails, post one line saying so. Never post `--full`: it
is the unfitted render, for the terminal when he asks what a "+N" hides, and
it writes nothing a later brief reads - pass the same `--log` so it sees the
remembered gaps and gave-up titles too. The fit's one-line summary is recorded in the event log as
`morning_fit` and printed to stderr only in a terminal; it is never part of the
post. Log the soak day as shipped only when the posted text is byte-for-byte
what render printed.

`plan` gives you one step per source. Run each one **exactly as given** - the
query is built from `daydag.recipes`, which carries the bounds the #2 audit
measured: one calendar day (five days returned 156,681 chars and never
arrived), an id-scoped Slack query (a display name silently matches nothing),
a bounded JQL (an unbounded four-project query returned 125,231 chars).

Then write a payloads file keyed by source:

```json
{"calendar": [...], "slack": [...], "gmail": [...], "vault": "the note text"}
```

**Fields that matter, because their absence fails quietly:**

| source | must carry | what breaks without it |
|---|---|---|
| calendar | `id`, `summary`, `start`, `end`, `attendees`, `response_status`, `organizer`, `organizer_is_self`, `notes_attached`, `permalink` (`htmlLink`) | no `end` and the ledger refuses the event - no notes-gap, today or tomorrow. No `permalink` and EVERY line renders "couldn't source this one", because a claim without evidence is tagged rather than trusted |
| gmail | `id` (the message id), `subject`, the mail's own `date`, `body` (PLAIN_TEXT `plaintextBody`), `permalink` (`viewUrl`) - one `get_message` per hit, search results alone are metadata | without a date a note can never attach to its meeting. Without the body there are no next steps and no attendance evidence, and the sweep names the note "unplaced" rather than marking it seen. Without the id the sweep cannot dedupe it |
| slack | `permalink`, `who` (the sender's name, from the connector's `From: <Name> (ID: U…)`), `user` (that id), `ts`, `text` | no link and the line renders tagged "couldn't source this one". No `who` and no `user` the directory knows, and the line reads "someone" - he has to click to learn who said it (#190). No `user` and his own message - a DM he sent with a link - renders as a mention of him (#183) |
| slack_sent *(eod)* | `text`, `ts`, `permalink`, `channel`, `channel_name` (e.g. "DM with <name>, <him>"), `thread_ts` for a reply | HIS messages today, fetched as his by the query - that is what licenses `answered` (his reply in the thread an ask came from) and `sent` (a link he dropped where the person he owes it would see it). No `channel_name` and `sent` can never fire; no `thread_ts` and a thread reply cannot be matched to its ask |
| gmail_sent *(eod)* | `threadId`, `id`, `snippet`, `subject`, `to`, `date`, `permalink` (`viewUrl`) - **one record per SENT message dated today**, not per thread | no `threadId` and his reply on the ask's own thread is invisible: the thread id is the match, not the words |
| slack_sweep *(eod)* | same fields as `slack_sent`; every watched-channel step and the DM step concatenated into ONE list | channel traffic and DMs to him - `discussed`, never closing. A DM does not @-mention him, so the morning query never saw these |
| jira *(eod)* | `key`, `webUrl` (or `permalink`), and `summary` / `status.name` / `assignee.displayName` flat or under `fields`; every project's step concatenated into ONE list | no link and the ticket is dropped. Keys are the match - a ticket counts for the item that NAMES it, never on shared words |
| github *(eod)* | `kind` (the step's own: `merged` / `approved` / `changes_requested` / `issue_closed`), `url`, `number`, `title`, `repository.nameWithOwner`; all four steps in ONE list | no `kind` and the hit is dropped - a merged PR and a closed issue propose different things. Merged is evidence of movement, never closure |

**Shaping the calendar payload**, because google's shape is not the ledger's:

- `start`/`end` are `{"dateTime": ...}` - pass the inner value or the whole object, both are read.
- `response_status` is per-attendee in google. Take it from the attendee marked `self`, or a meeting he DECLINED counts as one he attended.
- `attendees` must be PEOPLE. Google lists conference rooms as attendees on
  `resource.calendar.google.com`; a room cannot take a note, and counting one
  made a solo block with a room booked look like a two-person meeting.
- **Pass each attendee as google's own `{"email": ..., "displayName": ...}`
  dict, or as a bare address.** `Ledger.seed_day` splits name from address once
  at the seam. The name matters: plenty of addresses are a bare first name -
  `leopold@`, `alex@` - so the surname exists ONLY in `displayName`, and
  without it `prep --for "leopold strauss"` cannot match while bare
  "leopold" matches a different Leopold. Do NOT fold the name into the
  address string yourself (`"Full Name <addr>"`): that was the first contract,
  and every consumer that compares addresses - external-party detection,
  leadership, note matching, the principal skip - broke at once.
- `organizer` and `organizer_is_self` decide the one-attendee case. An ATS
  interview invite lists only him - the candidate comes through a different
  calendar - so without an organizer a 45-minute interview is invisible. With
  it, his own focus blocks would read as meetings, which is what
  `organizer_is_self` prevents.
- `notes_attached` is **the** notes-gap signal, and it makes the gap knowable
  the same evening instead of the next morning. Google attaches the notes doc
  to the event, so set it `true` when any entry in google's `attachments` has
  `usp=meet_tnfm_calendar` in its `fileUrl`.
  Match that URL marker, not the attachment's title, and not merely "has an
  attachment" - both fail, in opposite directions:
  - the title is **localized**. One real event carries both `Notes by Gemini`
    and `Anotações do Gemini`; a meeting run in a pt-BR locale carries only the
    second, and matching English reports it as a gap forever.
  - a Drive **recording** is attached to the recurring SERIES and shows on
    every instance, so "Data Health Check" would otherwise claim a note on
    occurrences that never produced one. Recordings carry `usp=drive_web`.

  If you pass google's `attachments` straight through the ledger reads them
  itself, so forgetting to shape this degrades to the arrival-window fallback
  rather than to a wrong answer.

**The weekly note has three states, and `vault` encodes all three.** The note
is hand-written and the series has had a gap for weeks, so the middle one is
the one a real run actually meets:

| `vault` value | means | renders |
|---|---|---|
| key omitted | you could not reach the vault | "couldn't check the weekly note" |
| `null` | the file does not exist | "⚠ no weekly note for MMDD-MMDD" |
| `""` | it exists and is empty | nothing |
| the text | the note | triage against the week's priorities |

Do not send `""` for a file that is not there - it means "read it, it was
empty", so the brief says nothing at all and the day is silently triaged
against no plan of record. An absent note is a fact about the week; an
unreachable vault is a degrade. They must not read the same.

**The evening sweep (`plan eod`, #167).** Besides the morning's steps, the EOD
plan asks for his own side of the day and for board and repo movement, each
under its own key: `slack_sent`, `gmail_sent`, `slack_sweep`, `jira`,
`github`. Every step is bounded - one day, id-scoped Slack at most
`max_pages` pages, one JQL per project at `maxResults` 15 with five fields
(three projects at nine fields measured 81,582 chars on 2026-09-25 and
overflowed), one `gh search` per kind across every watched repo. Run them
**verbatim**. The wrap renders what they show as questions: `looks closed -
confirm` (`answered`, `sent`) and `looks moved - confirm` (`merged`,
`ticket-moved`, `reviewed`, `scheduled`, `discussed`), each line `item:
"verbatim evidence" (permalink) · proposed: <status>`, plus `board + repos
moved` for merges and ticket moves no open item names. Nothing auto-closes
and nothing here adds to `closed`, which stays his own ticks. If `plan` says
there are no watched repos, leave `github` out.

A source you could not reach: **leave the key out**. That renders one
"couldn't check X" line and the push still ships. Do not pass an empty list to
mean "unreachable" - an empty list means the query ran and found nothing, and
those are different facts.

Pass `--log` so the run remembers. Without it the ledger starts empty every
morning, and a meeting seeded today cannot be reported as a gap tomorrow -
which is the one thing this system does that nothing else does.

## The loops

| Ask | Loop | Window |
|---|---|---|
| "run my morning" | morning brief, SPEC §3.1 | since 6pm yesterday |
| "prep me for <meeting>" | meeting prep, §3.2 | that meeting's last ~4 weeks |
| evening, with the wrap / "prep tomorrow's calls" | day-before prep, §3.2 (#171) - `plan prep-ahead`, then `plan prep-ahead --calendar <json> --log <db>` for the reads | the next WORKING day (fri -> mon); notes 8 weeks back |
| "ingest" / a note landed | meeting-note ingestion, §3.3 - a repeatable sweep, see below | since the last sweep |
| "chase" / "what's owed to me" / "what's on my plate" | open-loop chaser, §3.4 - `plan chase` names one read per ask; do every one before `render` | the whole chase list, Owed by you, Decisions.md |
| "wrap up" | EOD wrap, §3.5 | today |
| "week ahead" | Sunday week-ahead, §3.6 | next 7 days |
| "what shipped" / `ship` | engineering pulse, §3.7 | since the stored cursor |

### The ingest sweep, and attendance (#168)

`ingest` is safe to run every ~30 minutes, 7am-7pm PT weekdays. It dedupes
on the Gmail message id against the event log (`note_ingested` rows, outside
the vault), so a second sweep over the same notes says "nothing new since the
last sweep". Always pass `--log` - without it nothing is remembered and every
sweep re-reports everything. A note fetched without its body is listed as
unplaced and NOT marked seen, so the next sweep that fetches it still reads it.

Nothing fires it on a schedule yet (#25 - a bare cron cannot call an MCP
connector). Until then, run it from a session: `/loop 30m` over
`plan ingest` -> fetch -> `render ingest --log ~/.local/state/daydag/events.db --write-state`,
or a scheduled cloud routine doing the same. Overlapping or repeated runs are
harmless by construction.

**Every actionable item goes to the chase list (#180).** Assigned to him, touches
an open decision in `Decisions.md`, or an ask to one of his reports: each is
recorded in the event log once per (message id, item text), and with
`--write-state` appended to `State.md`'s chase list through the append-only
writer - owner, the step's title as the ask, the full step as the verbatim quote,
note permalink, asked-on, the attendance marker, status open. Only `[Owner]` next
steps are filed; a prose sentence or a section heading never is. Never a
rewrite; his edits and strikes win. The DM lists the same steps in the same
words, and says `filed N to the State.md chase list`. "Everything else" stays in
the DM. So a missed DM is no longer a missed item. An unplaced note (no body,
not Gemini-shaped) is named once, not every sweep; the EOD's attendance roll
names it again if it is still unread.

Every note carries his attendance, read off the calendar row's RSVP
(`response_status` from the attendee marked `self`):
accepted -> attended · declined -> not attended · needsAction / tentative ->
unconfirmed, upgraded to attended when the note's prose quotes him speaking
("<name> noted that ..."), with the sentence as the reason. Lines from calls he
was not in say so: `(from DE Demo Prep - you weren't in it)`; an item assigned
to him from such a call adds `⚠ you may not have heard this one`. The EOD wrap
carries "priorities from today's calls", ranked: assigned to him > touches an
open decision in `Decisions.md` > asks to his reports > everything else, every
line with the note's permalink. Personnel/comp text is quoted like any other
line, in the DM and in `State.md` (guardrail 3, changed by #180); with
`state.WITHHOLD_PRIVATE` on, both go back to the pre-#180 minimal quoting.

Match the message format in the SPEC section exactly - the formats were tuned against
real briefs, and a redesign costs a correction round-trip. Three rules cut across all
of them:

- **The pulse is a pre-step, not a loop.** Morning brief, EOD wrap and week-ahead each
  run it first; don't run it twice in one pass, and don't schedule it separately.
- **Read, don't re-derive.** Friday's `weekly-planning` output *is* the week's plan.
  The Sunday week-ahead reports the delta since Friday; it never re-synthesises the
  week. Same for the Goals & Progress doc.
- **Repo evidence moves a loop, it never closes one.** A merged PR with a plausible
  title is not proof the thing he asked for landed. Mark it moved, show the diff or
  the ticket, let him close it.

## On-demand commands, and which of them the runner can run

The description advertises ten. **Two of them are loops the runner executes (plus
`prep-ahead`, which runs on the evening schedule); the other eight are things you do, following SPEC §3.8.** Asking `daydag.run` for one
of the eight gets a refusal naming the loops, which is correct and not a bug -
but knowing which is which before you start saves a wasted round-trip.

| Command | How |
|---|---|
| `prep <meeting or person>` | `python -m daydag.run plan prep --for "<name or title words>"`, then fetch, then `render prep --for ...`. Searches the next 7 days in his zone. When the name fits several meetings it ASKS - narrow with words from the title (`"rowan / nitin"`), never pick one for him. Without `--for`, `prep` takes the next qualifying meeting |
| `prep-ahead` | the day-before prep for the calls his `## Prep rules` (in `DayDAG/Watchlist.md`) name. Two plan stages: `plan prep-ahead` gives the next working day's calendar step; fetch it (keep `attachments` and `description`) and run `plan prep-ahead --calendar cal.json --log <db>` for one read per ingredient per matched call. Put each result under `prep_ahead.<event_id>.<put_under>`, then write up to 5 `points` (`what`, `why_now`, verbatim `quote`, `permalink`) and, only where the recipe says `ideas`, 1-3 `ideas`. A deck you cannot open goes in as `{"url", "error"}` - never summarise what you could not read. Drop notes whose quoted title is a different meeting - gmail's `subject:` matches words. Posts to his DM only. Rows, not code: to prep a new call, he adds a row |
| `ship <repo>` | `render ship --mirrors --log <db>`: syncs the watchlist's repos into `MIRROR_DIR`, builds the `Pulse`, and stores each mirror's cursor so the next run reads on. Without `--mirrors` it degrades to a line; `--mirrors` on the morning, eod or week-ahead render adds their shipping sections |
| `sweep` | you, following SPEC §3.8 - a pending-items pass across Slack/Gmail/Notion/Obsidian, triaged, every item with a permalink. **Before any line is reported open, run `chase` first**: it reads the reply under every ask State.md already carries, and a sweep that re-lists those from their ask text repeats the 2026-09-18 miss |
| `find <question>` | you - person-scoped Slack: `from:<@ID>` in the search tool's `filters`, the topic in `keywords`, oldest first as its own `sort=timestamp`, `sort_dir=asc` - never `sort:` tokens anywhere, never a bare `<@ID>` mention in `filters` (#183). Then Gmail, then read the thread. Answer with quote + link, never from memory |
| `draft <what>` | you, in the voice above. A draft, never a send |
| `status <workstream>` | you - read the Workstreams block, then the freshest evidence, report the delta |
| `sprint [project]` | you - bounded JQL against `CDI`. Read-only by construction |
| `done` / `add` / `snooze` | you, editing `DayDAG/State.md` |

**`done`, `add` and `snooze` write to the vault**, so they carry the write rules
rather than being conveniences: inside `DayDAG/` only, additive or a proposed
diff, never a wholesale rewrite. `State.md` is the file he corrects by hand and
those corrections WIN - so append his instruction, do not re-derive the list
around it. Personnel, comp and M&A are written there like anything else since #180
(guardrail 3).

## The output contract

Every loop returns the same shape, which is what lets its items land in the decision
queue and the briefs:

- **Items**, each with `text`, `evidence[]` (verbatim quote + permalink or note path),
  and whether it `requires_decision`. No link, no claim - cut it instead.
- **A one-line failure per unreachable source**, so the brief still ships.
- **Drafts, never sends**, for anything not addressed to `${SLACK_USER_PRINCIPAL}`.

Voice: lowercase openers, short sentences, `def / w/ / iirc / lmk / nw`, **hyphens not
em dashes**, warm but unpolished - for DayDAG's own messages to him. Drafts in his name
(the `draft` command, pre-drafted nudges) are standard English instead: capitalised
sentences and names, shorthand spelled out (house row in `DayDAG/Style.md`, 2026-10-19). Emoji only 🔴🟡🟢 ✓ ⭐ ⚠ - and note the plain `⚠`
U+26A0 the vault actually uses, not the emoji-presentation variant.

## Guardrails - the ones that get broken

1. **One autonomous channel: the DM to `${SLACK_USER_PRINCIPAL}`.** Everything else -
   Slack, Gmail, calendar, Jira - is a draft awaiting a per-item yes.
2. **Write only inside `DayDAG/`.** The weekly note, `Fact Base/Workstreams.md`, the
   Goals doc and the feedback log each have another sole writer. Propose a block diff
   into `DayDAG/Proposals/`, in its kind's subfolder - `weekly-notes/` for a weekly
   note, `ingest/` for edits from a notes ingest, `drafts/` for a document or prep
   drafted for someone else (`Proposals/README.md` lists them all; never a loose
   file); never edit them, and never rewrite any note wholesale. When one lands,
   or a later one replaces it, or its moment passes, set its `status:` to
   `applied`, `superseded` or `expired` with a `why:` citing the evidence, and the
   morning's `daydag.proposals file` archives it. Never on inference.
3. **Personnel, comp and M&A are treated like any other item** - quoted in the DM and
   written to `DayDAG/State.md` the same way. Changed 2026-09-25 on the principal's
   explicit decision (#180): "i think we should treat sensitive items the same" /
   "wire everything consistently for now, we can change later". They still never go
   into a channel draft or to anyone else (guardrail 1). Every record keeps its
   sensitivity mark, so this can be tightened again later with one switch,
   `state.WITHHOLD_PRIVATE`, which gates the vault and the DM together. The feedback scan's carry-forward items are
   still not fed into DayDAG at all (SPEC §10.1).
4. **Surface, don't resolve.** Conflicting dates, duplicate slots, defunct invites from
   people who left, unverified "done" claims - flag them and move on.
5. **No weekend chases.** Sunday lists what is due Mon-Wed so Monday is not a surprise;
   the nudge drafts themselves wait for the Monday chaser.

## Source patterns worth not rediscovering

- **Calendar day-by-day.** A five-day pull returned 156,681 chars and blew the output
  limit. One day per call.
- **Slack by id, not display name.** `from:<@USER_ID> in:<#CHANNEL_ID> after:…` beats
  keyword search; `from:@displayname` fails *silently*. Follow `message_ts` into the
  thread - a top-level read misses every reply.
- **Open is a verdict, not a default.** Nothing in `Chase list`, `Owed by you`,
  `promises you made` or `Decisions.md` is reported open until the conversation
  AFTER the ask and the thread UNDER it have been read this run. `python -m
  daydag.run plan chase` lists exactly those reads, keyed by permalink; pass what
  you read back as `{"closure": {"<permalink>": [messages]}}` and `render chase`
  sorts every line into open / answered-strike? / couldn't verify. The MORNING
  does the same for the rows it will show (#187): `plan morning` adds one
  `closure` step per Slack-cited "owed to you" / "owed by you" row the brief
  shows, and those lines render answered (closing quote, strike it?), as-is
  (read, still open) or "couldn't verify". Rows a thread cannot settle - most
  cite the meeting note they came from - are matched against `morning_sent` /
  `morning_mail_sent` (his own Slack and mail, for HIS rows) and
  `morning_to_him` (DMs and mentions to him, for rows owed to him), since the
  oldest shown row was asked: "looks closed, confirm?" or "discussed since:",
  each with its quote and link. Proposals, never closures. An ask you did
  not read renders as "couldn't verify", never as open - on 2026-09-18 three
  items were reported open that he had already answered in the thread, because
  the ask text was matched and the reply never read. His words: *"these are
  things you should already try before coming back to me for directions"*. The
  same rule applies to anything you surface by hand: read the reply first, then
  come back with the answer, not the question.
- **Gemini notes have a structured subject** - `Notes: "<meeting title>" <date>`, from
  `gemini-notes@google.com`, all labelled `meeting notes`. Parse the subject; it
  resolves the back-to-back-1:1 case that fuzzy body matching gets wrong.
- **Notion lags ~a week.** Check Gmail before declaring a meeting note missing, and
  keep the ledger row open rather than closing it - a late note backfills.
- **Obsidian recency needs the filesystem.** Semantic search surfaces old notes; list
  `Weekly Notes/` and sort the `MMDD-MMDD.md` filenames instead - a subfolder or a
  copy is not a weekly note. Ranges are Mon-Fri, not Sun-Sat.
- **Jira is read-only** (`read:jira-work`), live board `CDI`. Bound every JQL - an
  unbounded four-project query returned 125k chars.
- **Databricks is on-demand only** and never blocks a brief. Expired OAuth surfaces as
  an "outputSchema / no structured output" error, not an auth error.

## Where the pieces live

Three things, three homes - keep them apart. All paths below are from the repo root,
not from this directory:

| | Holds | Example |
|---|---|---|
| this `SKILL.md` | the instructions - what to do, in what order, with what guardrails | "run the pulse first, then the brief" |
| `<repo>/reference/` | durable facts a run reads: the connector audit, vault recipes, the goals snapshot | which Jira board is live |
| `<repo>/src/daydag/` | the code the checks and the state stores are made of | the one-writer registry, the ledger, the event log |

If something here starts describing *how a function works*, it belongs in a module
docstring. If it is a fact that will be stale in a month, it belongs in `reference/`.

## Ending a run

Append one line to the run log in `DayDAG/State.md`: timestamp · loop · sources
reached · sources skipped. There is no platform observability behind this, so that
line is the only way a silent failure is diagnosable afterwards.

## While the soak is running (M2-5, #13)

The morning brief is inside its five-day gate. Two extra steps, both after the
push is on screen, both against the SAME log the run used:

```sh
python -m daydag.soak shipped --log ~/.local/state/daydag/events.db
python -m daydag.soak note "<his words, verbatim>" --log ~/.local/state/daydag/events.db
```

**Log every edit he asks for, in his wording, one `note` each.** That count is
the §8 brief-fitness baseline and the thing the gate actually measures. Quote
him rather than paraphrasing - the journal matches repeats on the text, and a
tidied-up paraphrase reads as a different request and hides the repeat.

An edit he asks on a second day is the signal that matters: SPEC §8 says
*anything he asks twice gets folded into the skill*. `report` flags those with
`⚠ asked twice`. When one has actually been folded in, record it, or the gate
can never close:

```sh
python -m daydag.soak folded "<the edit>" --log ~/.local/state/daydag/events.db
python -m daydag.soak report  --log ~/.local/state/daydag/events.db
```

Do not "fix it quickly" in the renderer and skip the `note`. An unlogged edit is
a day of the gate spent for nothing, and the churn it represents is exactly what
the five days exist to surface while it is still cheap.
