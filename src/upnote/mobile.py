from __future__ import annotations

import json
import re
import uuid as uuidlib
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from . import constants, crypto
from .client import _authenticate, _identify, _load_settings
from .session import PronoteError, PronoteSession, Workspace

MOBILE_QUERY = "fd=1&login=true"
DEVICE_INFO = {"modele": "iPhone18,3", "platforme": "iOS"}
PAGE_PATTERN = re.compile(r"^(?:mobile\.)?([a-z]+)\.html$")


class QrCodeError(ValueError):
    pass


@dataclass(frozen=True)
class QrCredentials:
    url: str
    username: str
    token: str


@dataclass(frozen=True)
class MobileToken:
    url: str
    username: str
    token: str
    device_uuid: str


def new_device_uuid() -> str:
    return str(uuidlib.uuid4())


def _split_mobile_url(url: str) -> tuple[str, str, int]:
    parsed = urlparse(url.strip())
    segments = [segment for segment in parsed.path.split("/") if segment]
    if not parsed.netloc or not segments:
        raise QrCodeError("The QR code does not contain a PRONOTE address.")
    match = PAGE_PATTERN.match(segments[-1].lower())
    if not match or match.group(1) not in constants.WORKSPACE_PAGES:
        raise QrCodeError(f"Unsupported PRONOTE page in the QR code: {segments[-1]!r}.")
    root = f"{parsed.scheme}://{parsed.netloc}" + "".join(f"/{segment}" for segment in segments[:-1])
    kind = match.group(1)
    return root, f"mobile.{kind}.html", int(constants.WORKSPACE_PAGES[kind])


def _parse_qr(qr_code: str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(qr_code, dict):
        data = qr_code
    else:
        try:
            data = json.loads(qr_code)
        except ValueError as exc:
            raise QrCodeError("The QR code content is not valid JSON.") from exc
    if not isinstance(data, dict) or not all(isinstance(data.get(key), str) for key in ("url", "login", "jeton")):
        raise QrCodeError("The QR code is not a PRONOTE mobile QR code.")
    return data


def decode_qrcode(qr_code: str | dict[str, Any], pin: str) -> QrCredentials:
    data = _parse_qr(qr_code)
    if not re.fullmatch(r"\d{4}", pin or ""):
        raise QrCodeError("The PIN must be the 4 digits chosen when the QR code was generated.")
    try:
        username = crypto.decrypt_with_pin(data["login"], pin)
        token = crypto.decrypt_with_pin(data["jeton"], pin)
    except ValueError as exc:
        raise QrCodeError("Wrong PIN, or the QR code is corrupted.") from exc
    return QrCredentials(url=data["url"], username=username, token=token)


def _open_mobile_session(url: str) -> PronoteSession:
    root, page, workspace_type = _split_mobile_url(url)
    workspace = Workspace(delegated=False, url=page, name=page, type=workspace_type)
    session = PronoteSession.create(root, workspace, cookies={"appliMobile": "1"}, query=MOBILE_QUERY)
    session.settings = _load_settings(session)
    return session


def _token_login(
    url: str, username: str, token: str, device_uuid: str, *, from_qrcode: bool
) -> tuple[PronoteSession, MobileToken]:
    if not device_uuid:
        raise ValueError("A device uuid is required for QR code and token logins.")
    session = _open_mobile_session(url)
    identification = _identify(
        session,
        username,
        demandeConnexionAppliMobile=from_qrcode,
        demandeConnexionAppliMobileJeton=from_qrcode,
        enConnexionAppliMobile=not from_qrcode,
        uuidAppliMobile=device_uuid,
        informationsAppareil=DEVICE_INFO,
    )
    key = crypto.generate_token_key(
        username,
        token,
        identification.get("alea", "") or "",
        lower_username=identification.get("modeCompLog") == 1,
        lower_token=identification.get("modeCompMdp") == 1,
    )
    authentication = _authenticate(session, identification["challenge"], key)

    next_token = authentication.get("jetonConnexionAppliMobile")
    if not next_token:
        raise PronoteError("PRONOTE did not return a mobile token: this instance may not allow the mobile app.")
    next_username = authentication.get("login") or username
    credentials = MobileToken(url=url, username=next_username, token=next_token, device_uuid=device_uuid)

    if from_qrcode and authentication.get("actionsDoubleAuth"):
        return _token_login(url, next_username, next_token, device_uuid, from_qrcode=False)
    return session, credentials


def login_qrcode(
    qr_code: str | dict[str, Any], pin: str, device_uuid: str | None = None
) -> tuple[PronoteSession, MobileToken]:
    credentials = decode_qrcode(qr_code, pin)
    return _token_login(
        credentials.url,
        credentials.username,
        credentials.token,
        device_uuid or new_device_uuid(),
        from_qrcode=True,
    )


def login_token(url: str, username: str, token: str, device_uuid: str) -> tuple[PronoteSession, MobileToken]:
    return _token_login(url, username, token, device_uuid, from_qrcode=False)


def generate_qrcode(session: PronoteSession, pin: str) -> dict[str, Any]:
    if not re.fullmatch(r"\d{4}", pin):
        raise ValueError("The PIN must be 4 digits.")
    data = session.post("JetonAppliMobile", {"code": pin}, signature={"onglet": 7})
    page = session.workspace.url.rsplit("/", 1)[-1]
    match = PAGE_PATTERN.match(page.lower())
    kind = match.group(1) if match else "eleve"
    return {**data, "url": f"{session.source}/mobile.{kind}.html"}
