"""`daydag.proposals file`: the net under every writer of DayDAG/Proposals."""

import datetime

import pytest

from daydag import proposals

DAY = datetime.date(2026, 12, 14)


@pytest.fixture
def daydag(tmp_path):
    root = tmp_path / "DayDAG"
    (root / "Proposals").mkdir(parents=True)
    (root / "Proposals" / "README.md").write_text("# Proposals\n\nWhat each folder holds.\n")
    return root


def note(path, body="# a proposal\n", **fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    head = "".join(f"{k}: {v}\n" for k, v in fields.items())
    path.write_text(f"---\n{head}---\n{body}" if fields else body)
    return path


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("2026-09-06-workstreams-changelog", "workstreams"),
        ("2026-09-07-progress-tab-v090726", "progress-tab"),
        ("2026-09-15-ingest", "ingest"),
        ("2026-09-15-weekly-note-movement", "weekly-notes"),
        ("2026-09-03-weekly-refresh-after-review", "weekly-notes"),
        ("2026-11-04-devops-guidelines", "drafts"),
    ],
)
def test_a_loose_note_goes_to_its_kind_by_name(daydag, name, kind):
    note(daydag / "Proposals" / f"{name}.md")
    report = proposals.file(daydag, today=DAY)
    assert (daydag / "Proposals" / kind / f"{name}.md").exists()
    assert not (daydag / "Proposals" / f"{name}.md").exists()
    assert report.moved[0].why == f"filed as {kind}"


def test_a_note_marked_done_moves_to_the_archive_and_the_log_says_why(daydag):
    note(
        daydag / "Proposals" / "drafts" / "2026-09-15-offer-package-edits.md",
        status="superseded - became a consulting agreement",
        why="signed, effective 1 Nov",
    )
    proposals.file(daydag, today=DAY)
    assert (
        daydag / "Archive" / "proposals" / "drafts" / "2026-09-15-offer-package-edits.md"
    ).exists()
    log = (daydag / "Proposals" / "README.md").read_text()
    assert "What each folder holds." in log, "the README's own text is kept"
    assert proposals.LOG_HEADING in log
    name = "2026-09-15-offer-package-edits.md"
    assert (
        f"| 2026-12-14 | `{name}` | `Proposals/drafts/{name}` | `Archive/proposals/drafts/{name}`"
        " | superseded: signed, effective 1 Nov |"
    ) in log


def test_an_open_note_stays_where_it_is(daydag):
    draft = note(
        daydag / "Proposals" / "drafts" / "2026-11-04-devops-guidelines.md",
        status="draft v0.1 - not shared yet",
    )
    bare = note(daydag / "Proposals" / "workstreams" / "2026-09-06-workstreams-changelog.md")
    assert proposals.file(daydag, today=DAY).moved == []
    assert draft.exists() and bare.exists()


def test_a_word_inside_a_status_is_not_a_verdict(daydag):
    """`draft - applied once the owner agrees` is a draft: only the first word counts."""
    kept = note(
        daydag / "Proposals" / "drafts" / "x.md", status="draft - applied once the owner agrees"
    )
    proposals.file(daydag, today=DAY)
    assert kept.exists()


def test_a_dry_run_moves_nothing_and_logs_nothing(daydag):
    loose = note(daydag / "Proposals" / "2026-09-08-workstreams-changelog.md")
    before = (daydag / "Proposals" / "README.md").read_text()
    report = proposals.file(daydag, dry_run=True, today=DAY)
    assert len(report.moved) == 1
    assert loose.exists()
    assert (daydag / "Proposals" / "README.md").read_text() == before
    assert report.lines(dry_run=True)[0] == "proposals: 1 would move"


def test_an_existing_target_is_never_overwritten(daydag):
    note(daydag / "Proposals" / "drafts" / "same.md", body="the one already filed\n")
    loose = note(daydag / "Proposals" / "same.md", body="a second copy\n")
    report = proposals.file(daydag, today=DAY)
    assert report.moved == []
    assert report.skipped == ["Proposals/same.md: Proposals/drafts/same.md exists"]
    assert loose.exists()
    assert (daydag / "Proposals" / "drafts" / "same.md").read_text() == "the one already filed\n"


def test_the_readme_and_the_skills_own_folders_are_left_alone(daydag):
    site = note(daydag / "Proposals" / "progress-site" / "2026-12-31.md", status="published")
    practices = note(daydag / "Proposals" / "team-practices" / "x.md", status="applied")
    assert proposals.file(daydag, today=DAY).moved == []
    assert site.exists() and practices.exists()
    assert (daydag / "Proposals" / "README.md").exists()


def test_main_reads_the_vault_from_its_flag(daydag, capsys):
    note(daydag / "Proposals" / "2026-09-18-ingest.md")
    assert proposals.main(["file", "--vault", str(daydag.parent)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("proposals: 1 moved")
    assert "Proposals/2026-09-18-ingest.md -> Proposals/ingest/2026-09-18-ingest.md" in out


def test_the_morning_job_files_proposals_and_a_dry_run_moves_nothing():
    from pathlib import Path

    morning = (Path(__file__).parents[1] / "scripts" / "morning.sh").read_text()
    assert ".venv/bin/python -m daydag.proposals file ||" in morning
    assert ".venv/bin/python -m daydag.proposals file --dry-run ||" in morning
