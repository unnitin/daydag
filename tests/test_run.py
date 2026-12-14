"""The two-phase contract that makes the package runnable.

Python cannot call an MCP connector - the agent can. So a loop runs in two
halves with the fetch in between:

    plan(loop)  ->  the bounded queries      [python]
                    the agent runs them      [MCP]
    render(loop, payloads)  ->  the push     [python]

That is not a workaround for the injection design, it IS the injection design
with a name: every module already took its world as an argument, and nothing
had yet supplied one. It also keeps the connector tripwire true - no client
enters the package, because the package never fetches.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import pytest

from daydag import brief, recipes, run
from daydag.call_notes import CHASED
from daydag.config import Identities
from daydag.state import StateFolder

MONDAY = datetime(2026, 9, 7, 6, 40, tzinfo=UTC)

#: 06:40 PACIFIC on the same Monday - the hour a morning brief actually runs.
#: `MONDAY` above is 06:40 UTC, which is the previous EVENING in Pacific, and
#: the tests that use it are specifically about that convention. A test whose
#: payload carries Sep 7 events needs a clock whose Pacific day is Sep 7 too,
#: or it asserts on a brief for a day those events do not belong to - which is
#: what these did, silently, while `_Payloads.calendar` served any window from
#: one bucket and hid the mismatch.
MONDAY_PT = datetime(2026, 9, 7, 13, 40, tzinfo=UTC)


@pytest.fixture
def identities(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        f"SLACK_USER_PRINCIPAL=UPRINCIPAL1\nEMAIL_PRINCIPAL=principal@x.com\n"
        f"VAULT_ROOT={tmp_path / 'vault'}\n",
        encoding="utf-8",
    )
    (tmp_path / "vault" / "Weekly Notes").mkdir(parents=True)
    return Identities.from_file(env)


# --------------------------------------------------------------------------
# plan: what to fetch, bounded
# --------------------------------------------------------------------------


def test_the_plan_names_every_source_the_loop_reads(identities):
    plan = run.plan("morning", now=MONDAY, identities=identities)

    assert {step.source for step in plan.steps} == {"calendar", "slack", "gmail", "vault"}


def test_every_slack_search_step_orders_by_its_own_fields(identities, tmp_path):
    """#183: four call shapes, four behaviours, on the same night. The one that
    works passes the query bare and the order as the tool's parameters."""
    morning = run.plan("morning", now=MONDAY_PT, identities=identities)
    evening = run.plan("eod", now=datetime(2026, 9, 7, 23, 40, tzinfo=UTC), identities=identities)
    searches = [
        step
        for step in (*morning.steps, *evening.steps)
        if step.source in {"slack", "slack_sent", "slack_sweep"} and "query" in step.detail
    ]

    assert len(searches) >= 3
    for step in searches:
        detail = step.detail
        assert "sort" not in detail["query"], detail["query"]
        assert (detail["sort"], detail["sort_dir"]) == ("timestamp", "desc")
        assert detail == {
            **detail,
            **recipes.slack_fields(detail["query"], after=detail.get("after")),
        }
        for field in ("`keywords`", "`filters`", "`sort`/`sort_dir`", "`after`"):
            assert field in step.how, f"the step does not name {field}"
        assert "no such field" in step.how and "Never put sort" in step.how
    overnight = next(step for step in morning.steps if step.source == "slack")
    assert overnight.detail["keywords"] == ["<@UPRINCIPAL1>"], "the mention is a keyword"
    assert overnight.detail["filters"].startswith("after:")
    assert overnight.detail["after"] == int(overnight.detail["min_ts"]), "the cutoff, server-side"


def test_the_calendar_step_is_one_day_never_a_range(identities):
    """SPEC's measured rule: a 5-day pull returned 156,681 chars and never
    arrived. The plan carries the same bound the recipe does, so an agent
    following it cannot widen the window by accident."""
    plan = run.plan("morning", now=MONDAY, identities=identities)

    calendar = [step for step in plan.steps if step.source == "calendar"]

    assert len(calendar) == 1
    # The PRINCIPAL's day, not the runner's. 06:40 UTC is the previous evening
    # in Pacific, and `brief` renders that Pacific day - so a plan keyed off
    # `now.date()` fetched one day while the brief reported another, every run
    # between 5pm and midnight Pacific.
    assert calendar[0].detail["day"] == "2026-09-06"


def test_the_slack_step_carries_a_resolved_id_never_a_display_name(identities):
    """`from:@someone` does not fail in Slack search, it silently matches
    nothing - which is the whole reason ids are resolved before the query is
    built rather than after it comes back empty."""
    plan = run.plan("morning", now=MONDAY, identities=identities)

    (slack,) = [step for step in plan.steps if step.source == "slack"]

    query = slack.detail["query"]

    # `<@Uxxxx>` is Slack's id-mention syntax, so an `@` is expected. What must
    # be absent is the DISPLAY-NAME form - `from:@someone` - which does not
    # fail, it silently matches nothing.
    assert "UPRINCIPAL1" in query
    assert "from:@" not in query


def test_an_unknown_loop_is_refused_with_the_ones_that_exist(identities):
    with pytest.raises(run.RunError) as bad:
        run.plan("mornign", now=MONDAY, identities=identities)

    assert "morning" in str(bad.value), "the refusal names what it accepts"


def test_the_plan_round_trips_through_json(identities):
    """The agent reads this off stdout and writes payloads back, so it has to
    survive a serialise/parse with nothing lost."""
    plan = run.plan("morning", now=MONDAY, identities=identities)

    reloaded = json.loads(json.dumps(plan.to_dict()))

    assert reloaded["loop"] == "morning"
    assert len(reloaded["steps"]) == len(plan.steps)


# --------------------------------------------------------------------------
# render: payloads in, one push out
# --------------------------------------------------------------------------


def _payloads(**over):
    base = {"calendar": [], "slack": [], "gmail": [], "vault": ""}
    base.update(over)
    return base


def test_render_returns_the_push_text(identities):
    text = run.render("morning", now=MONDAY, identities=identities, payloads=_payloads())

    assert isinstance(text, str)
    assert text.strip(), "a brief with nothing in it still says something"


def test_a_missing_payload_degrades_rather_than_raising(identities):
    """Guardrail 6. An agent that could not reach gmail omits that key; the
    brief still ships, and says which source it could not check."""
    payloads = _payloads()
    del payloads["gmail"]

    text = run.render("morning", now=MONDAY, identities=identities, payloads=payloads)

    assert "gmail" in text.lower(), f"the unreachable source is not named:\n{text}"


def test_a_payload_of_the_wrong_shape_is_a_degrade_not_a_crash(identities):
    """The agent hands back whatever the connector said. A string where a list
    belongs is a bad fetch, not a reason to lose the other three sources."""
    text = run.render(
        "morning", now=MONDAY, identities=identities, payloads=_payloads(calendar="nope")
    )

    assert text.strip()
    assert "calendar" in text.lower()


def test_render_refuses_a_naive_now(identities):
    """`brief.assemble` refuses one because the overnight cutoff is an hour of
    his day; the runner must not quietly re-add a guess."""
    with pytest.raises(run.RunError):
        run.render(
            "morning",
            now=datetime(2026, 9, 7, 6, 40),
            identities=identities,
            payloads=_payloads(),
        )


# --------------------------------------------------------------------------
# the degrade path, on the push that ships (guardrail 6)
#
# Four properties the `smoke` pre-flight held over its own probes. No loop ran
# it, and it is retired, so they are held here on the path a run goes through:
# `_Payloads` raises for a payload that is absent or the wrong shape and
# `brief.Reader` turns that into one named line; the evening sources are named
# by `_unchecked`.
# --------------------------------------------------------------------------

#: 16:40 Pacific on the same Monday - the hour an EOD wrap runs.
MONDAY_EVENING = datetime(2026, 9, 7, 23, 40, tzinfo=UTC)


def _evening_payloads(**over):
    """Every source the Monday wrap reads, each answering with nothing."""
    base = _payloads(
        slack_sent=[], gmail_sent=[], slack_sweep=[], jira=[], github=[], vault_notes={}
    )
    base.update(over)
    return base


#: The clock each loop runs at, and its payloads when every source answers with
#: nothing - the quiet day a degrade must not be mistaken for.
_CLOCK = {"morning": MONDAY_PT, "eod": MONDAY_EVENING}
_QUIET = {"morning": _payloads, "eod": _evening_payloads}


def _couldnt_check(identities, loop, payloads):
    """The "couldn't check" lines of one render, in the order the push has them."""
    text = run.render(loop, now=_CLOCK[loop], identities=identities, payloads=payloads)
    return [line for line in text.splitlines() if "couldn't check" in line]


@pytest.mark.guardrail
def test_the_unfetched_source_is_named_in_the_line_the_push_ships(identities):
    """Guardrail 6 verbatim: one "couldn't check X" line, and it names the source."""
    payloads = _payloads()
    del payloads["gmail"]

    assert _couldnt_check(identities, "morning", payloads) == ["- couldn't check gmail"]


@pytest.mark.guardrail
@pytest.mark.parametrize(
    ("loop", "key"), [("morning", "calendar"), ("eod", "jira"), ("eod", "github")]
)
def test_an_answer_that_never_arrived_is_not_a_quiet_day(identities, loop, key):
    """An overflow returns nothing, and nothing must not read as nothing happened.

    The #2 audit measured three: Calendar at 156,681 chars, Jira at 125,231 and
    60,000. None raised and none arrived. On this path that is a key the agent
    could not fill, or the connector's complaint handed back where the records
    belong. Both name the source. Only a list that arrived empty is a quiet day.

    `render` does not measure a payload, so one that did arrive oversized is
    not caught here; the plan's bounds are what keep it from being asked for.
    """
    quiet = _QUIET[loop]()
    absent = {name: value for name, value in quiet.items() if name != key}
    complaint = {**quiet, key: "response exceeds maximum length"}

    assert _couldnt_check(identities, loop, absent) == [f"- couldn't check {key}"]
    assert _couldnt_check(identities, loop, complaint) == [f"- couldn't check {key}"]
    assert _couldnt_check(identities, loop, quiet) == [], "an empty list is the quiet day"


@pytest.mark.guardrail
@pytest.mark.parametrize(
    ("loop", "key", "payload"),
    [
        ("morning", "calendar", {"calendars": []}),
        ("morning", "gmail", {"messages": []}),
        ("morning", "slack", {"members": []}),
        ("eod", "jira", {"issues": []}),
        ("eod", "github", {"repositories": []}),
    ],
)
def test_a_call_that_did_not_raise_is_still_not_proof_the_source_answered(
    identities, loop, key, payload
):
    """The failure mode the audit found: silence that looks like success.

    Each payload came back from a call that raised nothing, and none is the
    list of records the source is read as. Taking it for an empty list is how a
    push reports a quiet day on a source that was never read, so it is named.
    """
    payloads = _QUIET[loop](**{key: payload})

    assert _couldnt_check(identities, loop, payloads) == [f"- couldn't check {key}"], (
        f"{payload!r} was read as a reachable {key}"
    )


@pytest.mark.guardrail
def test_a_run_handed_no_payloads_names_every_source_and_assumes_none(identities):
    """An agent that fetched nothing must fail closed, and say so per source.

    Each source the brief reads gets its own line, the meeting count is unknown
    rather than zero, and the push is still a message.
    """
    text = run.render("morning", now=MONDAY_PT, identities=identities, payloads={})

    assert [line for line in text.splitlines() if "couldn't check" in line] == [
        "- couldn't check calendar",
        "- couldn't check the weekly note",
        "- couldn't check slack",
        "- couldn't check gmail",
    ]
    assert "? meetings" in text and "0 meetings" not in text


# --------------------------------------------------------------------------
# the package still holds no connector
# --------------------------------------------------------------------------


def test_the_runner_fetches_nothing_itself():
    """The tripwire this whole two-phase shape exists to keep true."""
    import ast
    from pathlib import Path

    source = Path(run.__file__).read_text(encoding="utf-8")
    imported = {
        node.module.split(".")[0] if isinstance(node, ast.ImportFrom) else alias.name.split(".")[0]
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    }

    assert not imported & {"requests", "httpx", "urllib", "socket", "subprocess"}


def test_a_json_timestamp_becomes_a_datetime_before_the_brief_sees_it(identities):
    """The seam this whole module is, and the one place it can go wrong quietly.

    `brief._local` returns None unless the value is a `datetime` OBJECT. The
    agent fetches over MCP and hands back JSON, where every instant is a
    string - so passing payloads through untouched made every meeting render
    "all day", with the right title and the wrong time, on every real run.
    Nothing caught it because every test builds datetimes directly.
    """
    payloads = _payloads(
        calendar=[
            {
                "id": "e1",
                "summary": "Pod Steering",
                "start": "2026-09-07T09:00:00-07:00",
                "attendees": ["a@example.com", "b@example.com"],
            }
        ]
    )

    text = run.render("morning", now=MONDAY_PT, identities=identities, payloads=payloads, full=True)

    assert "all day" not in text, f"a timed meeting rendered as all-day:\n{text}"
    assert "9:00" in text or "9am" in text.lower(), f"the time is missing:\n{text}"


def test_googles_nested_start_shape_is_understood_too(identities):
    """Calendar hands back `{"start": {"dateTime": ...}}`, not a bare string."""
    payloads = _payloads(
        calendar=[
            {
                "id": "e1",
                "summary": "Pod Steering",
                "start": {"dateTime": "2026-09-07T09:00:00-07:00"},
                "attendees": ["a@example.com", "b@example.com"],
            }
        ]
    )

    text = run.render("morning", now=MONDAY_PT, identities=identities, payloads=payloads, full=True)

    assert "all day" not in text, f"the nested shape was not read:\n{text}"


def test_an_unparseable_timestamp_stays_all_day_rather_than_guessing(identities):
    payloads = _payloads(
        calendar=[
            {
                "id": "e1",
                "summary": "Mystery",
                "start": "sometime tuesday",
                "attendees": ["a@example.com", "b@example.com"],
            }
        ]
    )

    text = run.render("morning", now=MONDAY_PT, identities=identities, payloads=payloads, full=True)

    assert "Mystery" in text, "the meeting still ships"


#: An all-day entry as the connector hands it over (google's nested date) and
#: as an agent flattens it (a bare date). Both took render down (#156).
_ALL_DAY = {
    "google-date": {"start": {"date": "2026-09-07"}, "end": {"date": "2026-09-08"}},
    "bare-date": {"start": "2026-09-07", "end": "2026-09-08"},
}


def _all_day(shape):
    return {
        "id": "offsite",
        "summary": "Team offsite",
        "attendees": ["principal@x.com", "a@example.com", "b@example.com"],
        "permalink": "https://cal/offsite",
        **_ALL_DAY[shape],
    }


@pytest.mark.parametrize("shape", list(_ALL_DAY))
@pytest.mark.parametrize(
    ("loop", "hour"), [("morning", 13), ("eod", 23), ("week-ahead", 1), ("prep", 15)]
)
def test_an_all_day_entry_with_attendees_never_takes_a_loop_down(
    identities, tmp_path, shape, loop, hour
):
    """It raised inside render, before any text and with no degrade: unhashable
    as a dict key, and a zoneless midnight compared with every real meeting."""
    now = datetime(2026, 9, 7, hour, 40, tzinfo=UTC)
    payloads = _payloads(
        calendar=[_all_day(shape), _meeting("Pod Steering", "principal@x.com", "a@x.com")]
    )

    # The morning's meeting list lives in the whole render; the DM shows only
    # clashes (budget.for_the_dm).
    text = run.render(
        loop,
        now=now,
        identities=identities,
        payloads=payloads,
        log=tmp_path / "events.db",
        full=loop == "morning",
    )

    assert text
    if loop == "morning":
        assert "all day Team offsite" in text
        assert "overlap" not in text, "an all-day entry is not a clash with every meeting"


@pytest.mark.parametrize("shape", list(_ALL_DAY))
def test_tomorrow_reads_back_an_all_day_entry_without_reporting_it(identities, tmp_path, shape):
    """Replayed from the log the next morning, it is still no row: Gemini writes
    no note for an all-day entry, so there is no gap to report."""
    log = tmp_path / "events.db"
    payloads = _payloads(
        calendar=[_all_day(shape), _meeting("Pod Steering", "principal@x.com", "a@x.com")]
    )
    run.render("morning", now=MONDAY_PT, identities=identities, payloads=payloads, log=log)

    tomorrow = datetime(2026, 9, 8, 13, 40, tzinfo=UTC)
    text = run.render(
        "morning", now=tomorrow, identities=identities, payloads=_payloads(), log=log, full=True
    )

    assert "Pod Steering - no note found" in text
    assert "Team offsite - no note" not in text


def _gemini_note(title):
    return {
        "id": "m1",
        "subject": f"Notes: \u201c{title}\u201d Sep 7, 2026",
        "date": "2026-09-07T22:50:00Z",
        "body": "Summary\nwe talked\n\nNext steps\n[principal] send the doc",
        "permalink": "https://mail.example.com/#all/m1",
    }


@pytest.mark.parametrize("shape", list(_ALL_DAY))
@pytest.mark.parametrize("loop", ["eod", "ingest"])
@pytest.mark.parametrize("title", ["Pod Steering", "Pod Steering sync"], ids=["exact", "renamed"])
def test_a_note_offered_beside_an_all_day_entry_never_takes_a_loop_down(
    identities, tmp_path, shape, loop, title
):
    """A renamed meeting's note takes the fuzzy match, which compared the
    all-day entry's zoneless midnight with the note's aware arrival."""
    payloads = _payloads(
        calendar=[_all_day(shape), _meeting("Pod Steering", "principal@x.com", "a@x.com")],
        gmail=[_gemini_note(title)],
    )
    text = run.render(
        loop,
        now=datetime(2026, 9, 7, 23, 40, tzinfo=UTC),
        identities=identities,
        payloads=payloads,
        log=tmp_path / "events.db",
    )
    assert text


@pytest.mark.parametrize("shape", list(_ALL_DAY))
def test_the_wrap_never_previews_todays_all_day_entry_as_tomorrows(identities, tmp_path, shape):
    """Left unplaced, a bare date was served to every window, tomorrow's too."""
    payloads = _payloads(
        calendar=[_all_day(shape), _meeting("Pod Steering", "principal@x.com", "a@x.com")]
    )
    text = run.render(
        "eod",
        now=datetime(2026, 9, 7, 23, 40, tzinfo=UTC),
        identities=identities,
        payloads=payloads,
        log=tmp_path / "events.db",
    )
    assert "Team offsite" not in text.partition("tomorrow")[2]


@pytest.mark.parametrize("shape", list(_ALL_DAY))
def test_an_all_day_entry_falls_on_every_day_it_spans_and_no_other(shape):
    """A week-long out-of-office fetched on its last day starts on its first."""
    span = {
        "google-date": {"start": {"date": "2026-09-01"}, "end": {"date": "2026-09-08"}},
        "bare-date": {"start": "2026-09-01", "end": "2026-09-08"},
    }[shape]
    sources = run._Payloads(_payloads(calendar=[{"id": "ooo", "summary": "OOO", **span}]))

    def on(day):
        return [r["id"] for r in sources.calendar(recipes.calendar_day(day))]

    assert on(date(2026, 9, 1)) == ["ooo"] and on(date(2026, 9, 7)) == ["ooo"]
    assert on(date(2026, 9, 8)) == [], "the end is exclusive, as google sends it"
    assert on(date(2026, 8, 31)) == []


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-09-07", "2026-09-07"),
        ({"date": "2026-09-07"}, {"date": "2026-09-07"}),
        ("2026-09-07T09:00:00-07:00", datetime.fromisoformat("2026-09-07T09:00:00-07:00")),
        ("2026-09-07 09:00:00-07:00", datetime.fromisoformat("2026-09-07T09:00:00-07:00")),
        ("2026-09-07T09:00:00", datetime(2026, 9, 7, 9, tzinfo=run.recipes.PACIFIC)),
    ],
    ids=["bare-date", "google-date", "offset", "space-separated", "zoneless"],
)
def test_an_instant_is_parsed_and_a_date_is_left_a_date(value, expected):
    parsed = run._Payloads._instant(value)

    assert parsed == expected
    if isinstance(parsed, datetime):
        assert parsed.tzinfo is not None, "a zoneless time is his wall clock, never bare"


def test_the_ledger_gets_real_instants_for_both_ends_of_a_meeting(identities):
    """`start` was parsed and `end` was not - one field, not its twin.

    The ledger reads both, so it raised on the string and the whole notes-gap
    mechanism degraded to "couldn't check the meeting ledger" on every run.
    That is the differentiator quietly not working: a meeting with no row can
    never be surfaced as a gap tomorrow.
    """
    payloads = _payloads(
        calendar=[
            {
                "id": "e1",
                "summary": "Pod Steering",
                "start": "2026-09-07T09:00:00-07:00",
                "end": "2026-09-07T10:00:00-07:00",
                "attendees": ["a@example.com", "b@example.com"],
            }
        ]
    )

    text = run.render("morning", now=MONDAY_PT, identities=identities, payloads=payloads, full=True)

    assert "couldn't check the meeting ledger" not in text, text


def test_the_cli_accepts_the_log_flag_the_skill_documents(tmp_path, monkeypatch, capsys):
    """`SKILL.md` tells the agent to pass `--log` so the run remembers. A
    documented flag the parser rejects is the same docs-ahead-of-code failure
    this repo keeps finding, and it would have failed on the first real run."""
    env = tmp_path / ".env"
    env.write_text(
        f"SLACK_USER_PRINCIPAL=UPRINCIPAL1\nVAULT_ROOT={tmp_path / 'vault'}\n", encoding="utf-8"
    )
    (tmp_path / "vault" / "Weekly Notes").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    payloads = '{"calendar": [], "slack": [], "gmail": [], "vault": ""}'
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(payloads))

    code = run.main(["render", "morning", "--log", str(tmp_path / "events.db")])

    assert code == 0, capsys.readouterr().err
    assert (tmp_path / "events.db").exists(), "the run did not remember anything"


def test_render_reads_the_payloads_from_a_file_when_given_one(tmp_path, monkeypatch, capsys):
    """A scheduled run is headless Claude, which may not pipe or redirect into
    a command - the 2026-09-26 test of `scheduled_loop.sh` got through every
    fetch and then could not hand `render` its payload on stdin. A file path
    as an argument needs neither."""
    env = tmp_path / ".env"
    env.write_text(
        f"SLACK_USER_PRINCIPAL=UPRINCIPAL1\nVAULT_ROOT={tmp_path / 'vault'}\n", encoding="utf-8"
    )
    (tmp_path / "vault" / "Weekly Notes").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("not json - must not be read"))
    payloads = tmp_path / "payloads.json"
    payloads.write_text('{"calendar": [], "slack": [], "gmail": [], "vault": ""}', encoding="utf-8")

    code = run.main(["render", "morning", "--payloads", str(payloads)])

    assert code == 0, capsys.readouterr().err
    assert capsys.readouterr().out.strip(), "render printed nothing"


def test_payloads_without_a_path_is_refused_rather_than_read_from_stdin(capsys):
    assert run.main(["render", "morning", "--payloads"]) == 2
    assert "--payloads" in capsys.readouterr().err


def test_the_vault_step_names_the_note_once_not_twice(identities):
    """`recipes.weekly_note` already returns a full connector-relative path -
    the vault prefix included, because the Obsidian connector addresses from
    the vault's PARENT. Prepending "Weekly Notes/" to it produced
    `Weekly Notes/Create Music Group/Weekly Notes/0907-0911.md`, which names
    nothing. Found by running `plan` against a real vault and reading it.
    """
    (vault,) = [
        s
        for s in run.plan("morning", now=MONDAY, identities=identities).steps
        if s.source == "vault"
    ]

    path = vault.detail["path"]

    assert path.count("Weekly Notes") == 1, f"the prefix is doubled: {path}"
    assert path.endswith(".md")


def test_the_gmail_step_covers_the_window_the_brief_will_actually_ask_for(identities):
    """The plan is what the agent fetches; `brief` is what consumes it. If the
    two disagree the payload is simply wrong, and silently - `_Payloads.gmail`
    serves whatever was fetched regardless of the query it is handed.

    At 6:40am the brief reports on YESTERDAY's meetings and asks gmail for
    `after:<yesterday>`. The plan asked for today only, so a note for a
    meeting that ended at 16:30 the previous day was never fetched, and its
    meeting was reported as having no notes. Found on real mail: ML Model
    Review's note existed and arrived at 17:12 PDT; the query excluded it.
    """
    plan = run.plan("morning", now=MONDAY, identities=identities)

    (gmail,) = [s for s in plan.steps if s.source == "gmail"]
    query = gmail.detail["query"]

    # MONDAY is 06:40 UTC = the previous evening in Pacific, so the window the
    # brief opens starts the day before that again.
    assert "before:" not in query, (
        f"a closed day-window drops a note that arrives after it: {query}"
    )
    assert "2026/09/0" in query, f"the window does not reach back to yesterday: {query}"


# --------------------------------------------------------------------------
# the plan must fetch the window the loop will actually ask for (#94)
# --------------------------------------------------------------------------


def test_the_eod_plan_fetches_today_and_tomorrow_for_its_two_consumers(identities):
    """Tomorrow for `eod_wrap`, today for `daydag.movement`.

    The plan fetched today for every loop, because it never looked at `loop`
    at all - and `_Payloads.calendar` then answered the tomorrow request from
    the today bucket. The wrap printed this morning's 8:15 standup as
    tomorrow's first meeting, and nothing failed.

    Fixed to tomorrow-only, which was right while the wrap was the one
    consumer. #134 added a second: a room that was asked for and has now
    happened is evidence a loop moved, and that room is TODAY's. The wrap
    still sees only tomorrow, because `_Payloads.calendar` filters by window.

    Today is fetched too since #168 - the calls section labels attendance
    from today's RSVPs - and `_Payloads.calendar` serves each window only its
    own day, so the fix above still holds (`test_call_notes_run` pins that).
    """
    days = [
        s.detail["day"]
        for s in run.plan("eod", now=MONDAY_PT, identities=identities).steps
        if s.source == "calendar"
    ]

    assert days == ["2026-09-07", "2026-09-08"], (
        "the wrap previews tomorrow; movement and the calls section read today"
    )


def test_the_friday_eod_plan_fetches_monday_and_the_render_shows_it(identities):
    """Fri 2026-09-25 ~17:00 PT: the wrap read Saturday and said nothing about
    Monday 9/28 (#170). Two single-day windows, never a range - today's for the
    movement detector (#167), the next working day's for the preview. The
    one-day output bound stands per step.
    """
    friday = datetime(2026, 9, 26, 0, 0, tzinfo=UTC)  # Fri 17:00 PT
    calendars = [
        s
        for s in run.plan("eod", now=friday, identities=identities).steps
        if s.source == "calendar"
    ]

    days = [s.detail["day"] for s in calendars]
    assert days == ["2026-09-25", "2026-09-28"], "today, then monday - not saturday"

    payloads = _payloads(
        calendar=[
            {
                "id": "demo1",
                "summary": "Sprint demo",
                "start": "2026-09-28T10:30:00-07:00",
                "end": "2026-09-28T11:30:00-07:00",
                "attendees": ["a@example.com", "b@example.com"],
            }
        ]
    )
    text = run.render("eod", now=friday, identities=identities, payloads=payloads)

    assert "monday 9/28" in text, f"the header does not name monday:\n{text}"
    assert "10:30 Sprint demo" in text, f"monday's first meeting is missing:\n{text}"


def test_the_week_ahead_plan_fetches_seven_days_of_next_week(identities):
    """SKILL.md advertises "next 7 days". The plan fetched one, so the Monday
    prep queue could only ever see a single day - and that day was in the past
    relative to the week being previewed, so the loop rendered nothing at all.
    """
    days = [
        s.detail["day"]
        for s in run.plan("week-ahead", now=MONDAY_PT, identities=identities).steps
        if s.source == "calendar"
    ]

    # MONDAY_PT is Mon Sep 7, so the week ahead is Mon Sep 14 - Sun Sep 20.
    assert days == [f"2026-09-{d}" for d in range(14, 21)], days


def test_the_morning_plan_still_fetches_exactly_one_day(identities):
    """The loop that already worked must not change shape."""
    days = [
        s.detail["day"]
        for s in run.plan("morning", now=MONDAY_PT, identities=identities).steps
        if s.source == "calendar"
    ]

    assert days == ["2026-09-07"]


def test_a_window_the_plan_never_fetched_comes_back_empty_not_wrong(identities):
    """The tripwire under all of the above.

    Wrong data in a push is worse than a missing section, because a missing
    section says so. A consumer asking for a day that was never fetched used to
    be served a different day's events with no way to tell.
    """
    payloads = _payloads(
        calendar=[
            {
                "id": "today1",
                "summary": "Today's standup",
                "start": "2026-09-07T08:15:00-07:00",
                "end": "2026-09-07T08:30:00-07:00",
                "attendees": ["a@example.com", "b@example.com"],
            }
        ]
    )

    text = run.render("eod", now=MONDAY_PT, identities=identities, payloads=payloads)

    assert "Today's standup" not in text, f"today's meeting was served as tomorrow's:\n{text}"


def test_the_right_day_is_served_when_the_payload_carries_several(identities):
    """The other half - filtering must not mean filtering everything out."""
    payloads = _payloads(
        calendar=[
            {
                "id": "today1",
                "summary": "Today's standup",
                "start": "2026-09-07T08:15:00-07:00",
                "end": "2026-09-07T08:30:00-07:00",
                "attendees": ["a@example.com", "b@example.com"],
            },
            {
                "id": "tmrw1",
                "summary": "Tomorrow's kickoff",
                "start": "2026-09-08T09:00:00-07:00",
                "end": "2026-09-08T09:30:00-07:00",
                "attendees": ["a@example.com", "b@example.com"],
            },
        ]
    )

    text = run.render("eod", now=MONDAY_PT, identities=identities, payloads=payloads)

    assert "Tomorrow's kickoff" in text, f"tomorrow's meeting was dropped:\n{text}"
    assert "Today's standup" not in text, f"today's meeting leaked into tomorrow:\n{text}"


def test_an_unplaceable_event_is_still_offered_rather_than_dropped(identities):
    """An untimed meeting is still a meeting, and losing its ledger row loses a
    notes gap permanently. It is returned for every window rather than for
    none; `Ledger.seed_day` keys on (id, start) and absorbs the repeat."""
    payloads = _payloads(
        calendar=[
            {
                "id": "e1",
                "summary": "Mystery",
                "start": "sometime tuesday",
                "attendees": ["a@example.com", "b@example.com"],
            }
        ]
    )

    text = run.render("eod", now=MONDAY_PT, identities=identities, payloads=payloads)

    assert "Mystery" in text, f"an unplaceable meeting was silently dropped:\n{text}"


# --------------------------------------------------------------------------
# the weekly note has three states, not two (#97)
# --------------------------------------------------------------------------


def test_a_note_that_was_never_written_says_so(identities):
    """`brief.read_vault_note` splits three ways on exception type, and this
    layer could only ever produce two of them. The missing one is the state the
    vault is actually in: the note is hand-written and the series has had a gap
    for weeks, so every real run meets it."""
    payloads = _payloads()
    payloads["vault"] = None

    text = run.render("morning", now=MONDAY_PT, identities=identities, payloads=payloads, full=True)

    assert "no weekly note" in text, f"a note that does not exist went unmentioned:\n{text}"


def test_an_unreachable_vault_does_not_read_as_a_missing_note(identities):
    """An absent note is a FACT about the week; a downed source is a DEGRADE.
    They must not render the same, or a connector outage looks like "he hasn't
    planned the week" and vice versa."""
    payloads = _payloads()
    del payloads["vault"]

    text = run.render("morning", now=MONDAY_PT, identities=identities, payloads=payloads, full=True)

    assert "couldn't check the weekly note" in text, text
    assert "no weekly note" not in text, f"a degrade was reported as a fact:\n{text}"


def test_an_empty_note_is_a_note_that_was_read(identities):
    """The distinction `null` exists to make. "" means the file is there and
    has nothing in it, which is not the same as it never having been written -
    and sending "" was the only way to say "missing" before, so it said
    nothing at all."""
    payloads = _payloads(vault="")

    text = run.render("morning", now=MONDAY_PT, identities=identities, payloads=payloads, full=True)

    assert "no weekly note" not in text, f"an empty note was reported as absent:\n{text}"


def test_a_null_note_never_renders_as_the_text_None(identities):
    """`str(None)` is "None", so the body of the brief used to carry the note's
    content as that literal four-letter string."""
    payloads = _payloads()
    payloads["vault"] = None

    text = run.render("morning", now=MONDAY_PT, identities=identities, payloads=payloads, full=True)

    assert "None" not in text, f"the note body rendered as the string None:\n{text}"


# --------------------------------------------------------------------------
# every loop the skill advertises is reachable (#95)
# --------------------------------------------------------------------------


def test_every_advertised_loop_can_be_planned(identities):
    """`SKILL.md` advertised seven loops and the runner implemented three.

    `prep.py`, `ingestion.py` and `pulse.py` were built and tested with no way
    to reach them, so asking for "chase" got a refusal naming the other three.
    This is the tripwire: the skill and the runner agree, or this fails.
    """
    for loop in ("morning", "eod", "week-ahead", "prep", "ingest", "chase", "ship"):
        assert run.plan(loop, now=MONDAY_PT, identities=identities).steps or loop == "ship"


def test_every_advertised_loop_renders_something(identities):
    for loop in run.LOOPS:
        text = run.render(loop, now=MONDAY_PT, identities=identities, payloads=_payloads())
        assert text.strip(), f"{loop} rendered nothing at all"


def test_ship_asks_for_no_connector_fetch(identities):
    """`pulse` reads the git mirrors on disk. Emitting four connector steps
    whose payloads it ignores would be a round-trip for nothing."""
    (step,) = run.plan("ship", now=MONDAY_PT, identities=identities).steps

    assert step.source == "git"


def test_the_loops_that_ignore_the_calendar_do_not_fetch_it(identities):
    # `ingest` reads the calendar since #168 - attendance comes off the RSVP.
    for loop in ("chase", "ship"):
        sources = {s.source for s in run.plan(loop, now=MONDAY_PT, identities=identities).steps}
        assert "calendar" not in sources, f"{loop} fetches a calendar it never reads"


def test_chase_reads_the_file_he_corrects_by_hand(identities, tmp_path):
    """CLAUDE.md: a hand edit is an event and WINS over derived state. A chaser
    that rebuilt the list from Slack each run would undo every correction."""
    folder = StateFolder.create(tmp_path / "DayDAG")
    folder.update_state(chase=[{"owner": "VP-Data", "ask": "the compute consolidation plan"}])

    text = run.render(
        "chase", now=MONDAY_PT, identities=identities, payloads=_payloads(), state=folder
    )

    assert "compute consolidation" in text, f"State.md was not read:\n{text}"


def test_ingest_names_the_items_it_could_not_place(identities):
    """`classify_items` reads `item_id`. Handing it `id` made every item
    unplaceable with a BLANK name to show for it - the guess this section
    exists to refuse, with nothing he could act on."""
    payloads = _payloads(
        gmail=[{"id": "m1", "subject": "Re: advance mapping"}, {"id": "m2", "subject": "hello"}]
    )

    text = run.render("ingest", now=MONDAY_PT, identities=identities, payloads=payloads)

    assert "m1" in text and "m2" in text, f"unplaced items have no names:\n{text}"


def test_ship_without_a_pulse_degrades_rather_than_raising(identities):
    text = run.render("ship", now=MONDAY_PT, identities=identities, payloads=_payloads())

    assert "couldn't check" in text


# --------------------------------------------------------------------------
# the adapter implements what the protocol declares (#95)
# --------------------------------------------------------------------------


def test_the_payload_adapter_serves_every_source_method(identities):
    """`eod_wrap` reads next week's plan through `sources.vault_note`, which
    the `Sources` protocol never declared - so this adapter never implemented
    it, both reads raised, and the whole "friday - weekly-planning outcome"
    section was dropped on every real run. BOTH test doubles have the method,
    which is precisely why the suite stayed green: the fake was more capable
    than the thing it stood in for.
    """
    for name in ("calendar", "slack", "gmail", "weekly_note", "vault_note"):
        assert hasattr(brief.Sources, name), f"the protocol lost {name}"
        assert callable(getattr(run._Payloads(_payloads()), name, None)), (
            f"_Payloads does not implement {name}, so every read of it degrades"
        )


def test_the_friday_section_renders_when_its_notes_are_fetched(identities):
    friday = datetime(2026, 9, 11, 17, 0, tzinfo=UTC)
    plan = run.plan("eod", now=friday, identities=identities)
    (step,) = [s for s in plan.steps if s.source == "vault_notes"]

    payloads = _payloads()
    payloads["vault_notes"] = dict.fromkeys(step.detail["paths"])

    text = run.render("eod", now=friday, identities=identities, payloads=payloads)

    assert "weekly-planning outcome" in text, f"the friday section never renders:\n{text}"
    assert "hasn't landed yet" in text


# --------------------------------------------------------------------------
# prep, for a meeting he named
# --------------------------------------------------------------------------


def _meeting(summary, *attendees, day="2026-09-07", at="15:00"):
    return {
        "id": summary.lower().replace(" ", "-"),
        "summary": summary,
        "start": f"{day}T{at}:00-07:00",
        "end": f"{day}T{at[:2]}:45:00-07:00",
        "attendees": list(attendees),
        "response_status": "accepted",
        "permalink": f"https://cal/{summary[:6]}",
    }


def test_a_named_prep_picks_the_meeting_he_asked_for(identities):
    """`prep` alone takes the next qualifying meeting. Named, it takes the one
    named - even when another sorts earlier."""
    payloads = _payloads(
        calendar=[
            _meeting("Pod Steering", "a@x.com", "b@x.com", at="11:00"),
            _meeting("Finance x Data meeting", "a@x.com", "c@x.com", at="16:00"),
        ]
    )

    text = run.render(
        "prep",
        now=MONDAY_PT,
        identities=identities,
        payloads=payloads,
        selector="finance x data",
    )

    assert "Finance x Data" in text, text
    assert "Pod Steering" not in text, f"it prepped the sooner meeting instead:\n{text}"


def test_a_named_prep_that_matches_two_asks_rather_than_guessing(identities):
    """Invariant 5, and the common case: a recurring 1:1 appears twice in any
    horizon worth searching. Prep for the wrong one is worse than none."""
    payloads = _payloads(
        calendar=[
            _meeting("1:1 | Nitin x Wren", "a@x.com", "wren.alder@x.com", at="11:00"),
            _meeting(
                "1:1 | Nitin x Wren", "a@x.com", "wren.alder@x.com", day="2026-09-09", at="11:00"
            ),
        ]
    )

    text = run.render(
        "prep", now=MONDAY_PT, identities=identities, payloads=payloads, selector="wren"
    )

    assert "which one" in text.lower(), text


def test_a_named_prep_that_matches_nothing_says_what_it_searched(identities):
    text = run.render(
        "prep",
        now=MONDAY_PT,
        identities=identities,
        payloads=_payloads(calendar=[_meeting("Pod Steering", "a@x.com", "b@x.com")]),
        selector="nobody by that name",
    )

    assert "nobody by that name" in text.lower(), text


def test_a_named_standup_is_prepped_even_though_a_ping_never_would_be(identities):
    """`prep_worthy` answers "is this worth interrupting him unprompted". He
    asked - so the gate does not apply, and refusing would be the tool arguing
    with the request."""
    payloads = _payloads(calendar=[_meeting("DE Standup", "a@x.com", "b@x.com", at="11:00")])

    text = run.render(
        "prep", now=MONDAY_PT, identities=identities, payloads=payloads, selector="de standup"
    )

    assert "DE Standup" in text, text
    assert "nothing coming up" not in text, text


# --------------------------------------------------------------------------
# what the review of the selector found, at the runner
# --------------------------------------------------------------------------


def test_a_named_prep_plan_fetches_seven_days_in_his_zone_and_only_what_it_reads(identities):
    """Eight windows for a seven-day horizon, in hardcoded Pacific, plus gmail
    and vault steps `_prep` never reads. Now: seven, in `timezone_for`, and only
    the two sources the loop consumes."""
    steps = run.plan("prep", now=MONDAY_PT, identities=identities, selector="wren").steps

    days = [s.detail["day"] for s in steps if s.source == "calendar"]
    assert days == [f"2026-09-{d:02d}" for d in range(7, 14)], days
    assert {s.source for s in steps} == {"calendar", "slack"}


def test_a_shaped_attendee_does_not_break_the_ping_rules(identities):
    """The shape review caught: a display name folded into the address made
    every internal colleague read as external. Google's dict form goes straight
    through and is split at the seam."""
    from daydag.prep import Audience

    payloads = _payloads(
        calendar=[
            {
                "id": "e1",
                "summary": "Roadmap review",
                "start": "2026-09-07T11:00:00-07:00",
                "end": "2026-09-07T12:00:00-07:00",
                "attendees": [
                    {"email": "principal@x.com", "displayName": "Prin Cipal"},
                    {"email": "wren@x.com", "displayName": "Wren Alder"},
                    "Jo Strauss <jo@x.com>",
                ],
                "response_status": "accepted",
                "permalink": "https://cal/e1",
            }
        ]
    )
    from daydag.ledger import Ledger

    ledger = Ledger()
    ledger.seed_day(run._seedable(payloads))
    (row,) = ledger.open_rows()

    assert row.attendees == ["principal@x.com", "wren@x.com", "jo@x.com"]
    assert row.attendee_names == ["Prin Cipal", "Wren Alder", "Jo Strauss"]
    audience = Audience(leadership=frozenset({"jo@x.com"}), internal_domains=frozenset({"x.com"}))
    assert not audience.has_external(row.attendees), "a colleague read as external"
    assert audience.has_leadership(row.attendees), "leadership stopped matching"


def test_a_named_prep_does_not_persist_the_week_it_fetched(identities, tmp_path):
    """A prep is a question, not a day's seeding. Remembering its seven fetched
    days made a meeting cancelled after the snapshot a permanent notes gap."""
    from daydag.state import EventLog

    log = tmp_path / "events.db"
    payloads = _payloads(
        calendar=[_meeting("Finance x Data meeting", "a@x.com", "b@x.com", day="2026-09-10")]
    )
    run.render(
        "prep", now=MONDAY_PT, identities=identities, payloads=payloads, log=log, selector="finance"
    )

    assert EventLog.open(log).recorded("meeting") == [], "a named prep wrote future meetings"


def test_a_trailing_for_is_refused_not_silently_dropped(tmp_path, monkeypatch, capsys):
    """`render prep --for` with the name forgotten used to prep the next
    qualifying meeting and say nothing - the wrong-meeting failure."""
    env = tmp_path / ".env"
    env.write_text(
        f"SLACK_USER_PRINCIPAL=UPRINCIPAL1\nEMAIL_PRINCIPAL=p@x.com\n"
        f"VAULT_ROOT={tmp_path / 'vault'}\n"
    )
    (tmp_path / "vault" / "Weekly Notes").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO('{"calendar":[],"slack":[]}'))

    assert run.main(["render", "prep", "--for"]) == 2
    assert "--for needs" in capsys.readouterr().err


def test_a_blank_selector_is_one_line_on_stderr_not_a_traceback(identities):
    """CLAUDE.md rule 6. `select` raises ValueError; the runner turns it into
    the RunError path every other refusal takes."""
    with pytest.raises(run.RunError):
        run.render(
            "prep", now=MONDAY_PT, identities=identities, payloads=_payloads(), selector="  "
        )


# --------------------------------------------------------------------------
# what the review of the simplify pass found
# --------------------------------------------------------------------------


def test_two_meetings_at_the_same_time_cluster_instead_of_crashing():
    """`sorted((start, end, event))` compared the event dicts when the instants
    tied - TypeError on exactly the stacked-at-11:00 case, and `_clash_lines`
    sits outside `read()`, so the whole Sunday push died."""
    from datetime import UTC, datetime

    from daydag.brief import overlap_clusters

    at = datetime(2026, 9, 17, 18, 0, tzinfo=UTC)
    a = {"summary": "Finance x Data", "start": at, "end": at.replace(hour=19)}
    b = {"summary": "Nitin x Remy", "start": at, "end": at.replace(hour=19)}

    clusters = overlap_clusters([a, b])

    assert len(clusters) == 1 and len(clusters[0]) == 2


def test_a_meeting_with_a_start_but_no_end_can_still_sit_inside_another():
    """Same asymmetry as `_overlap_flags`, so the two detectors agree: a
    tentative invite with no end that begins inside a hold is a clash."""
    from datetime import UTC, datetime

    from daydag.brief import overlap_clusters

    hold = {
        "summary": "Hold",
        "start": datetime(2026, 9, 17, 16, 0, tzinfo=UTC),
        "end": datetime(2026, 9, 17, 19, 0, tzinfo=UTC),
    }
    tentative = {"summary": "Maybe", "start": datetime(2026, 9, 17, 18, 0, tzinfo=UTC)}

    assert len(overlap_clusters([hold, tentative])) == 1


def test_chase_with_write_state_does_not_wipe_the_notes_gaps_a_morning_wrote(identities, tmp_path):
    """The ledger gate handed chase an EMPTY ledger, and `_project` still ran,
    writing `notes_gaps=[]` over the section the morning had just recorded."""
    log = tmp_path / "events.db"
    yesterday = _meeting("Pod Steering", "a@x.com", "b@x.com", day="2026-09-06", at="09:00")
    run.render(
        "morning",
        now=MONDAY_PT,
        identities=identities,
        payloads=_payloads(calendar=[yesterday]),
        log=log,
        write_state=True,
    )
    (state,) = [p for p in (tmp_path / "vault").rglob("State.md")]
    assert "Pod Steering" in state.read_text(), "the morning did not record the gap"

    run.render(
        "chase",
        now=MONDAY_PT,
        identities=identities,
        payloads=_payloads(),
        log=log,
        write_state=True,
    )

    assert "Pod Steering" in state.read_text(), "chase --write-state erased the notes gaps"


def test_ingest_lines_are_bulleted_like_every_other_section(identities):
    text = run.render(
        "ingest",
        now=MONDAY_PT,
        identities=identities,
        payloads=_payloads(gmail=[{"id": "m1", "subject": "x"}, {"id": "m2"}]),
    )

    body = [
        line
        for line in text.splitlines()[1:]
        if line and not line.startswith(("placed", "unplaced"))
    ]
    assert body and all(line.startswith("- ") for line in body), text


def test_a_carried_chase_item_keeps_its_quote_and_permalink(identities, tmp_path):
    """House rule 1. Bare `owner: ask` dropped both, and was invisible to
    `voice_check.unsourced_claims` for want of a bullet."""
    from daydag.state import EventLog, StateFolder

    folder = StateFolder.create(tmp_path / "vault" / "DayDAG")
    folder.update_state(chase=[{"owner": "VP-Data", "ask": "the compute plan"}])
    log = tmp_path / "events.db"
    EventLog.open(log).record(
        CHASED,
        sensitivity="normal",
        owner="VP-AI",
        ask="confirm the cutover",
        quote="we cut over friday iirc",
        permalink="https://slack/x",
        key="k9",
    )

    text = run.render("chase", now=MONDAY_PT, identities=identities, payloads=_payloads(), log=log)

    assert "https://slack/x" in text and "cut over friday" in text, text


def test_a_slack_message_with_null_text_is_not_quoted_as_the_word_None(identities):
    payloads = _payloads(
        calendar=[_meeting("1:1 | Nitin x Wren", "a@x.com", "wren@x.com", at="11:00")],
        slack=[{"text": None, "permalink": "https://slack/file-only"}],
    )

    text = run.render("prep", now=MONDAY_PT, identities=identities, payloads=payloads)

    assert "None" not in text, text


def test_a_room_never_reaches_the_stored_attendees(identities):
    """Rooms were filtered only inside the qualifying COUNT; stored, the room's
    domain read as an outside party to has_external and as the second person
    of a 1:1 (#116)."""
    from daydag.ledger import Ledger

    ledger = Ledger()
    ledger.seed_day(
        run._seedable(
            _payloads(
                calendar=[
                    _meeting(
                        "Finance x Data",
                        "principal@x.com",
                        "juno@x.com",
                        "c_1@resource.calendar.google.com",
                    )
                ]
            )
        )
    )
    (row,) = ledger.open_rows()

    assert row.attendees == ["principal@x.com", "juno@x.com"]


def test_a_past_meeting_teaches_the_directory_and_a_future_one_does_not(identities, tmp_path):
    from daydag.people import People
    from daydag.state import EventLog

    log = tmp_path / "events.db"
    payloads = _payloads(
        calendar=[
            _meeting(
                "Yesterday sync", "principal@x.com", "wren@x.com", day="2026-09-06", at="09:00"
            ),
            _meeting("Tomorrow sync", "principal@x.com", "bo@x.com", day="2026-09-08", at="09:00"),
        ]
    )
    run.render("morning", now=MONDAY_PT, identities=identities, payloads=payloads, log=log)

    directory = People(EventLog.open(log))
    assert directory.resolve("wren@x.com") is not None, "a past meeting taught nothing"
    assert directory.resolve("bo@x.com") is None, "a meeting not yet held was recorded as met"
    assert directory.resolve("principal@x.com") is None, "he was added to his own directory"


def test_the_eod_wrap_gets_movement_from_the_payloads_it_already_fetched(identities, tmp_path):
    """#134, wired. `plan eod` already asks for slack and gmail; the wrap read
    neither, and reported the day from checkboxes he had not ticked.

    The chase item lives in State.md, the evidence arrives in the Slack
    payload, and nothing about either mentions the other - which is the point:
    the vault says nothing moved and the live sources say otherwise.
    """
    from daydag.state import StateFolder

    folder = StateFolder.create(tmp_path / "vault" / "DayDAG")
    # Written by hand, not through the writer: this is the file he corrects,
    # and `movement` only ever reads it. It also keeps this branch independent
    # of the append path on #130.
    folder.state_path.write_text(
        "# State\n\n## Chase list\n\n- vp-data · fruits metadata list for finance · status open\n",
        encoding="utf-8",
    )
    payloads = _payloads(
        slack=[
            {
                "text": "fruits metadata list is in the workhorse, sending to finance now",
                "ts": "1789000000.0001",
                "permalink": "https://example.com/p1",
            }
        ]
    )

    text = run.render("eod", now=MONDAY_PT, identities=identities, payloads=payloads, state=folder)

    assert "looks moved - confirm" in text, f"the live sources were not read:\n{text}"
    assert "sending to finance now" in text, "the verbatim quote was dropped"


# -- a remembered meeting keeps its own `kind` ---------------------------------


def test_a_remembered_meeting_keeps_its_kind(identities, tmp_path):
    """The raw Calendar API puts `kind: "calendar#event"` on every event.
    Splatting the record into `EventLog.record(kind, ...)` collided with that
    parameter and raised `TypeError` out of every morning and wrap with a log -
    the memory tests hand-rolled records with no `kind` and never met it.
    Stored whole, the value is data the ledger reads on replay; google's own
    token is not one of `NON_MEETING_KINDS`, so the row stays a meeting."""
    from daydag.state import EventLog

    log = tmp_path / "events.db"
    meeting = {**_meeting("Pod Steering", "a@x.com", "b@x.com"), "kind": "calendar#event"}

    run.render(
        "morning",
        now=MONDAY_PT,
        identities=identities,
        payloads=_payloads(calendar=[meeting]),
        log=log,
    )

    (remembered,) = EventLog.open(log).recorded("meeting")
    assert remembered["kind"] == "calendar#event", "the record is stored whole"
    replayed = run._remembered(run._latest(EventLog.open(log)), MONDAY_PT)
    assert [row.summary for row in replayed.open_rows()] == ["Pod Steering"]


# -- #112: a note is served under the path it was fetched for -----------------

#: Sunday evening Pacific - when the week-ahead runs.
SUNDAY_PT = datetime(2026, 9, 14, 1, 0, tzinfo=UTC)


def _next_week_note() -> str:
    from daydag import recipes

    return recipes.weekly_note(date(2026, 9, 14))


def test_the_week_ahead_plan_asks_for_next_weeks_note(identities):
    """The check for next week's plan needs next week's note fetched. The plan
    only ever asked for this week's, under `vault`."""
    steps = run.plan("week-ahead", now=SUNDAY_PT, identities=identities).steps
    asked = [p for s in steps if s.source == "vault_notes" for p in s.detail["paths"]]

    assert _next_week_note() in asked


def test_this_weeks_note_is_not_served_as_next_weeks(identities):
    """#112: `weekly_note(path)` ignored its path and returned the `vault`
    payload - THIS week's note - so with this week's note written, the
    week-ahead's "no week-ahead plan" check could never fire. Without next
    week's note in the payload, the honest answer is that it was not checked."""
    text = run.render(
        "week-ahead",
        now=SUNDAY_PT,
        identities=identities,
        payloads=_payloads(vault="# this week\n- 🔴 something open\n"),
    )

    assert "no week-ahead plan" not in text
    assert "couldn't check" in text and "week-ahead plan" in text, text


def test_a_missing_next_week_note_leads_the_week_ahead(identities):
    text = run.render(
        "week-ahead",
        now=SUNDAY_PT,
        identities=identities,
        payloads=_payloads(vault="# this week\n", vault_notes={_next_week_note(): None}),
    )

    assert "no week-ahead plan" in text, text


def test_a_written_next_week_note_is_not_reported_missing(identities):
    text = run.render(
        "week-ahead",
        now=SUNDAY_PT,
        identities=identities,
        payloads=_payloads(vault="# this week\n", vault_notes={_next_week_note(): "# next week\n"}),
    )

    assert "no week-ahead plan" not in text
    assert "week-ahead plan" not in text, "next week's note was read, nothing to report"
