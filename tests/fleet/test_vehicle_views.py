"""Pages des véhicules (lot F12, spec 019, US2, FR-013 à FR-018, contracts/routes.md). Un lundi
fixe ; données fictives seulement."""

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.fleet import services
from apps.fleet.models import FleetSettings, Vehicle
from tests import pages

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


def _vehicle(name="Fourgon 1", plate="GE 1", **fields) -> Vehicle:
    return Vehicle.objects.create(name=name, plate=plate, **fields)


def _page(client, name="fleet:vehicles", *args, **query) -> str:
    response = client.get(reverse(name, args=args), query)
    assert response.status_code == 200
    return pages.as_read(response.content.decode())


def _row(page: str, vehicle: Vehicle) -> str:
    start = page.index(f'href="{reverse("fleet:vehicle", args=[vehicle.pk])}"')
    return page[start : page.index("</a>", start)]


def test_the_list_shows_tiles_and_one_row_per_vehicle(login_client, bureau, technicien):
    soon = _vehicle("Fourgon A", "GE 1", inspection_due=date(2027, 1, 3), driver=technicien)
    late = _vehicle("Fourgon B", "GE 2", service_due=date(2026, 12, 13))
    fine = _vehicle("Fourgon C", "VD 3", service_due=date(2027, 6, 1))
    bare = _vehicle("Fourgon D", "GE 4")
    _vehicle("Fourgon E", "GE 5", retired_at=timezone.now())
    page = _page(login_client(bureau))
    assert '<span class="count">4</span> <span class="label">Véhicules du parc</span>' in page
    assert '<span class="count">1</span> <span class="label">Échéances proches</span>' in page
    assert '<span class="count">1</span> <span class="label">Échéances dépassées</span>' in page
    row = _row(page, soon)
    assert "Fourgon A" in row and "GE 1</span> · Tom Terrain" in row
    assert '<span class="status status--warn">Échéance proche</span>' in row
    assert "Expertise le 03.01.2027" in row
    assert '<span class="status status--late">Échéance dépassée</span>' in _row(page, late)
    assert "Service le 13.12.2026" in _row(page, late)
    assert '<span class="status status--ok">À jour</span>' in _row(page, fine)
    assert "Aucune échéance saisie" in _row(page, bare)
    assert "GE 4</span> · Sans conducteur" in _row(page, bare)
    assert "Fourgon E" not in page
    # G4 : dépassée, proche, à jour, sans échéance (et non plus l'ordre des noms).
    order = [page.index(f"Fourgon {letter}") for letter in "BACD"]
    assert order == sorted(order)
    assert '<a href="?retires=1">Véhicules retirés (1)</a>' in page
    assert f'href="{reverse("fleet:vehicle_add")}"' in page


def test_each_deadline_is_on_the_row_the_nearest_first(login_client, bureau):
    """D-866 : le service et l'expertise, chacun avec sa date ; l'état est celui du plus proche."""
    both = _vehicle(
        "Fourgon A", "GE 1", service_due=date(2027, 6, 1), inspection_due=date(2027, 1, 3)
    )
    same = _vehicle(
        "Fourgon B", "GE 2", service_due=date(2027, 7, 1), inspection_due=date(2027, 7, 1)
    )
    page = _page(login_client(bureau))
    dates = re.compile(r'<span class="vehicle-due">([^<]+)</span>')
    assert dates.findall(_row(page, both)) == ["Expertise le 03.01.2027", "Service le 01.06.2027"]
    assert '<span class="status status--warn">Échéance proche</span>' in _row(page, both)
    assert dates.findall(_row(page, same)) == ["Service le 01.07.2027", "Expertise le 01.07.2027"]


def test_a_deactivated_driver_is_said_so(login_client, bureau, technicien):
    vehicle = _vehicle(driver=technicien)
    technicien.is_active = False
    technicien.save()
    row = _row(_page(login_client(bureau)), vehicle)
    # US2, scénario 6 : le véhicule garde le nom du conducteur, marqué « compte désactivé ».
    assert f"GE 1</span> · {technicien.display_name} (compte désactivé)" in row


def test_the_list_reads_do_not_grow_with_the_vehicles(login_client, bureau, technicien):
    client = login_client(bureau)
    _vehicle("Fourgon A", "GE 1", driver=technicien)
    with CaptureQueriesContext(connection) as few:
        _page(client)
    for number in range(2, 8):
        _vehicle(f"Fourgon {number}", f"GE {number}", driver=technicien)
    with CaptureQueriesContext(connection) as many:
        _page(client)
    assert len(many) == len(few)


def test_the_retired_vehicles_have_their_own_list(login_client, bureau):
    gone = _vehicle("Fourgon E", "GE 5", retired_at=timezone.now())
    _vehicle("Fourgon A", "GE 1")
    page = _page(login_client(bureau), retires="1")
    assert "Véhicules retirés (1)" in page
    row = _row(page, gone)
    assert '<span class="status status--off">Retiré</span>' in row and "le 14.12.2026" in row
    assert "Fourgon A" not in page and 'class="summary' not in page


def test_the_office_adds_a_vehicle_without_the_tracker(login_client, bureau, technicien):
    client = login_client(bureau)
    form = _page(client, "fleet:vehicle_add")
    assert 'name="plate"' in form and 'name="tracker_id"' not in form
    response = client.post(
        reverse("fleet:vehicle_add"),
        {
            "name": "Fourgon 1",
            "plate": "ge 123456",
            "driver": technicien.pk,
            "inspection_due": "2027-01-03",
            "tracker_id": "traceur-1",  # ignoré : le champ n'existe pas pour le Bureau
        },
        follow=True,
    )
    vehicle = Vehicle.objects.get()
    assert response.redirect_chain[-1][0] == reverse("fleet:vehicle", args=[vehicle.pk])
    assert (vehicle.plate, vehicle.driver, vehicle.tracker_id) == ("GE 123456", technicien, "")
    page = response.content.decode()
    assert "Véhicule ajouté." in page and "Échéance proche" in page
    assert "Identifiant du traceur" not in page
    assert AuditEntry.objects.filter(action="fleet.vehicle.create").count() == 4


def test_the_direction_sets_and_sees_the_tracker(login_client, direction):
    client = login_client(direction)
    assert 'name="tracker_id"' in _page(client, "fleet:vehicle_add")
    client.post(
        reverse("fleet:vehicle_add"),
        {"name": "Fourgon 1", "plate": "GE 1", "driver": "", "tracker_id": "traceur-1"},
    )
    vehicle = Vehicle.objects.get()
    assert vehicle.tracker_id == "traceur-1"
    page = _page(client, "fleet:vehicle", vehicle.pk)
    assert "<dt>Identifiant du traceur</dt><dd>traceur-1</dd>" in page


def test_the_direction_sees_the_reception_state_next_to_its_link(
    login_client, direction, bureau, settings
):
    """T060 : les deux clés réunies, comme la page « Positions des véhicules »."""
    link = f'<a href="{reverse("fleet:reception")}">Positions des véhicules</a>'
    settings.FLEET_TRACKER_SECRET = "s" * 32
    assert f"{link} · réception coupée" in _page(login_client(direction))
    services.reception_on(informed_on=MONDAY, actor=direction)
    assert f"{link} · réception activée" in _page(login_client(direction))
    settings.FLEET_TRACKER_SECRET = ""
    assert f"{link} · réception coupée" in _page(login_client(direction))
    assert "Positions des véhicules" not in _page(login_client(bureau))


def test_the_office_never_sees_the_tracker(login_client, bureau):
    vehicle = _vehicle(tracker_id="traceur-secret-1")
    client = login_client(bureau)
    for name in ("fleet:vehicle", "fleet:vehicle_edit"):
        page = _page(client, name, vehicle.pk)
        assert "traceur-secret-1" not in page and "Identifiant du traceur" not in page
    assert "traceur-secret-1" not in _page(client)


def test_a_form_error_is_shown_next_to_its_field(login_client, bureau):
    _vehicle(plate="GE 1")
    response = login_client(bureau).post(
        reverse("fleet:vehicle_add"), {"name": "Fourgon 2", "plate": "GE 1", "driver": ""}
    )
    assert response.status_code == 200
    assert "Un véhicule du parc porte déjà cette plaque." in response.content.decode()
    assert Vehicle.objects.count() == 1


def test_a_plate_taken_at_the_same_time_is_a_field_error(login_client, bureau, monkeypatch):
    def taken(data, *, actor):
        raise ValidationError({"plate": "Un véhicule du parc porte déjà cette plaque."})

    monkeypatch.setattr(services, "create", taken)
    response = login_client(bureau).post(
        reverse("fleet:vehicle_add"), {"name": "Fourgon 2", "plate": "GE 9", "driver": ""}
    )
    assert response.status_code == 200
    assert "Un véhicule du parc porte déjà cette plaque." in response.content.decode()


def test_the_office_edit_keeps_the_tracker(login_client, bureau):
    vehicle = _vehicle(tracker_id="traceur-1", inspection_due=date(2027, 1, 3))
    client = login_client(bureau)
    form = _page(client, "fleet:vehicle_edit", vehicle.pk)
    assert 'value="Fourgon 1"' in form and 'value="2027-01-03"' in form
    response = client.post(
        reverse("fleet:vehicle_edit", args=[vehicle.pk]),
        {"name": "Fourgon 1", "plate": "GE 1", "driver": "", "inspection_due": "2028-01-03"},
        follow=True,
    )
    vehicle.refresh_from_db()
    assert (vehicle.inspection_due, vehicle.tracker_id) == (date(2028, 1, 3), "traceur-1")
    page = response.content.decode()
    assert "Véhicule enregistré." in page and "À jour" in page
    entry = AuditEntry.objects.get(action="fleet.vehicle.update")
    assert (entry.field, entry.old_value, entry.new_value) == (
        "Prochaine expertise",
        "03.01.2027",
        "03.01.2028",
    )


def test_retire_then_restore_after_a_confirmation(login_client, bureau):
    vehicle = _vehicle()
    client = login_client(bureau)
    sheet = _page(client, "fleet:vehicle", vehicle.pk)
    assert "<summary>Retirer du parc</summary>" in sheet
    assert client.get(reverse("fleet:vehicle_retire", args=[vehicle.pk])).status_code == 405
    response = client.post(reverse("fleet:vehicle_retire", args=[vehicle.pk]), follow=True)
    vehicle.refresh_from_db()
    assert vehicle.retired_at is not None
    page = response.content.decode()
    assert "Véhicule retiré du parc." in page
    assert '<summary class="button secondary">Remettre au parc</summary>' in page
    response = client.post(reverse("fleet:vehicle_restore", args=[vehicle.pk]), follow=True)
    vehicle.refresh_from_db()
    assert vehicle.retired_at is None
    assert "Véhicule remis au parc." in response.content.decode()


def test_restore_refused_when_the_plate_was_taken(login_client, bureau):
    gone = _vehicle(retired_at=timezone.now())
    _vehicle("Fourgon 2", "GE 1")
    response = login_client(bureau).post(
        reverse("fleet:vehicle_restore", args=[gone.pk]), follow=True
    )
    gone.refresh_from_db()
    assert gone.retired_at is not None
    assert "Un véhicule du parc porte déjà la plaque GE 1" in response.content.decode()


def test_a_taken_plate_leads_to_the_plate_to_change(login_client, bureau, direction):
    """Recette R54-3 (D-660) : le refus de la remise au parc porte « Modifier la plaque », qui
    mène à la case de la plaque ; la fiche d'un véhicule retiré garde « Modifier », et « Remettre
    au parc » n'y est plus rouge. Pour la Direction, un traceur repris mène à sa case."""
    gone = _vehicle(retired_at=timezone.now())
    _vehicle("Fourgon 2", "GE 1")
    client = login_client(bureau)
    edit = reverse("fleet:vehicle_edit", args=[gone.pk])
    url = reverse("fleet:vehicle_restore", args=[gone.pk])
    page = client.post(url, follow=True).content.decode()
    assert f'<a href="{edit}#id_plate">Modifier la plaque</a>' in page
    assert f'<a class="button secondary" href="{edit}">Modifier</a>' in page
    assert '<details class="remove">' not in page
    assert 'id="id_plate"' in client.get(edit).content.decode()
    taken = _vehicle("Fourgon 3", "GE 3", tracker_id="traceur-2", retired_at=timezone.now())
    _vehicle("Fourgon 4", "GE 4", tracker_id="traceur-2")
    boss = login_client(direction)
    page = boss.post(reverse("fleet:vehicle_restore", args=[taken.pk]), follow=True)
    edit = reverse("fleet:vehicle_edit", args=[taken.pk])
    assert f'<a href="{edit}#id_tracker_id">Modifier le traceur</a>' in page.content.decode()
    assert 'id="id_tracker_id"' in boss.get(edit).content.decode()


def test_the_bureau_is_not_told_about_a_tracker_taken_again(login_client, bureau, direction):
    """Revue de sécurité du lot F12 : le Bureau ne voit pas le traceur (FR-013) ; le refus de la
    remise au parc lui demande de voir avec la Direction, sans parler du traceur."""
    gone = _vehicle(tracker_id="traceur-1", retired_at=timezone.now())
    _vehicle("Fourgon 2", "GE 2", tracker_id="traceur-1")
    url = reverse("fleet:vehicle_restore", args=[gone.pk])
    page = login_client(bureau).post(url, follow=True).content.decode()
    gone.refresh_from_db()
    assert gone.retired_at is not None
    assert "demandez à la Direction" in page
    assert "traceur" not in page.lower()
    page = login_client(direction).post(url, follow=True).content.decode()
    assert "porte déjà ce traceur" in page


def test_an_unknown_vehicle_is_not_found(login_client, bureau):
    client = login_client(bureau)
    for name in ("fleet:vehicle", "fleet:vehicle_edit"):
        assert client.get(reverse(name, args=[999])).status_code == 404
    for name in ("fleet:vehicle_retire", "fleet:vehicle_restore"):
        assert client.post(reverse(name, args=[999])).status_code == 404


def test_the_direction_is_warned_when_the_deadline_check_is_late(login_client, direction, bureau):
    """research.md R8 : lundi 9 h, aucun contrôle réussi depuis plus de 26 heures ; la Direction
    seule le voit, et plus du tout quand le contrôle est à jour ; en mots simples (A-G19, D-394)."""
    warning = "Les rappels des échéances ne partent peut-être plus"
    assert warning in _page(login_client(direction))
    assert warning not in _page(login_client(bureau))
    FleetSettings.objects.create(pk=1, deadlines_checked_at=timezone.now() - timedelta(hours=25))
    assert warning not in _page(login_client(direction))


# Relecture du bureau, G4 : ordre, tuiles qui filtrent, date passée, échéance faite ------------


def test_the_most_urgent_vehicles_come_first(login_client, bureau):
    """Dépassées, puis proches, puis à jour, puis sans échéance ; la date la plus proche d'abord."""
    none = _vehicle("Aaa sans date", "GE 10")
    ok = _vehicle("Bbb à jour", "GE 11", service_due=MONDAY + timedelta(days=90))
    soon = _vehicle("Ccc proche", "GE 12", service_due=MONDAY + timedelta(days=20))
    sooner = _vehicle("Ddd plus proche", "GE 13", inspection_due=MONDAY + timedelta(days=3))
    late = _vehicle("Eee dépassé", "GE 14", service_due=MONDAY - timedelta(days=2))
    page = _page(login_client(bureau))
    found = [
        page.index(f'href="{reverse("fleet:vehicle", args=[item.pk])}"')
        for item in (late, sooner, soon, ok, none)
    ]
    assert found == sorted(found)


def test_a_tile_filters_the_list(login_client, bureau):
    late = _vehicle("Fourgon dépassé", "GE 20", service_due=MONDAY - timedelta(days=1))
    soon = _vehicle("Fourgon proche", "GE 21", inspection_due=MONDAY + timedelta(days=10))
    client = login_client(bureau)
    page = _page(client, echeances="depassees")
    assert "Fourgon dépassé" in page and "Fourgon proche" not in page
    assert 'href="?echeances=depassees" aria-current="true"' in page
    assert "Échéances dépassées : 1 véhicule · " in page and "Tous les véhicules" in page
    page = _page(client, echeances="proches")
    assert "Fourgon proche" in page and "Fourgon dépassé" not in page
    page = _page(client, echeances="inconnu")
    assert (
        "Fourgon proche" in page and "Fourgon dépassé" in page and "Tous les véhicules" not in page
    )
    services.update(late.pk, {"service_due": MONDAY + timedelta(days=200)}, actor=bureau)
    assert "Aucune échéance dépassée." in _page(client, echeances="depassees")
    assert soon.pk


def test_a_past_date_is_red_and_offers_the_quick_action(login_client, bureau):
    late = _vehicle(
        "Fourgon 9",
        "GE 9",
        service_due=MONDAY - timedelta(days=1),
        inspection_due=MONDAY + timedelta(days=200),
    )
    page = _page(login_client(bureau), "fleet:vehicle", late.pk)
    assert '<dd class="vehicle-date--late">13.12.2026 · dépassé</dd>' in page
    assert ">Service fait</a>" in page and "Expertise passée" not in page
    assert 'class="button secondary" href="' + reverse("fleet:vehicle_edit", args=[late.pk]) in page


def test_service_done_asks_only_for_the_next_date(login_client, bureau):
    late = _vehicle(
        "Fourgon 7", "GE 7", service_due=MONDAY - timedelta(days=5), inspection_due=date(2027, 3, 1)
    )
    client = login_client(bureau)
    url = reverse("fleet:service_done", args=[late.pk])
    page = _page(client, "fleet:service_done", late.pk)
    assert "Le service prévu le 09.12.2026 est fait : indiquez la prochaine date." in page
    assert "Prochain service" in page and 'name="due"' in page and 'name="plate"' not in page
    response = client.post(url, {"due": "2026-12-14"})
    assert "Indiquez une date après aujourd&#x27;hui." in response.content.decode()
    response = client.post(url, {"due": "2027-12-09"})
    assert response.status_code == 302
    late.refresh_from_db()
    assert late.service_due == date(2027, 12, 9) and late.inspection_due == date(2027, 3, 1)
    assert AuditEntry.objects.filter(action="fleet.vehicle.update", object_id=late.pk).count() == 1


def test_a_retired_vehicle_has_no_quick_action(login_client, bureau):
    gone = _vehicle("Fourgon 8", "GE 8", inspection_due=MONDAY - timedelta(days=1))
    services.retire(gone.pk, actor=bureau)
    client = login_client(bureau)
    assert client.get(reverse("fleet:inspection_done", args=[gone.pk])).status_code == 404
    page = _page(client, "fleet:vehicle", gone.pk)
    assert "Expertise passée" not in page and "vehicle-date--late" not in page


def test_an_empty_list_is_a_card_with_its_next_step(login_client, bureau):
    """B-F13 : une carte, l'icône des véhicules, une phrase, puis l'action suivante."""
    client = login_client(bureau)
    card = '<div class="card empty-state"><span class="row-icon i-van" aria-hidden="true"></span>'
    add = reverse("fleet:vehicle_add")
    every = reverse("fleet:vehicles")
    assert (
        f"{card}<p>Aucun véhicule au parc pour l'instant.</p>"
        f'<a class="button secondary" href="{add}">Ajouter un véhicule</a></div>'
    ) in _page(client)
    assert (
        f"{card}<p>Aucune échéance dépassée.</p>"
        f'<a class="button secondary" href="{every}">Tous les véhicules</a></div>'
    ) in _page(client, echeances="depassees")
    assert (
        f"{card}<p>Aucun véhicule retiré du parc.</p>"
        f'<a class="button secondary" href="{every}">Voir les véhicules du parc</a></div>'
    ) in _page(client, retires="1")
