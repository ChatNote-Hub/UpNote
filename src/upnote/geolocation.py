from __future__ import annotations

import json
import math
from dataclasses import dataclass

import requests

from . import constants

GEOLOCATION_URL = "https://www.index-education.com/swie/geoloc.php"
EARTH_RADIUS_M = 6378137
ACCENTS = (("COLLEGE", "COLLÈGE"), ("LYCEE", "LYCÉE"))


@dataclass(frozen=True)
class GeoInstance:
    url: str
    name: str
    postal_code: str
    latitude: float
    longitude: float
    distance_m: float


def _distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlat, dlon = rlat2 - rlat1, math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2
    return EARTH_RADIUS_M * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _clean_name(name: str) -> str:
    name = name.strip()
    for plain, accented in ACCENTS:
        name = name.replace(plain, accented)
    return name


def parse_instances(payload: object, latitude: float, longitude: float) -> list[GeoInstance]:
    if not isinstance(payload, list):
        return []
    instances = []
    for raw in payload:
        try:
            lat, lon = float(raw["lat"]), float(raw["long"])
            instances.append(
                GeoInstance(
                    url=str(raw["url"]).lower(),
                    name=_clean_name(str(raw["nomEtab"])),
                    postal_code=str(raw.get("cp", "")),
                    latitude=lat,
                    longitude=lon,
                    distance_m=_distance_m(latitude, longitude, lat, lon),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(instances, key=lambda item: (item.distance_m, item.name))


def find_instances(latitude: float, longitude: float, timeout: float = 10.0) -> list[GeoInstance]:
    body = "data=" + json.dumps({"nomFonction": "geoLoc", "lat": str(latitude), "long": str(longitude)})
    response = requests.post(
        GEOLOCATION_URL,
        data=body.encode(),
        headers={
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
            "User-Agent": constants.USER_AGENT,
        },
        timeout=timeout,
    )
    response.raise_for_status()
    return parse_instances(response.json(), latitude, longitude)
