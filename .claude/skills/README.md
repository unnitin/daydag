# Skills — the four weekly routines, plus DayDAG

All planning work is orchestrated from this repo. Four skills were copied **verbatim** from Cowork on 2026-09-05; `daily-loops` is this repo's own.

| Skill | Role | Came from |
|---|---|---|
| `daily-loops` | the day between the Fridays: briefs, ingestion, chase, pulse, on-demand commands | this repo (#4) |
| `weekly-planning-and-progress` | orchestrator (order + cross-cutting guardrails only) | `~/Documents/Claude/Scheduled/weekly-planning-and-progress/` |
| `weekly-planning` | forward-looking: week-ahead plan + per-meeting talking points + Workstreams write-back | Cowork skills-plugin (live) |
| `weekly-progress-reporting` | backward-looking: Goals & Progress doc + highlights email | Cowork skills-plugin (live) |
| `weekly-feedback-scan` | private weekly VP feedback log for VP-AI & VP-Data → Drive | Cowork skills-plugin (live) |
| `consulting-slides` | BCG-style decks and slides as `.pptx`: storyline, anatomy, charts, pattern library, a pptxgenjs helper library, the sticky feedback loop, and the style rules it writes through to `DayDAG/Style.md`; not orchestrated by DayDAG | this repo, 2026-10-10 |
| `slide-review` | runs on every `consulting-slides` build, in a fresh agent, before the deck is handed over (and by hand on any deck); adversarial content review of a deck or slide: titles-only read against Minto's pyramid, one idea per slide proved by its exhibit, the visual build across slides, a sceptic's attack on the numbers; findings by page with a fix each, never edits; `scripts/outline.py` reads a `.pptx` as titles, bodies, figures and sources | this repo, 2026-10-25 |
| `progress-deck` | the Sponsor progress deck, ready the weekend before every Sponsor 1:1: hunts the calendar by attendee, refreshes numbers, dates and status from live sources into the next `-vNN` through `consulting-slides` and `slide-review`, builds a pre-read copy that is never sent, DMs what changed plus talking points; structural changes wait in the deck's pending file; scheduled on weekends through the morning's headless app | this repo, 2026-11-17 |
| `sponsor-one-pager` | the one-page table the bi-weekly Sponsor 1:1 runs from: every area Data & AI supports, who leads it, why it matters, Nitin's role in it as one dated example from the last two weeks, and the Sponsor's open asks; plus a private backpocket (talking points, feedback questions, roadmap status per area from the progress deck, sources, the Sponsor's feedback log). Two living Claude Docs refreshed in place; his edits win; structure waits for his go; runs unattended the day before each Sponsor 1:1 through the morning's headless app (page edited only while private, else staged for his go) | this repo, 2026-12-11 |
| `cost-check` | the cloud bill and the cost-saving levers, on demand: run rate by service against a base week, each lever's before and after on its own pipeline or warehouse, what drove a spike, what moved in Slack; billing tables first (`daydag.cost` over Databricks `system.billing` and the GCP billing export), Slack second; read only, the lever register is its owner's | this repo, 2026-11-11 |
| `expenses` | receipts out of Gmail and into Rippling Spend's receipts inbox, after his go per batch; Amex reconciliation; `sensitivity: private`, nothing in the vault | this repo, 2026-10-15 |

## Every skill here carries a `daydag:` manifest

Frontmatter block: `writes` / `reads` / `consumes` / `emits` / `schedule` / `sensitivity`. The Skill loader ignores it; `daydag.manifests` reads it and checks the set: it refuses to load two writers for one artifact, and its `Registry.route` refuses a `sensitivity: private` skill any surface with an audience above one. Run `python -m daydag.manifests` to see the ownership table and schedule as declared; `scripts/preflight.sh` runs the same check on every push. Preflight and the test suite are where the check happens - nothing loads the manifests when a loop runs.

Three consequences worth knowing before you edit one:

- **`weekly-feedback-scan` is `sensitivity: private`** and stays that way. SPEC §10.1 is the strictest rule in the repo and this key is what makes it mechanical. A guardrail test asserts it.
- **`Fact Base/Workstreams.md` is `weekly-planning`'s** until the custody cut (#37). Adding it to another skill's `writes:` fails `python -m daydag.manifests` and the test suite, on purpose.
- **The block is validated strictly.** An unknown key or an unknown `sensitivity` fails to load, because both of those failures are otherwise silent: `write:` for `writes:` leaves an artifact unowned, and `privat` reads as "not private".

Two limits worth knowing rather than rediscovering:

- **`writes:` holds artifact ids, `route()` takes surfaces.** Different namespaces. `weekly-feedback-scan` writes the artifact `drive:${GDRIVE_FEEDBACK_LOG_FOLDER}/` onto the surface `drive:private`; nothing derives one from the other yet, so passing an artifact id to `route()` gets a refusal that looks like a guardrail firing and is really a category error. `slack:dm-nitin` is a surface only - it is the one place every skill may land output, so no skill declares it as an artifact.
- **Ids are matched exactly.** A trailing `/` records that a skill owns a folder; it is a different id from every file inside it, so it does not collide with a sibling skill declaring one of those files. Nothing checks a write as it happens, so an id records custody and no more. Prefix matching is a change to `daydag.manifests`, not to a manifest.

### Skill vs reference file vs code

The question #4 raised, now answerable because all three exist. `SKILL.md` holds **instructions to an agent** — what to do, in what order, under which guardrails. `reference/` holds **durable facts a run consults** (the connector audit, vault recipes, the goals snapshot). `src/daydag/` holds **mechanism**. Tie-breakers: prose describing how a function works belongs in a module docstring; a fact that will be stale in a month belongs in `reference/`. See ARCHITECTURE's Extensibility section.

### One deliberate edit to the verbatim copies

`weekly-planning-and-progress` shipped frontmatter that is **not valid YAML** — an unquoted `description:` whose value contains `": "`, which parses as a nested mapping and raises. Its description is now quoted. Same treatment, pre-emptively, for `weekly-feedback-scan`. Bodies are untouched; worth fixing at the Cowork source too.

## Which copy is live — resolved 2026-09-05

Two versions of each content skill existed. The first import took the wrong one.

| | `~/Downloads` copy | Cowork skills-plugin copy |
|---|---|---|
| date | 2026-05-31 | **2026-06-28** |
| `Priorities` / `🔴` / `(mine)` | 0 / 0 / 0 | 10 / 10 / 8 |
| `Section A` | 6 (as its output spec) | 4 (only as history: *"replaced an older Section A–D layout"*) |
| audience | Former-Sponsor ×8 | Sponsor, with an explicit *"Former-Sponsor has departed; never hard-code Former-Sponsor"* note |

The real weekly note (`0817-0821.md`) uses `# Priorities` with 🔴🟡🟢 and `*(mine)*`. **The Cowork copy is what populates Obsidian**; the Downloads copy is its pre-0622 ancestor. Both repo skills now come from:

```
~/Library/Application Support/Claude/local-agent-mode-sessions/skills-plugin/
  246f9f7d-…/339338ef-…/skills/          ← 339338ef… matches ownerAccountId in cowork-enabled-cli-ops.json
```

The Downloads copies are stale and should not be re-imported.

`weekly-feedback-scan` was imported later, on 2026-09-05: it was **not present** when that directory was first listed (13 skills, no feedback one) and appeared after a sync. If a routine seems missing from this mirror, re-list before concluding it doesn't exist.

**It carries the strictest handling rule of anything here** — *"send nothing to anyone… VP-AI and VP-Data must never receive anything from this workflow"* — and its content is personnel data about named reports. See SPEC §10.1 before wiring it into any loop; in particular its carry-forward items must not be written into the vault's `DayDAG/State.md`.

### Bug fixed on import

The live `weekly-planning/SKILL.md` was **456 lines containing its own body twice**, with a second YAML frontmatter block spliced mid-line into `- ${SLACK_CH_PROJECT_DREAM} — project-dream---`. Deduplicated to 227 lines here. Worth fixing at the Cowork source too — as shipped it doubles the skill's token cost on every run and embeds a stray frontmatter block mid-document. `weekly-progress-reporting` is unaffected.

**Copied, not moved.** Originals are still in place — the Cowork routine may still be scheduled server-side (the local folder looks like a mirror, last touched Jun 28), and two sibling routines are tagged `[DISABLED — superseded by …]` where the named supersessor has no local folder at all. Deleting the source before confirming what actually runs on Friday would be a guess. Retire the Cowork schedule deliberately once this copy is working.

They are unedited so the diff stays reviewable. Everything below is what needs changing, and nothing has been changed yet.

## Porting deltas — Cowork mechanics that don't exist here

| Reference | Where | Replacement in Claude Code |
|---|---|---|
| `/mnt/user-data/outputs/` | `weekly-planning:19` | vault path directly, or a repo `outputs/` dir |
| `present_files` | `weekly-planning:19`, orchestrator `:26` | terminal output / write to vault |
| `obsidian-search:search_notes`, `get_note_content` | `weekly-progress-reporting:27`, orchestrator `:13,:18` | filesystem read — CLAUDE.md §3 designates direct vault access as the Claude Code path |
| Slack / Gmail / Calendar / Notion as ambient connectors | throughout | present as MCP in this session; **Atlassian is not authorized** (#1) |

## Guardrail conflict to resolve deliberately

Orchestrator `:13–14` says use pinned read MCPs, never reconstruct vault content via shell/filesystem, and treat the vault as READ-ONLY absent dedicated write tools. `CLAUDE.md` §3 says the opposite for this environment: *"Obsidian vault (direct filesystem access in Claude Code — no MCP needed)."*

Both are right for their own runtime. The rule is environment-scoped, not a vault-wide policy — so the ported orchestrator needs the guardrail rewritten conditionally rather than deleted. This is the same question as #24.

## Staleness — mostly resolved by taking the live copy

Both "bugs" recorded here initially (the Former-Sponsor audience, and the Section A/B/C output format) were artifacts of the wrong copy. The live skills handle both correctly: the progress skill opens with *"Former-Sponsor has departed CMG; Sponsor is the interim sponsor… never hard-code 'Former-Sponsor'"*, and the planning skill documents the Section A–D → Priorities migration and instructs matching the latest note.

What remains:

1. **`(x-team)` doesn't exist in the vault.** Both live skills describe tags as `(mine)/(tracking)/(x-team)`, but no note uses `(x-team)` — cross-team work is a `**Cross-teaming (…)**` sub-header under 🟢. Minor, but it is the one place the live skill still describes something the vault doesn't do. See `reference/vault-recipes.md`.
2. **The orchestrator was not refreshed** — it still comes from `~/Documents/Claude/Scheduled/` (Jun 28) and may itself have a newer Cowork version that isn't mirrored locally.
3. `dt-leadership-monitor` (not moved) should be **disabled**, not fixed — the D&T leadership call is cancelled, it left with Former-Sponsor. Nothing to port.
