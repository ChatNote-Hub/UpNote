import sys
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import requests

from upnote import crypto, homework
from upnote.session import PronoteError, PronoteSession, Workspace

FIRST_MONDAY = datetime(2026, 8, 31)


def _session():
    session = PronoteSession(
        "https://demo.index-education.net/pronote",
        Workspace(delegated=False, url="mobile.eleve.html", name="Students", type=6),
    )
    session.session_id = "1234"
    session.settings = {"General": {"PremierLundi": FIRST_MONDAY, "PlacesParHeure": 2}}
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


def _item(**overrides):
    base = {
        "N": "42#abc",
        "Matiere": {"_T": 24, "V": {"N": "7", "L": "MATHEMATIQUES"}},
        "CouleurFond": "#3e6fa6",
        "descriptif": {"_T": 21, "V": "<p>Exercices <b>12</b> &amp; 13</p><ul><li>page 54</li><li>page&nbsp;55</li></ul>"},
        "PourLe": {"_T": 7, "V": "08/12/2026"},
        "DonneLe": {"_T": 7, "V": "01/12/2026"},
        "TAFFait": False,
        "niveauDifficulte": 2,
        "duree": 30,
        "ListePieceJointe": {
            "_T": 24,
            "V": [
                {"N": "9", "L": "https://example.org/cours", "G": 0},
                {"N": "10", "L": "fiche exercices.pdf", "G": 1},
            ],
        },
    }
    base.update(overrides)
    return base


def test_week_numbers():
    monday = date(2026, 8, 31)
    assert homework.week_number(monday, date(2026, 8, 31)) == 1
    assert homework.week_number(monday, date(2026, 9, 6)) == 1
    assert homework.week_number(monday, date(2026, 9, 7)) == 2
    assert homework.week_number(monday, date(2026, 8, 20)) == 1


def test_html_is_turned_into_plain_text():
    text = homework.html_to_text("<p>Exercices <b>12</b> &amp; 13</p><ul><li>page 54</li><li>page&nbsp;55</li></ul>")
    assert text == "Exercices 12 & 13\n\n• page 54\n• page 55"
    assert homework.html_to_text("<script>alert(1)</script>ok") == "alert(1)ok"


def test_get_homework_request_and_parsing():
    captured = {}
    body = {
        "ListeTravauxAFaire": {
            "_T": 24,
            "V": [
                _item(),
                _item(N="later", PourLe={"_T": 7, "V": "20/12/2026"}),
                _item(N="done", TAFFait=True, PourLe={"_T": 7, "V": "07/12/2026"}),
            ],
        }
    }
    session = _session()
    session.use_encryption = False
    session.use_compression = False
    with _patched_post(body, captured):
        found = homework.get_homework(session, date(2026, 12, 7), date(2026, 12, 13))

    request = captured["calls"][0]
    assert request["id"] == "PageCahierDeTexte"
    assert request["dataSec"]["Signature"] == {"onglet": 88}
    assert request["dataSec"]["data"]["domaine"] == {"_T": 8, "V": "[15]"}

    assert [hw.id for hw in found] == ["done", "42#abc"]
    first = found[1]
    assert first.subject == "MATHEMATIQUES"
    assert first.color == "#3e6fa6"
    assert first.due_date == date(2026, 12, 8)
    assert first.given_date == date(2026, 12, 1)
    assert first.done is False
    assert first.difficulty == 2 and first.duration_minutes == 30
    assert first.description.startswith("Exercices 12 & 13")
    assert first.attachments[0] == homework.HomeworkAttachment(
        id="9", name="https://example.org/cours", kind="link", url="https://example.org/cours"
    )
    assert first.attachments[1].kind == "file" and first.attachments[1].url is None
    assert found[0].done is True


def test_week_range_spans_several_weeks():
    assert homework.build_payload(3, 5) == {"domaine": {"_T": 8, "V": "[3..5]"}, "Domaine": {"_T": 8, "V": "[3..5]"}}


def test_set_homework_done():
    captured = {}
    session = _session()
    with _patched_post({}, captured):
        homework.set_homework_done(session, "42#abc", True)
    request = captured["calls"][0]
    assert request["id"] == "SaisieTAFFaitEleve"
    assert request["dataSec"]["Signature"] == {"onglet": 88}
    assert request["dataSec"]["data"] == {"listeTAF": [{"N": "42#abc", "TAFFait": True, "E": 2}]}


def test_missing_first_monday():
    session = _session()
    session.settings = {}
    try:
        homework.get_homework(session, date(2026, 12, 7), date(2026, 12, 13))
    except PronoteError:
        return
    raise AssertionError("expected PronoteError")


def test_file_attachment_url():
    session = _session()
    url = homework.attachment_file_url(
        session, homework.HomeworkAttachment(id="10", name="fiche exercices.pdf", kind="file")
    )
    prefix = "https://demo.index-education.net/pronote/FichiersExternes/"
    assert url.startswith(prefix)
    token, name = url[len(prefix) :].split("/")
    assert name == "fiche%20exercices.pdf?Session=1234"
    assert session.aes.decrypt(bytes.fromhex(token)) == b'{"N":"10","Actif":true}'
    assert crypto.md5(b"") == session.aes.key


class _FakeResponse:
    def __init__(self, status=200, content_type="application/pdf", chunks=(b"%PDF-1.4 ", b"demo"), length=None):
        self.status_code = status
        self.headers = {"Content-Type": content_type}
        if length is not None:
            self.headers["Content-Length"] = str(length)
        self._chunks = chunks
        self.closed = False

    def iter_content(self, chunk_size):
        yield from self._chunks

    def close(self):
        self.closed = True


@contextmanager
def _patched_get(response, captured):
    original = requests.Session.get

    def fake_get(self, url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return response

    requests.Session.get = fake_get
    try:
        yield
    finally:
        requests.Session.get = original


FILE = homework.HomeworkAttachment(id="10", name="fiche.pdf", kind="file")


def test_fetch_attachment_downloads_the_file():
    captured = {}
    response = _FakeResponse()
    with _patched_get(response, captured):
        content = homework.fetch_attachment(_session(), FILE)
    assert content == homework.AttachmentContent(name="fiche.pdf", content_type="application/pdf", data=b"%PDF-1.4 demo")
    assert "/FichiersExternes/" in captured["url"]
    assert captured["kwargs"]["stream"] is True
    assert response.closed


def test_fetch_attachment_rejects_html_pages():
    with _patched_get(_FakeResponse(content_type="text/html; charset=utf-8"), {}):
        try:
            homework.fetch_attachment(_session(), FILE)
        except PronoteError as exc:
            assert "expired" in str(exc)
            return
    raise AssertionError("expected PronoteError")


def test_fetch_attachment_enforces_the_size_limit():
    for response in (_FakeResponse(length=1001), _FakeResponse(chunks=(b"x" * 600, b"x" * 600))):
        with _patched_get(response, {}):
            try:
                homework.fetch_attachment(_session(), FILE, max_bytes=1000)
            except homework.AttachmentTooLarge:
                assert response.closed
                continue
        raise AssertionError("expected AttachmentTooLarge")


def test_fetch_attachment_http_errors_and_links():
    with _patched_get(_FakeResponse(status=404), {}):
        try:
            homework.fetch_attachment(_session(), FILE)
        except PronoteError:
            pass
        else:
            raise AssertionError("expected PronoteError")
    link = homework.HomeworkAttachment(id="9", name="Cours", kind="link", url="https://example.org")
    try:
        homework.fetch_attachment(_session(), link)
    except ValueError:
        return
    raise AssertionError("expected ValueError")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
            print(f"OK   {name}")


def test_parent_homework_is_signed_with_the_child():
    captured = {}
    session = _session()
    session.use_encryption = False
    session.use_compression = False
    child = homework.Resource(kind=4, id="child-1")
    with _patched_post({"ListeTravauxAFaire": {"_T": 24, "V": []}}, captured):
        assert homework.get_homework(session, date(2026, 12, 7), date(2026, 12, 13), member=child) == []
    assert captured["calls"][0]["dataSec"]["Signature"] == {"onglet": 88, "membre": {"G": 4, "N": "child-1"}}
