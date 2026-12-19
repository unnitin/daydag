"""The transform repo's review health, read every Friday for the VP-Data 1:1.

USING IT
    gh pr list -R <repo> --state merged --search "merged:>=<monday>" --limit 100 \
      --json number,url,author,reviews,files,isDraft,createdAt > merged.json
    gh pr list -R <repo> --state open --limit 100 --json <the same> > open.json
    python -m daydag.team_practices reviews merged.json open.json --week-of <monday>
    #   -> who reviewed what merged that week (by role token), the PRs that
    #      needed a human and merged on a bot's review alone, open PRs stuck
    #      two business days or more without a human review, drafts past a week

    reviews(merged, open_prs, repo=REPO, week_of=monday, roles=ROLES, now=now).render()
    risk_tier(paths, load_risk_rules())   # -> "human" / "bot"

    The `weekly-planning` skill runs it and turns the render into talking
    points for the week's VP-Data 1:1 (his call, 2026-12-18). The
    `team-practices` skill and the monthly ticket-coverage report it also ran
    retired the same day, never having run; both are on tag
    `pre-value-pass-2026-12-18`.

CONTRACTS
    1. Records are INJECTED, never fetched here. The caller runs `gh pr list`
       and hands the saved answer over. A client built into this module would
       be a source nobody can make fail on purpose, and the two failures that
       matter - an unauthorised token returning 403 and a window that quietly
       returns nothing - both arrive as a plausible empty list, not an error.
    2. A GITHUB LOGIN never renders. `PullRequest` keeps no author: the
       author's login is compared with each reviewer's to drop self-reviews and
       goes no further. Reviewers are named by people-directory role token,
       and a login with no token is counted and not named - the directory has
       no login field yet (#162), and guessing one in a public repo is the
       failure this module is shaped around.
    3. Every PR it names renders with its own link. A list of bare numbers is
       a list nobody can act on.

WHY IT EXISTS
    The Data Engineering "How we work" doc asks who is reviewing and sets three
    review rules a machine can see: risk tier, stuck PRs, old drafts. On
    2026-12-03 he acted on a stuck-PR count built by hand; this is that count,
    with the risk-tier check the hand-built one lacked.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

from daydag.brief import Section, claim, render_push
from daydag.voice import WARN

#: The repo the doc is about. The default for the command line, nothing more.
REPO = "CreateMusicGroup/cmg-sdp-transform"


@dataclass(frozen=True)
class Review:
    """One review, reduced to who gave it, when, and whether it was the author's own.

    `is_self` is the only trace the PR's author leaves anywhere in this module:
    it is computed while the record is being read and the login is dropped on
    the same line. The doc excludes a self-review from the count, which cannot
    be done without comparing the two - but it can be done without keeping one.
    """

    by: str
    at: datetime | None
    is_self: bool


@dataclass(frozen=True)
class PullRequest:
    """One PR, reduced to what the review checks ask. See contract 2 for what is missing."""

    number: int
    repo: str
    url: str
    reviews: tuple[Review, ...] = ()
    paths: tuple[str, ...] = ()
    is_draft: bool = False
    created_at: datetime | None = None

    @classmethod
    def from_record(cls, record: dict[str, Any], *, repo: str) -> PullRequest:
        """Read one `gh pr list --json` row. Unknown keys are ignored, `author` among them."""
        number = int(record["number"])
        author = str((record.get("author") or {}).get("login") or "")
        return cls(
            number=number,
            repo=repo,
            url=str(record.get("url") or f"https://github.com/{repo}/pull/{number}"),
            reviews=tuple(_reviews_of(record, author)),
            paths=tuple(
                str(entry.get("path") or "") for entry in (record.get("files") or []) if entry
            ),
            is_draft=bool(record.get("isDraft")),
            created_at=_utc(record.get("createdAt")),
        )


def _reviews_of(record: dict[str, Any], author: str) -> list[Review]:
    """Every review on the record, each marked self or not. ``author`` goes no further."""
    out = []
    for entry in record.get("reviews") or []:
        by = str((entry.get("author") or {}).get("login") or "")
        out.append(
            Review(by=by, at=_utc(entry.get("submittedAt")), is_self=bool(by) and by == author)
        )
    return out


def _utc(value: Any) -> datetime | None:
    """A GitHub timestamp as an aware UTC datetime, or None when the record has none.

    A machine wrote the stamp, so a naive one is read as UTC - the same
    provenance rule `pulse._as_of` follows, and the opposite of `brief._local`,
    where the naive value came from a human's calendar.
    """
    if not value:
        return None
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _share(part: int, whole: int) -> int:
    """A whole percent. An empty week is 0%, not a division by zero."""
    return round(100 * part / whole) if whole else 0


def _month_day(day: date) -> str:
    return f"{day.strftime('%b').lower()} {day.day}"


#: Business days a PR may sit without human review before it is called stuck.
#: SPEC 3.7's open-loop clock, applied to a review instead of an ask - one
#: number for both, because they are the same question about a different queue.
STALE_AFTER_BUSINESS_DAYS = 2

#: Calendar days a draft may stay open. The doc says "drafts <= 1 week".
DRAFT_AFTER_DAYS = 7

#: The role token a mapped bot account carries. A login ending `[bot]` is one
#: too, which covers a GitHub App without anyone having to list it.
BOT_ROLE = "bot"

#: Shipped risk rules. `reference/` holds facts a run consults; this is one.
RISK_PATHS = Path(__file__).resolve().parents[2] / "reference" / "team-practices-risk-paths.yml"


@dataclass(frozen=True)
class RiskRules:
    """Which paths need a human, which the bot can carry. Both from a config file."""

    human_required: tuple[str, ...] = ()
    bot_enough: tuple[str, ...] = ()


def load_risk_rules(path: Path | str | None = None) -> RiskRules:
    """Read `reference/team-practices-risk-paths.yml`.

    Raises:
        FileNotFoundError: if the file is gone. Deliberately not a silent
            empty ruleset - `risk_tier` treats an unmatched path as human, so
            an empty ruleset would report every merged PR as under-reviewed
            and the report would read as a crisis rather than a missing file.
    """
    import yaml

    text = Path(path or RISK_PATHS).read_text(encoding="utf-8")
    loaded = yaml.safe_load(text) or {}
    return RiskRules(
        human_required=tuple(loaded.get("human_required") or ()),
        bot_enough=tuple(loaded.get("bot_enough") or ()),
    )


def risk_tier(paths: Sequence[str], rules: RiskRules) -> str:
    """``"human"`` or ``"bot"`` for the set of paths a PR touched.

    The doc's tie-break, applied twice: one human-required path makes the whole
    PR human-required, and a path in neither list is human-required too. A PR
    that touched nothing at all is human - an empty file list means the query
    did not ask for files, not that the change was harmless.
    """
    if not paths:
        return "human"
    if any(_matches(path, rules.human_required) for path in paths):
        return "human"
    return "bot" if all(_matches(path, rules.bot_enough) for path in paths) else "human"


def _matches(path: str, patterns: Sequence[str]) -> bool:
    """`fnmatch`, in which `*` crosses `/` - so `docs/*` covers any depth."""
    return any(fnmatch(path, pattern) for pattern in patterns)


def business_days(start: date, end: date) -> int:
    """Weekdays in ``(start, end]``. Zero when ``end`` is not after ``start``.

    Half-open at the start so a review this morning reads as zero days idle,
    and holidays are not modelled - a company calendar the agent cannot see
    would make the number look precise without making it truer.
    """
    days = 0
    day = start
    while day < end:
        day += timedelta(days=1)
        if day.weekday() < 5:
            days += 1
    return days


def _is_bot(login: str, roles: Mapping[str, str]) -> bool:
    return roles.get(login) == BOT_ROLE or login.endswith("[bot]")


def _human_reviews(pr: PullRequest, roles: Mapping[str, str]) -> list[Review]:
    """Reviews that count: not the author's own, not the bot's."""
    return [r for r in pr.reviews if not r.is_self and not _is_bot(r.by, roles)]


@dataclass(frozen=True)
class Reviews:
    """One week's answer to "who is reviewing", plus the three checkable §2 rules."""

    repo: str
    week_of: date
    merged: int
    counts: tuple[tuple[str, int], ...]
    bot_reviewed: int
    unmapped: int
    human_required_on_bot_only: tuple[int, ...]
    stale: tuple[tuple[int, int], ...]
    old_drafts: tuple[tuple[int, int], ...]
    unreachable: tuple[str, ...] = ()

    @property
    def concentration(self) -> tuple[str, int] | None:
        """The top reviewer's share of what merged, or None if nothing did."""
        if not self.counts or not self.merged:
            return None
        token, count = self.counts[0]
        return token, _share(count, self.merged)

    @property
    def query_url(self) -> str:
        return f"https://github.com/{self.repo}/pulls?q=is%3Apr+is%3Amerged"

    def _pr_url(self, number: int) -> str:
        return f"https://github.com/{self.repo}/pull/{number}"

    def render(self) -> str:
        header = f"reviews - week of {_month_day(self.week_of)}"
        sections: list[Section] = []

        if not self.merged:
            sections.append(
                Section(
                    _month_day(self.week_of),
                    (f"- nothing merged that week ({self.query_url})",),
                )
            )
        else:
            table = " · ".join(f"{token} {count}" for token, count in self.counts)
            table = table or "no human reviews"
            lines = [claim(f"{table} · bot {self.bot_reviewed} of {self.merged}", self.query_url)]
            top = self.concentration
            if top:
                token, share = top
                glyph = "🔴" if share >= 50 else "🟡"
                lines.append(
                    claim(
                        f"{glyph} {token} reviewed {share}% of what merged"
                        " - the one-person-on-leave risk the doc names",
                        self.query_url,
                    )
                )
            if self.unmapped:
                plural = "" if self.unmapped == 1 else "s"
                verb = "has" if self.unmapped == 1 else "have"
                lines.append(
                    f"- {self.unmapped} reviewer{plural} {verb} no directory entry"
                    " - couldn't name them (python -m daydag.people)"
                )
            sections.append(Section(f"{self.merged} merged", tuple(lines)))

        if self.human_required_on_bot_only:
            sections.append(
                Section(
                    f"{WARN} human-required, merged on bot review alone "
                    f"({len(self.human_required_on_bot_only)})",
                    tuple(
                        claim(f"#{number}", self._pr_url(number))
                        for number in self.human_required_on_bot_only
                    ),
                )
            )
        if self.stale:
            sections.append(
                Section(
                    f"stuck ≥ {STALE_AFTER_BUSINESS_DAYS} biz days ({len(self.stale)})",
                    tuple(
                        claim(f"#{number} {days}d idle", self._pr_url(number))
                        for number, days in self.stale
                    ),
                )
            )
        if self.old_drafts:
            sections.append(
                Section(
                    f"drafts past a week ({len(self.old_drafts)}) - finish or close",
                    tuple(
                        claim(f"#{number} {days}d", self._pr_url(number))
                        for number, days in self.old_drafts
                    ),
                )
            )
        return render_push(header, sections, self.unreachable)


def reviews(
    merged: Iterable[PullRequest],
    open_prs: Iterable[PullRequest],
    *,
    repo: str,
    week_of: date,
    roles: Mapping[str, str],
    now: datetime,
    rules: RiskRules | None = None,
) -> Reviews:
    """Who reviewed what, and which of the doc's §2 rules the week broke.

    Args:
        merged: PRs merged in the week, with `reviews` and `files` fetched.
        open_prs: every open PR, for the stale and draft clocks. Passed
            separately because they answer different questions over different
            windows - folding them into one list was how an earlier draft
            reported a merged PR as stuck.
        roles: `github login -> people-directory role token`. A login absent
            from it is counted and NOT named: the directory has no login field
            yet (plan §7), and guessing one in a public repo is the failure
            this whole module is shaped around.
        now: the clock, injected. Business days are read in whatever zone the
            caller's `now` carries.
        rules: risk paths. Defaults to the shipped `reference/` file.
    """
    rules = rules if rules is not None else load_risk_rules()
    merged_list = list(merged)
    counter: Counter[str] = Counter()
    unmapped: set[str] = set()
    bot_reviewed = 0
    on_bot_only: list[int] = []

    for pr in merged_list:
        if any(_is_bot(r.by, roles) for r in pr.reviews if not r.is_self):
            bot_reviewed += 1
        human = _human_reviews(pr, roles)
        for login in {r.by for r in human}:
            token = roles.get(login)
            if token:
                counter[token] += 1
            else:
                unmapped.add(login)
        if not human and risk_tier(pr.paths, rules) == "human":
            on_bot_only.append(pr.number)

    stale: list[tuple[int, int]] = []
    drafts: list[tuple[int, int]] = []
    for pr in open_prs:
        opened = pr.created_at or now
        if pr.is_draft:
            age = (now - opened).days
            if age > DRAFT_AFTER_DAYS:
                drafts.append((pr.number, age))
            continue
        touched = [r.at for r in _human_reviews(pr, roles) if r.at]
        since = max(touched) if touched else opened
        idle = business_days(since.date(), now.date())
        if idle >= STALE_AFTER_BUSINESS_DAYS:
            stale.append((pr.number, idle))

    return Reviews(
        repo=repo,
        week_of=week_of,
        merged=len(merged_list),
        counts=tuple(sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))),
        bot_reviewed=bot_reviewed,
        unmapped=len(unmapped),
        human_required_on_bot_only=tuple(on_bot_only),
        stale=tuple(stale),
        old_drafts=tuple(drafts),
    )


def _prs(path: Path, repo: str) -> list[PullRequest]:
    return [PullRequest.from_record(r, repo=repo) for r in json.loads(path.read_text("utf-8"))]


def main(argv: Sequence[str] | None = None) -> int:
    """``python -m daydag.team_practices reviews merged.json open.json --week-of <monday>``."""
    ap = argparse.ArgumentParser(prog="python -m daydag.team_practices")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("reviews", help="one week's review health, from two saved gh answers")
    p.add_argument("merged", type=Path, help="gh pr list --state merged, for the week")
    p.add_argument("open", type=Path, help="gh pr list --state open")
    p.add_argument("--week-of", required=True, type=date.fromisoformat, help="the monday")
    p.add_argument("--repo", default=REPO)
    p.add_argument("--roles", type=Path, default=None, help="json: github login -> role token")
    args = ap.parse_args(argv)
    roles = json.loads(args.roles.read_text("utf-8")) if args.roles else {}
    report = reviews(
        _prs(args.merged, args.repo),
        _prs(args.open, args.repo),
        repo=args.repo,
        week_of=args.week_of,
        roles=roles,
        now=datetime.now().astimezone(),
    )
    print(report.render())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
