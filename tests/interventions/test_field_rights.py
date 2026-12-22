"""Droits du terrain en L3 : tests négatifs (T132 ; CA-4, FR-004, FR-005, D-031, D-035).

Un technicien n'ouvre que ses interventions planifiées ; jamais celle d'un autre, un écran du
bureau, le répertoire, un prix ni la facturation ; il ne retire que ce qu'il a saisi. Tout
est vérifié côté serveur, quelles que soient les adresses ou les valeurs envoyées.
"""

import io
import uuid
from datetime import UTC, date, datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.interventions import fieldwork, photos
from apps.interventions.models import MaterialLine, TimeEntry
from apps.worksites import services as worksite_services
from tests import factories, pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

HIDDEN = (
    "Régie Fictive SA",
    "Régie Facture SA",
    "BT-4521",
    "Demandeur",
    "Facture",
    "facturer",
    "Facturée",
    "Non facturable",
    "Référence du bon",
    "Répertoire",
    "prix",
    "Prix",
    "CHF",
)
GET_ROUTES = ["detail", "hours", "material", "photos", "report", "end", "visit"]
POST_ROUTES = ["start", "hours", "material", "photos", "report", "end", "visit"]
REMOVALS = ["hours_remove", "material_remove", "photo_remove"]
OFFICE_ROUTES = [
    ("home", []),
    ("interventions:list", []),
    ("interventions:create", []),
    ("planning:week", []),
    ("planning:month", []),
    ("planning:day", []),
    ("planning:absences", []),
    ("planning:to_plan", []),
    ("directory:index", []),
    ("accounts:list", []),
    ("site_settings", []),
    ("working_hours", []),
]


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def today():
    return timezone.localdate()


@pytest.fixture
def mine(bureau, technicien, today):
    request_ = factories.intervention(
        bureau,
        invoice_recipient=factories.requester(name="Régie Facture SA"),
        work_order_ref="BT-4521",
    )
    return factories.planned(bureau, [technicien], today, intervention_=request_)


@pytest.fixture
def theirs(bureau, technicien_b, today):
    return factories.planned(bureau, [technicien_b], today)


@pytest.fixture
def entered(theirs, technicien_b, today):
    """Heures, matériel et photo saisis par l'autre technicien sur son intervention."""
    fieldwork.record_hours(
        theirs,
        actor=technicien_b,
        token=uuid.uuid4(),
        day=today,
        workers=[technicien_b],
        duration_minutes=60,
    )
    fieldwork.add_material(
        theirs, actor=technicien_b, token=uuid.uuid4(), quantity=1, unit="pce", label="Joint"
    )
    buffer = io.BytesIO()
    Image.new("RGB", (16, 16), "white").save(buffer, format="JPEG")
    photo = photos.reduce(SimpleUploadedFile("photo.jpg", buffer.getvalue()))
    added = fieldwork.add_photos(theirs, [photo], actor=technicien_b, token=uuid.uuid4()).added
    return {
        "hours_remove": TimeEntry.objects.get(intervention=theirs).pk,
        "material_remove": MaterialLine.objects.get(intervention=theirs).pk,
        "photo_remove": added[0].pk,
    }


def _url(name, intervention, *args):
    return reverse(f"field:{name}", args=[intervention.number, *args])


@pytest.mark.parametrize("name", GET_ROUTES)
def test_another_workers_intervention_is_not_found(login_client, technicien, theirs, name):
    assert login_client(technicien).get(_url(name, theirs)).status_code == 404


@pytest.mark.parametrize("name", POST_ROUTES)
def test_writing_on_another_workers_intervention_is_not_found(
    login_client, technicien, theirs, today, name
):
    data = {"token": str(uuid.uuid4()), "day": today.isoformat(), "duration": "1"}
    assert login_client(technicien).post(_url(name, theirs), data).status_code == 404
    theirs.refresh_from_db()
    assert theirs.status == "planifiee"
    assert not TimeEntry.objects.exists()


@pytest.mark.parametrize("name", REMOVALS)
def test_removing_what_someone_else_entered_is_not_found(
    login_client, technicien, mine, theirs, entered, name
):
    client = login_client(technicien)
    # Ni sur l'intervention de l'autre, ni en glissant son identifiant sous la sienne.
    assert client.post(_url(name, theirs, entered[name])).status_code == 404
    assert client.post(_url(name, mine, entered[name])).status_code == 404
    assert TimeEntry.objects.filter(removed_at__isnull=False).count() == 0
    assert MaterialLine.objects.filter(removed_at__isnull=False).count() == 0


@pytest.mark.parametrize("name", REMOVALS)
def test_a_colleague_on_the_same_intervention_cannot_remove_my_material_or_photos(
    login_client, bureau, technicien, theirs, entered, name
):
    """Sur la même intervention : seules les heures qui le concernent, jamais le reste."""
    factories.planned(
        bureau,
        [theirs.assignments.get().worker, technicien],
        theirs.appointment_start_date,
        intervention_=theirs,
    )
    response = login_client(technicien).post(_url(name, theirs, entered[name]))
    assert response.status_code == 404


def test_a_colleague_cannot_be_given_hours_on_an_intervention_he_is_not_on(
    login_client, technicien, technicien_b, mine, today
):
    data = {
        "token": str(uuid.uuid4()),
        "day": today.isoformat(),
        "duration": "1",
        "workers": [technicien_b.pk],
    }
    response = login_client(technicien).post(_url("hours", mine), data)
    assert response.status_code == 200
    assert not TimeEntry.objects.exists()


@pytest.mark.parametrize("status", ["a_planifier", "annulee"])
def test_interventions_outside_the_planning_are_not_found(login_client, technicien, mine, status):
    factories.force_status(
        mine,
        status,
        **(
            {"appointment_start_date": None, "appointment_end_date": None, "appointment_slot": ""}
            if status == "a_planifier"
            else {}
        ),
    )
    client = login_client(technicien)
    for name in GET_ROUTES:
        assert client.get(_url(name, mine)).status_code == 404, name


def test_office_accounts_without_field_work_are_refused(login_client, bureau, mine):
    client = login_client(bureau)
    assert client.get(reverse("field:planning")).status_code == 403
    assert client.get(reverse("field:week")).status_code == 403
    for name in GET_ROUTES:
        assert client.get(_url(name, mine)).status_code == 403, name
    for name in POST_ROUTES:
        assert client.post(_url(name, mine)).status_code == 403, name


def test_a_deactivated_technician_is_sent_back_to_login(login_client, technicien, mine):
    client = login_client(technicien)
    technicien.is_active = False
    technicien.save()
    response = client.get(_url("detail", mine))
    assert response.status_code == 302
    assert response.url.startswith("/connexion/")


@pytest.mark.parametrize(("name", "args"), OFFICE_ROUTES[1:])
def test_office_screens_stay_closed_to_technicians(login_client, technicien, name, args):
    assert login_client(technicien).get(reverse(name, args=args)).status_code == 403


def test_office_actions_on_attachments_stay_closed(login_client, technicien, mine, entered):
    client = login_client(technicien)
    photo = entered["photo_remove"]
    assert client.post(reverse("attachments:visibility", args=[photo])).status_code == 403
    assert client.get(reverse("attachments:remove", args=[photo])).status_code == 403
    assert client.get(reverse("interventions:plan", args=[mine.number])).status_code == 403
    assert client.get(reverse("interventions:detail", args=[mine.number])).status_code == 403


def test_photo_of_another_intervention_is_not_served(login_client, technicien, entered):
    response = login_client(technicien).get(
        reverse("attachments:serve", args=[entered["photo_remove"]])
    )
    assert response.status_code == 404


@pytest.mark.parametrize("name", GET_ROUTES)
@pytest.mark.parametrize("status", ["planifiee", "terminee", "facturee", "non_facturable"])
def test_no_billing_or_price_on_field_screens(login_client, technicien, mine, name, status):
    factories.force_status(mine, status)
    response = login_client(technicien).get(_url(name, mine), follow=True)
    pages.assert_absent(response.content.decode(), HIDDEN, (name, status))


def test_planning_pages_show_no_billing(login_client, technicien, mine):
    client = login_client(technicien)
    factories.force_status(mine, "facturee")
    for url in (reverse("field:planning"), reverse("field:week"), "/"):
        pages.assert_absent(client.get(url).content.decode(), HIDDEN, url)


@pytest.fixture
def monday(monkeypatch):
    """Lundi 21 décembre 2026, 10 h à Genève : dates et heures fixes, objets créés compris."""
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 21, 9, 0, tzinfo=UTC))
    return date(2026, 12, 21)


def test_a_part_day_step_shows_no_price_billing_nor_agency_to_the_field(
    monday, login_client, bureau, technicien
):
    """Spec 024 (FR-021) : une étape du matin sur l'accueil et la semaine du technicien, avec son
    moment, sans prix, sans facturation, sans le nom du client ou de sa régie."""
    day = monday
    site = make.worksite(bureau, name="Villa Matinale")
    worksite_services.add_step(
        site,
        actor=bureau,
        label="Dépose matinale",
        start_date=day,
        end_date=day,
        team=[technicien],
        slot="matin",
    )
    client = login_client(technicien)
    for url in (reverse("home"), reverse("field:week")):
        page = client.get(url).content.decode()
        assert "Dépose matinale" in page
        assert '<span class="dot"> </span><span class="ws-job-moment">Matin</span>' in page
        for hidden in (
            make.CLIENT,
            make.QUOTE_REFERENCE,
            "CHF",
            "facturer",
            *make.QUOTE_AMOUNT_TEXTS,
        ):
            assert hidden not in page, (url, hidden)
