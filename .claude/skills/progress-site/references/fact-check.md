# The adversarial fact-check

Read by `progress-site` at step 6, after every build and before any publish. Nitin's
ask (2026-12-12): "fact checking adversarial pass to check figures and ensure all
facts tie out across the full document after the build is complete, do it with agents
that havent built the website."

## Who checks

- **Fresh agents only.** `Agent` with `subagent_type: "general-purpose"` (never
  `fork`, which inherits the builder's context and its blind spots). Four run in
  parallel, one message, each with a narrow brief below.
- **They get files, not conclusions**: the built `index.html`, the per-page text from
  `site-check.sh` (`<run folder>/views/`), the Sources page's links, and the repo's
  CLAUDE.md section 4 on how to read Slack, Jira and GitHub. Never the change list,
  the diff, or the builder's reasoning: a checker told what changed checks only that.
- **Read only.** A checker never edits the site.
- Unattended, the run's allowlist carries `Agent`; the checkers inherit its read-only
  tools.

## The four briefs

Briefs 1 to 3 start with the same frame, then their own scope (brief 4 has its own):

> You did not build this website and you are not on its side. Assume every page holds
> at least one figure that is wrong, inconsistent or unsupported, and find it. Check
> each figure; do not sample. Report what you checked and found clean as well as what
> failed, so a clean result can be told from an unread one. Return a list of findings:
> `page · element (quote the words) · claim · problem · evidence (permalink, file:line
> or the arithmetic) · verdict: wrong | inconsistent | unsupported | clean`.

1. **Tie-out across the whole site.** Every figure that appears in more than one place
   agrees: Home against the Progress table against the area pages; the Enterprise
   value page against Self-service, Discovery, Future levers, Methodology and
   Assumptions; exhibit titles against their exhibits; footnotes against the text that
   cites them. Arithmetic holds: sums, low-high ranges, done-of-total, percentages,
   conversions (x margin x multiple), the waterfall's steps adding to its totals.
   Counted words match ("Ten assumptions" is ten items; "five future levers" is five
   rows). Each `data-o` placeholder in the HTML equals the rendered value at default
   settings. The same event carries the same date everywhere.
2. **Progress facts against their sources.** Every dated claim and count on Home,
   Progress, the area pages and How it fits together, against the source it cites:
   GitHub `sub_issues_summary`, Jira `status = Done` (never `statusCategory`), the
   Slack permalink (date from the `p<ts>`, converted to Pacific), production traces,
   the rollout sheet. Each Gantt row's dates and "where it stands" against its source
   field. Any figure with no source on the page or on Sources is `unsupported`.
3. **Business plan numbers against theirs.** Every input against its source (FP&A head
   count and cost, the advance ledger, the Discovery back-test, `daydag.cost bill` for
   the run cost, the capitalization threads); `calc()` against the formulas the
   Methodology page states; the Low/Mid/High presets against the ranges quoted in the
   text. And the plan's own rules: cash lines take no multiple; only Databricks is
   added run cost; future levers are hatched, marked "Not delivered yet", called
   illustrative and kept out of the priced value; no person's capitalization
   percentage, comp or title anywhere. Each base's coverage against its source (group
   the advance ledger by account): a lever that adds scope the base already holds is
   `wrong`. Each people-saving share has a source or a named owner, or it is
   `unsupported`.
4. **The Sponsor, in his persona.** He is CMG's CFO and the site's first reader. The
   agent gets the built file, the per-page text, his persona file
   (`${PROGRESS_SITE_DIR}/sponsor-persona.md`) and `slide-review`'s
   `references/attack.md`, and its own frame:

   > You are the Sponsor, CMG's CFO, reading this site the evening before your 1:1
   > with Nitin. Read your persona file first: it is what you have asked, approved and
   > pushed back on, in your own words, and what you are trying to do for CMG. Then
   > read Home and every business plan page as you would: sceptical, short of time,
   > a CFO's lens first (attack.md §12, "A CFO's standing questions"), then the
   > questions your persona shows you ask. For each page write the questions you
   > would ask, in your own voice, and check whether the page answers each. Name
   > the one thing you would open the call with: the Achilles heel. Return
   > `page · element (quote) · your question, in your words · does the page answer
   > it · what would answer it (a rewrite, a number, a source, an owner) · the
   > persona line or CFO check behind the question · verdict: weak | clean`, then
   > the Achilles heel in one sentence.

   It asks at least what Nitin asked on 13 Dec 2026: what each value figure is the
   value of (Data & AI, not "the platform"); what each lever makes better than today,
   read from its name alone; what each time share covers, task by task, and whether
   whole roles leave; what each base includes; what else the same data could do;
   whether a future lever runs on the same foundations, with evidence; whether each
   item sits with the team that executes it; whether a lead can lose a sentence (every
   lead is condensed on every build, and `site-check.sh` fails one over 65 words);
   whether every row of a table or list has one shape: the same columns, alignment,
   ending and wording pattern (his "keep formatting consistent throughout the
   table"), and whether a look changed on one page is the same on every other.
   A question with no persona line or CFO check behind it is dropped: the agent
   plays him, it does not invent him. `weak` never blocks a publish: in a session the
   builder lists them in chat with the Achilles heel first; unattended they go to the
   backpocket's talking points ("he will ask") and its queue, since wording and
   structure wait for Nitin's go. No persona file: the brief runs on the CFO lens
   alone and says so.

## Traps the checkers have caught

Hand these to every brief, and check them while building. Each one shipped once.

- **Jira counts.** `statusCategory = Done` includes Won't Do. Done means `Done` or
  `Closed`; Won't Do stays in the total and out of the done count.
- **Built is not published.** A ticket closed "in dev" is not "published in gold";
  look for the production refresh before saying so.
- **Closed is not delivered.** An epic closed as a duplicate or folded into another
  delivered nothing by closing: follow where its specs went and which are still open.
- **Re-read on the day.** A deliverable "not run yet" at 05:00 can be Done by 09:00.
  Read the ticket's status and resolved time the day the site is built.
- **The name on a link is its author.** "VP-Data, 10 Dec" must open a message VP-Data
  wrote; a plan restated in someone else's email takes that person's name.
- **A figure belongs to the model or period its source names.** Horizon 1's error is
  not V12's; ten months of advances are not "a year"; a share first reported can be
  restated later (look for the restatement before quoting it).
- **Pacific dates, posting dates.** A Slack post or GitHub issue is dated by when it
  was posted, in Pacific time (GitHub's `created_at` is UTC). The Sources table is in
  date order.
- **One basis per comparison.** List price against list, net against net, a week's
  pace against a week's pace: never a December pace as a share of November's invoice.
  A net figure names the discount or credit that makes it net.
- **Counts in words.** "Five levers", "three dates at risk", "six areas" must match the
  items the page shows, after every edit that adds or removes one.
- **Planned is not moved.** "Moved to mid-January" needs a source that says it moved;
  a plan with a condition ("slips if...") is reported as a plan with its condition.
- **My contribution is mine.** The linked message must show the principal doing the thing, not
  someone else doing something near it.
- **Verbs at the source's strength.** "Mentioned wanting" is not "asked"; an open
  epic "is adding" a tag, it does not "tag". A remark reported by someone else is
  dated when it was said, linked to the report, and both are named.
- **Coverage before a gap.** "The value counts only X" needs the base grouped by
  account or entity. Partner labels sat inside the advance ledger when a lever was
  proposed to add them.
- **Same foundations need a read and a write.** "Runs on the data platform" cites the
  config or the tables it reads and writes (a bundle that reads `silver.*` and writes
  `gold.*`, and the job's run-as identity); a diagram is not evidence.

## After the findings

1. The builder fixes every `wrong` and `inconsistent` from its source, never by
   splitting the difference, and re-runs `site-check.sh check`. Brief 4's `weak`
   items are not fixed unasked: they are listed for him.
2. **A new agent verifies the fixes**: one fresh `general-purpose` agent gets the
   findings list and the rebuilt file and checks only those items, returning the same
   verdicts. Not one of the three checkers, and not the builder.
3. An item no source settles is a discrepancy: it goes on the Sources page under
   "discrepancies left open", with both sources, and under "needs you" in the DM. The
   site keeps the last agreed value.
4. `unsupported` gets its source added, or the figure comes out, or it becomes a
   bracketed placeholder.
5. **Publish gate:** no `wrong` open. Unattended, one open `wrong` sets the build's
   note to `blocked`, so no session publishes it; the note and the DM name it.
6. Record the counts in the backpocket's run log: checked, clean, fixed, open.
