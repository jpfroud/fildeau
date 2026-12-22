"""Droits de bexio (research.md R2, R5 ; tâche T013) : toutes les adresses énumérées.

Chaque adresse ``bexio:*`` est lue dans le résolveur : une nouvelle adresse est couverte
d'office. Technicien et sous-traitant reçoivent 403 partout, bexio activé ou non ; sans
activation, le bureau et la Direction reçoivent 404 (après le contrôle du rôle).
"""

import re

import pytest
from django.urls import URLPattern, URLResolver, get_resolver

pytestmark = pytest.mark.django_db
DIRECTION_ONLY = {
    "bexio:settings",
    "bexio:connect",
    "bexio:callback",
    "bexio:disconnect",
    "bexio:articles",
    "bexio:article",
}


SAMPLES = {"numero": "2026-0001", "chantier": "CH-2026-001"}


def _sample(match) -> str:
    """Une valeur que le convertisseur accepte : le contrôle du rôle répond, pas un 404."""
    converter = match.group(0)[1:-1].split(":")[0]
    return SAMPLES.get(converter, "1")


def _routes():
    for pattern in get_resolver().url_patterns:
        if isinstance(pattern, URLResolver) and pattern.namespace == "bexio":
            prefix = str(pattern.pattern)
            for inner in pattern.url_patterns:
                if isinstance(inner, URLPattern):
                    path = "/" + prefix + str(inner.pattern)
                    yield f"bexio:{inner.name}", re.sub(r"<[^>]+>", _sample, path), inner.callback


ROUTES = sorted(_routes())


def test_every_route_declares_office_or_direction():
    assert len(ROUTES) >= 6
    for name, _path, view in ROUTES:
        expected = "direction" if name in DIRECTION_ONLY else "office"
        assert view.access_policy == expected, name


@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize(("name", "path"), [(name, path) for name, path, _v in ROUTES])
def test_field_and_subcontractor_get_403_everywhere(
    settings, login_client, technicien, subcontractor, enabled, name, path
):
    settings.BEXIO_ENABLED = enabled
    for user in (technicien, subcontractor):
        client = login_client(user)
        assert client.get(path).status_code == 403, (name, user.role)
        assert client.post(path).status_code == 403, (name, user.role)


@pytest.mark.parametrize(("name", "path"), [(name, path) for name, path, _v in ROUTES])
def test_office_gets_404_without_activation(settings, login_client, bureau, direction, name, path):
    settings.BEXIO_ENABLED = False
    user = direction if name in DIRECTION_ONLY else bureau
    assert login_client(user).get(path).status_code in (404, 405), name


@pytest.mark.parametrize("name", sorted(DIRECTION_ONLY))
def test_office_staff_never_open_the_direction_tab(bexio_on, login_client, bureau, name):
    path = next(path for route, path, _v in ROUTES if route == name)
    client = login_client(bureau)
    assert client.get(path).status_code == 403
    assert client.post(path).status_code == 403
