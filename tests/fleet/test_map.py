"""Page de la carte du jour (lot F12, US1) : politique de contenu propre à la page (research.md
R10, D-319, revue D6), seule à recevoir l'origine du fond de carte ; la géolocalisation du
navigateur reste refusée (jamais de localisation des téléphones)."""

import pytest
from django.urls import reverse

from apps.core.middleware import CONTENT_SECURITY_POLICY, PERMISSIONS_POLICY
from apps.fleet.views import TILES

pytestmark = pytest.mark.django_db


def _directives(policy: str) -> dict[str, str]:
    return dict(part.split(" ", 1) for part in policy.split("; "))


def test_the_map_policy_differs_from_the_others_only_by_the_tile_origin(login_client, bureau):
    client = login_client(bureau)
    mine = client.get(reverse("fleet:map"))["Content-Security-Policy"]
    other = client.get(reverse("fleet:vehicles"))["Content-Security-Policy"]
    assert other == CONTENT_SECURITY_POLICY
    mine, other = _directives(mine), _directives(other)
    assert list(mine) == list(other)
    assert {name for name in mine if mine[name] != other[name]} == {"img-src"}
    assert mine["img-src"] == f"{other['img-src']} https://wmts.geo.admin.ch"


def test_the_tile_host_is_written_once():
    assert TILES.origin == "https://wmts.geo.admin.ch"
    assert TILES.url.startswith(f"{TILES.origin}/")
    assert TILES.url.endswith("/3857/{z}/{x}/{y}.jpeg")
    assert "pixelkarte-grau" in TILES.url
    assert (TILES.min_zoom, TILES.max_zoom, TILES.max_native_zoom) == (8, 18, 16)
    assert TILES.attribution == "© swisstopo"


def test_the_map_keeps_the_browser_location_refused(login_client, bureau, direction):
    for user in (bureau, direction):
        response = login_client(user).get(reverse("fleet:map"))
        assert response.status_code == 200
        assert response["Permissions-Policy"] == PERMISSIONS_POLICY
        assert "geolocation=()" in response["Permissions-Policy"]
