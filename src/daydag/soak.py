"""How DayDAG is doing: whether the morning posted, how the scheduled jobs ran,
and which loops get used.

USING IT
    python -m daydag.soak shipped --log PATH [--day YYYY-MM-DD]   # the morning was posted
    python -m daydag.soak report  --log PATH [--days 14] [--runs DIR] [--day YYYY-MM-DD]

    shipped(events, day)
    report(events, runs, today=day, days=14)    # -> the text below

    daydag, last 14 days (fri 5 dec to thu 18 dec)
    morning: posted 6 of 10 working days
      mon 15 dec: 1 try, exit 1 - Claude Code is still loading your organization's...
      tue 16 dec: 1 try, no log (see runs/launchd.log)
    sponsor-page: finished 1 of 5 working days
      ...      (counted from the first day the job left a file)
    loops rendered: morning 6 · eod 1
      not run: prep (last mon 6 oct) · ingest (last thu 5 nov) · ...

WHAT IT READS - nothing new is recorded for it
    - `soak_shipped` rows: the days the morning was posted. `scripts/morning.sh`
      checks the same row before it posts, which is what stops a second post.
    - `runs/<job>-<day>.attempts`, `.log` and `.done`, left by the launchd
      gates and by `scripts/morning.sh` / `scripts/sponsor-page.sh` for every
      scheduled run: how many tries, how the last one ended (`== ... done
      (exit N)`) and its last line, and for the progress site its `RESULT:`.
    - the run log (`runlog`): one row per loop rendered with `--log`, by the
      morning job or by hand.

CONTRACTS
    1. Nothing here writes the vault, and only `shipped` writes the event log.
    2. A missing source is a line in the report, never an exception.
    3. Printed, never filed. A failure line quotes a job's own last line, which
       can carry a path or a url.

WHY IT EXISTS
    It was the five-day soak gate (M2-5): an edit counter that passed when his
    edits trended down. The gate closed in October and the counter retired on
    2026-12-18 (tag `pre-value-pass-2026-12-18`). He kept the need under it: a
    way to read how the agents are doing. The name stays because
    `scripts/morning.sh` calls `soak shipped` and checks its row.
"""

from __future__ import annotations

import argparse
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from daydag.run import LOOPS
from daydag.runlog import FAILED, RunLog, RunRow
from daydag.state import EventLog
from daydag.voice import clipped

__all__ = ["DAYS", "RUNS", "SHIPPED", "main", "report", "shipped"]

#: The event-log kind for "the morning was posted that day". `scripts/morning.sh`
#: queries it by this literal, so it does not change.
SHIPPED = "soak_shipped"

#: Where the gates and the job scripts leave their per-day files.
RUNS = Path.home() / ".local" / "state" / "daydag" / "runs"

#: The default window: two working weeks.
DAYS = 14

#: The scheduled jobs, and the word for a day each got through.
JOBS = (("morning", "posted"), ("sponsor-page", "finished"))

#: A job's last line is quoted up to this many characters.
WORDS = 110

#: `== 2026-12-18 13:30:19 PST done (exit 1)`, the line every run ends on.
_DONE = re.compile(r"^== .* done \(exit (\d+)\)$")

#: The line a run starts on, in either script.
_START = re.compile(r"^== .* (morning \(post:|sponsor-page for )")


def shipped(events: EventLog, day: date) -> None:
    """Record that the morning was posted on ``day``. Read back as a set of days."""
    events.record(SHIPPED, day=day.isoformat())


def report(events: EventLog, runs: Path, *, today: date, days: int = DAYS) -> str:
    """The read, as text: each scheduled job by working day, then loop use."""
    start = today - timedelta(days=days - 1)
    lines = [f"daydag, last {days} days ({_day(start)} to {_day(today)})"]
    files = _files(runs)
    if files is None:
        lines.append(f"couldn't read {runs} - the scheduled jobs are unchecked")
    else:
        posted = {d for row in events.recorded(SHIPPED) if (d := _as_day(row)) is not None}
        for job, verb in JOBS:
            lines += _job(job, verb, files, posted, start, today)
    rows = RunLog(events, clock=lambda: datetime.now(UTC)).rows()
    lines += _loops(rows, start, today)
    return "\n".join(lines)


def _job(
    job: str,
    verb: str,
    files: Mapping[str, Path],
    posted: set[date],
    start: date,
    today: date,
) -> list[str]:
    def through(day: date) -> bool:
        return day in posted if job == "morning" else f"{job}-{day}.done" in files

    def tried(day: date) -> bool:
        return any(f"{job}-{day}{suffix}" in files for suffix in (".attempts", ".log"))

    first = max(start, _first_day(job, files) or today)  # not before the job existed
    working = [first + timedelta(n) for n in range((today - first).days + 1)]
    working = [d for d in working if d.weekday() < 5]
    if working and working[-1] == today and not (through(today) or tried(today)):
        working.pop()  # today has not had its turn yet
    good = [d for d in working if through(d)]
    lines = [f"{job}: {verb} {len(good)} of {len(working)} working days"]
    lines += [f"  {_day(d)}: {_why_not(job, d, files)}" for d in working if not through(d)]
    if job != "morning" and good:
        result = _read(files[f"{job}-{good[-1]}.done"])
        if result:
            lines.append(f"  last, {_day(good[-1])}: {clipped(result, WORDS, ellipsis='…')}")
    return lines


def _why_not(job: str, day: date, files: Mapping[str, Path]) -> str:
    """How a day that did not get through ended, from the files its runs left."""
    attempts = files.get(f"{job}-{day}.attempts")
    tries = _tries(_read(attempts)) if attempts else 0
    said = f"{tries} {'try' if tries == 1 else 'tries'}, " if tries else ""
    log = files.get(f"{job}-{day}.log")
    if log is None:
        return f"{said}no log (see runs/launchd.log)" if tries else "didn't run"
    ended, words = _last_run(_read(log))
    head = f"{said}{ended}"
    return f"{head} - {clipped(words, WORDS, ellipsis='…')}" if words else head


def _last_run(text: str) -> tuple[str, str]:
    """How the last run in a job log ended, and its last line of output."""
    ended, words = "no runs in the log", ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if done := _DONE.match(line):
            ended = f"exit {done.group(1)}"
        elif _START.match(line):
            ended, words = "never finished", ""
        elif not line.startswith("== "):
            words = line
    return ended, words


def _loops(rows: Iterable[RunRow], start: date, today: date) -> list[str]:
    """How often each loop ran in the window, and when the quiet ones last did."""
    ran: Counter[str] = Counter()
    failed: Counter[str] = Counter()
    last: dict[str, date] = {}
    for row in rows:
        try:
            when = datetime.fromisoformat(row.at).date()
        except ValueError:
            continue  # an unreadable row says so in the log; it has no day here
        loop = row.loop.removeprefix("loop: ")
        last[loop] = max(last.get(loop, when), when)
        if start <= when <= today:
            ran[loop] += 1
            failed[loop] += row.outcome == FAILED
    used = [
        f"{loop} {ran[loop]}" + (f" ({failed[loop]} failed)" if failed[loop] else "")
        for loop in LOOPS
        if ran[loop]
    ]
    quiet = [
        f"{loop} ({'last ' + _day(last[loop]) if loop in last else 'never'})"
        for loop in LOOPS
        if not ran[loop]
    ]
    lines = [f"loops rendered: {' · '.join(used) or 'none'}"]
    if quiet:
        lines.append(f"  not run: {' · '.join(quiet)}")
    return lines


def _first_day(job: str, files: Iterable[str]) -> date | None:
    """The earliest day ``job`` left any file for: before it, it was not installed."""
    named = re.compile(rf"^{re.escape(job)}-(\d{{4}}-\d{{2}}-\d{{2}})\.")
    days = [m.group(1) for name in files if (m := named.match(name))]
    return date.fromisoformat(min(days)) if days else None


def _files(runs: Path) -> dict[str, Path] | None:
    try:
        return {path.name: path for path in runs.iterdir()}
    except OSError:
        return None


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _tries(text: str) -> int:
    try:
        return max(int(text), 1)
    except ValueError:
        return 1  # the file exists, so the gate tried at least once


def _day(day: date) -> str:
    return f"{day:%a} {day.day} {day:%b}".lower()


def _as_day(row: Any) -> date | None:
    try:
        return date.fromisoformat(str(row.get("day", ""))) if isinstance(row, Mapping) else None
    except ValueError:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m daydag.soak")
    parser.add_argument("command", choices=("shipped", "report"))
    parser.add_argument("--log", required=True, help="the event log, events.db")
    parser.add_argument("--day", type=date.fromisoformat, help="default: today")
    parser.add_argument("--days", type=int, default=DAYS, help="the window, ending --day")
    parser.add_argument("--runs", type=Path, default=RUNS, help="the jobs' per-day files")
    args = parser.parse_args(argv)
    events = EventLog.open(args.log)
    day = args.day or date.today()
    if args.command == "shipped":
        shipped(events, day)
        print(f"shipped {day}")
    else:
        print(report(events, args.runs, today=day, days=args.days))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
