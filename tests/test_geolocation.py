import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from upnote import geolocation

PAYLOAD = [
    {
        "url": "HTTPS://0860034V.index-education.net/pronote/",
        "nomEtab": "LYCEE VICTOR HUGO ",
        "lat": "46.5805",
        "long": "0.3377",
        "cp": "86000",
    },
    {
        "url": "https://0861071x.index-education.net/pronote/",
        "nomEtab": "COLLEGE HENRI IV",
        "lat": "46.5783",
        "long": "0.3421",
        "cp": "86000",
    },
    {"url": "https://broken", "nomEtab": "NO COORDS"},
]


def test_parse_instances_sorts_by_distance_and_cleans_names():
    instances = geolocation.parse_instances(PAYLOAD, 46.5784, 0.3420)
    assert [i.name for i in instances] == ["COLLÈGE HENRI IV", "LYCÉE VICTOR HUGO"]
    assert instances[1].url == "https://0860034v.index-education.net/pronote/"
    assert instances[0].distance_m < 50 < instances[1].distance_m < 1000


def test_empty_object_means_no_results():
    assert geolocation.parse_instances({}, 0, 0) == []


def test_find_instances_request_shape():
    response = MagicMock()
    response.json = MagicMock(return_value=PAYLOAD)
    with patch.object(geolocation.requests, "post", return_value=response) as post:
        instances = geolocation.find_instances(46.5784, 0.342)
    args, kwargs = post.call_args
    assert args[0] == "https://www.index-education.com/swie/geoloc.php"
    body = kwargs["data"].decode()
    assert body.startswith("data=")
    assert json.loads(body[5:]) == {"nomFonction": "geoLoc", "lat": "46.5784", "long": "0.342"}
    assert kwargs["headers"]["Content-Type"].startswith("application/x-www-form-urlencoded")
    assert len(instances) == 2


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
            print(f"OK   {name}")
