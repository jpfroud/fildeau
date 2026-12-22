"""Une maison n'a pas d'étage : l'adresse seule suffit (constat R05-2, D-737 ; R56-14, D-738).

Étage et logement vides : le lieu est « Lieu non précisé » de l'immeuble, celui de la reprise
d'Excel, sans migration ; ces mots ne s'écrivent sur aucune page, ni dans le PDF, ni dans les
listes : l'adresse seule. Noms et adresses inventés.
"""

import html
import re
from datetime import date
from pathlib import Path

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.directory import services as directory
from apps.directory.models import UNSPECIFIED, Location, LocationKind
from apps.exports import pdf, report
from apps.interventions import tracking
from apps.maintenance.models import MaintenanceRule
from apps.notifications.models import Notification
from tests import factories
from tests.exports.test_pdf import read, text
from tests.interventions.test_create import PHONE_CALL, URL, _created
from tests.pages import as_read

pytestmark = pytest.mark.django_db

HOUSE = PHONE_CALL | {"floor": "", "designation": ""}
ADDRESS = "Avenue des Essais 12, 1000 Exempleville"
STREET = "Avenue des Essais 12"


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def house(bureau):
    building = factories.building(street="Avenue des Essais", number="12")
    return directory.find_or_create_location(
        building=building, kind=LocationKind.LOGEMENT, floor="", designation="", actor=bureau
    )[0]


def _page(client, url, **params) -> str:
    response = client.get(url, params)
    assert response.status_code == 200, (url, response.status_code)
    return as_read(html.unescape(response.content.decode()))


def _words(page: str) -> str:
    """Le texte de la page, comme on le lit."""
    return " ".join(re.sub(r"<[^>]+>", " ", page[page.index("<main") :]).split())


def _never_said(page: str) -> None:
    """Ni « Lieu non précisé », ni séparateur ou parenthèse sans rien derrière."""
    assert UNSPECIFIED not in page and "Partie commune :" not in page
    words = _words(page)
    for left_over in (f"{STREET} ,", f"{STREET}, ·", f"{STREET} · ·", "()", "( )", " · · "):
        assert left_over not in words, left_over


# Enregistrer -------------------------------------------------------------------------------------


def test_a_house_needs_neither_floor_nor_lodging(office):
    first = _created(office.post(URL, HOUSE))
    assert (first.location.place, str(first.location)) == ("", ADDRESS)
    # Une seule fois par immeuble, et le même lieu que la reprise d'Excel.
    second = _created(office.post(URL, HOUSE))
    assert second.location == first.location
    assert list(Location.objects.values_list("kind", "floor", "designation")) == [
        (LocationKind.PARTIE_COMMUNE, "", UNSPECIFIED)
    ]
    # Le journal dit l'adresse seule.
    assert AuditEntry.objects.get(action="location.create").new_value == ADDRESS


def test_a_common_part_still_says_where(office):
    page = html.unescape(
        office.post(URL, HOUSE | {"location_kind": "partie_commune"}).content.decode()
    )
    assert "Indiquez l'emplacement de la partie commune." in page
    assert not Location.objects.exists()


def test_the_form_says_that_a_house_leaves_it_empty(office):
    page = _page(office, URL)
    assert '<p class="hint for-lodging">Une maison : laissez vide.</p>' in page


def test_a_lodging_already_known_is_never_mixed_with_the_address(office):
    """L'adresse seule et « App. 21, étage 2 » sont deux lieux : ni l'un ni l'autre ne change."""
    flat = _created(office.post(URL, PHONE_CALL)).location
    house = _created(office.post(URL, HOUSE)).location
    assert house != flat and house.building == flat.building
    assert flat.place == "App. 21, étage 2"


# Corriger ----------------------------------------------------------------------------------------


def _form(job, **changes) -> dict:
    data = PHONE_CALL | {
        "requester_id": job.requester_id,
        "building_id": job.location.building_id,
        "location_id": "",
        "floor": "",
        "designation": "",
        "contact_name": "",
        "contact_phone": "",
        "description": job.description,
        "subject": job.subject,
        "version": job.version,
    }
    return data | changes


def test_correcting_something_else_keeps_the_address(office, bureau, house):
    job = factories.intervention(bureau, location_=house)
    url = reverse("interventions:update", args=[job.number])
    page = _page(office, url)
    # L'immeuble choisi et les champs vides, comme ils ont été laissés ; aucun lieu sans nom.
    assert f'name="building_id" value="{house.building_id}"' in page
    assert 'name="location_id" value=""' in page
    assert re.search(r'name="location_kind" value="logement" checked', page)
    assert re.search(r'id="id_designation"[^>]*value=""', page)
    _never_said(page)
    assert office.post(url, _form(job, description="Fuite plus grande")).status_code == 302
    job.refresh_from_db()
    assert (job.location, job.description) == (house, "Fuite plus grande")
    fields = AuditEntry.objects.filter(action="intervention.update").values_list("field", flat=True)
    assert list(fields) == ["description"]


def test_the_floor_can_be_added_later(office, bureau, house):
    job = factories.intervention(bureau, location_=house)
    url = reverse("interventions:update", args=[job.number])
    assert office.post(url, _form(job, floor="2")).status_code == 302
    job.refresh_from_db()
    assert job.location.place == "Logement étage 2"
    entry = AuditEntry.objects.get(action="intervention.update", field="location")
    assert (entry.old_value, entry.new_value) == (ADDRESS, f"{ADDRESS} — Logement étage 2")


def test_the_workers_learn_the_new_address(office, bureau, technicien, house):
    job = factories.planned(bureau, [technicien], date(2026, 3, 10))
    url = reverse("interventions:update", args=[job.number])
    form = _form(job, building_id=house.building_id)
    assert office.post(url, form).status_code == 302
    told = Notification.objects.filter(recipient=technicien).order_by("-pk").first().text
    assert told == f"Intervention n° {job.number} déplacée : nouveau lieu, {STREET}"


# Lire --------------------------------------------------------------------------------------------


def test_every_office_page_says_the_address_alone(office, bureau, technicien, house):
    job = factories.planned(bureau, [technicien], timezone.localdate(), location_=house)
    waiting = factories.intervention(bureau, location_=house, subject="Fuite au lave-linge")
    again = factories.intervention(bureau, location_=house, subject="Vanne bloquée")
    factories.force_status(
        again,
        "a_poursuivre",
        appointment_start_date=date(2026, 3, 10),
        appointment_end_date=date(2026, 3, 10),
        appointment_slot="journee",
    )
    done = factories.intervention(bureau, location_=house, subject="Siphon changé")
    factories.force_status(done, "terminee")
    requester = reverse("directory:requester", args=[job.requester_id])
    for url in (
        reverse("interventions:detail", args=[job.number]),
        reverse("interventions:plan", args=[job.number]),
        reverse("interventions:list"),
        reverse("billing:to_invoice"),
        reverse("billing:to_reschedule"),
        reverse("billing:tracking") + "?etat=toutes",
        reverse("directory:building", args=[house.building_id]),
        reverse("planning:day"),
        requester,
    ):
        page = _page(office, url)
        assert STREET in page, url
        _never_said(page)
    assert waiting.location == house
    sheet = _page(office, reverse("interventions:detail", args=[job.number]))
    assert reverse("directory:location", args=[house.pk]) not in sheet


def test_the_worker_reads_the_address_alone(login_client, bureau, technicien, house):
    job = factories.planned(bureau, [technicien], timezone.localdate(), location_=house)
    worker = login_client(technicien)
    for url in (
        reverse("field:planning"),
        reverse("field:week"),
        reverse("field:detail", args=[job.number]),
        reverse("field:visit", args=[job.number]),
    ):
        page = _page(worker, url)
        assert STREET in page, url
        _never_said(page)


def test_the_follow_up_and_the_report_say_the_address_alone(bureau, technicien, house):
    job = factories.planned(bureau, [technicien], timezone.localdate(), location_=house)
    job = tracking.filter_interventions(type(job).objects, {"etat": tracking.ALL}).get(pk=job.pk)
    assert tracking.row(job)[4] == ADDRESS
    written = text(read(pdf.render(report.build(job, produced_at=timezone.now()))))
    assert ADDRESS in written and UNSPECIFIED not in written


def test_the_directory_never_lists_it(office, house):
    """Ni dans les lieux de l'immeuble, ni proposé ; sa page est celle de l'immeuble."""
    factories.location(house.building, floor="2", designation="App. 21")
    building = reverse("directory:building", args=[house.building_id])
    page = _page(office, building)
    assert "Logements et parties communes (1)" in page
    _never_said(page)
    for name in ("directory:location", "directory:location_update"):
        assert office.get(reverse(name, args=[house.pk])).url == building
    choose = _page_part(office, "directory:choose", "immeubles", id=house.building_id)
    assert "App. 21, étage 2" in choose and choose.count('class="suggestion"') == 1
    typed = {"building_id": house.building_id, "designation": "lieu"}
    assert "suggestion" not in _page_part(office, "directory:suggest", "lieux", **typed)


def _page_part(client, name, kind, **params) -> str:
    response = client.get(reverse(name, args=[kind]), params)
    assert response.status_code == 200
    found = html.unescape(response.content.decode())
    assert UNSPECIFIED not in found
    return found


def test_a_former_address_gives_no_words_to_the_next_building(office, house):
    """« Changer » d'immeuble recopie l'étage et le logement du lieu d'avant (D-740) : une adresse
    seule n'en a pas."""
    other = factories.building(street="Rue du Plan", number="3")
    params = {"id": other.pk, "building_id": house.building_id, "location_id": house.pk}
    page = _page_part(office, "directory:choose", "immeubles", **params)
    assert re.search(r'name="location_kind" value="logement" checked', page)
    assert re.search(r'id="id_designation"[^>]*value=""', page)


# Entretiens --------------------------------------------------------------------------------------


def test_a_visit_every_year_at_a_house(office, bureau, house):
    """« Nouvel entretien » : même règle, et la fiche de l'immeuble montre ses entretiens."""
    agency = factories.requester()
    data = {
        "nouvelle": "1",
        "requester_id": agency.pk,
        "building_id": house.building_id,
        "location_kind": LocationKind.LOGEMENT,
        "floor": "",
        "designation": "",
        "subject": "Contrôle de la chaudière",
        "description": "Ramonage et réglage du brûleur.",
        "every": "1",
        "unit": "year",
        "next_due": f"{date.today().year + 1}-09-15",
        "ends_on": "",
        "lead_days": "30",
    }
    assert office.post(reverse("maintenance:create"), data).status_code == 302
    rule = MaintenanceRule.objects.get()
    assert rule.location == house
    for url in (
        reverse("maintenance:list"),
        reverse("maintenance:detail", args=[rule.pk]),
        reverse("maintenance:edit", args=[rule.pk]),
        reverse("maintenance:stop", args=[rule.pk]),
        reverse("maintenance:create") + f"?lieu={house.pk}",
        reverse("directory:building", args=[house.building_id]),
    ):
        page = _page(office, url)
        assert STREET in page, url
        _never_said(page)
    sheet = _page(office, reverse("directory:building", args=[house.building_id]))
    assert "Contrôle de la chaudière" in sheet
    assert f"{reverse('maintenance:create')}?lieu={house.pk}" in sheet


# Garde-fou ---------------------------------------------------------------------------------------


def test_the_words_are_written_in_one_place_only():
    """« Une seule fonction décide de ce qu'on montre d'un lieu » : ``Location.place``."""
    found = [
        path.as_posix()
        for suffix in ("py", "html", "js")
        for path in Path("apps").rglob(f"*.{suffix}")
        if UNSPECIFIED in path.read_text(encoding="utf-8")
    ]
    assert found == ["apps/directory/models.py"]
