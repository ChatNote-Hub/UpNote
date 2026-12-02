"""
Grades and averages: the periods a student is graded on, then the
`DernieresNotes` page (onglet 198) for one period - every grade with its
class statistics, plus the per-subject and overall averages.

Mirrors `api/private/grades-overview.ts` and `decoders/grade.ts` from
Blocksnote. PRONOTE encodes a grade either as a number ("15,5") or as a
status code ("|1" = absent, "|2" = dispensé, ...); both are kept.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from .session import PronoteSession
from .user import Resource, User

FETCH_FUNCTION = "DernieresNotes"
TAB = 198

STATUSES = {
    "1": "Absent",
    "2": "Dispensé",
    "3": "Non noté",
    "4": "Inapte",
    "5": "Non rendu",
    "6": "Absent zéro",
    "7": "Non rendu zéro",
    "8": "Félicitations",
}


@dataclass(frozen=True)
class Period:
    id: str
    name: str
    kind: int


@dataclass(frozen=True)
class GradeValue:
    """A numeric grade, or a PRONOTE status ("Absent", ...) when `value` is None."""

    value: float | None
    status: str | None = None


@dataclass(frozen=True)
class Grade:
    id: str
    subject: str
    color: str | None
    date: date | None
    value: GradeValue
    out_of: float
    coefficient: float
    average: GradeValue
    minimum: GradeValue
    maximum: GradeValue
    comment: str
    is_bonus: bool = False
    is_optional: bool = False


@dataclass(frozen=True)
class SubjectAverage:
    subject: str
    color: str | None
    student: GradeValue
    class_average: GradeValue
    minimum: GradeValue
    maximum: GradeValue
    out_of: float


@dataclass
class GradesOverview:
    period: Period
    grades: list[Grade] = field(default_factory=list)
    subjects: list[SubjectAverage] = field(default_factory=list)
    overall: GradeValue = field(default_factory=lambda: GradeValue(None))
    overall_class: GradeValue = field(default_factory=lambda: GradeValue(None))


def _number(value: Any, default: float = 0.0) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.replace(",", "."))
        except ValueError:
            return default
    return default


def parse_value(raw: Any) -> GradeValue:
    """'15,5' / 15.5 -> 15.5 ; '|1' -> Absent ; empty -> no value."""
    if isinstance(raw, dict):
        raw = raw.get("V", raw.get("value"))
    if isinstance(raw, (int, float)):
        return GradeValue(float(raw))
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("|"):
            return GradeValue(None, STATUSES.get(text[1:], "Non noté"))
        if text:
            try:
                return GradeValue(float(text.replace(",", ".")))
            except ValueError:
                return GradeValue(None, text)
    return GradeValue(None)


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _items(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict) and "V" in value:
        value = value["V"]
    return [item for item in value or [] if isinstance(item, dict)]


def get_periods(user: User) -> tuple[list[Period], Period | None]:
    """The grade periods (trimestres, semestres...) and PRONOTE's default one."""
    tabs = _items((user.raw.get("ressource") or {}).get("listeOngletsPourPeriodes"))
    tab = next((item for item in tabs if item.get("G") == TAB), None)
    if tab is None:
        return [], None
    periods = [
        Period(id=str(item["id"]), name=item.get("label", ""), kind=int(item.get("G", 2)))
        for item in _items(tab.get("listePeriodes"))
        if "id" in item
    ]
    default_raw = tab.get("periodeParDefaut") or {}
    default = next((p for p in periods if p.id == str(default_raw.get("id"))), periods[0] if periods else None)
    return periods, default


def build_signature(member: Resource | None = None) -> dict[str, Any]:
    signature: dict[str, Any] = {"onglet": TAB}
    if member is not None:
        signature["membre"] = {"G": member.kind, "N": member.id}
    return signature


def _subject(raw: dict[str, Any]) -> tuple[str, str | None]:
    service = raw.get("service") or {}
    if isinstance(service, dict) and "V" in service:
        service = service["V"]
    return service.get("label", "") if isinstance(service, dict) else "", (
        service.get("couleur") if isinstance(service, dict) else None
    )


def _grade(raw: dict[str, Any]) -> Grade | None:
    if "id" not in raw:
        return None
    subject, color = _subject(raw)
    return Grade(
        id=str(raw["id"]),
        subject=subject,
        color=color,
        date=_as_date(raw.get("date")),
        value=parse_value(raw.get("note")),
        out_of=_number(raw.get("bareme"), 20.0) or 20.0,
        coefficient=_number(raw.get("coefficient"), 1.0),
        average=parse_value(raw.get("moyenne")),
        minimum=parse_value(raw.get("noteMin")),
        maximum=parse_value(raw.get("noteMax")),
        comment=str(raw.get("commentaire") or ""),
        is_bonus=bool(raw.get("estBonus")),
        is_optional=bool(raw.get("estFacultatif")),
    )


def _subject_average(raw: dict[str, Any]) -> SubjectAverage:
    return SubjectAverage(
        subject=raw.get("label", ""),
        color=raw.get("couleur"),
        student=parse_value(raw.get("moyEleve")),
        class_average=parse_value(raw.get("moyClasse")),
        minimum=parse_value(raw.get("moyMin")),
        maximum=parse_value(raw.get("moyMax")),
        out_of=_number(raw.get("baremeMoyEleve"), 20.0) or 20.0,
    )


def parse_overview(data: dict[str, Any], period: Period) -> GradesOverview:
    grades = [grade for grade in (_grade(item) for item in _items(data.get("listeDevoirs"))) if grade]
    grades.sort(key=lambda grade: (grade.date or date.min, grade.id), reverse=True)
    return GradesOverview(
        period=period,
        grades=grades,
        subjects=[_subject_average(item) for item in _items(data.get("listeServices"))],
        overall=parse_value(data.get("moyGenerale")),
        overall_class=parse_value(data.get("moyGeneraleClasse")),
    )


def get_grades(session: PronoteSession, period: Period, member: Resource | None = None) -> GradesOverview:
    data = session.post(
        FETCH_FUNCTION,
        {"Periode": {"N": period.id, "G": period.kind, "L": period.name}},
        signature=build_signature(member),
    )
    return parse_overview(data, period)
