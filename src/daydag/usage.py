"""What DayDAG's Claude Code sessions used, in tokens and in API-equivalent dollars.

USING IT
    python -m daydag.usage day --folder ~/Documents/repos/daydag --log events.db
                                    # today, as one DM: scheduled runs, his sessions, the month
    python -m daydag.usage day --date 2026-12-18 --folder <repo> --log events.db --record
                                    # another day; --record keeps its total as a `day_cost` row

    used = scan([folder], since=start)          # -> one Use per model call
    period = total(used, first=day, last=day, tz=tz, labels=labels)
    period.dollars                              # -> what those calls cost at API prices

CONTRACTS - break one and the guarantee is gone
    1. It reads transcripts and nothing else. Claude Code writes each model
       call's usage into the session's file; this prices what is there. No API
       call, no connector.
    2. One API response counts once. Claude Code writes one entry per content
       block, each carrying the same usage, so a message id is counted once
       (as `transcript._stats` does).
    3. The dollars are API list prices for the same tokens: what the day WOULD
       cost on the API. A seat plan does not bill per token. The number is for
       comparing days, models and plans, never an invoice.
    4. A call on a model the table does not price is counted and named, never
       priced at a guess - a new model's price is a fact to look up, not infer.

WHY IT EXISTS
    His ask, 2026-12-19: the total run cost for DayDAG at the end of every day,
    to judge before moving it to a personal plan. The 30 days before, measured
    from these files: the scheduled morning about $5.50 a run on Opus and about
    $0.85 on Sonnet once it read its own transcript (#236); his own sessions in
    the folder about nine tenths of the total.

KNOWN LIMIT
    Claude Code deletes transcripts after 30 days by default
    (`cleanupPeriodDays`), so a past day can be priced only while its files
    last. `--record` keeps each day's total in the event log for longer.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, tzinfo
from pathlib import Path
from typing import Any

from daydag.transcript import RUN_STATS

#: One row per day the end-of-day job priced (`--record`).
DAY_COST = "day_cost"


@dataclass(frozen=True)
class Price:
    """Dollars per million tokens."""

    input: float
    output: float
    cache_read: float


#: API list prices, per million tokens, as published 2026-11 (the claude-api
#: reference). The one place to change when a price moves or a model ships.
#: A cache write costs 1.25x input for five minutes and 2x for an hour.
PRICES: dict[str, Price] = {
    "claude-fable-5-2": Price(8.00, 40.00, 0.20),
    "claude-fable-5-1": Price(10.00, 50.00, 1.00),
    "claude-fable-5": Price(10.00, 50.00, 1.00),
    "claude-opus-5-5": Price(4.00, 20.00, 0.20),
    "claude-opus-5": Price(5.00, 25.00, 0.50),
    "claude-sonnet-5-5": Price(2.00, 10.00, 0.10),
    "claude-sonnet-5": Price(2.00, 10.00, 0.20),
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01),
}
#: Haiku 5.5 costs five times as much on a prompt over 100k tokens.
_HAIKU_LONG = (100_000, Price(0.50, 2.50, 0.05))
#: Fast mode is twice the standard price on every model that has it.
_FAST = 2.0

_SUFFIX = re.compile(r"(\[[^\]]*\]|-\d{8})$")


def price_of(model: str) -> Price | None:
    """The table's price for ``model``: exact after a `[1m]` or date suffix."""
    name = model
    while True:
        bare = _SUFFIX.sub("", name)
        if bare == name:
            break
        name = bare
    return PRICES.get(name)


def family(model: str) -> str:
    """`opus`, `sonnet`, `haiku`, `fable` - or the id itself."""
    for word in ("fable", "opus", "sonnet", "haiku", "mythos"):
        if word in model:
            return word
    return model


@dataclass(frozen=True)
class Use:
    """One model call's usage, as the transcript recorded it."""

    session: str
    when: datetime
    model: str
    headless: bool
    input_tokens: int = 0
    cache_read: int = 0
    cache_write_5m: int = 0
    cache_write_1h: int = 0
    output_tokens: int = 0
    fast: bool = False

    @property
    def dollars(self) -> float | None:
        price = price_of(self.model)
        if price is None:
            return None
        prompt = self.input_tokens + self.cache_read + self.cache_write_5m + self.cache_write_1h
        if self.model.startswith("claude-haiku-5-5") and prompt > _HAIKU_LONG[0]:
            price = _HAIKU_LONG[1]
        cost = (
            self.input_tokens * price.input
            + self.cache_read * price.cache_read
            + self.cache_write_5m * price.input * 1.25
            + self.cache_write_1h * price.input * 2.0
            + self.output_tokens * price.output
        ) / 1e6
        return cost * (_FAST if self.fast else 1.0)


def _projects_root() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser() / "projects"


def _slug(folder: Path) -> str:
    """The name Claude Code gives a working directory's transcript folder."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(folder))


def _folders(folders: Iterable[Path], root: Path) -> list[Path]:
    found: dict[Path, Path] = {}
    for folder in folders:
        folder = Path(folder).expanduser()
        for name in {folder.absolute(), folder.resolve()}:
            path = root / _slug(name)
            if path.is_dir():
                found.setdefault(path.resolve(), path)
    return list(found.values())


_ENTRYPOINT = re.compile(r'"entrypoint"\s*:\s*"([a-z-]+)"')


def _read(path: Path, session: str, since: datetime, seen: set[str]) -> tuple[list[Use], bool]:
    """The calls in one file since ``since``, and whether a headless run wrote it."""
    uses: list[Use] = []
    headless = False
    entry_seen = False
    try:
        handle = path.open(encoding="utf-8")
    except OSError:
        return uses, headless
    with handle:
        for line in handle:
            if not entry_seen and (found := _ENTRYPOINT.search(line)):
                entry_seen, headless = True, found.group(1) == "sdk-cli"
            if '"usage"' not in line or '"assistant"' not in line:
                continue  # cheap: most lines are tool results, never parsed
            try:
                entry = json.loads(line)
            except ValueError:
                continue  # a line half-written while the run was still going
            use = _use(entry, session, since, seen)
            if use is not None:
                uses.append(use)
    return uses, headless


def _use(entry: Mapping[str, Any], session: str, since: datetime, seen: set[str]) -> Use | None:
    message = entry.get("message")
    if entry.get("type") != "assistant" or not isinstance(message, Mapping):
        return None
    usage = message.get("usage")
    model = str(message.get("model") or "")
    if not isinstance(usage, Mapping) or not model or model.startswith("<"):
        return None  # Claude Code's own synthetic turns cost nothing
    key = str(message.get("id") or "")
    if key and key in seen:
        return None
    try:
        when = datetime.fromisoformat(str(entry.get("timestamp")).replace("Z", "+00:00"))
    except ValueError:
        return None
    if when < since:
        return None
    if key:
        seen.add(key)

    def count(value: Any) -> int:
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    written = count(usage.get("cache_creation_input_tokens"))
    split = usage.get("cache_creation")
    if isinstance(split, Mapping):
        hour = count(split.get("ephemeral_1h_input_tokens"))
        five = count(split.get("ephemeral_5m_input_tokens"))
        five += max(written - hour - five, 0)
    else:
        hour, five = written, 0  # no split recorded: the dearer rate, not a guess low
    return Use(
        session=session,
        when=when,
        model=model,
        headless=False,
        input_tokens=count(usage.get("input_tokens")),
        cache_read=count(usage.get("cache_read_input_tokens")),
        cache_write_5m=five,
        cache_write_1h=hour,
        output_tokens=count(usage.get("output_tokens")),
        fast=usage.get("speed") == "fast",
    )


def scan(folders: Iterable[Path], *, since: datetime, root: Path | None = None) -> list[Use]:
    """Every model call since ``since`` in the sessions run from ``folders``.

    A session's subagents count as the session. A file last written before
    ``since`` holds nothing newer and is not opened.
    """
    root = _projects_root() if root is None else root
    cutoff = since.timestamp()
    uses: list[Use] = []
    files: dict[Path, Path] = {}
    for project in _folders(folders, root):
        for path in project.glob("*.jsonl"):
            files.setdefault(path.resolve(), path)
    for path in files.values():
        session = path.stem
        parts = [path, *sorted((path.parent / session / "subagents").glob("*.jsonl"))]
        seen: set[str] = set()
        found: list[Use] = []
        headless = False
        for index, part in enumerate(parts):
            try:
                if part.stat().st_mtime < cutoff:
                    continue
            except OSError:
                continue
            got, was_headless = _read(part, session, since, seen)
            found.extend(got)
            if index == 0:
                headless = was_headless
        uses.extend(replace(use, headless=True) if headless else use for use in found)
    return uses


@dataclass
class Period:
    """The calls of a span of days, priced and grouped."""

    first: date
    last: date
    dollars: float = 0.0
    #: loop -> dollars, for the scheduled runs `run_stats` names.
    scheduled: dict[str, float] = field(default_factory=dict)
    scheduled_models: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    #: Headless runs no `run_stats` row names (a job before #236, a hand-run `claude -p`).
    other_headless: float = 0.0
    #: His own sessions: family -> dollars, and how many sessions.
    yours: dict[str, float] = field(default_factory=dict)
    your_sessions: set[str] = field(default_factory=set)
    #: model -> calls the table does not price.
    unpriced: Counter[str] = field(default_factory=Counter)
    calls: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "first": self.first.isoformat(),
            "last": self.last.isoformat(),
            "dollars": round(self.dollars, 2),
            "scheduled": {k: round(v, 2) for k, v in self.scheduled.items()},
            "other_headless": round(self.other_headless, 2),
            "yours": {k: round(v, 2) for k, v in self.yours.items()},
            "your_sessions": len(self.your_sessions),
            "unpriced": dict(self.unpriced),
            "calls": self.calls,
        }


def total(
    uses: Iterable[Use],
    *,
    first: date,
    last: date,
    tz: tzinfo,
    labels: Mapping[str, str] | None = None,
) -> Period:
    """The calls whose local day falls in ``first``..``last``, grouped.

    ``labels`` maps a session id to the loop its `run_stats` row names.
    """
    labels = labels or {}
    period = Period(first=first, last=last)
    for use in uses:
        if not first <= use.when.astimezone(tz).date() <= last:
            continue
        period.calls += 1
        dollars = use.dollars
        if dollars is None:
            period.unpriced[use.model] += 1
            continue
        period.dollars += dollars
        loop = labels.get(use.session)
        if loop:
            period.scheduled[loop] = period.scheduled.get(loop, 0.0) + dollars
            period.scheduled_models[loop].add(family(use.model))
        elif use.headless:
            period.other_headless += dollars
        else:
            name = family(use.model)
            period.yours[name] = period.yours.get(name, 0.0) + dollars
            period.your_sessions.add(use.session)
    return period


def _money(value: float) -> str:
    return f"${value:,.2f}"


def text(day: Period, month: Period) -> str:
    """The end-of-day DM: the day, what ran it, the month so far."""
    when = f"{day.last:%a} {day.last.day} {day.last:%b}".lower()
    if not day.calls:
        lines = [f"daydag today ({when}): nothing ran"]
    else:
        lines = [f"daydag today ({when}): {_money(day.dollars)} at api prices"]
        if day.scheduled or day.other_headless:
            parts = [
                f"{loop} {_money(cost)} ({'/'.join(sorted(day.scheduled_models[loop]))})"
                for loop, cost in sorted(day.scheduled.items(), key=lambda kv: -kv[1])
            ]
            if day.other_headless:
                parts.append(f"other headless {_money(day.other_headless)}")
            spent = sum(day.scheduled.values()) + day.other_headless
            lines.append(f"- scheduled: {_money(spent)} - {', '.join(parts)}")
        if day.yours:
            count = len(day.your_sessions)
            models = ", ".join(
                f"{name} {_money(cost)}"
                for name, cost in sorted(day.yours.items(), key=lambda kv: -kv[1])
            )
            lines.append(
                f"- your sessions: {_money(sum(day.yours.values()))}"
                f" - {count} session{'s' if count != 1 else ''}, {models}"
            )
        if day.unpriced:
            named = ", ".join(f"{n} calls on {m}" for m, n in day.unpriced.most_common())
            lines.append(f"- not priced (not in the price table): {named}")
    lines.append(f"- {month.last:%b}".lower() + f" so far: {_money(month.dollars)}")
    return "\n".join(lines)


def labels_from(log: str | Path | None) -> dict[str, str]:
    """session id -> loop, from the `run_stats` rows the scheduled jobs record."""
    if not log:
        return {}
    from daydag.state import EventLog

    found: dict[str, str] = {}
    for row in EventLog.open(log).recorded(RUN_STATS):
        if isinstance(row, Mapping) and row.get("session") and row.get("loop"):
            found[str(row["session"])] = str(row["loop"])
    return found


# -- the command --------------------------------------------------------------


def _now() -> datetime:
    """This Mac's clock, in its own time zone: a day is his local day."""
    return datetime.now().astimezone()


def _arg(args: list[str], flag: str) -> str | None:
    if flag in args[:-1]:
        return args[args.index(flag) + 1]
    return None


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] != "day":
        print(
            "usage: python -m daydag.usage day [--date YYYY-MM-DD] [--folder PATH]..."
            " [--log PATH] [--record]",
            file=sys.stderr,
        )
        return 2
    now = _now()
    tz = now.tzinfo or UTC
    given = _arg(args, "--date")
    try:
        day = date.fromisoformat(given) if given else now.date()
    except ValueError:
        print(f"--date wants YYYY-MM-DD, not {given}", file=sys.stderr)
        return 2
    folders = [Path(args[i + 1]) for i, a in enumerate(args[:-1]) if a == "--folder"]
    folders = folders or [Path.cwd()]
    log = _arg(args, "--log")
    if "--record" in args and not log:
        print("--record needs --log PATH", file=sys.stderr)
        return 2
    month_start = day.replace(day=1)
    used = scan(folders, since=datetime.combine(month_start, time.min, tz))
    labels = labels_from(log)
    today = total(used, first=day, last=day, tz=tz, labels=labels)
    month = total(used, first=month_start, last=day, tz=tz, labels=labels)
    if "--record" in args and log:
        from daydag.state import EventLog

        EventLog.open(log).record(DAY_COST, today.to_dict(), month=round(month.dollars, 2))
    print(text(today, month))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
