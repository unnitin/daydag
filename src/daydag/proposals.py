"""Keep ``DayDAG/Proposals/`` filed: a subfolder per kind, the done ones archived.

Each writer is told its subfolder (daily-loops' guardrail 2, weekly-planning,
weekly-progress-reporting, progress-site). This is the net under them, run by
the morning job before the brief, and by hand::

    python -m daydag.proposals file            # file and archive; print what moved
    python -m daydag.proposals file --dry-run  # print what would move; move nothing

Two moves, both mechanical:

1. A note loose in ``Proposals/`` goes to its kind's folder, by its name.
2. A note in a kind's folder whose frontmatter ``status:`` says it is done -
   ``applied``, ``superseded`` or ``expired`` - goes to
   ``Archive/proposals/<kind>/``. Deciding that a proposal landed is a
   session's call, made from live evidence (house rule 8: nothing
   auto-closes); this only carries the call out.

Every move appends a row to the log in ``Proposals/README.md``, so a path an
older note still names can be followed to where the file went. A move whose
target already exists is skipped and reported, never overwritten. The
``progress-site/`` and ``team-practices/`` folders are left to the skills that
own them.
"""

from __future__ import annotations

import datetime
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from daydag.config import ConfigError, Identities

USAGE = "usage: python -m daydag.proposals file [--dry-run] [--vault PATH]"

#: Name fragment -> kind folder, first match wins. Anything else is a draft.
KIND_BY_NAME: tuple[tuple[str, str], ...] = (
    ("workstreams-changelog", "workstreams"),
    ("progress-tab", "progress-tab"),
    ("-ingest", "ingest"),
    ("weekly-note", "weekly-notes"),
    ("weekly-refresh", "weekly-notes"),
)
DEFAULT_KIND = "drafts"
#: The folders this module files into and archives from.
KINDS = ("workstreams", "progress-tab", "weekly-notes", "ingest", DEFAULT_KIND)
#: A ``status:`` whose first word is one of these is done.
DONE = frozenset({"applied", "superseded", "expired"})

LOG_HEADING = "## Filed by `daydag.proposals`"
LOG_TABLE = "| Date | Note | From | To | Why |\n|---|---|---|---|---|"


@dataclass(frozen=True)
class Move:
    name: str
    src: str  # relative to DayDAG/
    dst: str
    why: str


@dataclass
class Report:
    moved: list[Move] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    def lines(self, dry_run: bool) -> list[str]:
        verb = "would move" if dry_run else "moved"
        head = f"proposals: {len(self.moved)} {verb}"
        if self.skipped:
            head += f", {len(self.skipped)} skipped"
        rows = [f"- {m.src} -> {m.dst} ({m.why})" for m in self.moved]
        return [head, *rows, *(f"- skipped: {s}" for s in self.skipped)]


def kind_of(name: str) -> str:
    """The kind folder a proposal's file name belongs in."""
    for fragment, kind in KIND_BY_NAME:
        if fragment in name:
            return kind
    return DEFAULT_KIND


_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def frontmatter(text: str) -> dict[str, str]:
    """The top ``---`` block's ``key: value`` lines; empty when there is none."""
    match = _FRONTMATTER.match(text)
    if not match:
        return {}
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() and not key.startswith((" ", "\t")):
            fields[key.strip()] = value.strip()
    return fields


def done_status(text: str) -> str | None:
    """``applied`` / ``superseded`` / ``expired`` when the note says so, else None."""
    status = frontmatter(text).get("status", "")
    first = re.split(r"[\s,;:(-]", status.lower(), maxsplit=1)[0] if status else ""
    return first if first in DONE else None


def plan(daydag: Path) -> Report:
    """What `file` would move under ``daydag`` (the vault's ``DayDAG/`` folder)."""
    proposals = daydag / "Proposals"
    archive = daydag / "Archive" / "proposals"
    report = Report()
    if not proposals.is_dir():
        return report
    for note in sorted(proposals.glob("*.md")):
        if note.name == "README.md":
            continue
        kind = kind_of(note.stem)
        _add(report, daydag, note, proposals / kind / note.name, f"filed as {kind}")
    for kind in KINDS:
        for note in sorted((proposals / kind).glob("*.md")):
            try:
                text = note.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as unread:
                report.skipped.append(f"{kind}/{note.name}: unreadable ({unread})")
                continue
            status = done_status(text)
            if status:
                why = frontmatter(text).get("why", "")
                reason = f"{status}: {why}" if why else status
                _add(report, daydag, note, archive / kind / note.name, reason)
    return report


def _add(report: Report, daydag: Path, src: Path, dst: Path, why: str) -> None:
    if dst.exists():
        report.skipped.append(f"{src.relative_to(daydag)}: {dst.relative_to(daydag)} exists")
        return
    report.moved.append(
        Move(src.name, str(src.relative_to(daydag)), str(dst.relative_to(daydag)), why)
    )


def apply(daydag: Path, report: Report, today: datetime.date | None = None) -> None:
    """Carry out ``report``'s moves and log each one in ``Proposals/README.md``."""
    if not report.moved:
        return
    day = (today or datetime.date.today()).isoformat()
    for move in report.moved:
        target = daydag / move.dst
        target.parent.mkdir(parents=True, exist_ok=True)
        (daydag / move.src).rename(target)
    readme = daydag / "Proposals" / "README.md"
    text = readme.read_text(encoding="utf-8") if readme.exists() else "# Proposals\n"
    if LOG_HEADING not in text:
        text = text.rstrip("\n") + f"\n\n{LOG_HEADING}\n\n{LOG_TABLE}\n"
    rows = "".join(
        f"| {day} | `{m.name}` | `{m.src}` | `{m.dst}` | {m.why.replace('|', '/')} |\n"
        for m in report.moved
    )
    readme.write_text(text.rstrip("\n") + "\n" + rows, encoding="utf-8")


def file(daydag: Path, dry_run: bool = False, today: datetime.date | None = None) -> Report:
    report = plan(daydag)
    if not dry_run:
        apply(daydag, report, today)
    return report


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] != "file":
        print(USAGE, file=sys.stderr)
        return 2
    dry_run = "--dry-run" in args
    if "--vault" in args:
        after = args[args.index("--vault") + 1 :]
        if not after or after[0].startswith("--"):
            print("--vault needs the vault's path", file=sys.stderr)
            return 2
        root = after[0]
    else:
        try:
            root = Identities.from_file(Path(".env")).get("VAULT_ROOT", "")
        except ConfigError as broken:
            print(f"couldn't file proposals: {broken}", file=sys.stderr)
            return 2
    if not root:
        print("couldn't file proposals: VAULT_ROOT is not set", file=sys.stderr)
        return 2
    daydag = Path(os.path.expandvars(root.strip())).expanduser() / "DayDAG"
    if not daydag.is_dir():
        print(f"couldn't file proposals: no {daydag}", file=sys.stderr)
        return 2
    print("\n".join(file(daydag, dry_run).lines(dry_run)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
