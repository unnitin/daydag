---
name: sponsor-one-pager
description: "Ready the one-page table Nitin runs his bi-weekly 1:1 with the Sponsor from, plus a private backpocket. The page: every area Data & AI supports, who leads it, what the team does, why it matters to CMG, and Nitin's role in it as one short, dated, specific example from the last two weeks, so the Sponsor never has to ask what his role is in an area a VP leads; plus a strip of the Sponsor's own open asks. The backpocket, never shared: each area's latest roadmap status (the progress deck and the team roadmaps), the source behind every line on the page, the Sponsor's feedback from past calls, and three feedback questions for the second half of the call. Refreshes two living docs in place; his edits win; facts refresh, rows and columns wait for his go. Runs unattended the day before every Sponsor 1:1 and DMs him; use it by hand for \"prep my 1:1 page with the Sponsor\", \"refresh the role page\", \"backpocket for the sponsor 1:1\", \"what did I do in each area in the last two weeks\". Do NOT use for the progress deck itself (progress-deck), the weekly highlights email (weekly-progress-reporting) or general meeting prep (daily-loops prep)."
daydag:
  # Writes two living docs and nothing else: the page, which Nitin shares
  # himself, and the backpocket, which stays his. Unattended, it edits the page
  # only while the page is private; once shared, the refresh is staged in the
  # backpocket for his go. Reads the progress deck that progress-deck keeps (the
  # weekend before) and never writes it.
  writes:
    - claude-doc:${SPONSOR_PAGE_DOC}
    - claude-doc:${SPONSOR_BACKPOCKET_DOC}
  reads: [calendar, slack, gmail, jira, github, drive, notion]
  consumes: [deck.progress]
  emits: [page.sponsor]
  schedule: "daily 07:13-12:43 every 30m; works only the day before a Sponsor 1:1"
  sensitivity: shared
---

# sponsor-one-pager - the page that answers "what is your role in it"

The Sponsor sends every Discovery ask to VP-AI, has said he does not see the data
platform, and was surprised to learn the products run on it. He described his own
role as advocate and fast sign-off, with Nitin owning the roadmap and execution. So
the bi-weekly 1:1 runs 30 minutes from one page: 15 on the table below, 15 on the
Sponsor's feedback. The page answers the role question before it is asked. The
backpocket answers the depth questions if he goes there, and is never shown.
Three things shape it. Nitin's call (2026-12-11): the role column is short, focused
on the last two weeks, and made of examples, very specific. The Sponsor wants
examples, not abstractions, and Nitin's own overlay, not a read, so the page is
talked, not sent as a status. And he prefers to hear the problems, the "Achilles
heel", which the feedback half opens with.
**Facts refresh on their own; rows, columns and wording wait for his go.**

## Where everything lives

| What | Where |
|---|---|
| The page (shared by Nitin, never by this skill) | Claude Doc at `${SPONSOR_PAGE_DOC}`. `read` the link first; the doc id for every later call is the `frame.slug` it returns |
| The backpocket (his only) | Claude Doc at `${SPONSOR_BACKPOCKET_DOC}`: talking points, feedback questions, roadmap status per area, sources, the Sponsor's feedback log, the queue, the run log |
| Roadmap numbers | the progress deck: `bash .claude/skills/consulting-slides/scripts/nextver.sh --latest "$PROGRESS_DECK"`, read with `python3 .claude/skills/slide-review/scripts/outline.py <deck>`, plus its `-pending.md`. The page and the deck never disagree on a number |
| Team roadmaps | the links in `Fact Base/Internal Links.md` (Discovery roadmap, AI platform plan, data platform timeline, the Jira board); cost from `.venv/bin/python -m daydag.cost bill` |
| The five moves | Nitin's How I Work deck: agree the plan, protect focus, staff the team, step in where needed, connect to the platform. The page's footer carries them |
| The Sponsor | `.venv/bin/python -m daydag.people show sponsor --log ~/.local/state/daydag/events.db`: email, Slack id, the 1:1 DM |
| Style | `.venv/bin/python -m daydag.style show --project "Sponsor 1:1 page"`: house rows plus this page's own. They outrank this file |

## Two ways it runs

- **Unattended, the day before.** launchd fires `scripts/sponsor-page-gate.sh` every
  morning, and the gate opens `scripts/sponsor-page.sh` in the morning's faceless app
  (USAGE.md, "The day-before Sponsor page"). The run checks tomorrow's calendar first;
  no 1:1 with the Sponsor there, it stops and posts nothing. One there: steps 1 to 6,
  under these rules:
  - **The page is edited only while it is private.** Read its sharing first
    (`get_artifact` on the page link: `read`). `owner`: edit it as step 4 says. Any
    other value, or no answer: the Sponsor can see it, so leave it untouched, write
    the refreshed tables into the backpocket under "Page refresh waiting for your go",
    and say so in the DM. A session applies them on his go.
  - It never asks a question; what needs him goes under "needs you" in the DM.
  - Nobody is there to approve a command: one command per Bash call with literal
    paths, no shell variables, `$(...)`, `;`, `&&` or pipes. The allowlist is in
    `scripts/sponsor-page.sh`; `DAYDAG_SHOW_ALLOWED=1` prints it.
- **By hand, any day.** Refresh the local repos first
  (`.venv/bin/python -m daydag.repos sync --log ~/.local/state/daydag/events.db`), then
  the same steps for the next 1:1 in 14 days or the call he names, replying in chat.
  "go" on a staged refresh applies it to the page as step 4 says.

Before the first Docs call of a run: `guide(items=["topic.index"])` on the Claude Docs
connector. Edit through `update` with `find` targets; never recreate either doc.

## The page's shape - the contract

- Title, as-of chip, a three-sentence lead (what Data & AI runs, who leads day to day,
  Nitin's job in one sentence), then `Agenda, 30 minutes: this page (15), then your feedback (15).`
- **Two tables, same four columns.** "What CMG uses" (the products and the labels'
  data) above "What it runs on" (the platforms, the bill, the team). The split is the
  point: it shows the products standing on the platforms.
- Columns: `Area · who leads` | `What the team does` | `Why it matters to CMG` | `My role, last two weeks`.
- **The Sponsor's asks of us:** a four-column strip under the tables (`Your ask` |
  `Asked` | `Owner` | `Where it stands`). New asks come from the last call and his
  messages; one that closed shows once as done, then moves to the backpocket.
- Footer: the five moves in one line, and that dates and sources are with him.
- **One page:** at most 9 rows and 5 asks, about 25 words a cell.

Cell rules:

- **Who leads:** the one person accountable day to day (house rule: one owner per
  cell). `me` where Nitin leads it himself.
- **What the team does:** what runs today, with a count (labels live, tables read).
- **Why it matters:** money, speed or risk in CMG's terms. A number carries its basis
  ("estimate") and matches the progress deck; with none, `No figure yet: <what sets it>`.
  Where the Sponsor has defined an area's purpose himself, use his words, marked
  `Your words, <date>:`.
- **My role, last two weeks:** one example, about 20 words, starting with its date:
  an act of Nitin's own in the last two weeks (or since the last 1:1, if that is
  shorter) - a decision he made or held, a person he placed, a rule he set, a
  question he forced - with the number or the name that makes it specific (`11 Dec:
  kept a longer track list out of deal pricing until ... It cut the pricing basis by
  72%`). No generic role text: the five moves live in the footer. A question the
  Sponsor asked that the act answers can say so. Never the team's work (that is the
  backpocket's). Nothing on record means
  `[to fill: nothing from me on record since <date>]`; never invented, never read off
  a meeting merely being held.
- **Plain business words:** no repo, ticket, forum or tool names; leaders by name,
  everyone else by role; counts, not adjectives; a date, not "a few weeks".
- **Never on the page:** comp, title, reporting line, his own asks of the Sponsor, a
  judgement about a person, anything personal, Slack links, internal quotes.

## 1. Find the call and the cut-off

Use progress-deck's step 1 as written: the Sponsor's email from the directory, the
calendar one day at a time, a 1:1 is exactly Nitin and the Sponsor as required
attendees, a moved instance counts at its new time, a declined or cancelled one is
skipped and said. Take the next 1:1 in 14 days, or the call he names. The cut-off for
the role column is 14 days back, or the last instance both attended if that is later.

## 2. Read what is already said, before writing a word

1. **The page as it stands.** Read it from the last run's `rev` (the backpocket's run
   log) with `sinceRev`. His retyped words and deletions win and are carried; never
   resend a block he changed. A comment on the page from the Sponsor is feedback:
   copy it verbatim into the feedback log.
2. **The last 1:1's notes.** Gmail from `gemini-notes@google.com` with the series'
   exact title in the subject, then the transcript for the Sponsor's own words: the
   summary drops his lines, and Gemini writes Nitin as "Nathan". Gemini also merges
   speakers: on a call with VP-AI it filed VP-AI's lines under the Sponsor, so check
   who said a line before it is quoted as his. Notion's meeting notes after that. None:
   say "no notes of the <date> call" in the reply, and ask what he said.
   Page comments left during the call count as notes.
3. **The Sponsor since the cut-off.** His 1:1 DM, and `from:<@ID>` with `after:` in
   Slack's filter fields, every thread followed. Asks and remarks go to the feedback
   log and the talking points; an ask of Nitin or his team goes in the asks strip.
4. **His own open asks of the Sponsor.** Search the 1:1 DM with no date bound for what
   he asked and has not had answered. Backpocket only, never the page.

## 3. Refresh the last column, and any fact that moved

- **Role column, per row:** Nitin's own messages (`from:<@principal>`) in that area's
  channels and group DMs after the cut-off, his DMs with the area's lead, and the
  notes of his meetings on it. Pick the one act with the clearest number or name;
  where two tie, the one that answers something the Sponsor asked.
  Write each as `row · event · quote · permalink`; that list is the sources section.
- **The asks strip:** each ask's owner's latest message on it; closed only when a
  source shows it delivered to the Sponsor.
- **Columns 1 to 3:** change only a fact a live source moved: a new lead, a count, the
  deck's number. Re-read the latest progress deck for every number on the page.
- **Structure waits.** A new or dropped row or column, a new order:
  queue it in the backpocket under "Queued for your go" with who asked and the quote.
- **Discrepancies are surfaced, not resolved.** Two sources disagreeing go in the
  backpocket and the reply, and the page keeps the last agreed value.
- A source you cannot reach is one line in the reply; its cells keep their values.

## 4. Write the page

Edit in place, one table per call, touching only the cells that moved and leaving
every other word as it stands. Move the as-of chip to today. Then count: rows at most
9, cells about 25 words, role examples about 20; trim the role column first. Any `[to fill]` or other
bracketed placeholder still on the page means it is not ready: say how many and where.

## 5. Write the backpocket

Sections, in this order; replace 1 to 4 each run, append to 5 to 7:

1. **Talking points** (numbered): talk the page, a minute a row, landing on the
   example; what the Sponsor asked last call and the answer; the three biggest moves
   since; Nitin's open asks of the Sponsor, marked "if time".
2. **Feedback questions** for the second 15 minutes: the opener "which row is the
   Achilles heel, and which is wrong or missing?", then three tied to rows (the row
   he asked about last call, the row whose role he reads differently, the row he
   hears least about). Never generic. End with how his answers get captured.
3. **If he asks, area by area:** where it stands, next dated milestone, risk, and the
   questions he asked before that went unanswered in the room, each with its
   progress deck page or roadmap link and the date read.
4. **Sources for the page:** every last-column event and every number, with its
   verbatim quote and permalink.
5. **The Sponsor's feedback log:** dated, verbatim, with source, newest first. Never trimmed.
6. **Queued for your go:** structural changes, with who asked; and, on an unattended
   run while the page is shared, "Page refresh waiting for your go" with the new tables.
7. **Run log:** run date, the call it was for, the page and backpocket `rev`.

## 6. Tell him

In a session, reply in chat. Unattended, one DM to Nitin (`SLACK_USER_PRINCIPAL`) and
nowhere else, in DayDAG's own register: lowercase openers, short lines, `w/`, `lmk`,
hyphens never em dashes, only the sanctioned emoji. Answer first either way:

```
page ready for your 1:1 w/ the Sponsor - <day date time>: <page link>
<n> examples refreshed, <n> placeholders left (<rows>)
(or: page is shared, so the refresh is staged in the backpocket - say go to apply)
backpocket: <link> - <n> talking points, 3 feedback questions
needs you: <placeholder to fill / queued change / discrepancy / missing notes>
```

No 1:1 tomorrow: post nothing. A step that failed: one line naming it, and "run
/sponsor-one-pager in a session to finish".

## Guardrails

- **Drafts, not sends.** The skill never shares either doc and never messages the
  Sponsor; Nitin shares the page himself. Once it is shared, an unattended run does
  not touch it (two ways it runs, above). The backpocket is never linked from the page.
- **Live sources, not the vault.** Slack, Gmail, the calendar, Jira, GitHub and the deck.
- **Quote, don't paraphrase.** Every page line has its quote and permalink in the backpocket.
- **Nothing auto-closes.** A merged PR is not a delivered row; a scheduled call is not a held one.
- **Rules his feedback teaches** go to Style.md:
  `.venv/bin/python -m daydag.style add "Sponsor 1:1 page" "<rule> · <why> · <holds> · <source>"`.
