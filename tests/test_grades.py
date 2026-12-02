import sys
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import requests

from upnote import grades, parsing
from upnote.session import PronoteSession, Workspace
from upnote.user import Resource, User


def _session():
    session = PronoteSession(
        "https://demo.index-education.net/pronote",
        Workspace(delegated=False, url="mobile.eleve.html", name="Students", type=6),
    )
    session.session_id = "1234"
    session.use_encryption = False
    session.use_compression = False
    return session


@contextmanager
def _patched_post(body, captured):
    original = requests.Session.post

    def fake_post(self, url, json=None, **kwargs):
        captured.setdefault("calls", []).append(json)
        response = MagicMock()
        response.raise_for_status = MagicMock()
        response.json = MagicMock(return_value={"dataSec": {"data": body, "_Signature_": {}}})
        return response

    requests.Session.post = fake_post
    try:
        yield
    finally:
        requests.Session.post = original


def test_values_and_statuses():
    assert grades.parse_value("15,5") == grades.GradeValue(15.5)
    assert grades.parse_value(12.0) == grades.GradeValue(12.0)
    assert grades.parse_value("|1") == grades.GradeValue(None, "Absent")
    assert grades.parse_value("|9") == grades.GradeValue(None, "Non noté")
    assert grades.parse_value("") == grades.GradeValue(None)


def test_periods_come_from_the_grades_tab():
    raw = parsing.parse(
        {
            "ressource": {
                "L": "x",
                "N": "1",
                "G": 4,
                "listeOngletsPourPeriodes": {
                    "_T": 24,
                    "V": [
                        {"G": 88, "listePeriodes": {"_T": 24, "V": [{"L": "Autre", "N": "9", "G": 2}]}},
                        {
                            "G": 198,
                            "listePeriodes": {
                                "_T": 24,
                                "V": [{"L": "Trimestre 1", "N": "t1", "G": 2}, {"L": "Trimestre 2", "N": "t2", "G": 2}],
                            },
                            "periodeParDefaut": {"_T": 24, "V": {"L": "Trimestre 2", "N": "t2"}},
                        },
                    ],
                },
            }
        }
    )
    user = User(full_name="x", resource=Resource(kind=4, id="1"), raw=raw)
    periods, default = grades.get_periods(user)
    assert [p.name for p in periods] == ["Trimestre 1", "Trimestre 2"]
    assert default == grades.Period(id="t2", name="Trimestre 2", kind=2)


def test_overview_request_and_parsing():
    captured = {}
    body = {
        "listeDevoirs": {
            "_T": 24,
            "V": [
                {
                    "N": "g1",
                    "note": {"_T": 10, "V": "15,5"},
                    "bareme": {"_T": 10, "V": "20"},
                    "coefficient": 2,
                    "date": {"_T": 7, "V": "03/12/2026"},
                    "service": {"_T": 24, "V": {"L": "MATHEMATIQUES", "N": "s1", "couleur": "#3e6fa6"}},
                    "moyenne": {"_T": 10, "V": "11,2"},
                    "noteMin": {"_T": 10, "V": "4"},
                    "noteMax": {"_T": 10, "V": "18"},
                    "commentaire": "Contrôle suites",
                },
                {
                    "N": "g2",
                    "note": {"_T": 10, "V": "|1"},
                    "bareme": {"_T": 10, "V": "10"},
                    "date": {"_T": 7, "V": "01/12/2026"},
                    "service": {"_T": 24, "V": {"L": "SES", "N": "s2"}},
                },
            ],
        },
        "listeServices": {
            "_T": 24,
            "V": [{"L": "MATHEMATIQUES", "N": "s1", "couleur": "#3e6fa6", "moyEleve": {"_T": 10, "V": "15,5"}}],
        },
        "moyGenerale": {"_T": 10, "V": "14,1"},
        "moyGeneraleClasse": {"_T": 10, "V": "12,3"},
    }
    period = grades.Period(id="t1", name="Trimestre 1", kind=2)
    with _patched_post(body, captured):
        overview = grades.get_grades(_session(), period, member=Resource(kind=4, id="child"))

    request = captured["calls"][0]
    assert request["id"] == "DernieresNotes"
    assert request["dataSec"]["Signature"] == {"onglet": 198, "membre": {"G": 4, "N": "child"}}
    assert request["dataSec"]["data"] == {"Periode": {"N": "t1", "G": 2, "L": "Trimestre 1"}}

    first, second = overview.grades
    assert first.id == "g1" and first.subject == "MATHEMATIQUES" and first.color == "#3e6fa6"
    assert first.value.value == 15.5 and first.out_of == 20.0 and first.coefficient == 2.0
    assert first.date == date(2026, 12, 3) and first.average.value == 11.2 and first.maximum.value == 18.0
    assert second.value.status == "Absent" and second.out_of == 10.0
    assert overview.subjects[0].student.value == 15.5
    assert overview.overall.value == 14.1 and overview.overall_class.value == 12.3
