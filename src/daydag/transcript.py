"""A run's own transcript: what the connectors returned, and what the run cost.

USING IT
    python -m daydag.run render morning --session <id> --log events.db
                                    # the payloads come from the session's transcript
    python -m daydag.transcript stats --session <id> --loop morning --log events.db \
        --sent-with <the job's send tool>
                                    # one `run_stats` row: minutes, calls, tokens, the post check
    python -m daydag.transcript report --log events.db   # the last runs, one line each

    run = Transcript.load(path)                 # the session file and its subagents
    run.calls                                   # every tool call, paired with its result
    built = payloads(steps, run.calls, ids)     # -> what `run.render` takes
    run.stats("morning")                        # -> Stats

CONTRACTS - break one and the guarantee is gone
    1. It fetches nothing. Claude Code writes every tool result into the
       session's transcript as it arrives; this reads that file. `run`'s
       contract 1 stands: the package still holds no connector client.
    2. The model copies nothing. Before this, a scheduled morning spent most of
       its 20 to 40 minutes retyping 100k-170k characters of connector results
       into a payloads file, then pasting the brief back. Output tokens are the
       slow ones, and a retyped quote is a paraphrase waiting to happen (house
       rule 1). Here every quote is the connector's own bytes.
    3. A step nothing answered leaves its key OUT, and so does a call that
       errored or a result this cannot read. That renders "couldn't check X";
       an empty list would say "looked, found nothing", which is a different
       and false fact.
    4. A call counts for a step only if it asked what the step asked: the same
       calendar day, the same search terms, the same conversation. A search the
       model made off-plan is not mistaken for the plan's.
    5. When a result was too large and Claude Code saved it to a file, only a
       file inside the session's own folder is followed.

WHY IT EXISTS
    The 2026-12-19 measurement: 40-80 model calls a morning, each re-reading
    about 200k tokens of context, and 125k-180k output tokens - most of them
    the payload, retyped. The connector results were already on disk.

KNOWN LIMIT
    It shapes the sources the scheduled morning fetches: calendar, the Slack
    searches, the Gmail searches, the weekly note, and the closure reads. A
    step of any other source (Jira, GitHub, a channel sweep) is not built here;
    render takes it from `--payloads` as before. The Slack connector answers in
    formatted text rather than JSON, so its parser follows that text's labels
    (`From:`, `Message_ts:`, `Permalink:`) and a label renamed upstream reads
    as "couldn't check slack" until this is taught the new one.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from daydag import recipes
from daydag.ledger import _NOTES_DOC_MARKER

__all__ = [
    "RUN_STATS",
    "Call",
    "Stats",
    "Transcript",
    "locate",
    "main",
    "payloads",
]

#: The event kind one finished run is recorded under.
RUN_STATS = "run_stats"

#: What the morning's render prints between the DM and its thread reply
#: (`budget._SEPARATOR`), repeated here so reading a transcript needs no budget.
_THREAD_SEPARATOR = "\n\n--- thread ---\n\n"

_SESSION_ID = re.compile(r"^[0-9a-fA-F][0-9a-fA-F-]{7,63}$")
_SAVED_TO = re.compile(r"[Oo]utput has been saved to (?P<path>/\S+?)\.?(?=\s|$)")


# -- reading the file ---------------------------------------------------------


@dataclass(frozen=True)
class Call:
    """One tool call and what came back.

    ``name`` is the tool's full name (``mcp__claude_ai_Slack__slack_read_channel``);
    ``tool`` is its last part (``slack_read_channel``). ``text`` is the result as
    the model saw it, or the saved file's text when the result was too large.
    ``stdout`` is a shell command's own stdout, apart from its stderr.
    """

    name: str
    input: Mapping[str, Any]
    text: str
    error: bool
    stdout: str | None = None

    @property
    def tool(self) -> str:
        return self.name.rsplit("__", 1)[-1]


def locate(session: str, *, root: Path | None = None) -> Path | None:
    """The transcript of ``session``, or None when there is none.

    Claude Code files a session under a folder named for its working directory;
    globbing for the id finds it without re-deriving that name.
    """
    if not _SESSION_ID.match(session):
        return None
    if root is None:
        base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser()
        root = base / "projects"
    found = sorted(root.glob(f"*/{session}.jsonl"), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


def _lines(path: Path) -> list[dict[str, Any]]:
    entries = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    for line in text.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue  # a line half-written while the run was still going
        if isinstance(entry, dict):
            entries.append(entry)
    return entries


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(part.get("text", "")) for part in content if isinstance(part, Mapping))
    return ""


@dataclass
class Transcript:
    """A session's entries, its subagents' included."""

    path: Path
    entries: list[dict[str, Any]]
    subagent_entries: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path | str) -> Transcript:
        path = Path(path)
        folder = path.with_suffix("")
        subagents: list[dict[str, Any]] = []
        for extra in sorted((folder / "subagents").glob("*.jsonl")):
            subagents.extend(_lines(extra))
        return cls(path=path, entries=_lines(path), subagent_entries=subagents)

    @property
    def _folder(self) -> Path:
        return self.path.with_suffix("")

    def _saved(self, text: str) -> str | None:
        """The file a too-large result was saved to - only inside this session."""
        found = _SAVED_TO.search(text)
        if not found:
            return None
        saved = Path(found["path"])
        try:
            saved.resolve().relative_to(self._folder.resolve())
            return saved.read_text(encoding="utf-8")
        except (ValueError, OSError):
            return None

    @property
    def calls(self) -> list[Call]:
        uses: dict[str, Mapping[str, Any]] = {}
        calls: list[Call] = []
        for entry in [*self.entries, *self.subagent_entries]:
            message = entry.get("message")
            if not isinstance(message, Mapping):
                continue
            content = message.get("content")
            if not isinstance(content, list):
                continue
            if entry.get("type") == "assistant":
                for block in content:
                    if isinstance(block, Mapping) and block.get("type") == "tool_use":
                        uses[str(block.get("id"))] = block
                continue
            if entry.get("type") != "user":
                continue
            for block in content:
                if not isinstance(block, Mapping) or block.get("type") != "tool_result":
                    continue
                use = uses.get(str(block.get("tool_use_id")))
                if use is None:
                    continue
                text = _content_text(block.get("content"))
                error = bool(block.get("is_error"))
                saved = self._saved(text)
                if saved is not None:
                    text, error = saved, False
                extra = entry.get("toolUseResult")
                stdout = extra.get("stdout") if isinstance(extra, Mapping) else None
                calls.append(
                    Call(
                        name=str(use.get("name", "")),
                        input=use.get("input") if isinstance(use.get("input"), Mapping) else {},
                        text=text,
                        error=error,
                        stdout=stdout if isinstance(stdout, str) else None,
                    )
                )
        return calls

    def plan_steps(self, loop: str) -> list[dict[str, Any]] | None:
        """The steps `daydag.run plan <loop>` printed in this session, latest run."""
        for call in reversed(self.calls):
            command = str(call.input.get("command", ""))
            if call.tool != "Bash" or call.error or f"daydag.run plan {loop}" not in command:
                continue
            parsed = _first_json(call.stdout if call.stdout is not None else call.text)
            if isinstance(parsed, Mapping) and isinstance(parsed.get("steps"), list):
                return [step for step in parsed["steps"] if isinstance(step, Mapping)]
        return None

    def stats(self, loop: str, *, sent_with: Iterable[str] = ()) -> Stats:
        """What the run cost; ``sent_with`` names the tools its posts went out
        through - the job's own send allowlist, so this package never names a
        send tool (`test_guardrails`' outbound tripwire). None given, nothing
        counts as posted."""
        return _stats(self, loop, frozenset(sent_with))


def _first_json(text: str) -> Any:
    start = text.find("{")
    if start < 0:
        return None
    try:
        value, _ = json.JSONDecoder().raw_decode(text[start:])
    except ValueError:
        return None
    return value


def _json(call: Call) -> Any:
    if call.error:
        return None
    try:
        return json.loads(call.text)
    except ValueError:
        return None


# -- matching a call to the step that asked for it ---------------------------


def _terms(value: Any) -> frozenset[str]:
    """A query's terms, in any order: `a after:x` asks what `after:x a` does."""
    return frozenset(str(value or "").split())


def _search_terms(call_input: Mapping[str, Any]) -> frozenset[str]:
    """A Slack search's terms, whichever fields the connector took them in."""
    words = str(call_input.get("query") or "").split()
    keywords = call_input.get("keywords")
    if isinstance(keywords, list):
        words += [str(k) for k in keywords]
    elif keywords:
        words += str(keywords).split()
    words += str(call_input.get("filters") or "").split()
    return frozenset(words)


def _channel_types(value: Any) -> frozenset[str]:
    return frozenset(part.strip() for part in str(value or "").split(",") if part.strip())


def _asks_slack(call: Call, detail: Mapping[str, Any]) -> bool:
    if call.tool not in ("slack_search_public_and_private", "slack_search_public"):
        return False
    if _search_terms(call.input) != _terms(detail.get("query")):
        return False
    wanted = _channel_types(detail.get("channel_types"))
    return not wanted or _channel_types(call.input.get("channel_types")) == wanted


# -- slack: the connector answers in labelled text ---------------------------

_RESULT = re.compile(r"^### Result \d+ of \d+\s*$", re.MULTILINE)
_CHANNEL = re.compile(r"^Channel:\s*(?P<name>.*?)\s*\(ID:\s*(?P<id>[A-Z0-9]+)\)", re.MULTILINE)
_FROM = re.compile(
    r"^-?\s*From:\s*(?P<who>[^<(\n]*?)\s*(?:<[^>\n]*>)?\s*\((?:ID:\s*)?(?P<id>[A-Z0-9]+)\)",
    re.MULTILINE,
)
_TS = re.compile(r"^Message[_ ](?:ts|TS):\s*(?P<ts>\d+\.\d+)", re.MULTILINE)
_PERMALINK = re.compile(r"^Permalink:.*?\((?P<url>https?://[^)\s]+)\)", re.MULTILINE)
_TEXT_ENDS = re.compile(r"^(?:Reply count|Context before|Context after|Files?):", re.MULTILINE)
#: What a channel read appends inside a message's quote, after its text: the
#: reply count, the reactions, the files, an unfurled link (whose URL runs on to
#: the next line, so the quote is cut at the first note, not trimmed from the
#: end). Shaped tightly - `Thread: 3 replies (`, `Reactions: name (2)`,
#: `Files: a.png (ID: F1, image/png, 2 KB)` - so the message's own words are
#: not taken for one. An unfurl's title is free text, so `Attachment:` counts
#: only after the message's first line.
_READ_NOTE = re.compile(
    r"^(?:Thread: \d+ repl(?:y|ies) \(|Reactions: (?:[\w+:'-]+ \(\d+\),? ?)+$"
    r"|Files?: .*\((?:ID: )?\w+, [\w.+-]+/[\w.+-]+, [\d.]+ ?\w+\))"
)
_UNFURL = re.compile(r"^Attachment: ")


def _unquote(lines: Sequence[str]) -> str:
    """The message text, without the connector's `> ` quoting."""
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    while lines and not lines[0].strip():
        lines = lines[1:]
    if lines and all(line.startswith(">") for line in lines if line.strip()):
        lines = [line[2:] if line.startswith("> ") else line[1:] for line in lines]
    return "\n".join(lines)


def _thread_of(url: str) -> str | None:
    found = re.search(r"[?&]thread_ts=(\d+\.\d+)", url)
    return found[1] if found else None


def slack_search(text: str) -> list[dict[str, Any]] | None:
    """The messages a search returned, or None when ``text`` is not a search answer."""
    parsed = _first_json(text)
    body = parsed.get("results") if isinstance(parsed, Mapping) else None
    if not isinstance(body, str):
        return None
    records = []
    for block in _RESULT.split(body)[1:]:
        block = re.split(r"^---\s*$", block, maxsplit=1, flags=re.MULTILINE)[0]
        ts, sender, link = _TS.search(block), _FROM.search(block), _PERMALINK.search(block)
        if not (ts and link):
            continue  # a file hit, not a message
        start = re.search(r"^Text:[ \t]*", block, re.MULTILINE)
        said = block[start.end() :] if start else ""
        ends = _TEXT_ENDS.search(said)
        said = said[: ends.start()] if ends else said
        channel = _CHANNEL.search(block)
        record: dict[str, Any] = {
            "ts": ts["ts"],
            "text": _unquote(said.split("\n")),
            "permalink": link["url"],
            "who": sender["who"].strip() if sender else "",
            "user": sender["id"] if sender else "",
        }
        if channel:
            record["channel"], record["channel_name"] = channel["id"], channel["name"]
        thread = _thread_of(link["url"])
        if thread:
            record["thread_ts"] = thread
        records.append(record)
    return records


_READ_BLOCK = re.compile(
    r"^(?:=== Message from .*===|=== THREAD PARENT MESSAGE ===|--- Reply \d+ of \d+ ---)\s*$",
    re.MULTILINE,
)
_READ_HEADER = re.compile(
    r"^=== Message from (?P<who>[^<(\n]*?)\s*(?:<[^>\n]*>)?\s*\((?P<id>[A-Z0-9]+)\)", re.MULTILINE
)


def slack_read(
    text: str, *, channel: str, base: str, thread: str | None
) -> list[dict[str, Any]] | None:
    """The messages a channel or thread read returned, or None if unreadable.

    Only the connector's detailed answer carries each message's ts and sender;
    the concise one does not, so it reads as not read at all.
    """
    parsed = _first_json(text)
    body = parsed.get("messages") if isinstance(parsed, Mapping) else None
    if not isinstance(body, str):
        return None
    starts = [m.start() for m in _READ_BLOCK.finditer(body)]
    if not starts:
        return [] if not body.strip() or "no more messages" in body.casefold() else None
    records = []
    for begin, end in zip(starts, [*starts[1:], len(body)], strict=True):
        block = body[begin:end]
        cut = re.search(r"^=== THREAD REPLIES", block, re.MULTILINE)
        block = block[: cut.start()] if cut else block
        ts = _TS.search(block)
        sender = _READ_HEADER.search(block) or _FROM.search(block)
        if not ts:
            continue
        quoted = [line for line in block.split("\n") if line.startswith(">")]
        notes = [
            i
            for i, line in enumerate(quoted)
            if _READ_NOTE.match(line[1:].lstrip(" ")) or (i and _UNFURL.match(line[1:].lstrip(" ")))
        ]
        quoted = quoted[: notes[0]] if notes else quoted
        record: dict[str, Any] = {
            "ts": ts["ts"],
            "text": _unquote(quoted),
            "user": sender["id"] if sender else "",
            "who": sender["who"].strip() if sender else "",
            "channel": channel,
            "permalink": f"{base}/archives/{channel}/p{ts['ts'].replace('.', '')}",
        }
        # No `thread_ts` on the record: `run._thread_replies` narrows to the
        # ask's thread whenever one carries it, and the payloads the agent
        # handed over never did - this changes how the data arrives, not what
        # counts as an answer.
        if thread and ts["ts"] != thread:
            record["permalink"] += f"?thread_ts={thread}&cid={channel}"
        records.append(record)
    return records


# -- gmail --------------------------------------------------------------------


def _mail_record(message: Mapping[str, Any]) -> dict[str, Any]:
    record = {
        "id": message.get("id"),
        "threadId": message.get("threadId"),
        "subject": message.get("subject"),
        "date": message.get("date"),
        "internalDate": message.get("internalDate"),
        "snippet": message.get("snippet"),
        "body": message.get("plaintextBody"),
        "permalink": message.get("viewUrl"),
        "to": message.get("toRecipients"),
        "from": message.get("sender"),
    }
    return {key: value for key, value in record.items() if value not in (None, "")}


_ADDRESS = re.compile(r"<([^>]+)>")


def _his(message: Mapping[str, Any], principal: str) -> bool:
    """Whether he sent ``message``: its SENT label, or, on a search hit that
    carries no labels, its sender. Unknown is not his."""
    labels = message.get("labelIds")
    if isinstance(labels, list):
        return "SENT" in labels
    sender = str(message.get("sender") or "")
    found = _ADDRESS.search(sender)
    address = (found[1] if found else sender).strip().casefold()
    return bool(principal) and address == principal.strip().casefold()


def _gmail(
    calls: Sequence[Call], detail: Mapping[str, Any], *, sent_only: bool, principal: str = ""
) -> list[dict[str, Any]] | None:
    searches = [
        call
        for call in calls
        if call.tool == "search_threads"
        and _terms(call.input.get("query")) == _terms(detail.get("query"))
    ]
    answers = [_json(call) for call in searches]
    if not searches or not any(isinstance(answer, Mapping) for answer in answers):
        return None
    hits: list[tuple[str, str, Mapping[str, Any]]] = []
    for answer in answers:
        if not isinstance(answer, Mapping):
            continue
        for thread in answer.get("threads") or []:
            if not isinstance(thread, Mapping):
                continue
            for message in thread.get("messages") or [{}]:
                if isinstance(message, Mapping):
                    hits.append(
                        (str(message.get("id") or ""), str(thread.get("id") or ""), message)
                    )
    opened: dict[str, Mapping[str, Any]] = {}
    by_thread: dict[str, list[Mapping[str, Any]]] = {}
    threads: dict[str, list[Mapping[str, Any]]] = {}
    for call in calls:
        answer = _json(call)
        if not isinstance(answer, Mapping):
            continue
        if call.tool == "get_message" and answer.get("id"):
            opened[str(answer["id"])] = answer
            by_thread.setdefault(str(answer.get("threadId") or ""), []).append(answer)
        elif call.tool == "get_thread" and answer.get("id"):
            threads[str(answer["id"])] = [
                m for m in answer.get("messages") or [] if isinstance(m, Mapping)
            ]
    # A thread read returns every message in it, years back; the search's own
    # `after:` is the window this step asked about.
    window = re.search(r"after:(\d{4})/(\d{2})/(\d{2})", str(detail.get("query") or ""))
    since = "-".join(window.groups()) if window else ""
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for message_id, thread_id, hit in hits:
        if message_id and message_id in opened:
            found = [opened[message_id]]
        elif not message_id and thread_id in by_thread:
            # A search in the ids-only view names threads, not messages: what
            # was opened in that thread is what it answered.
            found = by_thread[thread_id]
        elif thread_id in threads:
            whole = threads[thread_id]
            found = (
                whole
                if sent_only
                else [m for m in whole if str(m.get("id")) == message_id] or whole
            )
        else:
            found = [{**hit, "threadId": hit.get("threadId") or thread_id}]
        for message in found:
            if not (message.get("subject") or message.get("snippet")):
                continue  # a bare id says nothing a brief can quote
            if sent_only and not _his(message, principal):
                continue
            if sent_only and since and str(message.get("date") or "9")[:10] < since:
                continue
            key = str(message.get("id") or "")
            if key and key in seen:
                continue
            seen.add(key)
            records.append(_mail_record(message))
    # Hits that none of could be read are not "nothing there": an `in:sent`
    # search with hits has mail of his in it, and a notes search with hits has
    # notes. Saying otherwise would close a loop on missing evidence.
    if hits and not records and any(message_id or thread_id for message_id, thread_id, _ in hits):
        return None
    return records


# -- calendar -------------------------------------------------------------------

#: The connector's event types, as `prep_ahead` reads them, in the ledger's words.
_KINDS = {"OUT_OF_OFFICE": "ooo", "FOCUS_TIME": "focus"}


def _person(attendee: Any) -> bool:
    if not isinstance(attendee, Mapping):
        return False
    # A room's address is <id>@resource.calendar.google.com: compare the domain
    # whole, so a person whose address merely ends in those words still counts.
    domain = str(attendee.get("email", "")).rpartition("@")[2].lower()
    return not attendee.get("resource") and domain != "resource.calendar.google.com"


def calendar_record(event: Mapping[str, Any]) -> dict[str, Any]:
    """Google's event in the shape the ledger and the brief read (SKILL.md's table)."""
    attendees = event.get("attendees") or []
    organizer = event.get("organizer") if isinstance(event.get("organizer"), Mapping) else {}
    me = next((a for a in attendees if isinstance(a, Mapping) and a.get("self")), None)
    record: dict[str, Any] = {
        "id": event.get("id"),
        "summary": event.get("summary"),
        "start": event.get("start"),
        "end": event.get("end"),
        "status": event.get("status"),
        "attendees": [
            {k: a[k] for k in ("email", "displayName", "responseStatus", "optional") if k in a}
            for a in attendees
            if _person(a)
        ],
        "organizer": organizer.get("email"),
        "organizer_is_self": bool(organizer.get("self")),
        "permalink": event.get("htmlLink"),
        "eventType": event.get("eventType"),
        # The notes doc google attaches to the event, told by its URL marker -
        # not its title, which is localized, and not "has an attachment", which
        # a series-wide recording also is (SKILL.md, "Shaping the calendar").
        "notes_attached": any(
            _NOTES_DOC_MARKER in str(item.get("fileUrl", ""))
            for item in event.get("attachments") or []
            if isinstance(item, Mapping)
        ),
    }
    if me is not None and me.get("responseStatus"):
        record["response_status"] = me["responseStatus"]
    if str(event.get("eventType")) in _KINDS:
        record["kind"] = _KINDS[str(event["eventType"])]
    return {key: value for key, value in record.items() if value is not None}


def _calendar(calls: Sequence[Call], detail: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    day = str(detail.get("day") or "")
    answers = [
        _json(call)
        for call in calls
        if call.tool == "list_events"
        and day
        and str(call.input.get("startTime") or call.input.get("timeMin") or "").startswith(day)
    ]
    answers = [answer for answer in answers if isinstance(answer, Mapping)]
    if not answers:
        return None
    seen: set[str] = set()
    events = []
    for answer in answers:
        for event in answer.get("events") or []:
            if isinstance(event, Mapping) and str(event.get("id")) not in seen:
                seen.add(str(event.get("id")))
                events.append(calendar_record(event))
    return events


# -- the vault ----------------------------------------------------------------


def _vault(detail: Mapping[str, Any], identities: Mapping[str, str]) -> tuple[bool, str | None]:
    """(read, text). The note is on this disk; a connector was never needed for it.

    Not read is (False, None); a note that does not exist is (True, None).
    """
    relative = str(detail.get("path") or "")
    parts = [part for part in relative.split("/") if part]
    if parts and parts[0] == recipes.VAULT_PREFIX:
        parts = parts[1:]
    if not parts:
        return False, None
    try:
        path = recipes.vault_path(identities, *parts)
        return True, path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return True, None
    except (OSError, recipes.RecipeError):
        return False, None


# -- closure reads ----------------------------------------------------------


def _closure(calls: Sequence[Call], detail: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    channel = str(detail.get("conversation") or "")
    thread = str(detail.get("thread_ts") or "") or None
    key = str(detail.get("key") or "")
    base = key.split("/archives/", 1)[0] if "/archives/" in key else ""
    if not channel or not base:
        return None
    read: list[dict[str, Any]] | None = None
    for call in calls:
        if str(call.input.get("channel_id") or "") != channel or call.error:
            continue
        if call.tool == "slack_read_channel":
            oldest = detail.get("oldest")
            if oldest and str(call.input.get("oldest") or "") not in ("", str(oldest)):
                continue
            records = slack_read(call.text, channel=channel, base=base, thread=None)
        # A thread read is told by what it asked - this conversation, this
        # thread's ts - like every other match here (contract 4). It is a
        # finished result read as data: nothing here receives or acts on a
        # message.
        elif "Slack" in call.name and thread and str(call.input.get("message_ts")) == thread:
            records = slack_read(call.text, channel=channel, base=base, thread=thread)
        else:
            continue
        if records is not None:
            read = [*(read or []), *records]
    if read is None:
        return None
    unique: dict[str, dict[str, Any]] = {}
    for record in read:
        unique.setdefault(record["ts"], record)
    return list(unique.values())


# -- the whole payload --------------------------------------------------------

_SLACK = frozenset({"slack", "morning_sent", "morning_to_him", "slack_sent"})
_MAIL = {"gmail": False, "morning_mail_sent": True, "gmail_sent": True}


def payloads(
    steps: Iterable[Mapping[str, Any]],
    calls: Sequence[Call],
    identities: Mapping[str, str],
) -> dict[str, Any]:
    """The payloads `run.render` takes, built from the session's own results.

    Steps of one source share its key - two `morning_to_him` searches are one
    list - and a source with no step answered is left out (contract 3).
    """
    built: dict[str, Any] = {}
    closure: dict[str, Any] = {}
    for step in steps:
        source = str(step.get("source") or "")
        detail = step.get("detail") if isinstance(step.get("detail"), Mapping) else {}
        if source in _SLACK:
            answered = [slack_search(call.text) for call in calls if _asks_slack(call, detail)]
            found = [record for answer in answered if answer is not None for record in answer]
            if any(answer is not None for answer in answered):
                merged = {r["permalink"]: r for r in [*built.get(source, []), *found]}
                built[source] = list(merged.values())
        elif source in _MAIL:
            records = _gmail(
                calls,
                detail,
                sent_only=_MAIL[source],
                principal=str(identities.get("EMAIL_PRINCIPAL") or ""),
            )
            if records is not None:
                merged = {(r.get("id") or id(r)): r for r in [*built.get(source, []), *records]}
                built[source] = list(merged.values())
        elif source == "calendar":
            events = _calendar(calls, detail)
            if events is not None:
                built[source] = [*built.get(source, []), *events]
        elif source == "vault":
            read, text = _vault(detail, identities)
            if read:
                built["vault"] = text
        elif source == "closure":
            records = _closure(calls, detail)
            if records is not None:
                closure[str(detail.get("key"))] = records
    if closure:
        built["closure"] = closure
    return built


# -- what the run cost --------------------------------------------------------


@dataclass(frozen=True)
class Stats:
    """One run, measured from its transcript."""

    loop: str
    started: str
    minutes: float
    model: str
    model_calls: int
    input_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    output_tokens: int
    tool_calls: dict[str, int]
    tool_errors: int
    posts: int
    #: None when nothing was posted (a dry run, a failed one) or the loop has
    #: no render to compare with (the progress site writes its own DM). A
    #: loop that renders but posted without rendering is False: composed.
    posted_matches_render: bool | None

    def to_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in self.__dataclass_fields__}

    def line(self) -> str:
        posted = {None: "not posted", True: "posted = render", False: "posted != render"}
        total = self.input_tokens + self.cache_read_tokens + self.cache_write_tokens
        return (
            f"{self.started[:16]} {self.loop} {self.model or '?'}: {self.minutes:.0f} min,"
            f" {self.model_calls} model calls, {total / 1e6:.1f}M in"
            f" ({self.cache_read_tokens / max(total, 1):.0%} cached),"
            f" {self.output_tokens / 1e3:.0f}k out, {sum(self.tool_calls.values())} tool calls"
            f" ({self.tool_errors} failed), {posted[self.posted_matches_render]}"
        )


def _when(entry: Mapping[str, Any]) -> datetime | None:
    try:
        return datetime.fromisoformat(str(entry.get("timestamp")).replace("Z", "+00:00"))
    except ValueError:
        return None


def _stats(run: Transcript, loop: str, sent_with: frozenset[str] = frozenset()) -> Stats:
    usage: dict[str, Mapping[str, Any]] = {}
    models: Counter[str] = Counter()
    for entry in [*run.entries, *run.subagent_entries]:
        message = entry.get("message")
        if entry.get("type") != "assistant" or not isinstance(message, Mapping):
            continue
        model = str(message.get("model") or "")
        if model.startswith("<"):
            continue  # Claude Code's own synthetic turns cost nothing
        # One API response is written as one entry per content block, each
        # carrying the same usage: count it once per message id.
        key = str(message.get("id") or id(message))
        if isinstance(message.get("usage"), Mapping):
            usage[key] = message["usage"]
            models[model] += 1
    times = [t for t in (_when(e) for e in run.entries) if t is not None]
    calls = run.calls
    tools: Counter[str] = Counter(call.name.replace("mcp__claude_ai_", "") for call in calls)
    rendered = next(
        (
            call
            for call in reversed(calls)
            if call.tool == "Bash"
            and not call.error
            and f"daydag.run render {loop}" in str(call.input.get("command", ""))
            and "--full" not in str(call.input.get("command", ""))
        ),
        None,
    )
    posts = [call for call in calls if call.name in sent_with and not call.error]
    from daydag.run import LOOPS  # run imports this module

    matches: bool | None = None
    if posts and rendered is None and loop in LOOPS:
        matches = False  # a loop that renders posted without rendering: composed by hand
    elif posts and rendered is not None:
        printed = (rendered.stdout if rendered.stdout is not None else "").rstrip("\n")
        head, _, thread = printed.partition(_THREAD_SEPARATOR)
        tops = [str(p.input.get("message", "")) for p in posts if not p.input.get("thread_ts")]
        replies = [str(p.input.get("message", "")) for p in posts if p.input.get("thread_ts")]
        matches = (
            bool(printed) and tops == [head] and (replies == [thread] if thread else not replies)
        )

    def total(name: str) -> int:
        return sum(int(u.get(name) or 0) for u in usage.values())

    return Stats(
        loop=loop,
        started=times[0].isoformat() if times else "",
        minutes=round((times[-1] - times[0]).total_seconds() / 60, 1) if len(times) > 1 else 0.0,
        model=models.most_common(1)[0][0] if models else "",
        model_calls=len(usage),
        input_tokens=total("input_tokens"),
        cache_read_tokens=total("cache_read_input_tokens"),
        cache_write_tokens=total("cache_creation_input_tokens"),
        output_tokens=total("output_tokens"),
        tool_calls=dict(tools.most_common()),
        tool_errors=sum(1 for call in calls if call.error),
        posts=len(posts),
        posted_matches_render=matches,
    )


# -- the command --------------------------------------------------------------


def _arg(args: list[str], flag: str) -> str | None:
    if flag in args[:-1]:
        return args[args.index(flag) + 1]
    return None


def main(argv: list[str] | None = None) -> int:
    from daydag.state import EventLog

    args = list(sys.argv[1:] if argv is None else argv)
    command = args[0] if args else ""
    log = _arg(args, "--log")
    if command == "report":
        if not log:
            print("report needs --log PATH", file=sys.stderr)
            return 2
        last = int(_arg(args, "--last") or 10)
        rows = EventLog.open(log).recorded(RUN_STATS)[-last:]
        if not rows:
            print("no runs measured yet")
        for row in rows:
            print(Stats(**{k: row.get(k) for k in Stats.__dataclass_fields__}).line())
        return 0
    if command != "stats":
        print(
            "usage: python -m daydag.transcript stats (--session ID | --transcript PATH)"
            " --loop LOOP [--log PATH] [--sent-with TOOL]\n"
            "       python -m daydag.transcript report --log PATH [--last N]",
            file=sys.stderr,
        )
        return 2
    session, given = _arg(args, "--session"), _arg(args, "--transcript")
    path = Path(given) if given else (locate(session) if session else None)
    if path is None or not path.exists():
        print(f"no transcript for {given or session}", file=sys.stderr)
        return 1
    sent_with = [args[i + 1] for i, flag in enumerate(args[:-1]) if flag == "--sent-with"]
    measured = Transcript.load(path).stats(_arg(args, "--loop") or "morning", sent_with=sent_with)
    if log:
        EventLog.open(log).record(RUN_STATS, measured.to_dict(), session=path.stem)
    print(measured.line())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
