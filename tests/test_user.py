import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from upnote import parsing
from upnote.user import Child, Resource, User


def _parent_raw():
    return parsing.parse(
        {
            "ressource": {
                "L": "MARTIN Sophie",
                "N": "p-1",
                "G": 3,
                "listeRessources": {
                    "_T": 24,
                    "V": [
                        {"L": "MARTIN Lucas", "N": "e-1", "G": 4, "classeDEleve": {"L": "Terminale G3", "N": "c-1"}},
                        {"L": "MARTIN Zoé", "N": "e-2", "G": 4},
                        {"L": "sans identifiant"},
                    ],
                },
            }
        }
    )


def test_parent_children_are_listed():
    user = User(full_name="MARTIN Sophie", resource=Resource(kind=3, id="p-1"), raw=_parent_raw())
    assert user.children == [
        Child(full_name="MARTIN Lucas", resource=Resource(kind=4, id="e-1"), class_name="Terminale G3"),
        Child(full_name="MARTIN Zoé", resource=Resource(kind=4, id="e-2"), class_name=None),
    ]


def test_student_has_no_children():
    user = User(full_name="DUPONT Jean", resource=Resource(kind=4, id="abc"), raw={"ressource": {"label": "x"}})
    assert user.children == []
