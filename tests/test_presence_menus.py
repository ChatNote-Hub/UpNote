import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from upnote import menus, parsing, presence
from upnote.grades import Period

PERIOD = Period(id="t2", name="Trimestre 2", kind=2)


def _presence_payload():
    return parsing.parse(
        {
            "listeAbsences": {
                "_T": 24,
                "V": [
                    {
                        "G": 13,
                        "N": "a1",
                        "dateDebut": {"_T": 7, "V": "08/09/2026 8:00:00"},
                        "dateFin": {"_T": 7, "V": "14/09/2026 18:00:00"},
                        "justifie": True,
                        "reglee": False,
                        "NbrHeures": "25h00",
                        "listeMotifs": {"_T": 24, "V": [{"L": "PROBLEME DE TRANSPORT", "N": "m1"}]},
                    },
                    {
                        "G": 14,
                        "N": "r1",
                        "date": {"_T": 7, "V": "22/10/2026 8:00:00"},
                        "duree": 5,
                        "justifie": False,
                        "listeMotifs": {"_T": 24, "V": []},
                    },
                    {
                        "G": 40,
                        "N": "d1",
                        "matiere": {"_T": 24, "V": {"L": "ÉDUCATION PHYSIQUE ET SPORTIVE", "N": "s1"}},
                        "dateDebut": {"_T": 7, "V": "02/12/2026 8:00:00"},
                        "dateFin": {"_T": 7, "V": "04/12/2026 8:30:00"},
                        "strGenreDispense": "Dispense sur une matière",
                        "justifie": True,
                    },
                    {
                        "G": 42,
                        "N": "s1",
                        "dateDemande": {"_T": 7, "V": "09/09/2026 13:42:37"},
                        "dateDebut": {"_T": 7, "V": "31/08/2026 0:00:00"},
                        "dateFin": {"_T": 7, "V": "31/08/2026 0:00:00"},
                        "nature": {"_T": 24, "V": {"L": "Avertissement", "N": "n1"}},
                        "estUneExclusion": False,
                        "listeMotifs": {"_T": 24, "V": [{"L": "Dissipation", "N": "m2"}]},
                        "demandeur": {"_T": 24, "V": {"L": "Index I.", "N": "p1"}},
                    },
                ],
            },
            "listeRecapitulatifs": {
                "_T": 24,
                "V": [{"G": 13, "NombreTotal": 61, "NbrHeures": "166h30", "NombreNonJustifie": 10}],
            },
        }
    )


def test_presence_events_and_totals():
    result = presence.parse_presence(_presence_payload(), PERIOD)
    kinds = {event.kind: event for event in result.events}
    assert [event.kind for event in result.events] == ["dispense", "retard", "sanction", "absence"]

    absence = kinds["absence"]
    assert absence.start == datetime(2026, 9, 8, 8) and absence.end == datetime(2026, 9, 14, 18)
    assert absence.justified is True and absence.reasons == ["PROBLEME DE TRANSPORT"] and absence.hours == "25h00"

    assert kinds["retard"].minutes == 5 and kinds["retard"].justified is False
    assert kinds["dispense"].title == "ÉDUCATION PHYSIQUE ET SPORTIVE"

    sanction = kinds["sanction"]
    assert sanction.title == "Avertissement" and sanction.start == datetime(2026, 9, 9, 13, 42, 37)
    assert sanction.end is None and "Index I." in sanction.detail

    assert result.summaries == [presence.Summary(kind="absence", total=61.0, unjustified=10.0, hours="166h30")]


def test_presence_request_payload():
    sent = {}

    class Session:
        def post(self, function, data, signature=None):
            sent.update(function=function, data=data, signature=signature)
            return {"listeAbsences": []}

    presence.get_presence(Session(), PERIOD, date(2026, 9, 1), date(2027, 7, 31))
    assert sent["function"] == "PagePresence" and sent["signature"] == {"onglet": 19}
    assert sent["data"]["DateDebut"] == {"_T": 7, "V": "01/09/2026 0:0:0"}
    assert sent["data"]["periode"] == {"N": "t2", "G": 2, "L": "Trimestre 2"}


def test_menus_by_day_meal_and_course():
    data = parsing.parse(
        {
            "ListeJours": {
                "_T": 24,
                "V": [
                    {
                        "Date": {"_T": 7, "V": "03/12/2026 0:00:00"},
                        "ListeRepas": {
                            "_T": 24,
                            "V": [
                                {
                                    "G": 0,
                                    "ListePlats": {
                                        "_T": 24,
                                        "V": [
                                            {"G": 0, "ListeAliments": {"_T": 24, "V": [{"L": "Tomate vinaigrette"}]}},
                                            {
                                                "G": 1,
                                                "ListeAliments": {
                                                    "_T": 24,
                                                    "V": [
                                                        {
                                                            "L": "Côte de porc",
                                                            "listeLabelsAlimentaires": {
                                                                "_T": 24,
                                                                "V": [{"L": "Produits locaux"}],
                                                            },
                                                        }
                                                    ],
                                                },
                                            },
                                            {"G": 4, "ListeAliments": {"_T": 24, "V": []}},
                                        ],
                                    },
                                }
                            ],
                        },
                    },
                    {"Date": {"_T": 7, "V": "04/12/2026 0:00:00"}, "ListeRepas": {"_T": 24, "V": []}},
                ],
            }
        }
    )
    days = menus.parse_menus(data)
    assert [day.day for day in days] == [date(2026, 12, 3)]
    lunch = days[0].meals[0]
    assert lunch.kind == "midi"
    assert [(course.name, [dish.name for dish in course.dishes]) for course in lunch.courses] == [
        ("Entrée", ["Tomate vinaigrette"]),
        ("Plat", ["Côte de porc"]),
    ]
    assert lunch.courses[1].dishes[0].labels == ["Produits locaux"]
