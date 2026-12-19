"""The performance read: what the scheduled jobs and the loops left behind, said plainly.

The failure to guard against is the flattering one: a day with no run reading
as fine, a job counted before it existed, a crash with no reason given. Every
case here builds the files a real run leaves (`runs/<job>-<day>.*`, event-log
rows) and reads the report back.
"""

from __future__ import annotations

from datetime import date

import pytest

from daydag import soak
from daydag.state import EventLog

FRI = date(2026, 12, 18)
THU, WED, TUE, MON = (date(2026, 12, d) for d in (17, 16, 15, 14))


@pytest.fixture
def events(tmp_path):
    return EventLog.open(tmp_path / "events.db")


@pytest.fixture
def runs(tmp_path):
    folder = tmp_path / "runs"
    folder.mkdir()
    return folder


def _left(runs, name, text=""):
    (runs / name).write_text(text, encoding="utf-8")


def _read(events, runs, today=FRI, days=5):
    return soak.report(events, runs, today=today, days=days).splitlines()


def _line(lines, start):
    (hit,) = [line for line in lines if line.strip().startswith(start)]
    return hit


def test_a_posted_morning_counts_and_a_missed_one_says_why(events, runs):
    for day in (MON, TUE, WED, THU, FRI):
        _left(runs, f"morning-{day}.attempts", "1")
    for day in (MON, WED, THU, FRI):
        soak.shipped(events, day)
    _left(
        runs,
        f"morning-{TUE}.log",
        "== 2026-12-15 06:45:01 PST morning (post: yes)\n"
        "repos: 4 synced\n"
        "Claude Code is still loading your organization's settings.\n"
        "== 2026-12-15 06:46:10 PST done (exit 1)\n",
    )

    lines = _read(events, runs)

    assert _line(lines, "morning:") == "morning: posted 4 of 5 working days"
    assert _line(lines, "tue 15 dec") == (
        "  tue 15 dec: 1 try, exit 1 - Claude Code is still loading your organization's settings."
    )


def test_a_try_that_left_no_log_points_at_the_launcher_log(events, runs):
    _left(runs, f"morning-{FRI}.attempts", "3")

    assert _line(_read(events, runs), "fri 18 dec") == (
        "  fri 18 dec: 3 tries, no log (see runs/launchd.log)"
    )


def test_a_day_nothing_tried_is_not_read_as_fine(events, runs):
    _left(runs, f"morning-{MON}.attempts", "1")
    soak.shipped(events, MON)

    lines = _read(events, runs, today=THU, days=4)

    assert _line(lines, "morning:") == "morning: posted 1 of 3 working days"
    assert _line(lines, "tue 15 dec").endswith("didn't run")


def test_a_run_that_started_and_never_finished_says_so(events, runs):
    _left(
        runs,
        f"morning-{FRI}.log",
        "== 2026-12-17 06:45:01 PST morning (post: yes)\n"
        "== 2026-12-17 06:46:10 PST done (exit 0)\n"
        "== 2026-12-18 06:45:01 PST morning (post: yes)\n"
        "fetching mirrors\n",
    )

    assert (
        _line(_read(events, runs), "fri 18 dec")
        == "  fri 18 dec: never finished - fetching mirrors"
    )


def test_today_is_not_counted_before_its_run(events, runs):
    """A report read at 6am is not a missed morning."""
    _left(runs, f"morning-{THU}.attempts", "1")
    soak.shipped(events, THU)

    lines = _read(events, runs, today=FRI, days=1)

    assert _line(lines, "morning:") == "morning: posted 0 of 0 working days"


def test_weekends_and_days_before_a_job_existed_do_not_count(events, runs):
    _left(runs, f"sponsor-page-{THU}.done", "RESULT: no 1:1 on 2026-12-21")
    _left(runs, f"sponsor-page-{FRI}.attempts", "3")

    lines = _read(events, runs, days=14)

    assert _line(lines, "sponsor-page:") == "sponsor-page: finished 1 of 2 working days"
    assert _line(lines, "last, thu 17 dec") == "  last, thu 17 dec: RESULT: no 1:1 on 2026-12-21"


def test_a_long_last_line_is_clipped(events, runs):
    _left(runs, f"morning-{FRI}.log", "x" * 500 + "\n== 2026-12-18 06:46:10 PST done (exit 2)\n")

    hit = _line(_read(events, runs), "fri 18 dec")

    assert hit.startswith("  fri 18 dec: exit 2 - xxx") and hit.endswith("…")
    assert len(hit) < 160


def test_loops_show_use_in_the_window_and_when_the_quiet_ones_last_ran(events, runs):
    for at, loop, outcome in (
        ("2026-12-16T09:00:00-08:00", "loop: morning", "ok"),
        ("2026-12-17T09:00:00-08:00", "loop: morning", "failed"),
        ("2026-11-17T18:00:00-08:00", "loop: eod", "ok"),
        ("2026-09-20T13:58:00-07:00", "loop: week-ahead", "ok"),
    ):
        events.record("run", at=at, loop=loop, outcome=outcome, reached=[], failure="")

    lines = _read(events, runs)

    assert _line(lines, "loops rendered:") == "loops rendered: morning 2 (1 failed)"
    quiet = _line(lines, "not run:")
    assert "eod (last tue 17 nov)" in quiet and "chase (never)" in quiet
    assert "week-ahead" not in quiet, "a retired loop is not a quiet one"


def test_a_missing_runs_folder_is_a_line_not_a_crash(events, tmp_path):
    lines = _read(events, tmp_path / "nowhere")

    assert any(line.startswith("couldn't read") for line in lines)
    assert lines[-1].startswith(("loops rendered:", "  not run:"))


def test_shipped_is_the_row_the_morning_script_checks(events):
    """`scripts/morning.sh` queries this kind and payload by hand before posting."""
    soak.shipped(events, FRI)

    assert events.recorded("soak_shipped") == [{"day": "2026-12-18"}]


def test_the_cli_keeps_shipped_and_drops_the_gate(tmp_path, capsys):
    log = str(tmp_path / "events.db")

    assert soak.main(["shipped", "--log", log, "--day", "2026-12-18"]) == 0
    assert soak.main(["report", "--log", log, "--runs", str(tmp_path), "--day", "2026-12-18"]) == 0
    assert "daydag, last 14 days" in capsys.readouterr().out
    for retired in ("note", "folded"):
        with pytest.raises(SystemExit):
            soak.main([retired, "an edit", "--log", log])
