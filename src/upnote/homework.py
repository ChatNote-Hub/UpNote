from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from html import unescape
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote

from . import parsing
from .session import PronoteError, PronoteSession
from .user import Resource

FETCH_FUNCTION = "PageCahierDeTexte"
DONE_FUNCTION = "SaisieTAFFaitEleve"
TAB = 88
MODIFIED = 2
LINK, FILE = 0, 1


@dataclass(frozen=True)
class HomeworkAttachment:
    id: str
    name: str
    kind: str
    url: str | None = None


@dataclass
class Homework:
    id: str
    subject: str | None
    color: str | None
    description: str
    description_html: str
    due_date: date
    given_date: date | None
    done: bool
    difficulty: int | None = None
    duration_minutes: int | None = None
    attachments: list[HomeworkAttachment] = field(default_factory=list)
    raw: dict[str, Any] = field(repr=False, default_factory=dict)


class _TextExtractor(HTMLParser):
    BREAKS = frozenset({"p", "div", "tr", "ul", "ol", "h1", "h2", "h3", "h4"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "li":
            self.parts.append("\n• ")
        elif tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.BREAKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def html_to_text(html: str) -> str:
    extractor = _TextExtractor()
    extractor.feed(html or "")
    extractor.close()
    text = unescape("".join(extractor.parts)).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def week_number(first_monday: date, day: date) -> int:
    return max(1, 1 + (day - first_monday).days // 7)


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value:
        try:
            return parsing.parse_date(value).date()
        except (ValueError, IndexError):
            return None
    return None


def first_monday(session: PronoteSession) -> date:
    value = _as_date((session.settings.get("General") or {}).get("PremierLundi"))
    if value is None:
        raise PronoteError("Missing 'PremierLundi' in the instance settings - was the session created by login()?")
    return value


def build_payload(start_week: int, end_week: int) -> dict[str, Any]:
    weeks = f"[{start_week}]" if start_week == end_week else f"[{start_week}..{end_week}]"
    return parsing.encode_type("domaine", 8, weeks)


def _attachment(raw: dict[str, Any]) -> HomeworkAttachment:
    kind = "link" if raw.get("G") == LINK else "file"
    name = str(raw.get("label") or "")
    url = (raw.get("url") or name) if kind == "link" else None
    return HomeworkAttachment(id=str(raw.get("id", "")), name=name, kind=kind, url=url)


def _homework(raw: dict[str, Any]) -> Homework | None:
    due = _as_date(raw.get("PourLe"))
    if due is None:
        return None
    subject = raw.get("Matiere") or {}
    html = raw.get("descriptif") or ""
    html = html if isinstance(html, str) else ""
    duration = raw.get("duree")
    difficulty = raw.get("niveauDifficulte")
    return Homework(
        id=str(raw.get("id", "")),
        subject=subject.get("label") if isinstance(subject, dict) else None,
        color=raw.get("CouleurFond"),
        description=html_to_text(html),
        description_html=html,
        due_date=due,
        given_date=_as_date(raw.get("DonneLe")),
        done=bool(raw.get("TAFFait", False)),
        difficulty=int(difficulty) if isinstance(difficulty, (int, float)) and difficulty else None,
        duration_minutes=int(duration) if isinstance(duration, (int, float)) and duration else None,
        attachments=[_attachment(item) for item in raw.get("ListePieceJointe") or [] if isinstance(item, dict)],
        raw=raw,
    )


def parse_homework(data: dict[str, Any], start: date, end: date) -> list[Homework]:
    items = data.get("ListeTravauxAFaire") or []
    found = [hw for hw in (_homework(item) for item in items if isinstance(item, dict)) if hw is not None]
    selected = [hw for hw in found if start <= hw.due_date <= end]
    return sorted(selected, key=lambda hw: (hw.due_date, hw.subject or "", hw.id))


def build_signature(member: Resource | None = None) -> dict[str, Any]:
    """The tab number, plus the student when a parent reads a child's homework."""
    signature: dict[str, Any] = {"onglet": TAB}
    if member is not None:
        signature["membre"] = {"G": member.kind, "N": member.id}
    return signature


def get_homework(session: PronoteSession, start: date, end: date, member: Resource | None = None) -> list[Homework]:
    if end < start:
        raise ValueError("end must not be before start")
    monday = first_monday(session)
    data = session.post(
        FETCH_FUNCTION,
        build_payload(week_number(monday, start), week_number(monday, end)),
        signature=build_signature(member),
    )
    return parse_homework(data, start, end)


def set_homework_done(session: PronoteSession, homework_id: str, done: bool) -> None:
    session.post(
        DONE_FUNCTION,
        {"listeTAF": [{"N": homework_id, "TAFFait": bool(done), "E": MODIFIED}]},
        signature={"onglet": TAB},
    )


def attachment_file_url(session: PronoteSession, attachment: HomeworkAttachment) -> str:
    if attachment.kind == "link" and attachment.url:
        return attachment.url
    entity = json.dumps({"N": attachment.id, "Actif": True}, separators=(",", ":"))
    token = session.aes.encrypt_hex(entity)
    name = quote(attachment.name, safe="~()*!.'")
    return f"{session.source}/FichiersExternes/{token}/{name}?Session={session.session_id}"


@dataclass(frozen=True)
class AttachmentContent:
    name: str
    content_type: str
    data: bytes


class AttachmentTooLarge(PronoteError):
    pass


def fetch_attachment(
    session: PronoteSession, attachment: HomeworkAttachment, *, max_bytes: int = 25 * 1024 * 1024, timeout: float = 30.0
) -> AttachmentContent:
    if attachment.kind != "file":
        raise ValueError("Only file attachments can be downloaded; links point elsewhere.")
    response = session.http.get(attachment_file_url(session, attachment), stream=True, timeout=timeout)
    try:
        if response.status_code != 200:
            raise PronoteError(f"PRONOTE refused the attachment download (HTTP {response.status_code}).")
        content_type = (response.headers.get("Content-Type") or "application/octet-stream").split(";")[0].strip()
        if content_type == "text/html":
            raise PronoteError("PRONOTE sent a web page instead of the file: the session has probably expired.")
        declared = response.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            raise AttachmentTooLarge(f"Attachment larger than {max_bytes} bytes.")
        chunks: list[bytes] = []
        size = 0
        for chunk in response.iter_content(chunk_size=64 * 1024):
            size += len(chunk)
            if size > max_bytes:
                raise AttachmentTooLarge(f"Attachment larger than {max_bytes} bytes.")
            chunks.append(chunk)
    finally:
        response.close()
    return AttachmentContent(name=attachment.name, content_type=content_type, data=b"".join(chunks))
