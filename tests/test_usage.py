"""`daydag.usage`: the day's Claude Code use, priced, from invented transcripts."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path

import pytest

from daydag import usage
from daydag.state import EventLog
from daydag.transcript import RUN_STATS

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
PT = timezone(timedelta(hours=-8))
DAY = date(2026, 12, 18)


def _at(day: date, hour: int) -> str:
    return datetime.combine(day, time(hour), PT).astimezone(UTC).isoformat()


def _call(msg_id, model, when, *, entrypoint="cli", **counts):
    return {
        "type": "assistant",
        "timestamp": when,
        "entrypoint": entrypoint,
        "message": {
            "id": msg_id,
            "model": model,
            "usage": {
                "input_tokens": counts.get("i", 0),
                "cache_read_input_tokens": counts.get("r", 0),
                "cache_creation_input_tokens": counts.get("w5", 0) + counts.get("w1", 0),
                "cache_creation": {
                    "ephemeral_5m_input_tokens": counts.get("w5", 0),
                    "ephemeral_1h_input_tokens": counts.get("w1", 0),
                },
                "output_tokens": counts.get("o", 0),
                "speed": counts.get("speed", "standard"),
            },
        },
    }


def _write(path: Path, entries) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    first = {"type": "user", "entrypoint": entries[0].get("entrypoint", "cli")}
    path.write_text("\n".join(json.dumps(e) for e in [first, *entries]) + "\n", encoding="utf-8")


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A repo folder and the transcripts Claude Code filed for it."""
    config = tmp_path / "claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    repo = tmp_path / "repo"
    repo.mkdir()
    project = config / "projects" / usage._slug(repo.resolve())
    today, yesterday = _at(DAY, 10), _at(DAY - timedelta(days=1), 10)
    # His session: one response written as two entries (counted once), a
    # synthetic turn (free), a call yesterday, a model the table does not price.
    _write(
        project / "0a1b2c3d-0001.jsonl",
        [
            _call("m1", "claude-opus-5-5", today, i=1_000_000, o=100_000),
            _call("m1", "claude-opus-5-5", today, i=1_000_000, o=100_000),
            _call("m2", "<synthetic>", today, i=5_000_000),
            _call("m3", "claude-opus-5-5[1m]", yesterday, r=1_000_000, w1=1_000_000),
            _call("m4", "claude-opus-9", today, i=10),
        ],
    )
    # A subagent of his session, on fast mode: twice the price.
    _write(
        project / "0a1b2c3d-0001" / "subagents" / "agent-1.jsonl",
        [_call("s1", "claude-fable-5-2", today, o=10_000, speed="fast")],
    )
    # The scheduled morning (headless, named by its run_stats row).
    _write(
        project / "0a1b2c3d-0002.jsonl",
        [_call("h1", "claude-sonnet-5-5", today, entrypoint="sdk-cli", r=1_000_000, w5=100_000)],
    )
    # A headless run nothing names, on Haiku past 100k tokens of prompt.
    _write(
        project / "0a1b2c3d-0003.jsonl",
        [_call("h2", "claude-haiku-5-5", today, entrypoint="sdk-cli", i=200_000, o=1_000)],
    )
    # Another folder's session is not DayDAG's.
    _write(
        config / "projects" / "-elsewhere" / "0a1b2c3d-0004.jsonl",
        [_call("x1", "claude-opus-5-5", today, i=1_000_000)],
    )
    return repo


def _period(repo, first=DAY, last=DAY):
    used = usage.scan([repo], since=datetime.combine(first, time.min, PT))
    return usage.total(used, first=first, last=last, tz=PT, labels={"0a1b2c3d-0002": "morning"})


def test_prices_are_exact_ids_only():
    assert usage.price_of("claude-opus-5-5") == usage.PRICES["claude-opus-5-5"]
    assert usage.price_of("claude-opus-5-5[1m]") == usage.PRICES["claude-opus-5-5"]
    assert usage.price_of("claude-sonnet-5-5-20261101") == usage.PRICES["claude-sonnet-5-5"]
    assert usage.price_of("claude-opus-5-6") is None, "a new model is not priced as an old one"


def test_a_day_is_priced_and_split(world):
    day = _period(world)

    # opus: 1M in at $4 + 100k out at $20 = $6, once for the duplicated entry
    assert day.yours["opus"] == pytest.approx(6.00)
    # fable fast: 10k out at $40, doubled = $0.80
    assert day.yours["fable"] == pytest.approx(0.80)
    assert day.your_sessions == {"0a1b2c3d-0001"}, "a subagent is its session"
    # sonnet: 1M cache read at $0.10 + 100k five-minute write at 1.25 x $2 = $0.35
    assert day.scheduled == {"morning": pytest.approx(0.35)}
    # haiku past 100k: 200k in at $0.50 + 1k out at $2.50
    assert day.other_headless == pytest.approx(0.1025)
    assert day.unpriced == {"claude-opus-9": 1}
    assert day.dollars == pytest.approx(6.00 + 0.80 + 0.35 + 0.1025)
    assert day.calls == 5, "synthetic turns, duplicates and yesterday are out"


def test_an_hour_cache_write_is_twice_input(world):
    yesterday = DAY - timedelta(days=1)
    day = _period(world, first=yesterday, last=yesterday)
    # 1M cache read at $0.20 + 1M one-hour write at 2 x $4
    assert day.yours == {"opus": pytest.approx(8.20)}


def test_a_file_untouched_since_the_window_is_not_opened(world, tmp_path):
    old = (datetime(2026, 11, 1, tzinfo=PT)).timestamp()
    project = next((tmp_path / "claude" / "projects").glob("*repo"))
    for path in project.rglob("*.jsonl"):
        os.utime(path, (old, old))
    assert usage.scan([world], since=datetime.combine(DAY, time.min, PT)) == []


def test_the_dm_reads_as_one_message(world):
    day = _period(world)
    month = _period(world, first=DAY.replace(day=1))
    text = usage.text(day, month)
    lines = text.splitlines()

    assert lines[0] == "daydag today (fri 18 dec): $7.25 at api prices"
    assert lines[1] == "- scheduled: $0.45 - morning $0.35 (sonnet), other headless $0.10"
    assert lines[2] == "- your sessions: $6.80 - 1 session, opus $6.00, fable $0.80"
    assert lines[3] == "- not priced (not in the price table): 1 calls on claude-opus-9"
    assert lines[4] == "- dec so far: $15.45"
    assert "—" not in text, "hyphens, never em dashes"


def test_a_quiet_day_still_says_so(world):
    quiet = DAY + timedelta(days=1)
    text = usage.text(_period(world, first=quiet, last=quiet), _period(world, last=quiet))
    assert text.splitlines()[0] == "daydag today (sat 19 dec): nothing ran"


def test_the_command_labels_from_run_stats_and_records(world, tmp_path, monkeypatch, capsys):
    log = tmp_path / "events.db"
    EventLog.open(log).record(RUN_STATS, {"loop": "morning"}, session="0a1b2c3d-0002")
    monkeypatch.setattr(usage, "_now", lambda: datetime.combine(DAY, time(21, 7), PT))

    code = usage.main(["day", "--folder", str(world), "--log", str(log), "--record"])

    assert code == 0
    out = capsys.readouterr().out
    assert "- scheduled: $0.45 - morning $0.35 (sonnet)" in out
    [row] = EventLog.open(log).recorded(usage.DAY_COST)
    assert row["first"] == DAY.isoformat() and row["dollars"] == pytest.approx(7.25)
    assert row["scheduled"] == {"morning": 0.35} and row["your_sessions"] == 1


def test_record_needs_a_log(capsys):
    assert usage.main(["day", "--record"]) == 2
    assert usage.main(["week"]) == 2


def test_the_job_posts_with_one_tool_on_haiku():
    script = (SCRIPTS / "day-cost.sh").read_text(encoding="utf-8")
    allowed = re.search(r"--allowedTools (.*?) </dev/null", script).group(1)

    assert allowed == 'ToolSearch "${SEND[@]}"'
    assert "SEND=(mcp__claude_ai_Slack__slack_" + "send_message)" in script
    assert 'MODEL="${DAYDAG_COST_MODEL:-haiku}"' in script
    assert "daydag.usage day --folder" in script and "--record" in script
    assert "--loop day-cost" in script, "the post is measured, so it shows as scheduled"


def test_the_gate_and_the_app_hand_it_on():
    morning = (SCRIPTS / "morning.sh").read_text(encoding="utf-8")
    gate = (SCRIPTS / "day-cost-gate.sh").read_text(encoding="utf-8")
    install = (SCRIPTS / "install-day-cost.sh").read_text(encoding="utf-8")

    assert 'exec /bin/zsh scripts/day-cost.sh "$@"' in morning
    assert 'open -g -a "$APP" --args --day-cost' in gate
    assert "com.daydag.day-cost" in install and "day-cost-gate.sh" in install
    assert "/Users/" not in install + gate, "the plist is written with this machine's paths"
