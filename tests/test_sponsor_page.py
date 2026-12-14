"""The unattended progress-site run stages; only a session publishes.

`claude -p` has no artifact tools: they come from the interactive client, not
from `claude mcp`, so a headless run can neither see who can open the site nor
publish it (found 2026-12-12, when the run could only fall back to staging). The
runner says so outright instead of carrying tools it cannot reach: it builds,
checks and stages, and "publish the site" in a session does the rest. The Gmail
draft for an offline call moved with the publish, so it always matches what is
live. These tests keep both out of the headless allowlist.
"""

import re
from pathlib import Path

RUNNER = Path(__file__).resolve().parent.parent / "scripts" / "sponsor-page.sh"


def _code_lines():
    """The runner without its comments, which explain the rule and name the tools."""
    return [line for line in RUNNER.read_text().splitlines() if not line.lstrip().startswith("#")]


def test_the_headless_runner_holds_no_artifact_tool():
    hits = [line.strip() for line in _code_lines() if "mcp__claude-artifacts__" in line]
    assert hits == []


def test_the_headless_runner_drafts_no_email():
    pattern = re.compile(r"Gmail__(create_draft|update_draft|send_message)")
    hits = [line.strip() for line in _code_lines() if pattern.search(line)]
    assert hits == []


def test_its_dm_says_how_to_publish():
    assert "say publish the site" in RUNNER.read_text()
