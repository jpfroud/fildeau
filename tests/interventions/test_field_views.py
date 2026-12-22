"""Écrans de l'intervenant en L2 : sa semaine et ses interventions, en lecture (T118).

FR-004, FR-005, CA-4, SC-004, D-031 : seulement les interventions qui lui sont affectées, à
partir de « Planifiée » ; jamais le demandeur, la facturation, la référence du bon ni un
statut de facturation. Tout est vérifié côté serveur.
"""

from datetime import date, time

import pytest
from django.urls import reverse

from apps.interventions import attachments, services
from apps.interventions.planning import Appointment
from tests import factories, files, pages

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
# Ce que l'intervenant ne voit jamais (FR-004, D-031).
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
    "Nouvelle demande",
    "Nouvelle intervention",
    "Répertoire",
)


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def assigned(bureau, technicien, technicien_b):
    """Intervention urgente du lundi, à deux, avec facture à un tiers et référence du bon."""
    request_ = factories.intervention(
        bureau,
        priority="urgent",
        description="Fuite au plafond de la cuisine.",
        onsite_contact=factories.person(name="Camille Contact", phone="000 222 22 22"),
        onsite_contact_role="concierge",
        invoice_recipient=factories.requester(name="Régie Facture SA"),
        work_order_ref="BT-4521",
    )
    return factories.planned(
        bureau, [technicien, technicien_b], MONDAY, "journee", intervention_=request_
    )


def _detail(intervention):
    return reverse("field:detail", args=[intervention.number])


def _assert_nothing_hidden(page):
    pages.assert_absent(page, HIDDEN)


def test_detail_shows_what_the_worker_needs(field, assigned):
    response = field.get(_detail(assigned))
    assert response.status_code == 200
    page = response.content.decode()
    # La nature en titre, lue avec le numéro (s1-08, D-148) ; « À réaliser » pour « Planifiée ».
    assert f'<span class="visually-hidden">Dépannage, intervention {assigned.number}</span>' in page
    assert 'class="badge urgent"' in page
    assert "À réaliser" in page
    assert "lundi 14.12.2026, toute la journée" in page
    assert "Rue des Essais" in page
    assert "Camille Contact" in page
    assert "000 222 22 22" in page
    assert "Fuite au plafond de la cuisine." in page
    # L'autre intervenant est nommé ; l'intervenant connecté, seulement dans l'en-tête.
    assert "Avec Lou Lavabo" in page
    assert "(vous)" not in page
    _assert_nothing_hidden(page)


def test_detail_lists_only_the_visible_attachments(field, bureau, assigned):
    hidden = attachments.add_attachment(assigned, files.pdf("bon.pdf"), kind="bon", actor=bureau)
    shown = attachments.add_attachment(
        assigned, files.image("plan.png"), kind="document", actor=bureau, shown=True
    )
    removed = attachments.add_attachment(
        assigned, files.image("ancien.png"), kind="document", actor=bureau
    )
    attachments.remove_attachment(removed, actor=bureau)
    page = field.get(_detail(assigned)).content.decode()
    assert reverse("attachments:serve", args=[shown.pk]) in page
    assert "plan.png" in page
    for other in (hidden, removed):
        assert other.original_name not in page
        assert reverse("attachments:serve", args=[other.pk]) not in page
    # Aucun bouton du bureau.
    assert reverse("attachments:visibility", args=[shown.pk]) not in page
    assert reverse("attachments:remove", args=[shown.pk]) not in page


@pytest.mark.parametrize(
    "status", ["en_cours", "a_poursuivre", "terminee", "facturee", "non_facturable"]
)
def test_later_statuses_stay_visible_without_billing(field, assigned, status):
    factories.force_status(assigned, status)
    response = field.get(_detail(assigned))
    assert response.status_code == 200
    page = response.content.decode()
    _assert_nothing_hidden(page)
    if status in {"facturee", "non_facturable"}:
        assert "Terminée" in page


def test_other_interventions_are_not_found(field, bureau, technicien, technicien_b):
    someone_else = factories.planned(bureau, [technicien_b], MONDAY)
    without_date = factories.intervention(bureau)
    services.plan_intervention(
        without_date, appointment=Appointment(), workers=[technicien], version=1, actor=bureau
    )
    cancelled = factories.planned(bureau, [technicien], MONDAY)
    factories.force_status(cancelled, "annulee")
    for intervention in (someone_else, without_date, cancelled):
        assert field.get(_detail(intervention)).status_code == 404, intervention.status
    assert field.get(reverse("field:detail", args=["2099-9999"])).status_code == 404


def test_removed_worker_loses_access(field, bureau, technicien_b, assigned):
    assert field.get(_detail(assigned)).status_code == 200
    services.plan_intervention(
        assigned,
        appointment=Appointment.of(assigned),
        workers=[technicien_b],
        version=assigned.version,
        actor=bureau,
    )
    assert field.get(_detail(assigned)).status_code == 404


def test_my_planning_shows_my_week_only(field, bureau, technicien, technicien_b, assigned):
    later = factories.planned(
        bureau,
        [technicien],
        date(2026, 12, 17),
        "heure",
        start_time=time(14),
        end_time=time(15, 30),
    )
    someone_else = factories.planned(bureau, [technicien_b], MONDAY)
    next_week = factories.planned(bureau, [technicien], date(2026, 12, 21))
    page = field.get(reverse("field:week"), {"semaine": "2026-12-16"}).content.decode()
    assert "14 au 20 décembre 2026</h2>" in page  # comme « Mes heures » (T-A7, D-401)
    assert _detail(assigned) in page
    assert _detail(later) in page
    assert "14:00 – 15:30" in page  # espaces autour du tiret (T-E13, D-359)
    assert someone_else.number not in page
    assert next_week.number not in page
    assert "?semaine=2026-12-07" in page
    assert "?semaine=2026-12-21" in page
    _assert_nothing_hidden(page)


def test_empty_week_says_so_day_by_day(field):
    """Chaque jour ouvré dit « Rien de prévu » (T-A20, D-401)."""
    page = field.get(reverse("field:week"), {"semaine": "2026-12-14"}).content.decode()
    assert page.count('<p class="day-note">Rien de prévu</p>') == 5


def test_field_navigation_leads_to_my_planning(field):
    page = field.get("/").content.decode()
    assert f'href="{reverse("field:planning")}"' in page
    for name in ("planning:week", "planning:month", "planning:day", "planning:absences"):
        assert f'href="{reverse(name)}' not in page, name


def test_office_accounts_without_field_work_are_refused(login_client, bureau, assigned):
    client = login_client(bureau)
    assert client.get(reverse("field:planning")).status_code == 403
    assert client.get(_detail(assigned)).status_code == 403


def test_direction_on_the_field_sees_only_their_own(login_client, make_user, bureau, assigned):
    boss = make_user(
        "direction.terrain",
        role="direction",
        is_field_worker=True,
        first_name="Dom",
        last_name="Dépanne",
    )
    own = factories.planned(bureau, [boss], MONDAY)
    client = login_client(boss)
    assert client.get(_detail(own)).status_code == 200
    assert client.get(_detail(assigned)).status_code == 404
    page = client.get(reverse("field:week"), {"semaine": "2026-12-14"}).content.decode()
    assert own.number in page
    assert assigned.number not in page
