import hashlib
import json
import sys
import types
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import requests

from upnote import client, crypto, mobile
from upnote.session import PronoteError

FIXED_IV = bytes(range(100, 116))
PIN = "4821"
USERNAME = "jdupont"
TOKEN = "A1B2C3D4E5F6"
NEXT_TOKEN = "NEXTTOKEN0001"
DEVICE = "11111111-2222-3333-4444-555555555555"
PAGE = "<body onload=\"Start ({h:'77',sCrA:false,sCoA:false,a:6})\">"


def _qr(url="https://0000000a.index-education.net/pronote/mobile.eleve.html"):
    return json.dumps(
        {
            "avecPageConnexion": False,
            "jeton": crypto.encrypt_with_pin(TOKEN, PIN),
            "login": crypto.encrypt_with_pin(USERNAME, PIN),
            "url": url,
        }
    )


@contextmanager
def _patched(**methods):
    originals = {name: getattr(requests.Session, name) for name in methods}
    for name, fn in methods.items():
        setattr(requests.Session, name, fn)
    client.os = types.SimpleNamespace(urandom=lambda n: FIXED_IV)
    try:
        yield
    finally:
        import os

        client.os = os
        for name, fn in originals.items():
            setattr(requests.Session, name, fn)


def _response_text(text):
    response = MagicMock()
    response.text = text
    response.raise_for_status = MagicMock()
    return response


def _response_json(body):
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json = MagicMock(return_value=body)
    return response


def _server_key(username, token, alea):
    return (username + hashlib.sha256((alea + token).encode()).hexdigest().upper()).encode()


def _fake_server(record, *, alea="SEED", flags=None, double_auth=False):
    challenge_hex = bytes(range(16)).hex()
    final_key = list(range(1, 17))
    state = {"logins": 0}

    def server_aes(username, token):
        aes = crypto.AESSession()
        aes.set_iv(FIXED_IV)
        aes.set_key(_server_key(username, token, alea))
        return aes

    def fake_get(self, url, **kwargs):
        record.setdefault("pages", []).append((url, self.cookies.get("appliMobile"), self.headers["User-Agent"]))
        return _response_text(PAGE)

    def fake_post(self, url, json=None, **kwargs):
        name, data = json["id"], json["dataSec"]["data"]
        record.setdefault("calls", []).append((name, data))
        if name == "FonctionParametres":
            body = {"General": {"PlacesParHeure": 2}}
        elif name == "Identification":
            state["identity"] = data["identifiant"]
            body = {"challenge": challenge_hex, "alea": alea, **(flags or {})}
        elif name == "Authentification":
            state["logins"] += 1
            username = state["identity"]
            token = TOKEN if state["logins"] == 1 else NEXT_TOKEN
            if flags and flags.get("modeCompLog") == 1:
                username = username.lower()
            aes = server_aes(username, token)
            record.setdefault("challenge_ok", []).append(data["challenge"] == aes.encrypt_hex(challenge_hex.upper()))
            body = {
                "cle": server_aes(username, token).encrypt_hex(",".join(map(str, final_key))),
                "jetonConnexionAppliMobile": NEXT_TOKEN if state["logins"] == 1 else "FINALTOKEN",
                "login": USERNAME,
            }
            if double_auth and state["logins"] == 1:
                body["actionsDoubleAuth"] = {"_T": 26, "V": "[0..1]"}
        else:
            raise AssertionError(f"unexpected call {name}")
        return _response_json({"dataSec": {"data": body, "_Signature_": {}}})

    return fake_get, fake_post, final_key


def test_decode_qrcode_with_pin():
    credentials = mobile.decode_qrcode(_qr(), PIN)
    assert credentials.username == USERNAME
    assert credentials.token == TOKEN
    assert credentials.url.endswith("/mobile.eleve.html")


def test_decode_qrcode_accepts_a_dict():
    assert mobile.decode_qrcode(json.loads(_qr()), PIN).username == USERNAME


def test_decode_qrcode_rejects_wrong_pin_and_bad_content():
    for qr_code, pin in ((_qr(), "0000"), (_qr(), "12"), ("not json", PIN), ('{"url": "x"}', PIN)):
        try:
            mobile.decode_qrcode(qr_code, pin)
        except mobile.QrCodeError:
            continue
        raise AssertionError(f"expected QrCodeError for {qr_code!r} / {pin!r}")


def test_split_mobile_url_normalises_the_page():
    assert mobile._split_mobile_url("https://h/pronote/eleve.html") == ("https://h/pronote", "mobile.eleve.html", 6)
    assert mobile._split_mobile_url("https://h/pronote/mobile.parent.html") == (
        "https://h/pronote",
        "mobile.parent.html",
        7,
    )


def test_login_qrcode_full_flow():
    record = {}
    fake_get, fake_post, final_key = _fake_server(record)
    with _patched(get=fake_get, post=fake_post):
        session, token = mobile.login_qrcode(_qr(), PIN, DEVICE)

    url, cookie, user_agent = record["pages"][0]
    assert url == "https://0000000a.index-education.net/pronote/mobile.eleve.html?fd=1&login=true"
    assert cookie == "1"
    assert "PRONOTE Mobile APP" in user_agent

    identification = dict(record["calls"])["Identification"]
    assert identification["identifiant"] == USERNAME
    assert identification["demandeConnexionAppliMobile"] is True
    assert identification["demandeConnexionAppliMobileJeton"] is True
    assert identification["enConnexionAppliMobile"] is False
    assert identification["uuidAppliMobile"] == DEVICE

    assert record["challenge_ok"] == [True]
    assert session.aes.key == crypto.md5(bytes(final_key))
    assert token == mobile.MobileToken(
        url="https://0000000a.index-education.net/pronote/mobile.eleve.html",
        username=USERNAME,
        token=NEXT_TOKEN,
        device_uuid=DEVICE,
    )


def test_login_qrcode_reconnects_with_the_token_after_double_auth():
    record = {}
    fake_get, fake_post, _ = _fake_server(record, double_auth=True)
    with _patched(get=fake_get, post=fake_post):
        _, token = mobile.login_qrcode(_qr(), PIN, DEVICE)

    identifications = [data for name, data in record["calls"] if name == "Identification"]
    assert len(identifications) == 2
    assert identifications[1]["enConnexionAppliMobile"] is True
    assert identifications[1]["demandeConnexionAppliMobile"] is False
    assert record["challenge_ok"] == [True, True]
    assert token.token == "FINALTOKEN"


def test_login_token_uses_the_saved_token():
    record = {}
    fake_get, fake_post, _ = _fake_server(record)
    with _patched(get=fake_get, post=fake_post):
        mobile.login_token("https://h/pronote/mobile.eleve.html", USERNAME, TOKEN, DEVICE)
    identification = dict(record["calls"])["Identification"]
    assert identification["enConnexionAppliMobile"] is True
    assert identification["demandeConnexionAppliMobileJeton"] is False
    assert record["challenge_ok"] == [True]


def test_token_key_honours_case_flags():
    assert crypto.generate_token_key("JDupont", "Ab", "s", lower_username=True).startswith("jdupont")
    assert crypto.generate_token_key("JDupont", "Ab", "s").startswith("JDupont")
    lower = crypto.generate_token_key("u", "AB", "s", lower_token=True)
    assert lower == "u" + hashlib.sha256(b"sab").hexdigest().upper()


def test_missing_mobile_token_is_an_error():
    record = {}
    fake_get, fake_post, _ = _fake_server(record)

    def without_token(self, url, json=None, **kwargs):
        response = fake_post(self, url, json=json, **kwargs)
        body = response.json.return_value["dataSec"]["data"]
        body.pop("jetonConnexionAppliMobile", None)
        return response

    with _patched(get=fake_get, post=without_token):
        try:
            mobile.login_qrcode(_qr(), PIN, DEVICE)
        except PronoteError:
            return
    raise AssertionError("expected PronoteError")


if __name__ == "__main__":
    failed = 0
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            try:
                test()
                print(f"OK   {name}")
            except Exception:
                failed += 1
                print(f"FAIL {name}")
                raise
    sys.exit(1 if failed else 0)
