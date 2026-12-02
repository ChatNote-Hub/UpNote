"""
Vie scolaire: absences, lateness, exemptions and sanctions from the
`PagePresence` page (onglet 19), plus PRONOTE's own totals.

Each event of `listeAbsences` carries a kind in "G": 13 absence, 14 retard,
40 dispense; sanctions and punishments come with a `nature` (G 41, 42, 71...).
Shapes checked against the official PRONOTE demo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from .grades import Period
from .session import PronoteSession
from .user import Resource, User

FETCH_FUNCTION = "PagePresence"
TAB = 19

ABSENCE = 13
LATENESS = 14
EXEMPTION = 40


@dataclass(frozen=True)
class Event:
    id: str
    kind: str
    start: datetime | None
    end: datetime | None
    justified: bool | None
    settled: bool | None
    reasons: list[str]
    title: str = ""
    detail: str = ""
    hours: str | None = None
    minutes: int | None = None


@dataclass(frozen=True)
class Summary:
    kind: str
    total: float
    unjustified: float
    hours: str | None


@dataclass
class Presence:
    period: Period
    events: list[Event] = field(default_factory=list)
    summaries: list[Summary] = field(default_factory=list)


def _items(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict) and "V" in value:
        value = value["V"]
    return [item for item in value or [] if isinstance(item, dict)]


def _when(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    return None


def _labels(value: Any) -> list[str]:
    return [item["label"] for item in _items(value) if item.get("label")]


def _kind(raw: dict[str, Any]) -> str:
    genre = raw.get("G")
    if genre == ABSENCE:
        return "absence"
    if genre == LATENESS:
        return "retard"
    if genre == EXEMPTION:
        return "dispense"
    if raw.get("nature"):
        return "sanction"
    return "autre"


def _event(raw: dict[str, Any]) -> Event | None:
    if "id" not in raw:
        return None
    kind = _kind(raw)
    nature = raw.get("nature") or {}
    subject = raw.get("matiere") or {}
    requester = (raw.get("demandeur") or {}).get("label")
    start = _when(raw.get("dateDebut") or raw.get("date") or raw.get("dateDemande"))
    end = _when(raw.get("dateFin"))
    if kind == "sanction":
        start = _when(raw.get("dateDemande")) or start
        end = end if raw.get("estUneExclusion") else None
        title = nature.get("label", "Sanction")
        detail = " · ".join(part for part in (raw.get("circonstances"), raw.get("commentaire"), requester) if part)
    elif kind == "dispense":
        title = subject.get("label") or raw.get("strGenreDispense") or "Dispense"
        detail = raw.get("strGenreDispense") or ""
    else:
        title = ""
        detail = raw.get("justification") or ""
    duration = raw.get("duree")
    return Event(
        id=str(raw["id"]),
        kind=kind,
        start=start,
        end=end,
        justified=raw.get("justifie") if isinstance(raw.get("justifie"), bool) else None,
        settled=raw.get("reglee") if isinstance(raw.get("reglee"), bool) else None,
        reasons=_labels(raw.get("listeMotifs")),
        title=title,
        detail=detail,
        hours=raw.get("NbrHeures") if kind == "absence" else None,
        minutes=int(duration) if kind == "retard" and isinstance(duration, (int, float)) else None,
    )


def _summary(raw: dict[str, Any]) -> Summary:
    genre = raw.get("G")
    kind = {ABSENCE: "absence", LATENESS: "retard"}.get(genre, "autre")
    return Summary(
        kind=kind,
        total=float(raw.get("NombreTotal") or 0),
        unjustified=float(raw.get("NombreNonJustifie") or 0),
        hours=raw.get("NbrHeures"),
    )


def get_periods(user: User) -> tuple[list[Period], Period | None]:
    tabs = _items((user.raw.get("ressource") or {}).get("listeOngletsPourPeriodes"))
    tab = next((item for item in tabs if item.get("G") == TAB), None)
    if tab is None:
        return [], None
    periods = [
        Period(id=str(item["id"]), name=item.get("label", ""), kind=int(item.get("G", 2)))
        for item in _items(tab.get("listePeriodes"))
        if item.get("id")
    ]
    wanted = str((tab.get("periodeParDefaut") or {}).get("id"))
    return periods, next((p for p in periods if p.id == wanted), periods[0] if periods else None)


def parse_presence(data: dict[str, Any], period: Period) -> Presence:
    events = [event for event in (_event(item) for item in _items(data.get("listeAbsences"))) if event]
    events.sort(key=lambda event: event.start or datetime.min, reverse=True)
    return Presence(
        period=period,
        events=events,
        summaries=[_summary(item) for item in _items(data.get("listeRecapitulatifs"))],
    )


def build_signature(member: Resource | None = None) -> dict[str, Any]:
    signature: dict[str, Any] = {"onglet": TAB}
    if member is not None:
        signature["membre"] = {"G": member.kind, "N": member.id}
    return signature


def get_presence(
    session: PronoteSession, period: Period, start: date, end: date, member: Resource | None = None
) -> Presence:
    data = session.post(
        FETCH_FUNCTION,
        {
            "periode": {"N": period.id, "G": period.kind, "L": period.name},
            "DateDebut": {"_T": 7, "V": start.strftime("%d/%m/%Y 0:0:0")},
            "DateFin": {"_T": 7, "V": end.strftime("%d/%m/%Y 0:0:0")},
        },
        signature=build_signature(member),
    )
    return parse_presence(data, period)
