"""The run log (issue #26): the only thing that makes a silent failure diagnosable.

There is no platform observability behind this agent. SPEC section 7 states the
consequence plainly: *the failure mode is Nitin noticing a brief didn't arrive*.
By then the run is over, the process is gone, and nothing anywhere says which
source went quiet. The run log is the record that survives that.

So every test here is written against one of the three ways such a record is
useless:

1. **It says a source was skipped without saying which, or why.** "some sources
   were unavailable" sends the reader to check all eight by hand, which is the
   work the log exists to save.
2. **It only records successes.** A log that writes its row at the end of a
   clean run is missing exactly the runs anybody would ever read it for.
3. **It ends up in the vault.** Five scheduled loops appending to one
   iCloud-synced markdown file with no locking is a lost update, which is the
   reason ARCHITECTURE splits the stores at all.

The rows are records written out by hand rather than rendered text, and the
clock is injected, because a report that cannot be reproduced byte-for-byte in a
test is a report nobody can assert anything about.
"""

from __future__ import annotations

import ast
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from daydag import runlog as runlog_module
from daydag.call_notes import CHASED
from daydag.runlog import (
    AUTH,
    DEGRADED,
    FAILED,
    NOT_CONNECTED,
    OK,
    OVERFLOW,
    REACHED,
    RUN,
    SKIPPED,
    UNCHECKED,
    UNREADABLE,
    RunLog,
    RunRow,
)
from daydag.state import EventLog

PT = timezone(timedelta(hours=-7))
SIX_FORTY = datetime(2026, 9, 8, 6, 40, tzinfo=PT)


@pytest.fixture
def log():
    """A real event log, in memory. It is SQLite in production too."""
    return EventLog(sqlite3.connect(":memory:"))


@pytest.fixture
def clock():
    """A clock the test drives, so a timestamp assertion is exact rather than fuzzy.

    A stamp read off the wall clock is non-deterministic and therefore
    unassertable. The stamp has to happen somewhere, so it happens here,
    injected.
    """
    ticks = iter(SIX_FORTY + timedelta(minutes=n) for n in range(0, 600))
    return lambda: next(ticks)


@pytest.fixture
def runlog(log, clock):
    return RunLog(log, clock=clock)


# --------------------------------------------------------------------------
# fixtures: rows written out by hand, in the shape `Run.observe` takes
# --------------------------------------------------------------------------


def _row(name, source, status=REACHED, reason="", detail=""):
    """One source's row: the five text fields a caller hands the run log."""
    return {"name": name, "source": source, "status": status, "reason": reason, "detail": detail}


#: A healthy run, one row per check, in report order: eight sources that
#: answered and one that was never connected. Captured from the retired `smoke`
#: pre-flight's `as_rows()` and inlined, so the log is fed exactly the rows it
#: was fed before that module went.
HEALTHY_ROWS = (
    _row("calendar", "calendar", detail="one day of events"),
    _row("gmail", "gmail", detail="gemini notes by sender and the meeting notes label"),
    _row("slack", "slack", detail="one id resolved"),
    _row("notion", "notion", detail="the authenticated user"),
    _row("jira", "jira", detail="issues from a bounded jql on the live project"),
    _row("github api", "github", detail="the api answering for this account"),
    _row("github mirror", "github", detail="one mirror fetched"),
    _row("databricks", "databricks", detail="select 1 answering with 1"),
    _row(
        "granola",
        "granola",
        NOT_CONNECTED,
        detail="not wired up on purpose, the gemini notes cover the corpus",
    ),
)

#: Three skips, each as `(reason, detail)`: the word that says why the source
#: was not reached, and the one line kept about it.
UNAUTHORIZED = (AUTH, "401 unauthorized")
OVERFLOWED = (OVERFLOW, "response exceeds output limit")
#: Expired Databricks OAuth, which arrives as a complaint about the output's
#: schema. The reason is still `auth`, and the detail carries the fix.
SCHEMA_TRAP = (
    AUTH,
    "outputSchema missing; expired oauth reads exactly like this, "
    "so re-run the workspace login first",
)


def _rows(**skipped):
    """The healthy rows, with each source named here skipped instead.

    A skip is given as `(reason, detail)` and replaces that source's row in
    place, so the order never moves.
    """
    unknown = set(skipped) - {row["name"] for row in HEALTHY_ROWS}
    assert not unknown, f"no such row: {sorted(unknown)}"
    rows = []
    for row in HEALTHY_ROWS:
        if row["name"] in skipped:
            reason, detail = skipped[row["name"]]
            row = {**row, "status": SKIPPED, "reason": reason, "detail": detail}
        rows.append(dict(row))
    return rows


# --------------------------------------------------------------------------
# 1. one row per run, in the log outside the vault
# --------------------------------------------------------------------------


def test_a_run_appends_exactly_one_row(runlog, log):
    """One row per run. Not one per source - that is a trace, and nobody reads it."""
    runlog.record("morning brief", _rows())
    runlog.record("noon chaser", _rows())

    rows = log.recorded(RUN)
    assert len(rows) == 2
    assert [row["loop"] for row in rows] == ["morning brief", "noon chaser"]


def test_the_row_carries_the_four_fields_the_spec_names(runlog):
    """`timestamp · loop · sources reached · sources skipped`, verbatim from SPEC 7."""
    row = runlog.record("morning brief", _rows(jira=UNAUTHORIZED))

    assert row.at == SIX_FORTY.isoformat()
    assert row.loop == "morning brief"
    assert "calendar" in row.reached
    assert [skip.name for skip in row.skipped] == ["jira"]


def test_the_timestamp_comes_from_the_injected_clock(log):
    """Pinned time, exact assertion. A test that cannot control time flakes."""
    frozen = RunLog(log, clock=lambda: SIX_FORTY)
    assert frozen.record("morning brief", _rows()).at == "2026-09-08T06:40:00-07:00"


def test_two_runs_of_the_same_loop_are_both_kept(runlog, log):
    """Append, never overwrite. Yesterday's run is how you see when this started."""
    first = runlog.record("morning brief", _rows())
    second = runlog.record("morning brief", _rows(jira=UNAUTHORIZED))

    kept = [RunRow.from_payload(payload) for payload in log.recorded(RUN)]
    assert [row.at for row in kept] == [first.at, second.at]
    assert kept[0].skipped == () and [s.name for s in kept[1].skipped] == ["jira"]


def test_a_row_survives_the_round_trip_through_sqlite(tmp_path, clock):
    """The log is read back by a later process, which is the only time it matters."""
    path = tmp_path / "events.db"
    written = RunLog(EventLog.open(path), clock=clock).record(
        "morning brief", _rows(jira=UNAUTHORIZED)
    )

    reread = RunRow.from_payload(EventLog.open(path).recorded(RUN)[0])
    assert reread == written, "a row that does not survive json is not a record"


# --------------------------------------------------------------------------
# 2. a skipped source is NAMED, with its reason
# --------------------------------------------------------------------------


def test_a_skipped_source_is_named_with_its_reason(runlog):
    """The whole point. "couldn't check jira (auth)" beats "some sources failed"."""
    row = runlog.record(
        "morning brief",
        _rows(jira=UNAUTHORIZED, databricks=SCHEMA_TRAP),
    )

    named = {skip.name: skip for skip in row.skipped}
    assert set(named) == {"jira", "databricks"}
    assert named["jira"].reason == AUTH
    assert named["databricks"].reason == AUTH
    assert named["jira"].detail, "a reason without a detail is half a diagnosis"


def test_no_source_is_dropped_between_the_rows_and_the_run_row(runlog):
    """Every check that ran is accounted for under exactly one heading.

    A source that appears in neither list is a source nobody knows went
    unchecked, which is indistinguishable from one that answered.
    """
    rows = _rows(jira=UNAUTHORIZED)
    row = runlog.record("morning brief", rows)

    accounted = {*row.reached, *(skip.name for skip in row.skipped), *row.not_connected}
    assert accounted == {check["name"] for check in rows}


def test_an_unrecognised_status_is_refused_rather_than_dropped(runlog):
    """Fail loudly. A row silently binned is the failure this module exists to stop."""
    with pytest.raises(ValueError, match="invented"):
        runlog.record(
            "morning brief",
            [{"name": "jira", "source": "jira", "status": "invented", "reason": "", "detail": ""}],
        )


def test_a_row_with_no_check_name_is_refused_the_same_way(runlog):
    """The name is the key the row is filed under, so a missing one loses it.

    Refused with a message rather than a bare `KeyError`, which says nothing
    about what was wrong with it.
    """
    with pytest.raises(ValueError, match="no check name"):
        runlog.record("morning brief", [{"source": "jira", "status": REACHED}])


def test_a_malformed_row_still_leaves_a_run_row_behind(runlog, log):
    """Write, then raise. The loud error must not cost the record of the run.

    The bad case is a caller already in an `except`, recording the failure that
    brought it there: refusing the append loses that failure too, and the run
    goes down with no trace at all - the exact silence this module is for.
    """
    good = {
        "name": "calendar",
        "source": "calendar",
        "status": REACHED,
        "reason": "",
        "detail": "one day of events",
    }
    with pytest.raises(ValueError, match="no check name"):
        runlog.record(
            "morning brief",
            [good, {"source": "jira", "status": REACHED}],
            failure=RuntimeError("mirror fetch died"),
        )

    (payload,) = log.recorded(RUN)
    row = RunRow.from_payload(payload)
    assert row.outcome == FAILED
    assert row.reached == ("calendar",), "the rows it did read are still kept"
    assert "mirror fetch died" in row.failure, "and so is the failure it came to record"
    assert "no check name" in row.failure


@pytest.mark.parametrize(
    "bad_rows",
    [
        pytest.param(["not a record"], id="a list of strings"),
        pytest.param(42, id="not iterable at all"),
        pytest.param([{"name": 5, "status": REACHED}], id="a name that is not text"),
    ],
)
def test_any_malformed_input_still_leaves_a_run_row_behind(runlog, log, bad_rows):
    """`rows` is whatever the caller passed, and it can fail in more ways than one.

    Handing over something that is not iterable raises `TypeError` from the
    iteration, a list of strings raises `AttributeError`. Catching only the
    shape you thought of writes no row at all.
    """
    with pytest.raises(Exception):  # noqa: B017 - the type is the caller's, the row is the point
        runlog.record("morning brief", bad_rows, failure=RuntimeError("mirror fetch died"))

    (payload,) = log.recorded(RUN)
    row = RunRow.from_payload(payload)
    assert row.outcome == FAILED
    assert "mirror fetch died" in row.failure


def test_a_deliberately_unconnected_source_is_not_reported_as_a_failure(runlog):
    """Granola was never wired up. Reporting it as an outage sends someone to fix
    it every morning for the rest of time - the row says so, and the log agrees."""
    row = runlog.record("morning brief", _rows())

    assert "granola" in row.not_connected
    assert "granola" not in [skip.name for skip in row.skipped]
    assert row.outcome == OK, "a source nobody connected is not a degraded run"


def test_a_run_with_a_skip_is_degraded_not_ok(runlog):
    row = runlog.record("morning brief", _rows(gmail=UNAUTHORIZED))
    assert row.outcome == DEGRADED
    assert row.outcome in (OK, DEGRADED), "degrading is guardrail 6 working, not the run failing"


def test_a_run_that_observed_no_source_is_not_a_successful_run(runlog):
    """A loop that bailed before observing anything, or swallowed its own error.

    Otherwise it is identical to a healthy run in every field a reader checks,
    and "the agent last ran fine at 6:40" becomes a claim made by a run that
    read nothing at all.
    """
    row = runlog.record("morning brief", [])

    assert row.outcome == UNCHECKED
    assert row.outcome not in (OK, DEGRADED)


def test_a_run_of_nothing_but_unconnected_sources_is_not_a_successful_run(runlog):
    """Rows arrived, and every one of them read nothing.

    Counting observations rather than answers scores this `OK`. A caller whose
    every row is `not connected` reaches it, and so does a run the day a second
    connector is parked as unwired during a migration.
    """
    row = runlog.record(
        "morning brief",
        [
            {
                "name": "granola",
                "source": "granola",
                "status": NOT_CONNECTED,
                "reason": "",
                "detail": "not wired up on purpose",
            }
        ],
    )

    assert row.not_connected == ("granola",)
    assert row.outcome == UNCHECKED


# --------------------------------------------------------------------------
# 3. a run that fails partway still writes its row
# --------------------------------------------------------------------------


def test_a_run_that_fails_partway_still_writes_its_row(runlog, log):
    """The runs worth reading the log for are exactly the ones that did not finish."""
    with pytest.raises(RuntimeError, match="mirror fetch died"):
        with runlog.run("morning brief") as run:
            run.observe(_rows(jira=UNAUTHORIZED))
            raise RuntimeError("mirror fetch died")

    (payload,) = log.recorded(RUN)
    row = RunRow.from_payload(payload)
    assert row.outcome == FAILED
    assert row.outcome not in (OK, DEGRADED)
    assert "mirror fetch died" in row.failure


def test_the_partial_row_keeps_what_was_reached_before_the_failure(runlog):
    """Half a run is still evidence. Which half is the diagnosis."""
    with pytest.raises(RuntimeError):
        with runlog.run("morning brief") as run:
            run.observe(_rows(jira=UNAUTHORIZED))
            raise RuntimeError("mirror fetch died")

    row = runlog.rows()[-1]
    assert "calendar" in row.reached
    assert [skip.name for skip in row.skipped] == ["jira"]


def test_the_failure_propagates_after_it_is_recorded(runlog):
    """Recording is not handling. A swallowed failure is a silent failure again."""
    with pytest.raises(ZeroDivisionError):
        with runlog.run("morning brief"):
            raise ZeroDivisionError("division by zero")

    assert runlog.rows()[-1].outcome == FAILED


def test_a_run_that_dies_before_probing_anything_still_leaves_a_row(runlog, log):
    """Nothing observed is itself the finding: the run never got as far as a source."""
    with pytest.raises(RuntimeError):
        with runlog.run("morning brief"):
            raise RuntimeError("config missing")

    row = RunRow.from_payload(log.recorded(RUN)[0])
    assert row.reached == () and row.skipped == ()


def test_a_clean_run_through_the_context_manager_writes_one_ok_row(runlog, log):
    with runlog.run("morning brief") as run:
        run.observe(_rows())

    (payload,) = log.recorded(RUN)
    assert RunRow.from_payload(payload).outcome == OK


def test_a_stack_trace_is_trimmed_to_something_a_line_can_carry(runlog):
    with pytest.raises(RuntimeError):
        with runlog.run("morning brief"):
            raise RuntimeError("boom " * 200)

    assert len(runlog.rows()[-1].failure) <= 200, "a run log row is a line, not a traceback"


def test_a_loop_name_is_bounded_like_every_other_word_on_the_line(runlog):
    """`loop` comes straight from `record`/`run`, and nothing trimmed it.

    `RunRow.unreadable` trims the same field on the degraded-read path, so this
    was one path capped and its twin not - and the uncapped one is the live
    write. The newline matters more than the length: a report that lists the
    loops breaks on one.
    """
    runlog.record("morning\nbrief " + "X" * 2000, [])

    row = runlog.rows()[-1]
    assert len(row.loop) <= runlog_module.FAILURE_LIMIT
    assert "\n" not in row.loop


def test_a_check_name_is_bounded_too(runlog):
    """Same gap as the loop name: a skip's name is caller-supplied text."""
    runlog.record(
        "morning brief",
        [{"name": "jira\n" + "Y" * 2000, "source": "jira", "status": "skipped", "reason": "auth"}],
    )

    skip = runlog.rows()[-1].skipped[0]
    assert len(skip.name) <= runlog_module.FAILURE_LIMIT
    assert "\n" not in skip.name


def test_a_later_observation_of_the_same_source_replaces_the_earlier_one(runlog):
    """A source re-probed and now answering is reached, not both at once."""
    with runlog.run("morning brief") as run:
        run.observe(_rows(slack=UNAUTHORIZED))
        run.observe(_rows())

    row = runlog.rows()[-1]
    assert row.skipped == ()
    assert "slack" in row.reached
    assert row.reached.count("slack") == 1


# --------------------------------------------------------------------------
# 4. the log is the record; nothing here reaches the vault
# --------------------------------------------------------------------------


def test_a_run_row_is_not_a_chase_item(runlog, log):
    """`chase_items` is what feeds State.md. A run row must be invisible to it."""
    runlog.record("morning brief", _rows())
    assert log.chase_items() == []


def test_a_damaged_run_row_cannot_blank_the_chase_list(runlog, log):
    """The two readers share one table, and the run log is its busiest writer.

    `chase_items` feeds `update_state`, so a torn run payload raising out of the
    decode would take `State.md` down wholesale - over a row that has nothing to
    do with the chase list at all.
    """
    log.record(
        CHASED,
        sensitivity="normal",
        key="CDI-596",
        owner="VP-Data",
        ask="cutover rehearsal",
        day=1,
    )
    log._db.execute("INSERT INTO events (kind, payload) VALUES (?, ?)", (RUN, '{"at": "2026-'))
    log._db.commit()

    assert [item["key"] for item in log.chase_items()] == ["CDI-596"]
    assert runlog.rows()[0].outcome == UNREADABLE


# --------------------------------------------------------------------------
# 6. the reader degrades: one bad row must not cost the whole history
# --------------------------------------------------------------------------


def test_a_row_this_version_cannot_parse_does_not_take_the_history_with_it(runlog, log):
    """Guardrail 6 across time. The schema moving is when somebody is reading."""
    runlog.record("morning brief", _rows())
    log.record(RUN, at="2026-09-08T07:00:00-07:00", loop="noon chaser", surprise="from the future")
    good = runlog.record("eod wrap", _rows())

    rows = runlog.rows()
    assert [row.outcome for row in rows] == [OK, UNREADABLE, OK]
    assert "could not be read" in rows[1].failure
    assert rows[1].outcome != FAILED, "it may well be a run that succeeded"
    assert rows[1].outcome not in (OK, DEGRADED), (
        "an unreadable row is neither a success nor a failed run"
    )
    assert rows[2] == good


def test_an_unreadable_rows_timestamp_is_kept_only_if_it_still_looks_like_one(runlog, log):
    """`at` on the unreadable path comes from a payload nobody could parse,
    and a schema that made it a record would print its `str()`, urls and all,
    as the time of the run.
    """
    log.record(RUN, at={"start": "https://example.invalid/?token=nope"}, loop="morning brief")
    log.record(RUN, at="2026-09-09T06:40:00-07:00", loop="morning brief", surprise="?")

    first, second = runlog.rows()
    assert first.at == "unknown time"
    assert second.at == "2026-09-09T06:40:00-07:00", "a real stamp is still worth keeping"


def test_a_skip_field_that_is_not_text_is_refused_on_the_way_in(runlog, log):
    """The write-side gate matches the read-side one.

    Gating only `name` let this serialise cleanly and come back `UNREADABLE` on
    every later read - a run that succeeded, reported forever as unparseable.
    """
    with pytest.raises(ValueError, match="reason that is not text"):
        runlog.record(
            "morning brief",
            [{"name": "jira", "source": "jira", "status": SKIPPED, "reason": None}],
        )

    assert runlog.rows()[0].outcome != UNREADABLE, "what it did write must stay readable"


def test_an_unreadable_row_keeps_the_loop_it_can_still_read(runlog, log):
    """Enough to say which loop lost a row, which is the diagnosis."""
    log.record(RUN, at="2026-09-08T07:00:00-07:00", loop="noon chaser", surprise="?")
    assert runlog.rows("noon chaser")[0].outcome == UNREADABLE


def test_a_list_a_newer_schema_enriched_is_caught_here_and_not_later(runlog, log):
    """The keys are all present, so only a type check catches this one.

    Left unchecked it parses, and then raises from inside a reader - well past
    the point where `rows` could have degraded it.
    """
    log.record(
        RUN,
        at="2026-09-08T07:00:00-07:00",
        loop="morning brief",
        outcome=OK,
        reached=[{"name": "calendar", "ms": 12}],
    )

    assert runlog.rows()[0].outcome == UNREADABLE


def test_a_payload_that_is_not_a_record_at_all_still_degrades(runlog, log):
    """The handler that exists to degrade must not raise on its own input class."""
    # Written under the public API, because `record` takes keywords and so can
    # only ever store a record. A future writer, or a hand-repaired row, has no
    # such manners - which is the whole reason the reader cannot assume one.
    log._db.execute("INSERT INTO events (kind, payload) VALUES (?, ?)", (RUN, "[1, 2, 3]"))
    log._db.commit()

    assert [row.outcome for row in runlog.rows()] == [UNREADABLE]
    assert runlog.rows("morning brief")[0].loop == "?", "it may be any loop's row"


def test_a_row_that_cannot_say_which_loop_it_was_still_breaks_the_silence(runlog, log):
    """The subtlest form of the clean-line failure.

    If the `loop` key is the one a newer schema moved, every new row would drop
    out of that loop's history, and the last readable row - from before the
    trouble started - would read as the latest with nothing saying otherwise.
    """
    good = runlog.record("morning brief", _rows())
    log.record(RUN, at="2026-09-09T06:40:00-07:00", loopname="morning brief", outcome=OK)

    rows = runlog.rows("morning brief")
    assert rows[0] == good
    assert rows[-1].outcome == UNREADABLE, "the unparseable row is still in the loop's history"


def test_a_payload_that_will_not_decode_degrades_like_any_other_bad_row(runlog, log):
    """A torn write. It raises from inside the read, before any row can be blamed."""
    good = runlog.record("morning brief", _rows())
    log._db.execute(
        "INSERT INTO events (kind, payload) VALUES (?, ?)", (RUN, '{"at": "2026-09-09", "loo')
    )
    log._db.commit()

    assert [row.outcome for row in runlog.rows()] == [OK, UNREADABLE]
    assert runlog.rows()[0] == good


def test_an_unreadable_last_row_is_not_reported_as_a_failed_run(runlog, log):
    """It may well have succeeded. All that is known is the row cannot be read."""
    good = runlog.record("morning brief", _rows())
    log.record(RUN, at="2026-09-08T07:00:00-07:00", loop="morning brief", surprise="?")

    rows = runlog.rows("morning brief")
    assert rows[-1].outcome == UNREADABLE and rows[-1].outcome != FAILED
    assert rows[0] == good


# --------------------------------------------------------------------------
# 7. a failure that says nothing is still a failure
# --------------------------------------------------------------------------


@pytest.mark.parametrize("blank", [RuntimeError(), RuntimeError("   "), RuntimeError("\n\t")])
def test_a_failure_with_no_message_is_not_scored_as_a_success(runlog, blank):
    """`str(RuntimeError())` is empty, and empty read as "no failure at all".

    The whitespace cases are the same bug one step later: `RuntimeError("   ")`
    is truthy, so a fallback applied before the trim never fires and the trim
    then produces the empty string anyway.
    """
    with pytest.raises(RuntimeError):
        with runlog.run("morning brief"):
            raise blank

    row = runlog.rows()[-1]
    assert row.outcome == FAILED
    assert row.failure == "RuntimeError", "the type is all there is, so it is what is kept"


def test_the_direct_form_treats_a_blank_failure_the_same_way(runlog):
    """`record` is the API a caller reaches for with `failure=str(exc)` in hand."""
    row = runlog.record("morning brief", _rows(), failure=str(RuntimeError()))
    assert row.outcome == OK, "an empty string genuinely means no failure was reported"

    passed_the_object = runlog.record("morning brief", _rows(), failure=RuntimeError())
    assert passed_the_object.outcome == FAILED
    assert passed_the_object.failure == "RuntimeError"


def test_a_whitespace_only_failure_is_reported_rather_than_swallowed(runlog):
    row = runlog.record("morning brief", _rows(), failure="   \n ")
    assert row.outcome == FAILED
    assert "no message" in row.failure


def test_the_direct_form_can_be_told_when_the_run_started(runlog):
    """So `at` means the same thing whichever API wrote the row."""
    row = runlog.record("morning brief", _rows(), started=SIX_FORTY)
    assert row.at == SIX_FORTY.isoformat()


# --------------------------------------------------------------------------
# 5. the row is built from rows, and reads like him
# --------------------------------------------------------------------------


def test_the_row_is_built_from_rows_and_never_from_rendered_text(runlog):
    """The handover note: the rows are the reusable part, not the text.

    Passing rows that no `render()` could have produced still works, which is
    the proof that nothing here parses a rendered block back.
    """
    row = runlog.record(
        "morning brief",
        [
            {
                "name": "calendar",
                "source": "calendar",
                "status": REACHED,
                "reason": "",
                "detail": "one day of events",
            }
        ],
    )
    assert row.reached == ("calendar",)


def test_the_module_reads_no_clock_of_its_own(runlog):
    """The clock is injected and nothing else supplies one: determinism.

    A module that can call `datetime.now()` will, and the test that was supposed
    to pin the timestamp starts passing for the wrong reason.

    Scanned as CODE, not as text. A substring scan of the whole file also
    fires on the module docstring's own usage example - and a contract that
    cannot be written down is worse documented for the sake of a cruder check.
    Docstrings and comments cannot call anything, so dropping them costs the
    guardrail nothing.
    """
    tree = ast.parse(Path(runlog_module.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            node.value = ast.Constant(value="")  # a docstring, not a call
    code = ast.unparse(tree)  # also drops every comment

    for banned in ("datetime.now", "utcnow", "time.time", "time.monotonic"):
        assert banned not in code, f"{banned} called in runlog.py - the clock is injected"
