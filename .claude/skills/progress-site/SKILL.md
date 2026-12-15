---
name: progress-site
description: "Keep the Data & AI progress website ready for the Sponsor's bi-weekly 1:1 and for the executives Nitin shares it with (VP-AI, CTO and their peers). One artifact website: Home (a pyramid executive summary), Progress (each area's goal, the team's progress and Nitin's own contribution in the last two weeks, a page per area with a Gantt of what actually moved), How it fits together (the platform diagram and the data platform drill-down), the Business plan (enterprise value, self-service, Discovery's better picks, future levers, the AI platform, assumptions, methodology, all interactive), and Sources. Plus a private backpocket for the 1:1. Cites every source and invents nothing; every build ends with an adversarial fact-check by fresh agents that did not build it. Finds the 1:1 even when he declined it, and when the call is not happening drafts the update as an email for him to send. Runs unattended two working days before any meeting with the Sponsor (and every two weeks without one): builds, checks and stages, holds big changes for his go and DMs him; only a session publishes. Use it by hand for \"publish the site\", \"refresh the progress site\", \"update the site for Will\", \"prep my 1:1 with the Sponsor\", \"what moved in each area\", \"backpocket for the sponsor 1:1\", \"fact-check the site\", \"send Will the update by email\". Do NOT use for the weekly highlights email or the Goals doc (weekly-progress-reporting), a new deck (consulting-slides) or general meeting prep (daily-loops prep)."
daydag:
  # Writes the progress website (Nitin shares it, never this skill), the
  # backpocket (his only), and one Gmail draft to the Sponsor when the 1:1 is not
  # happening. Unattended, it never publishes: a headless run has no artifact
  # tools, so it builds, checks and stages, and a session publishes.
  writes:
    - artifact:${PROGRESS_SITE}
    - local:${PROGRESS_SITE_DIR}
    - claude-doc:${SPONSOR_BACKPOCKET_DOC}
    - gmail:draft-progress-update
    # One note per build, for him to read and tick in Obsidian. A distinct id,
    # not a claim on daily-loops' `vault:DayDAG/Proposals/` folder - the registry
    # matches EXACTLY, so a sub-id is its own artifact with its own single writer.
    - vault:DayDAG/Proposals/progress-site/
  reads: [calendar, slack, gmail, jira, github, drive, notion, elastic]
  emits: [doc.progress]
  schedule: "weekdays 07:13-12:43 every 30m; builds two working days before a meeting w/ the Sponsor, or on the 1:1's two-week cadence; applies his answers to the staged build the next morning; a session publishes"
  sensitivity: shared
---

# progress-site - one website for how Data & AI is doing

The Sponsor routes every Discovery ask to VP-AI, has said he does not see the data
platform, and was surprised to learn the products run on it. The CTO and the other
executives read the same gaps. So one website carries it all, read top down: a
summary that answers "how is Data & AI doing" in one screen, a table of every area's
goal, what the team moved and what Nitin did himself, a page per area with the plan
against what happened, a picture of how the pieces fit, and the business plan that
puts a value on it. The bi-weekly Sponsor 1:1 runs from it; the private backpocket
holds what is said in the room and never shown.

**History.** Nitin's call on 2026-12-12: this skill is the only way the Sponsor is
updated. The `sponsor-one-pager` and `progress-deck` skills are deprecated, with the
Claude Doc progress document and the business plan one-pager they fed: the website
is the record, and this skill reads none of them. Each refresh starts from the live
site and the live sources. His three rules hold: **cite all sources, make nothing up, write
the summary in the pyramid principle.** Two earlier calls hold too: the contribution
column is one short, dated, specific act from the last two weeks (2026-12-11), and
the Sponsor wants actual examples, not abstractions. **Facts refresh on their own;
pages, rows, columns, charts' shape and wording wait for his go.**

## Where everything lives

| What | Where |
|---|---|
| The website (Nitin shares it, never this skill) | artifact `${PROGRESS_SITE}`: `get_artifact` gives the live version and `read` (who can see it) |
| Its source | `${PROGRESS_SITE_DIR}/index.html`, one file: all CSS, data and script inline. Build manual: `references/site.md` |
| Checks and staging | `zsh .claude/skills/progress-site/scripts/site-check.sh` (syntax, em dashes, script errors, placeholders against the render, per-page text, screenshots, a publishable copy; `sync` fixes placeholders) |
| The fact-check | `references/fact-check.md`: fresh agents, after every build, before publish |
| The Sponsor's persona (private) | `${PROGRESS_SITE_DIR}/sponsor-persona.md`: how he reviews, the questions he asks of numbers, what has landed and what he pushed back on, his strategies for CMG, each with his quote and its source. The fourth fact-checker reviews in his voice from it. Never copied into the repo, the site or any message to anyone but Nitin |
| Each build's note (his to read and tick) | `${VAULT_ROOT}/DayDAG/Proposals/progress-site/<call day>.md`: the call, the status, the small changes already in, the big changes waiting for his go, the fact-check, a log. The record of a build; the HTML, screenshots and rendered text stay in the run folder `~/.local/state/daydag/runs/site-<call day>/` |
| The backpocket (his only) | Claude Doc at `${SPONSOR_BACKPOCKET_DOC}`: talking points, feedback questions, crib per area, private sources, the Sponsor's feedback log, the queue, the run log |
| Team roadmaps | the links in `Fact Base/Internal Links.md`: Discovery roadmap, the label rollout sheet's Waves tab, the AI platform's six-month plan, the data platform timeline |
| Cost | `.venv/bin/python -m daydag.cost bill` |
| The Sponsor | `.venv/bin/python -m daydag.people show sponsor --log ~/.local/state/daydag/events.db`: email, Slack id, the 1:1 DM |
| Style | `.venv/bin/python -m daydag.style show --project "Data & AI progress"`: house rows plus this project's rules. They outrank this file |

Where each area's evidence lives. Re-read every run; never carry a number forward:

| Area | Done of total | Dates | What people say |
|---|---|---|---|
| Discovery | D epics in `CreateMusicGroup/aim-program-management` (`gh api repos/CreateMusicGroup/aim-program-management/issues/<n> --jq .sub_issues_summary`); labels live from the Waves tab; deals submitted and decided from Discovery's production traces (Elastic) | VP-AI's dated roadmap posts in `${SLACK_CH_DATA_AI_LEADS}` | `${SLACK_CH_POD_DISCOVERY}`, `${SLACK_CH_SDP_DISCOVERY_POD}`, `${SLACK_CH_CREATEOS_DISCOVERY_STAGING_FEEDBACK}` |
| Grow and breakout models | PRs in the analytics repo behind `${SLACK_CH_CREATEOS_DREAM_ANALYTICS}` | VP-AI's posts | `${SLACK_CH_CREATEOS_DREAM_ANALYTICS}` and the Grow channels in the directory |
| Data platform, including acquired labels' data | Jira TDE: the epics on the page (Performance, Revenue by source, CreateOS) and the current sprint; each acquired label's day-0 data and statements work | VP-Data's dated plan posts; a label's close date as context | `${SLACK_CH_TEAM_DATA_ENGINEERING}`, the integration channels in Internal Links |
| AI platform | A epics in `aim-program-management`; the six-month plan map | none on record today: the page says so | `${SLACK_CH_CREATEOS_AI_PLATFORM}` |
| DevOps and security | Jira CDI epics with due dates (the resilience epic and its children; the security review's remediation epic) | the epics' `duedate` | the DevOps channels in Internal Links |
| CreateOS Labs | the Vault channels in Internal Links | owners' posts | same |
| Business plan | FP&A head count and cost; the advance ledger; the Discovery back-test; the billing export (`daydag.cost bill`); the capitalization threads | Finance's own dates | the FP&A and accounting threads |

## The site's shape - the contract

Top tabs and their pages, in this order (pills under a tab use each page's heading):

1. **Home: the executive summary, pyramid.** The governing thought as the `h1`: one
   sentence that answers "how is Data & AI doing". A line naming the readers and the
   window (`Two weeks to <d Mon yyyy>`). Then 3 to 5 key lines, each a claim, each
   with 2 or 3 dated, linked bullets that prove it, in this order: what landed, what
   is at risk, what comes next (each team's own dates), cost and people. One screen.
   Every key line summarises a page below it; nothing is on Home that the pages do
   not carry.
2. **Progress.** One table: `Area · who leads` | `Goal` | `Team's progress, last two
   weeks` | `My contribution, last two weeks`, nine rows at most, then **one page per
   area with a plan**: a claim heading, a short lead, the area's Gantt, `What moved`
   as dated, linked bullets, and `Dates that moved`, `What could slip` or `Open` as
   the area needs. The table's "team's progress" cell summarises the page's "what
   moved". **Dates live only on the area pages**: no other page carries a roadmap.
3. **How it fits together.** The layer diagram (products and who leads each, the two
   platforms, DevOps and security underneath, a band for the cloud bill and people)
   and **Data platform, in detail** (Sources -> Connected dataset -> Served through ->
   Read by, each box with a one-line status).
4. **Business plan.** Enterprise value, Self-service, Discovery's better picks, Future
   levers, The AI platform, Assumptions to confirm, Methodology. Interactive: sliders
   and Low/Mid/High presets drive every number through one model. Its rules are in
   `references/site.md`, "Business plan rules"; the ones most often broken: value is
   recurring EBITDA x the multiple, cash lines take no multiple, only Databricks is
   added run cost (BigQuery is business as usual), capitalization is shown but the
   plan stays on a cash basis, future levers are hatched, marked "Not delivered yet",
   sized only as illustrations and never in the priced value, and the value of Data &
   AI is never called "the platform". From 13 Dec 2026: a lever's name says what gets
   better than today, not which team or product does it; every future lever says what
   it reads from and writes to the data platform, with the evidence; and page leads
   are two or three sentences.
5. **Sources.** Documents, GitHub, Jira, a Slack table (`Date` | `What it shows` |
   `Link`), other sources (production logs, the billing export, meeting notes named
   without links), then **discrepancies left open**, each with both sources.

Cell rules for the Progress table:

- **Work sits with the Data & AI team that executes it.** An acquisition, a close
  date or another company event is never its own row or Home bullet: it is context
  inside the line of the team doing the work (an acquired label's data work sits
  under the data platform). His call twice on 13 Dec 2026: "move this to the data
  platform", "fold this within the data platform as that is the team that executes".
- **Who leads:** the one person accountable day to day. `me` where Nitin leads it.
- **Goal:** the team's own dated plan, in business words, with its source.
- **Team's progress:** two or three dated acts with a count or a name each, linked:
  what shipped, closed, reconciled or moved, never what someone said they would do.
- **My contribution:** one example, about 20 words, starting with its date: an act of
  Nitin's own in the window (a decision he made or held, a person he placed, a rule he
  set, a question he forced), with the number or the name that makes it specific.
  Never the team's work. Nothing on record: `[to fill: nothing from me on record since
  <date>]`; never invented, never read off a meeting merely being held.
- **About 25 words a cell.**

What never goes on any page: comp, titles, reporting lines, a person's capitalization
percentage, his own asks of the Sponsor, a judgement about a person, anything
personal, and a line from a private 1:1 or DM unless the speaker has said it may be
shared. Those live in the backpocket.

## Two ways it runs

- **Unattended, two working days ahead.** launchd (`com.daydag.sponsor-page`) fires
  `scripts/sponsor-page-gate.sh` every weekday morning, and the gate opens
  `scripts/sponsor-page.sh` in the morning's faceless app (USAGE.md, "The day-before
  progress site"). Nitin's design, 13 Dec 2026: two days so he has a day to approve.
  Each run does two parts. **A, answers:** a build whose note says `status: asked`
  reads his answer (below), applies only what he approved to the staged build,
  checks it again, and sets the note to `ready`. **B, the call day two
  working days out** (Thursday for a Tuesday run): step 1 decides whether anything
  triggers and the branch; then steps 2 to 8 under these rules. Most days nothing
  triggers and the run stops after one calendar read, posting nothing.
  - **Build on a staged copy.** `site-check.sh stage` copies the source into the run
    folder; every edit goes there. Never edit `${PROGRESS_SITE_DIR}` unattended.
  - **Unattended never publishes.** The artifact tools (`get_artifact`,
    `read_comments`, `publish_files`) come from the interactive client: `claude -p`
    does not have them, so a headless run can neither see who can open the site nor
    publish it (found 12 Dec 2026; the site is shared with named readers anyway).
    The runner's allowlist carries none of them, and `tests/test_sponsor_page.py`
    fails if one is added. The run builds, checks and fact-checks in the run folder,
    applies the small changes there, and writes the build's note (below). The DM
    links the note and ends "to publish: open claude in daydag, say publish the site".
  - **Big changes wait for his go** (step 4 sorts them). The build never applies one:
    each goes in the note, numbered, as an unticked task, before -> after with its
    source, and the DM lists them too. **His answer** is a reply in the DM's thread
    (`go 1 3`, `go all` or `no`) or ticks in the note; a thread reply wins over ticks.
    The next morning's part A reads both. No answer by then: nothing big goes in, the
    note goes to `ready` with the small changes only, and the DM says so. An answer
    that comes later is read by the session that publishes.
  - **The build's note** is `DayDAG/Proposals/progress-site/<call day>.md` in the
    vault, the one place the run writes there (the runner's only vault rule). Edited
    in place, never rewritten: frontmatter and the status line change, everything
    else is added. Never in it: the persona, the backpocket, private sources.

    ```
    ---
    call: <day date time>, <series title> (meeting | offline: <who declined / cancelled>)
    status: asked | ready | blocked | published
    build: ~/.local/state/daydag/runs/site-<call day>/
    dm: <permalink of the DM>
    published: <live version, once published>
    updated: <date>
    ---
    # Progress site for the <d Mon> call with the Sponsor

    > <one line: staged, not published - say "publish the site" in a session | published <version>>

    ## Big changes - your go
    - [ ] 1. <before> -> <after> · <source>
    Tick the ones to put in, or reply in the DM thread (`go 1 3`, `go all`, `no`); the thread wins.

    ## Small changes already in the build
    - <change> · <source>

    ## Fact-check
    checked <n> · clean <n> · fixed <n> · open <n>, each open item named

    ## Log
    - <date time> <what the run or session did>
    ```

    `status`: `asked` while a big change waits for his answer; `ready` once nothing
    does, the checks pass and nothing `wrong` is open; `blocked` when a check fails or
    a `wrong` stays open (the note and the DM name it); `published` after the
    session publishes. Part B stands down when the call day's note already has `dm`.
  - **The backpocket is edited in place**: it is private by construction.
  - **The email waits for the publish.** When the call is not happening, the run
    says so in the DM; the session that publishes creates the one Gmail draft
    (step 7), so the draft always matches what is live.
  - It never asks a question; what needs him goes under "needs you" in the DM.
  - Nobody is there to approve a command: one command per Bash call with literal
    paths, no shell variables, `$(...)`, `;`, `&&` or pipes. The allowlist is in
    `scripts/sponsor-page.sh`; `DAYDAG_SHOW_ALLOWED=1` prints it.
- **By hand, any day.** Refresh the local repos first
  (`.venv/bin/python -m daydag.repos sync --log ~/.local/state/daydag/events.db`),
  then the same steps for the next 1:1 in 14 days or the call he names. Edit the
  source in place (back it up first), check, fact-check, publish, reply in chat.
- **"Publish the site", in a session.** Take the newest note in
  `DayDAG/Proposals/progress-site/` whose status is `ready` or `asked`, for a call not
  yet past; its `build:` is the run folder. `blocked`: say why and stop. Then:
  1. **His answers.** Status `asked`: read the DM thread and the note's ticks and
     apply what he approved, as part A would, and check again.
  2. **His edits win.** `diff` the source against the run folder's `index.orig.html`.
     Different: the source changed since the build (his hand, or a comment answered
     on claude.ai). Carry those changes into the build, or stop and show him both.
  3. **The site as it stands**: step 2's items 1 and 2 (`get_artifact`, the live
     version against `live-version.txt`, `read_comments`).
  4. **Publish and promote** (step 7), the email draft on the offline branch, the
     backpocket's run log, then set the note to `published` with the version and a
     log line.
  Reply in chat with the site link, what went in, and the draft link if any.

## 1. Find the call, even one he declined

1. Look up the Sponsor's email in the people directory. With none there, say so and
   stop: searching by display name fails silently.
2. Query the calendar **one day at a time** (a week overflows), with the Sponsor's
   email as `fullText`. **Declined events come back**: the attendee with `self: true`
   carries `responseStatus: declined`. Never drop an event because he declined it.
   **Cancelled instances do not come back at all.**
3. **Find the 1:1 by its series, not only its guest list.** The 1:1 is the recurring
   series (`recurringEventId`) whose usual instance has exactly Nitin and the Sponsor
   as required guests (an assistant organising it as an optional guest changes
   nothing), or a one-off with exactly those two. An instance of that series still
   counts when it is moved, retitled or widened: on 10 Dec 2026 an instance of the
   1:1 series ran as "Broader Data Platform Discussion" with three more guests and
   the 1:1's notes doc still attached. Say so in the DM when it happens.
4. **Read whether it is happening**, from each side's `responseStatus` and the
   series' cadence:

   | What the calendar shows | Branch |
   |---|---|
   | both `accepted`, `tentative` or `needsAction` | **meeting**: build the site and the backpocket for the call |
   | widened instance, both still in | **meeting**; the DM names the extra guests and the pages they touch |
   | Nitin `declined` | **offline**: build the site, then draft the email (step 7) |
   | the Sponsor `declined`, or a decline comment ("out of office") | **offline** |
   | the series' next instance is missing on the day its cadence says (last instance + 14 days) | check Gmail for a cancellation (`from:` the organiser, "Canceled" or "Updated invitation", that week). Found or not: **offline**, since the update goes out every two weeks with or without a meeting (his call, 13 Dec 2026); the DM says which. Skip it when a build for a meeting with the Sponsor finished in the last 7 days |
   | no series and no one-off with both | stop: no 1:1 |

5. **Any meeting with both of them and five guests or fewer triggers a build**, the
   same as the 1:1, with the branch from the table above (his call, 13 Dec 2026: "a
   catch up w/ Will", not only the 1:1). Larger calls with both of them go under
   "also w/ the Sponsor" in the DM with the pages they touch, and trigger nothing.
   Unattended, the day looked at is two working days ahead; one build per call day.
6. **The window** for "last two weeks" is 14 days back, or since the last 1:1 both
   attended if that is later.

## 2. Read what is already said, before writing a word

Items 1 and 2 need the artifact tools: in a session, read them here; unattended,
skip both and say so in the run log. The session that publishes reads them.

1. **The site as it stands**: `get_artifact` for the live version and `read`, and
   compare it with `${PROGRESS_SITE_DIR}/live-version.txt`, the version this source
   was last published as. A different live version means someone published from
   elsewhere: a claude.ai session answers his artifact comments too (13 Dec 2026: it
   and a Code session made the same lead change three minutes apart, and the next
   publish hit a conflict). Stop, read the threads it answered for what it changed,
   read those parts of the live page (`read_artifact` with `offset`/`limit`), bring
   them into the source, and say so. Never publish a build made on an older version.
2. **Comments on the site**: `read_comments` on the artifact. A reader's comment is
   feedback: copy it verbatim into the backpocket's feedback log, and act on his:
   - **A change** ("move", "fold", "condense", "add a lever"): check the premise
     against the source first (on 13 Dec 2026 "the value only counts CMG's own
     advances" was half true: the ledger already held the partner labels), make the
     change, run the checks, publish, then reply in the thread with what changed and
     its sources, a correction to the premise first, and resolve it.
   - **A discussion** ("pressure test this in chat", "suggest names in chat"):
     answer in chat, answer first, with numbered options and your pick; reply in the
     thread that the answer is in the conversation, and leave it open until he
     decides. Nothing changes on the page until he does.
   - **Overlapping threads**: a change that touches something another open thread
     will rename or reprice says so in both, and the two land in one publish.
3. **The last 1:1's notes.** Gmail from `gemini-notes@google.com` with the series'
   exact title in the subject, then the transcript for the Sponsor's own words (the
   summary drops his lines, and Gemini writes Nitin as "Nathan"; it also merges
   speakers, so check who said a line). Notion's meeting notes after that. None:
   say "no notes of the <date> call".
4. **The Sponsor since the last 1:1 both attended**: his 1:1 DM, and `from:<@ID>`
   with `after:` in Slack's filter fields, every thread followed. Each new question,
   pushback, approval or stated priority in his own words (here, in his email and in
   the call transcripts) is added to the persona file with its date and link, newest
   first; a line it contradicts is marked superseded, never deleted. Unattended, the
   new lines go to the run folder's `persona-additions.md` instead, and the DM says
   how many; the next session merges them.
5. **His own open asks of the Sponsor**: the 1:1 DM, no date bound. Backpocket only.

## 3. Refresh the evidence, area by area

Re-read each source in the evidence table. Write each change as
`page · element · old -> new · quote · permalink`; that list drives the edits, the
Sources page, the fact-check and the DM.

- **Counts, not adjectives:** "3 of 18 labels", never "most". Done of total for an
  epic is its closed sub-issues (GitHub) or its children in `status = Done` (Jira).
- **Jira's done category is not done.** `statusCategory = Done` also counts
  `Won't Do`: on 12 Dec a "key-exposure fix" called done had been closed as Won't Do.
  Count `status = Done`, and read the status of every ticket named as done. Totals
  over many tickets: `searchResultMode: "count"`.
- **Dates move only when a live source restates them.** Never invent one.
- **Slack dates come from the timestamp, converted:** `date -r <ts>` in Pacific time.
  On 12 Dec four dates read by eye were a day off.
- **Nothing closes on its own.** A merged PR is not the deliverable in use.
- **Discrepancies are surfaced, not resolved**: both sources on the Sources page and
  in the DM; the site keeps the last agreed value.
- **A source you cannot reach** is one line in the DM; its elements keep their values.
- **Business plan inputs** change only when their own source moves (a new FP&A
  number, the billing pace, a ledger pull). A changed input moves every output: let
  the model compute them, never retype a computed number.
- **Read a base's coverage from the source, not its name.** Before saying a lever
  adds scope (more labels, more teams), group the base by account or entity (the
  advance ledger by account) and name what it already holds: scope inside it is
  already priced, and only scope outside it is a new lever.

## 4. Sort: small changes go in, big ones wait for his go

| Small: goes in this build | Big: numbered in the build's note and the DM, in only on his go |
|---|---|
| his edits and comments, carried | a headline figure moving more than 10% (the value range, the mid case, run cost, capital freed, any Home figure) |
| counts and dates a source moved | an area or lever turning at risk, or a new risk |
| a new dated act in a progress or contribution cell | a goal or a target date changing |
| Gantt rows a source moved (data only) | a lever added, dropped, renamed, or moving into the priced value |
| a business plan input whose source moved, if no headline moves 10% | a Home key line that changes the governing thought |
| Sources rows for this build | a new or dropped page, row, column, chart, diagram or layout; anything a reader asked for that changes the shape |

In a session, list the big ones in chat with the change; unattended, they never go
in without his reply (step 8). The backpocket's queue keeps the structural ones.

## 5. Build the site

Follow `references/site.md`. Bottom up, because each level summarises the one below:

1. **Area pages**: the Gantt rows (`GD` data), then "what moved" and the risk bullets.
2. **Progress table**: only the cells that moved.
3. **Data platform, in detail**: the box statuses that moved.
4. **Business plan**: inputs whose source moved; then read the pages' words against
   the new outputs (an action title that quoted a number must still be true).
5. **Home last**: rewrite only the key lines whose support moved.
6. **Sources**: add this build's rows; keep the rest.

Move the window line on Home to today. Then run the checks:

```sh
zsh .claude/skills/progress-site/scripts/site-check.sh check <index.html> <run folder>
```

It must print `SYNTAX ok`, `EMDASH 0`, `JSERR 0`, `PLACEHOLDERS 0`, `LEADS 0` and
`FORMAT 0`. `LEADS` names any page lead over 65 words: condense it to two or three
sentences before publishing, moving detail into the page. `FORMAT` names an inline
style on a lead or `h1`, and any list or table column whose items end in a mix of
ways: give every row the same shape (Nitin's formatting calls, 13 Dec 2026, in
`references/site.md`, Look). After changing a table or list, `site-check.sh phone
<index.html> <run folder> <view id>...` shows it at 390px. A placeholder
mismatch (static text in a `data-o` element that the script renders differently) is
fixed with `site-check.sh sync <index.html> <run folder>`, then `check` again. Look at the screenshot of every
page you changed; fix any overlap or clipped label. Any `[to fill]` left means the
site is not ready: say how many and where.

## 6. Fact-check, with agents that did not build it

Follow `references/fact-check.md`: four fresh agents in parallel, each given the
built file, the per-page text and the source list, never the change list or the
builder's reasoning. Three attack the facts: internal tie-out (every figure that
appears twice agrees, every sum and conversion holds), the progress facts against
their sources, and the business plan numbers against theirs. The fourth is the
Sponsor: it reads his persona file, then Home and the business plan as he would, a
CFO's lens first, and asks his questions in his words, with `slide-review`'s question
bank behind it (Nitin's ask, 13 Dec 2026: an adversarial review in the Sponsor's
persona, as the CFO he is). Fix what they prove wrong, then have a **new** agent verify
only the fixes. Nothing `wrong` may stay open at publish: unattended, an open `wrong`
sets the build's note to `blocked` and goes under "needs you". The fourth agent's findings are
wording and structure: they never block a publish and wait for his go (step 4).

## 7. Publish, or draft the email

- **meeting** branch: publish, in a session only (unattended runs stop at a `ready`
  note), after the fact-check. `publish_files` with the staged copy from
  `site-check.sh stage`, `base_version` from `get_artifact`, `shared_live` when
  `read` is not `owner`, and a label that says what moved. Then write the new
  version to `${PROGRESS_SITE_DIR}/live-version.txt`.
- **offline** branch: publish as above, then **one Gmail draft** (`create_draft`) to
  the Sponsor's email from the directory, nobody else, `includeSignature: true`.
  First `list_drafts` and look for this window's subject; one there: leave it and say
  so. In his name, so standard English (House row in Style.md): sentences start with
  a capital, "I" capitalised, no shorthand, hyphens never em dashes.

  ```
  Subject: Data & AI progress, two weeks to <d Mon>

  Hi <first name>,

  Since we are not meeting on <day d Mon>, here is the update in writing. The full
  picture, with sources, is here: <site link>

  <the governing thought, one sentence>
  - <key line 1, with its number>
  - <key line 2>
  - <key line 3>

  One question for you: which area is the Achilles heel, and what is wrong or missing?

  Happy to walk through it live next time.

  Nitin
  ```

  Every line comes from Home as published; nothing from the backpocket, no comp or
  personnel line, none of his own asks (the DM lists those as optional to add). Only
  when the site is shared with the Sponsor does the draft carry its link; otherwise
  the DM says "share the site with the Sponsor before you send".

## 8. Write the backpocket, then tell him

Backpocket sections, in this order; replace 1 to 4 each run, append to 5 to 7:

1. **Talking points** (numbered): walk Home, then the table, a minute a row, landing
   on the contribution example; what the Sponsor asked last call and the answer; the
   three biggest moves since; his open asks of the Sponsor, marked "if time". Offline
   branch: the same points, headed "for the email or the next call".
2. **Feedback questions**: the opener "which row is the Achilles heel, and which is
   wrong or missing?", then three tied to rows.
3. **If he asks, area by area:** where it stands, next dated milestone, risk, his
   earlier unanswered questions, each with its page link and the date read.
4. **Private sources:** DMs, meeting notes and anything that cannot sit on Sources.
5. **The Sponsor's feedback log:** dated, verbatim, with source, newest first.
6. **Queued for your go:** structural changes, with who asked and the quote.
7. **Run log:** run date, the call and its branch, the site version published or
   staged, the fact-check's counts.

In a session, reply in chat. Unattended, one DM to Nitin (`SLACK_USER_PRINCIPAL`) and
nowhere else, in DayDAG's own register: lowercase openers, short lines, `w/`, `lmk`,
hyphens never em dashes, only the sanctioned emoji. Answer first:

```
site ready for your 1:1 w/ the Sponsor - <day date time>: <site link>
(or) you're not meeting the Sponsor <day date> (<who declined / cancelled>) - the email is drafted when you publish
<n> facts refreshed, <n> placeholders left (<pages>)
fact-check: <n> checked, <n> fixed, <n> open
staged, not published: <n> small changes, <n> big (below) - note: <obsidian link>
backpocket: <link> - <n> talking points, 3 feedback questions
needs you: <placeholder / queued change / discrepancy / missing notes / open fact-check item>
```

Unattended, the build's DM also lists the big changes, numbered, before -> after,
and ends `reply here: go 1 3 / go all / no (or tick them in the note) - i apply it to
the staged build tomorrow morning`, then `to publish: open claude in daydag, say
publish the site`. The note's link is `obsidian://open?vault=<vault name>&file=<path
from the vault root, without .md>`, URL-encoded. The next
morning's answer DM, in the same register:

```
staged <items> for <call> (<n> left out) - ready to publish
(no answer) nothing big went in; the build has the small changes only
to publish: open claude in daydag, say publish the site
```

Nothing triggers: post nothing. A step that failed: one line naming it, and "run
/progress-site in a session to finish".

## Guardrails

- **Drafts, not sends.** The skill never shares the site or the backpocket, never
  sends the email, and never messages the Sponsor. The backpocket is never linked
  from the site.
- **Only a session publishes.** An unattended run stages; the runner holds no artifact
  tool, by test.
- **Cite everything, invent nothing.** Every number and date has its source beside it
  or on Sources. No source: no line, or a bracketed placeholder. An illustrative size
  says so where it is shown.
- **Live sources, not the vault.** Status comes from Jira, GitHub, Slack, production,
  the calendar and the teams' plans; Obsidian records what he had time to write down.
- **Nothing auto-closes.** A merged PR is not a delivered row; a scheduled call is not
  a held one.
- **The fact-checkers never built it.** Never fork the builder for the check, never
  hand a checker the builder's conclusions, and never let the agent that fixed an item
  be the one that verifies it.
- **Rules his feedback teaches** go to Style.md:
  `.venv/bin/python -m daydag.style add "Data & AI progress" "<rule> · <why> · <holds> · <source>"`.
