# Building the progress website

Read by `progress-site` at step 5. Everything here was learned building the site on
12 Dec 2026; each "cost a round" line is a mistake that already happened once.

## Files and publishing

- **One file**, `${PROGRESS_SITE_DIR}/index.html`: CSS in `<style>`, every page as a
  `<section class="view" data-v="<id>">`, data and script in the last, largest
  `<script>`. No build step, no external assets.
- **Back up before a round**: `site-check.sh stage` copies the source into the run
  folder; in a session also keep `index.before-<topic>.html` there.
- **Edit by scripted replacement**, not by hand: a short script with a helper that
  asserts each old string occurs exactly once (or the count you expect) before it
  replaces anything, and writes the file only after every assertion passed. A failed
  assertion then changes nothing (cost a round: a rename left one "Further levers" in
  a lead and the script stopped before writing, which is the point).
- **Inserting a footnoted row above others** renumbers the exhibit's notes: rename
  them from the highest down (`lv-n5` -> `lv-n6`, then `lv-n4` -> `lv-n5`), both the
  `data-f` button and the `<p id>`, so no two notes ever share a number mid-edit.
- **Publish the staged copy.** `publish_files` refuses paths outside the session's
  working folders (it refused the decks folder), so publish
  `<run folder>/publish/index.html`, which `site-check.sh stage` writes:
  `files: [{"as":"index.html","path":"<that path>"}]`, `base_version` from
  `get_artifact`, `shared_live` = its `read` when that is not `owner`, a `label` that
  says what moved. Then `site-check.sh promote` copies the staged build over the
  source (with a dated backup), so the source and the live page stay one file.
- **Never** `publish_version` with the whole page as text: it is 150 KB and a typo in
  transit cannot be checked.

## How the page is put together

| Piece | Where | Rule |
|---|---|---|
| Pages | `<section class="view" data-v="...">` | the URL hash is the view id: `#value`, `#levers` |
| Top tabs | `const GROUPS=[...]` | a tab is a list of view ids; the first is its landing page |
| Pill labels | `const NAMES={...}` | a pill's label is its page's heading, short form. The site is its own source: no other document's headings bind it |
| Page head | `.band.head`: `p.kick` (`Tab · Page`), `h1` (the claim), `p.lead` | the `h1` is a full-sentence claim, never a topic. The lead is two or three sentences, about 60 words: the answer with its number, what is not counted, where to look next (his "condense", 13 Dec 2026) |
| Exhibits | `<figure>`: `figcaption` = `span.exn` (numbered by script, never typed) + `span.ext` (the action title), `p.pt` chart title, `p.unit`, the chart, `.lg` legend, `.foot` | |
| Footnotes | `<button type="button" class="fn" data-f="<id>">n</button>` in the text, `<p id="<id>"><sup>n</sup>...</p>` in the `.foot` | ids are page-prefixed (`lv-n1`, `cap-n3`); numbering restarts per exhibit |
| Foot order (BCG) | `Sources:` line, then `Note:`, then numbered notes | |
| Gantt data | `const GD={<area>:{lo,hi,head,lg,rows}}` | row = `[name, bold, kind, start, end, milestone, where it stands, source]`; kinds `done`, `now`, `late`, `plan`, `flow`, `tbd` |
| Tables that stack on phones | `table.stack` | a script labels each cell from its header |
| Status rows | `tr.liv` (priced, delivered: green rule) and `tr.fut` (hatched, muted) | |
| Tags | `span.tag` | "Not delivered yet" |

### The business plan model

| Piece | What it is |
|---|---|
| `const D={...}` | default inputs: multiple `M`, margin `mg`, time freed `an`/`op`, hires `hi`, advances `A`, recoup `R`, lift `L`, capture `cap`, run cost `run` ($k a month), capitalized share `cz`, future-lever sizes `fo`/`fb`/`fw`/`fg`/`fr` |
| `const P={low,mid,high}` | the presets: they set only `op`, `hi`, `cap` |
| `const C={...}` | each slider: label, min, max, step, formatter. A `<div class="ctl" data-c="<key>">` renders one |
| `calc(s)` | the only arithmetic. Every output is derived here; nothing is computed in the HTML |
| `O={...}` in `render()` | the named outputs; any element with `data-o="<name>"` gets its text |
| `KEY` | the localStorage key for a reader's own settings. **Bump it** (`dap-v2` -> `dap-v3`) when a default changes meaning, or returning readers keep the old value |
| `drawB` / `drawC` | the value waterfall and the cases chart, SVG drawn from `last` |

Formulas, as the Methodology page states them:

- Self-service saving a year = 1.56 x `an`% + 2.28 x `op`% + 0.12 x `hi` ($M).
- Discovery: `base = A / R`, `full = base x (L - 1)`, revenue = `full x cap`%,
  EBITDA = revenue x `mg`%.
- Value = EBITDA x `M`. Run cost a year = `run` x 12 / 1000, valued the same way.
- Capital line (cash, no multiple): `A x (1 - 1.13/1.5)` x 25% to 100%.
- Future levers (illustrative): other labels `fo / R x (L - 1) x 0.5 x cap% x mg%`
  (advances outside the base, at half the lift); breakouts
  `A x fb% / R x (L - 1) x mg%`; write-offs avoided `A x fw%` (cost, in full); Grow
  `fg x mg%`; recovery `fr x mg%`. Acquisition discovery and pricing is cash per deal:
  no slider, no bar, a "Cash" marker on the waterfall.

**Every number in the HTML that a reader could also see computed is a `data-o`
span**, with the default-state value typed inside it as a placeholder. Cost a round:
a `data-o` name that is not in `O` renders the placeholder forever and nothing
complains; after any change, dump the rendered page and read the outputs.

## Business plan rules

1. **Value** is recurring EBITDA x the multiple. $1 saved is $20 at 20x; $1 of new
   revenue is $0.30 of EBITDA, $6 of value.
2. **Cash takes no multiple**: smaller advances, revenue recovered once, acquisition
   price saved. They are shown beside the value, never added to it.
3. **Added run cost is Databricks only.** Everything in BigQuery is business as usual
   (his rule, 12 Dec); as reporting moves to Databricks, part of Databricks becomes
   business as usual too (assumption 9).
4. **Cash basis for capitalization.** Capitalizing a cost raises reported EBITDA, not
   cash, so the plan counts Databricks in full; the capitalization exhibit shows the
   reported effect only. No person's percentage ever appears.
5. **Future levers** (Discovery at every label, breakout signings, deal valuation in
   the Deal Modeler, Grow, revenue recovery as a standing check, acquisition
   discovery and pricing) are hatched, tagged "Not delivered yet", sized only as
   illustrations the reader sets on the Future levers page, shown on the waterfall in
   a "Not delivered yet" zone after the net value, and **never in the priced value**.
   One moves into the priced value only on his go, once it is delivered and its input
   is measured. Each one says **what it reads from and writes to the data platform**,
   with the evidence (a bundle's config, the tables it reads and writes), or says it
   does not (his ask, 13 Dec 2026: "confirm if this is on the same foundations").
6. **Name things.** "Self-service and Discovery", never "the two drivers". The value
   of Data & AI is never "the platform's" value; "the data platform" is the data
   platform only.
7. **Words trace to the plan.** Every claim on a business plan page restates a number
   or a step that the model or its sources carry. No date appears in the business
   plan: dates live on the area pages.
8. **Counts live in several places; change them together.** Assumptions: the page
   `h1` ("Ten assumptions"), `#ckn` ("0 of 10 confirmed"), the Home line. Future
   levers: the Enterprise value lead, the Future levers `h1` and lead, Exhibit 15's
   title and note, Exhibit 16's title (static and `futTitle` in the script); the
   hatched count is the levers less the cash-only ones. Cost a round: the Future
   levers `h1` kept "five" after a sixth lever went in.
9. **A lever's name says what gets better than today**, not which team or product
   does it: "Discovery" does not say how deals improve; "Advances that recoup faster"
   does (his rule, 13 Dec 2026). New names are proposed in chat and applied only once
   he picks, then everywhere at once: `drawB` labels, page headings, both lever
   tables, `NAMES`, assumptions, methodology.
10. **Every lever covers every use of its data.** Ask what else the same dataset or
    model does: the data that finds artists also finds labels to buy, and the
    forecast that prices an advance also prices a catalog (his correction, 13 Dec
    2026: "should be pricing but also discovery"). A missing use is a missing lever.
11. **A base names its coverage, read from the source.** The advances base is Label
    Engine's ledger, which already holds the partner labels that advance through it;
    a lever may add only what the base leaves out (labels whose advances sit
    elsewhere), at a smaller lift, or it double counts. A priced value that assumes a
    product across its whole base while part of the base is live says so.
12. **A people saving names its tasks.** Each pool's time share has a source or an
    owner who agreed it, names the tasks it takes over (not business as usual, not
    work another workstream already automates), passes the payroll test (it counts
    only as whole roles leave; half a role per team banks nothing), and uses the
    team's own cost or says whose it borrowed. A pool that fails these is an
    assumption with an owner, or a future lever, on his call.

## Look

His formatting calls, 13 Dec 2026, each made in an artifact comment. `site-check.sh`
checks the first three (`LEADS`, `FORMAT`); the screenshots check the rest.

- **One look per element, site-wide.** A change to how one element looks goes into
  its shared CSS rule and lands on every page, or nowhere. Never an inline `style`
  on one page's lead or `h1` (`FORMAT` fails it). He asked for the full width on one
  lead, then "use it across the website if so": the leads are `max-width:90ch`
  everywhere. The old 64ch column made a long lead eleven lines, and the full width
  runs about 130 characters a line on a laptop, past the 60-90 that read well.
- **Leads are condensed on every build**: two or three sentences, about 60 words
  (`LEADS` fails one over 65). Detail moves into the page. A phrase he asked for
  stays, so something else goes: the Enterprise value lead keeps "run on the same
  foundations".
- **Every row of a table or list has one shape** ("keep formatting consistent
  throughout the table"):
  - column widths set once on the table or list, never by each row's content. A
    long owner in an `auto` column squeezed rows 10 and 11 of the assumptions into a
    narrow strip; the owner column is now a fixed `15em`.
  - one alignment per column: the owners are left-aligned, so they line up.
  - one ending per column: every item a sentence with a full stop, or none of them
    (`FORMAT` fails a mix). Nine of twelve assumptions had none.
  - one wording pattern per column: full sentences or short phrases, not both.
    The assumptions each open with what is to be confirmed ("The multiple: 20x,
    against the 12-17x catalog range."); an input cell is its value, a colon, then
    its basis ("50%: the low case takes 25%, the high case 75%.").
  - the full width of the page, like the tables: a list capped narrower than the
    exhibits below it reads as a different element.
  - a phone layout that stacks (`@media(max-width:640px)`): when a table or list
    changes, run `site-check.sh phone <index.html> <run folder> <view id>...` and
    look at `phone/<id>.png`. A `--window-size` under about 500px only crops a
    wider layout, so the step lays the page out in a 390px iframe.
  - a cell or item that ends on a footnote ends with its full stop before the
    marker: `rule of thumb.<button class="fn" ...>`. Cost a round: the edit that
    looked for `rest</td>` found nothing, because the cell ended on a button.
- Hyphens, never em dashes (`site-check.sh` counts them).
- BCG palette tokens from the `:root` block, light and dark through `light-dark()`;
  never a raw hex in a new rule unless the palette lacks it.
- Hatching means "not delivered yet", nothing else: CSS
  `repeating-linear-gradient(135deg, ...)` on tables and legends, an SVG `pattern`
  (`#htch`) on charts, with a dashed outline.
- SVG presentation attributes do not take `var()`: use `style="fill:var(--bg)"`.
- A chart with many bars drops its label size (`sw < 74` -> 11px) rather than
  overlapping; check the screenshot at 1300px wide.

## Checks before the fact-check

```sh
zsh .claude/skills/progress-site/scripts/site-check.sh check <index.html> <run folder>
```

Prints `SYNTAX ok|fail`, `EMDASH <n>`, `JSERR <n>` (script errors in headless Chrome,
display-link noise filtered), `PLACEHOLDERS <n>` (static `data-o` text that the
script renders differently; `site-check.sh sync` writes the rendered text in),
`LEADS <n>` (leads over 65 words), `FORMAT <n>` (an inline style on a page head, or
a list or table column whose items end in a mix of ways), `VIEWS <n>`, and writes `views/<id>.txt` (each page's
rendered text at default settings, what the fact-checkers read) and
`shots/<id>.png` (each page at 1300px). Open the shots of the pages you changed
(`sips -Z 1800` makes a long one readable). Then grep the text for the old wording of
anything you renamed, and for every count word after adding or removing an item:
search with Python, `re.finditer(r'(?i)\b(three|four|five|six|seven)\b[^.<]{0,30}(lever|area|date)', s)`.
A fixed-width grep context (`.\{60\}five`) misses a match near the start of a line,
which is how an `h1` kept a stale count.
