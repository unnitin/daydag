"""One row per run, so a silent failure is diagnosable after the fact.

USING IT
    log = RunLog(EventLog.open(path), clock=lambda: datetime.now(UTC))

    with log.run("loop: morning") as run:   # writes a row either way, re-raises
        run.observe(rows)

    log.record("loop: morning", rows, started=began)  # run already over
    log.rows()                               # oldest first; `daydag.soak report` reads it

    row.outcome in (OK, DEGRADED, UNCHECKED, FAILED, UNREADABLE)

    `rows` is one record per source, every field text:
        {"name": "jira", "source": "jira", "status": SKIPPED,
         "reason": AUTH, "detail": "401 unauthorized"}
    `status` is REACHED, SKIPPED or NOT_CONNECTED; any other is refused.
    `reason` says why a row was skipped.

CONTRACTS - break one and the guarantee is gone
    1. Rows live in the event log, never in the vault.
    2. Keep loop names literal. A name derived from a meeting title puts that
       title into every report that lists the loops.
    3. Feed it rows, never rendered report text. Parsing your own output makes
       the report's wording load-bearing.
    4. Pass the exception, not `str(exc)`. `str(RuntimeError())` is empty, and an
       empty failure scores the run as a success.
    5. The clock is injected, because a stamped row is otherwise unassertable.

WHY IT EXISTS
    There is no platform observability behind this agent, and SPEC section 7
    accepts the consequence: the failure mode is Nitin noticing a brief did not
    arrive. By then the process is gone and nothing says whether the run
    started, which source went quiet, or whether it died halfway. This is the
    only record that outlives the run, written to be read once, months later, by
    someone asking what happened on the 8th.

    `rows` degrades rather than raises. A payload from a newer schema becomes
    one UNREADABLE row, because the moment the schema moved is exactly the
    moment somebody is reading the history.

    The `State.md` projection and the `last_run` readers never had a caller and
    retired on 2026-12-18 (tag `pre-value-pass-2026-12-18`); `daydag.soak
    report` is the reader.

KNOWN LIMIT
    A process killed hard - SIGKILL, laptop shut - never reaches the recording
    code and leaves no row. So absence of a row is itself a finding: the
    scheduled jobs' own run files say whether one started.

    The rows this package writes are `REACHED` rows: `run.render` observes one
    for the loop it rendered. A source a brief could not check is named in the
    push (`brief.Reader`) and is not on the run row. The skip words are for a
    caller that has a skip to report.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from daydag.voice import clipped

if TYPE_CHECKING:  # pragma: no cover - import cycle only matters to type checkers
    from daydag.state import EventLog

#: The event-log `kind` every run row is written under. One kind, so a reader
#: can pull the run history without knowing which loops ever existed.
RUN = "run"

# -- what a row says about one source ---------------------------------------
#
# The words a row handed to `Run.observe` carries: a status on every row, a
# reason on a skipped one. This module owns them; `run` imports
# `REACHED` from here for the rows they write. They were the `smoke`
# pre-flight's words until it was retired with no caller, and the strings are
# unchanged so a row already in the log reads the same.

# -- statuses ---------------------------------------------------------------

REACHED = "reached"
SKIPPED = "skipped"
#: Not a failure. Granola was deliberately never wired up, and reporting it as
#: an outage sends someone to fix it every morning for the rest of time.
NOT_CONNECTED = "not connected"

# -- skip reasons -----------------------------------------------------------

#: Nothing was asked of this source at all, so there is no answer to judge.
NO_PROBE = "no probe"
AUTH = "auth"
#: The answer was too big to arrive. The expensive case: it looks like silence.
OVERFLOW = "overflow"
#: It answered, and the answer is not what this source looks like when it works.
SHAPE = "shape"
#: A mirror could not be fetched. Deliberately distinct from an API failure -
#: one is fixed with `gh auth`, the other with a clone on disk, and reporting
#: either as "github is down" sends the reader to the wrong place.
FETCH = "fetch"
#: The source failed and none of the reasons above says how. Named apart from
#: the run outcome `FAILED` below, which is the same word about a different
#: thing: this is why one source was skipped, that is how a whole run ended.
SKIP_FAILED = "failed"

# -- run outcomes -----------------------------------------------------------

#: Every source that is connected at all answered.
OK = "ok"
#: The run finished and shipped, with at least one source named as unreachable.
#: Guardrail 6 working, not the run failing.
DEGRADED = "degraded"
#: The run raised before it finished. The row is what it managed to learn first.
FAILED = "failed"
#: The run reported no failure and also never observed a single source. Not `OK`:
#: a loop that bailed before it observed anything, or that swallowed its own
#: connector error and forgot to report it, looks identical to a healthy one
#: otherwise - and "the agent last ran successfully at 6:40" would then be a
#: lie told by a run that read nothing.
UNCHECKED = "unchecked"
#: A row in the log that this version of the code cannot parse. Not an outcome
#: any run produces - it is what a *reader* reports when the schema has moved
#: under it, so one bad row degrades instead of taking the history with it.
UNREADABLE = "unreadable"

#: A failure trimmed to something one line can carry. A run row is read in a
#: list of run rows; a pasted traceback makes the whole list unreadable, and the
#: traceback itself was never in the log to begin with.
FAILURE_LIMIT = 160

#: A failure that was reported without saying anything. Better than the empty
#: string, which is indistinguishable from no failure at all.
UNSTATED = "failure reported with no message"

_STATUSES = (REACHED, SKIPPED, NOT_CONNECTED)

#: The loop of a row whose `loop` field could not be read. Not a real loop: it
#: means "some loop ran and this row cannot say which", and it is never itself
#: reported as a loop - such a row is folded into every real loop's history.
UNKNOWN_LOOP = "?"

#: The timestamp of a row whose `at` could not be read. Its own sentinel: a row
#: that cannot say *when* and a row that cannot say *which loop* are different
#: unknowns, and sharing one marker renders "? · ?" and reads like a bug.
UNKNOWN_AT = "unknown time"


def _one_line(text: str) -> str:
    """This module's budget, applied by the shared collapse-then-clip.

    The mechanism is `voice.clipped`; what is local is `FAILURE_LIMIT`, which
    is a run log line's budget and nobody else's. This was a third hand-rolled
    copy of `" ".join(text.split())[:cap]` - `brief` and the since-retired
    `smoke` had the other two, and they were consolidated for the same reason
    before it existed.
    """
    return clipped(text, FAILURE_LIMIT)


def _describe(failure: str | BaseException) -> str:
    """A failure as one line, however the caller reported it.

    Takes the exception itself as well as a string, because the natural call -
    `failure=str(exc)` - is empty for `RuntimeError()`, `KeyError()` and every
    other bare-arg exception, and a row whose failure field is blank is scored
    as a successful run. Passing the exception is the preferred form; a string
    that says nothing is turned into one that admits it rather than trusted.
    """
    if isinstance(failure, BaseException):
        # Trim FIRST, then fall back. `RuntimeError("   ")` is truthy, so
        # falling back on the raw string leaves the type name unused and the
        # trim then produces "" - a failed run scored as a clean one.
        return _one_line(str(failure)) or type(failure).__name__
    trimmed = _one_line(failure)
    return UNSTATED if failure and not trimmed else trimmed


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field} is {type(value).__name__}, not text")
    return value


#: What an ISO-8601 stamp is made of, and nothing else.
_STAMP_CHARS = frozenset("0123456789-:.+TZ ")


def _timestamp_or_unknown(value: Any) -> str:
    """A stored `at`, kept only if it still looks like a timestamp.

    Used on the unreadable path, where the payload is by definition one this
    version could not parse - so its `at` is arbitrary text, and a schema that
    made `at` a record would print its `str()`, urls and all, as a time.
    """
    if isinstance(value, str) and value and len(value) <= 40 and set(value) <= _STAMP_CHARS:
        return value
    return UNKNOWN_AT


def _names(value: Any, field: str) -> tuple[str, ...]:
    if not isinstance(value, list | tuple) or not all(isinstance(item, str) for item in value):
        raise TypeError(f"{field} is not a list of check names")
    return tuple(value)


@dataclass(frozen=True)
class Skip:
    """One source that was not reached, and why.

    The reason is what makes the row actionable: `auth` sends the reader to a
    login, `overflow` to the query, `fetch` to a clone on disk. Reporting all
    three as "unavailable" sends them to all three.

    A bare name is what a missing reason degrades to, not something this
    refuses. Nothing enforces a non-empty reason, because the enforcement would have to live in
    the caller, and a row that arrived without a reason is still worth logging
    as a skip that happened.
    """

    name: str
    source: str
    reason: str
    detail: str = ""


def _skip(entry: Any) -> Skip:
    """One stored skip, type-checked field by field.

    `Skip(**entry)` alone accepts any value types, so a skip of the wrong shape
    degrades the row to `UNREADABLE` like the rest.
    """
    if not isinstance(entry, Mapping):
        raise TypeError(f"a skip is {type(entry).__name__}, not a record")
    return Skip(
        name=_text(entry["name"], "skip name"),
        source=_text(entry["source"], "skip source"),
        reason=_text(entry["reason"], "skip reason"),
        detail=_text(entry.get("detail", ""), "skip detail"),
    )


@dataclass(frozen=True)
class RunRow:
    """One run: `timestamp · loop · sources reached · sources skipped`.

    Frozen, and every field either a string or a tuple of them, so the row that
    comes back out of SQLite compares equal to the one that went in.
    """

    #: When the run *started*, ISO-8601, from the caller's clock. Start rather
    #: than finish because that is the end a reader has in hand: the brief was
    #: due at 6:40 and never came.
    at: str
    loop: str
    outcome: str
    reached: tuple[str, ...] = ()
    skipped: tuple[Skip, ...] = ()
    #: Sources deliberately never wired up. Kept for the reader who wonders why
    #: a source is in neither list.
    not_connected: tuple[str, ...] = ()
    failure: str = ""

    def payload(self) -> dict[str, Any]:
        return {
            "at": self.at,
            "loop": self.loop,
            "outcome": self.outcome,
            "reached": list(self.reached),
            "skipped": [vars(skip) for skip in self.skipped],
            "not_connected": list(self.not_connected),
            "failure": self.failure,
        }

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> RunRow:
        """Rebuild a row. Raises on a payload this version cannot read.

        Strict on purpose, and strict about *types* rather than only about keys.
        A newer schema that enriches a list - `reached: [{"name": ..., "ms": 12}]`
        - parses fine if nothing checks, and then blows up later in a reader,
        well past the point where `rows` could have degraded it. Failing here
        is what makes the `UNREADABLE` fallback work at all.
        """
        return cls(
            at=_text(payload["at"], "at"),
            loop=_text(payload["loop"], "loop"),
            outcome=_text(payload["outcome"], "outcome"),
            reached=_names(payload.get("reached", ()), "reached"),
            skipped=tuple(_skip(entry) for entry in payload.get("skipped", ())),
            not_connected=_names(payload.get("not_connected", ()), "not_connected"),
            failure=_text(payload.get("failure", ""), "failure"),
        )

    @classmethod
    def unreadable(cls, payload: Mapping[str, Any]) -> RunRow:
        """A stand-in for a row this version of the code cannot parse.

        Guardrail 6 across time rather than across sources: one row written by a
        newer schema must not take `rows` down with it, because the moment the
        schema moved is exactly the moment somebody is reading the history. The
        row keeps its place in the sequence, says it cannot be read, and counts
        as neither a success nor a failed run.
        """
        # A payload that is not a record at all has no `.get`, and raising from
        # inside the handler that exists to degrade would take down the whole
        # history - the failure this fallback was added to prevent.
        fields = payload if isinstance(payload, Mapping) else {}
        loop = fields.get("loop")
        return cls(
            at=_timestamp_or_unknown(fields.get("at")),
            loop=_one_line(loop) if isinstance(loop, str) and loop else UNKNOWN_LOOP,
            outcome=UNREADABLE,
            failure="this row could not be read by this version",
        )


@dataclass
class Run:
    """A run in progress: what it has learned so far, before anything is written.

    Mutable and deliberately dumb. It collects rows and nothing else, so a
    loop can hand it one set and then a second after a retry without the log
    having to reconcile them.
    """

    loop: str
    at: str
    _seen: dict[str, Mapping[str, str]] = field(default_factory=dict)

    def observe(self, rows: Iterable[Mapping[str, str]]) -> None:
        """Take rows, one record per source. Callable more than once.

        Keyed by check name, last write winning: a source observed again and
        now answering is reached, not reached *and* skipped. Order is
        first-seen, so the order the caller gave is the order the row renders
        in.

        Raises:
            ValueError: a row with no text `name`, a `status` that is not one
                of the three, or a `source`, `reason` or `detail` that is not
                text.
        """
        for row in rows:
            name, status = row.get("name", ""), row.get("status", "")
            # Both checked, because both are the key to something: an unnamed
            # row cannot be filed under a source, and a row with an unknown
            # status cannot be filed under reached or skipped. Either way it
            # would vanish, and a source that vanished is the failure this
            # module exists to stop.
            if not name or not isinstance(name, str):
                # The type matters as much as the presence. A truthy non-string
                # name is accepted, stored, serialised - and then rejected by
                # the reader, so the row that was written successfully comes
                # back `UNREADABLE` forever.
                raise ValueError(f"a row carries no check name: {dict(row)!r}")
            if status not in _STATUSES:
                raise ValueError(
                    f"{name!r} carries status {status!r}; expected one of {', '.join(_STATUSES)}"
                )
            # The same fields `_skip` checks on the way back out. Gating only
            # `name` let a `reason=None` through: it serialised cleanly, and
            # then every read of that row came back `UNREADABLE` - a run that
            # succeeded, reported forever as one nobody can parse.
            for key in ("source", "reason", "detail"):
                if not isinstance(row.get(key, ""), str):
                    raise ValueError(f"{name!r} carries a {key} that is not text: {row[key]!r}")
            self._seen[name] = row

    def row(self, *, failure: str | BaseException = "") -> RunRow:
        """Freeze what has been observed into the row that gets written."""
        described = _describe(failure)
        by_status: dict[str, list[Mapping[str, str]]] = {status: [] for status in _STATUSES}
        for row in self._seen.values():
            by_status[row["status"]].append(row)

        skipped = tuple(
            Skip(
                # `Skip.line` already holds `reason` to the closed
                # vocabulary so a connector's own sentence cannot reach the
                # vault. The name printed beside it had no such guard.
                name=_one_line(row["name"]),
                source=_one_line(row.get("source", "")),
                reason=row.get("reason", ""),
                detail=row.get("detail", ""),
            )
            for row in by_status[SKIPPED]
        )
        if described:
            outcome = FAILED
        elif not by_status[REACHED] and not skipped:
            # Keyed off what was actually asked of a source, not off how many
            # rows arrived. A run whose every check is `not connected` observed
            # rows and read nothing, and scoring that `OK` is the healthy-looking
            # run that read nothing all over again - permanently, the day a
            # second source is parked as unwired.
            outcome = UNCHECKED
        elif skipped:
            outcome = DEGRADED
        else:
            outcome = OK
        return RunRow(
            at=self.at,
            # Trimmed here as `unreadable()` trims it on the degraded-read path:
            # one line, bounded, so a name with a newline in it cannot break a
            # report that lists the loops.
            loop=_one_line(self.loop),
            outcome=outcome,
            reached=tuple(row["name"] for row in by_status[REACHED]),
            skipped=skipped,
            not_connected=tuple(row["name"] for row in by_status[NOT_CONNECTED]),
            failure=described,
        )


class RunLog:
    """The run history, in the event log outside the vault.

    Reads and writes go through `EventLog`, so the run log inherits the store
    that already exists rather than introducing a second one. Nothing here
    touches the `DayDAG/` folder.
    """

    def __init__(self, log: EventLog, *, clock: Callable[[], datetime]) -> None:
        self._log = log
        self._clock = clock

    def _stamp(self, started: datetime | None = None) -> str:
        """When the run started, ISO-8601, from the caller's clock.

        ISO rather than an epoch because this is read by a human in six months,
        and it sorts lexicographically anyway.
        """
        return (started or self._clock()).isoformat()

    def _append(self, row: RunRow) -> RunRow:
        self._log.record(RUN, **row.payload())
        return row

    def record(
        self,
        loop: str,
        rows: Iterable[Mapping[str, str]] = (),
        *,
        started: datetime | None = None,
        failure: str | BaseException = "",
    ) -> RunRow:
        """Write one row for a run that is already over. Returns the row.

        Args:
            loop: which loop ran. Keep it a literal - see contract 2 in the
                module docstring.
            rows: one record per source, as `Run.observe` takes them. Anything
                else raises, and the row is still written before the raise.
            started: when the run BEGAN. Without it `at` is the moment this was
                called, which is a different meaning from `run`'s `at` - two
                loops using the two APIs would write one field two ways and
                their timestamps would differ by a run's duration.
            failure: the exception, preferably, not `str(exc)` - which is empty
                for `RuntimeError()` and scores the run as a success.

        Raises:
            Whatever iterating ``rows`` raises, AFTER writing a row that says
            so. Use `run` instead for a loop that might not reach this call.
        """
        run = Run(loop=loop, at=self._stamp(started))
        try:
            run.observe(rows)
        except Exception as bad:
            # Write, then raise - the same order `run` uses, and for the same
            # reason. A caller that reached here from its own `except` would
            # otherwise lose both rows: the malformed one it was told about, and
            # the failure it came here to record in the first place.
            #
            # `Exception`, not `ValueError`: `rows` is whatever the caller
            # passed. Handing over something that is not iterable raises
            # `TypeError` from the iteration, a list of strings raises
            # `AttributeError`, and a generator can raise anything at all
            # halfway through - every one of which wrote no row while this
            # caught the one shape it had thought of.
            # Both halves through `_describe`: `bad` can be a bare `TypeError()`
            # too, and interpolating it raw records "brief died; " - the exact
            # blank-failure problem, one operand over.
            described, why = _describe(failure), _describe(bad)
            self._append(run.row(failure=f"{described}; {why}" if described else why))
            raise
        return self._append(run.row(failure=failure))

    @contextmanager
    def run(self, loop: str) -> Iterator[Run]:
        """Run a loop and write its row either way. Yields a `Run` to observe into.

            with log.run("morning brief") as run:
                run.observe(rows)

        ``at`` is stamped on ENTRY, so it is the run's start time.

        A raise from the body is recorded and then RE-RAISED - recording is not
        handling, and swallowing here would turn a loud failure back into a
        silent one. `BaseException`, so a cancelled or interrupted scheduled run
        still leaves a row.

        Prefer this over `record` whenever the body might not finish: a `record`
        at the end of a block is skipped by the exception, and the runs that
        never finished are exactly the ones this log exists for.
        """
        run = Run(loop=loop, at=self._stamp())
        try:
            yield run
        except BaseException as failure:
            self._append(run.row(failure=failure))
            raise
        self._append(run.row())

    # -- reading it back --------------------------------------------------

    def rows(self, loop: str | None = None) -> list[RunRow]:
        """Every run row, oldest first, optionally for one loop.

        A payload this version cannot parse becomes an `UNREADABLE` row rather
        than an exception - see `RunRow.unreadable`.

        A row whose *loop* could not be read is returned for every loop asked
        for, because it might be that loop's. Filtering it out is how a dead
        loop keeps rendering a clean line: the rows that would have said so are
        the ones that stopped parsing, and the last readable row - from before
        the trouble started - answers in their place.
        """
        rows = []
        for payload in self._log.recorded(RUN):
            try:
                rows.append(RunRow.from_payload(payload))
            except (KeyError, TypeError, AttributeError, ValueError):
                rows.append(RunRow.unreadable(payload))
        return [row for row in rows if loop is None or row.loop in (loop, UNKNOWN_LOOP)]
