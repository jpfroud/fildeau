"""Page de la carte du jour (lot F12, US1) : politique de contenu propre à la page (research.md
R10, D-319, revue D6), seule à recevoir l'origine du fond de carte ; la géolocalisation du
navigateur reste refusée (jamais de localisation des téléphones)."""

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.middleware import CONTENT_SECURITY_POLICY, PERMISSIONS_POLICY
from apps.fleet.models import GeocodedAddress, Outcome
from apps.fleet.views import TILES
from tests import factories, pages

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


@pytest.mark.parametrize("name", ["fleet:map", "fleet:vehicles"])
def test_the_fleet_styles_are_in_the_head(login_client, bureau, name):
    """R-110 : les feuilles de style de la rubrique agissent avant ses scripts (dans l'en-tête),
    jamais dans le corps de la page."""
    page = login_client(bureau).get(reverse(name)).content.decode()
    head, body = page.split("</head>", 1)
    assert re.search(r'<link rel="stylesheet" href="[^"]*fleet/fleet[^"]*\.css">', head)
    assert '<link rel="stylesheet"' not in body
    if name == "fleet:map":
        assert re.search(r'<link rel="stylesheet" href="[^"]*leaflet/leaflet[^"]*\.css">', head)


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


# Page de la carte (T020) : la liste rendue par le serveur, sans attendre la carte (SC-010) ------


MONDAY = date(2026, 12, 14)


@pytest.fixture
def on_monday(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


def _place(page: str, place_id: str) -> str:
    start = page.index(f'<li class="day-place" id="{place_id}" data-kind="')
    return page[start : page.index("</li>", start)]


def test_the_list_of_the_day_is_in_the_page_and_nothing_goes_out(
    login_client, bureau, technicien, technicien_b, geocoder, on_monday
):
    planned = factories.planned(
        bureau, [technicien, technicien_b], MONDAY, "matin", subject="Fuite fictive"
    )
    response = login_client(bureau).get(reverse("fleet:map"))
    page = pages.as_read(response.content.decode())
    assert geocoder.requests == []  # aucune conversion pendant la page (FR-011)
    row = _place(page, f"lieu-i-{planned.number}")
    assert f'href="{reverse("interventions:detail", args=[planned.number])}"' in row
    assert "Fuite fictive" in row and str(planned.location.building) in row
    assert '<span class="day-place-when">Matin</span> · Lou L., Tom T.' in row
    assert '<span class="status">Planifiée</span>' in row
    assert '<span class="day-place-unplaced" hidden>Pas placé sur la carte</span>' in row
    assert "Lieux du jour (1)" in page
    area = page[page.index('<div class="day-map-area"') :]
    area = area[: area.index(">")]
    assert f'data-source="{reverse("fleet:map_data")}"' in area
    assert f'data-tiles="{TILES.url}"' in area
    assert f'data-attribution="{TILES.attribution}"' in area
    assert 'data-min-zoom="8" data-max-zoom="18" data-max-native-zoom="16"' in area
    assert 'role="region" aria-label="Carte des lieux du jour"' in area
    scripts = re.findall(r'<script src="([^"]+)" defer>', page)
    assert scripts[-2:] == ["/static/fleet/leaflet/leaflet.js", "/static/fleet/map.js"]
    assert "La carte ne s'affiche pas ; la liste reste complète." in page
    # F5 et G5 : titres de carte, légende des deux couleurs, sorte de chaque lieu pour map.js.
    assert '<h2 id="carte-titre" class="card-title i-pin">' in page
    assert '<h2 id="lieux-titre" class="card-title i-list">' in page
    assert 'class="day-map-key day-map-key--job">Intervention<' in page
    assert 'class="day-map-key day-map-key--step">Étape de chantier<' in page
    assert 'data-map-count role="status"' in page and "data-map-none hidden" in page
    assert f'id="lieu-i-{planned.number}" data-kind="job"' in page
    assert 'class="secondary day-place-show i-pin" hidden' in page


def test_a_known_unplaced_address_is_marked_at_once(login_client, bureau, technicien, on_monday):
    lost = factories.planned(bureau, [technicien], MONDAY, "matin")
    fresh = factories.planned(bureau, [technicien], MONDAY, "apres_midi")
    GeocodedAddress.objects.create(
        key=lost.location.building.normalized_key, country="CH", outcome=Outcome.NOT_FOUND,
        retry_after=timezone.now() + timedelta(days=7),
    )  # fmt: skip
    page = login_client(bureau).get(reverse("fleet:map")).content.decode()
    # G5 : la raison et la suite, avec le lien vers l'immeuble à corriger.
    fix = reverse("directory:building_update", args=[lost.location.building.pk])
    marked = (
        '<span class="day-place-unplaced">Adresse introuvable : '
        f'<a href="{fix}">corriger l\'adresse</a></span>'
    )
    assert marked in _place(page, f"lieu-i-{lost.number}")
    assert '<span class="day-place-unplaced" hidden>Pas placé sur la carte</span>' in _place(
        page, f"lieu-i-{fresh.number}"
    )
    GeocodedAddress.objects.filter(key=lost.location.building.normalized_key).update(
        outcome=Outcome.FAILED
    )
    page = login_client(bureau).get(reverse("fleet:map")).content.decode()
    failed = "Recherche de l'adresse en échec : nouvel essai plus tard"
    assert f'<span class="day-place-unplaced">{failed}</span>' in _place(
        page, f"lieu-i-{lost.number}"
    )


def test_a_day_without_place_says_so_with_a_link_to_the_planning(login_client, bureau, on_monday):
    page = login_client(bureau).get(reverse("fleet:map")).content.decode()
    assert "Aucun lieu prévu aujourd'hui au planning de l'équipe." in page
    # Carte commune d'une liste vide (D-606) : la phrase, puis l'action suivante en bouton.
    assert '<div class="card empty-state"><span class="row-icon i-pin"' in page
    planning = reverse("planning:day")
    assert f'<a class="button secondary" href="{planning}">Voir le planning du jour</a>' in page
    assert "map.js" not in page and 'id="carte"' not in page


def test_a_day_with_places_links_to_the_planning_too(
    login_client, bureau, technicien, geocoder, on_monday
):
    factories.planned(bureau, [technicien], MONDAY, "matin", subject="Fuite fictive")
    page = login_client(bureau).get(reverse("fleet:map")).content.decode()
    places = page[page.index('<section class="card day-places"') :]
    places = places[: places.index("</section>")]
    # FR-001, FR-007, D-313 : le planning du jour reste à un clic, liste vide ou non (T059).
    assert "Lieux du jour (1)" in places
    assert f'<a href="{reverse("planning:day")}">Voir le planning du jour</a>' in places
