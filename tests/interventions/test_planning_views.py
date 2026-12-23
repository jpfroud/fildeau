"""Écrans du bureau : « Planifier », « À planifier », planning de la semaine, accueil (T117).

US3-1 à US3-7, FR-030, FR-032, FR-033, FR-047, D-032, D-034.
"""

import re
from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import planning, services
from apps.interventions.forms_planning import PlanForm
from apps.interventions.models import Intervention, Status
from apps.interventions.planning import Appointment
from tests import factories, pages

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _plan_url(intervention):
    return reverse("interventions:plan", args=[intervention.number])


def _post(client, intervention, **data):
    intervention.refresh_from_db()
    payload = {
        "start_date": "2026-12-14",
        "end_date": "",
        "slot": "matin",
        "start_time": "",
        "end_time": "",
        "workers": [],
        "version": intervention.version,
    }
    payload.update(data)
    return client.post(_plan_url(intervention), payload)


def _aged(intervention, days):
    Intervention.objects.filter(pk=intervention.pk).update(
        created_at=timezone.now() - timedelta(days=days)
    )
    return intervention


def _order(page, interventions):
    return sorted(interventions, key=lambda item: page.index(item.number))


# --- « Planifier » --------------------------------------------------------------------------


def test_plan_form_offers_active_field_workers_only(
    office, bureau, technicien, technicien_b, make_user
):
    make_user("bureau.seul", role="bureau", first_name="Béa", last_name="Bureau")
    make_user(
        "ancien.tech", role="technicien", is_active=False, first_name="Ali", last_name="Ancien"
    )
    request_ = factories.intervention(bureau, description="Chasse qui coule sans arrêt.")
    page = office.get(_plan_url(request_)).content.decode()
    assert "Tom Terrain" in page
    # La description sur trois lignes au plus, le bouton dit ce qu'il fixe (liste t1 n° 17, 19).
    assert '<p class="clamp-3">Chasse qui coule sans arrêt.</p>' in page
    assert ">Enregistrer le rendez-vous</button>" in page
    assert "Lou Lavabo" in page
    assert "Béa Bureau" not in page
    assert "Ali Ancien" not in page
    assert 'name="version"' in page
    assert "Chasse qui coule sans arrêt." in page
    # R-21 : la rue une seule fois, dans l'en-tête ; le lieu dans l'immeuble dessous ; une aide
    # qui dit quoi faire.
    building = request_.location.building
    assert page.count(building.street_line) == 1 and str(building) not in page
    assert f'<p class="hint">{request_.location.place}</p>' in page
    assert "Laissez vide si rien n'est fixé." in page


def test_planning_on_two_workers_from_the_form(office, bureau, technicien, technicien_b):
    request_ = factories.intervention(bureau)
    response = _post(office, request_, workers=[technicien.pk, technicien_b.pk])
    detail = reverse("interventions:detail", args=[request_.number])
    assert response.status_code == 302
    assert response.url == detail
    request_.refresh_from_db()
    assert request_.status == Status.PLANIFIEE
    # Un seul jour quand le dernier jour est laissé vide.
    assert request_.appointment_end_date == MONDAY
    page = office.get(detail).content.decode()
    assert f"Intervention {request_.number} planifiée" in page
    assert "Lundi 14.12.2026, le matin" in page  # en début de ligne (D-393)
    assert "Tom Terrain" in page
    assert "Lou Lavabo" in page


def test_hours_slot_from_the_form(office, bureau, technicien):
    request_ = factories.intervention(bureau)
    _post(
        office,
        request_,
        slot="heure",
        start_time="07:30",
        end_time="09:00",
        end_date="2026-12-15",
        workers=[technicien.pk],
    )
    request_.refresh_from_db()
    assert Appointment.of(request_).label() == (
        "du lundi 14.12.2026 au mardi 15.12.2026, de 07:30 à 09:00 chaque jour"
    )


@pytest.mark.parametrize(
    ("data", "error"),
    [
        ({"slot": ""}, "Choisissez un moment."),
        ({"slot": "heure"}, "Indiquez l&#x27;heure de début et l&#x27;heure de fin."),
        (
            {"slot": "heure", "start_time": "10:00", "end_time": "09:00"},
            "L&#x27;heure de fin doit suivre l&#x27;heure de début.",
        ),
        ({"end_date": "2026-12-13"}, "Le dernier jour ne peut pas précéder le premier."),
        ({"end_date": "2027-01-30"}, "31 jours au plus"),
        ({"start_date": "", "end_date": "2026-12-15"}, "Indiquez le premier jour"),
        (
            {"start_date": "", "slot": "heure", "start_time": "08:00", "end_time": "09:00"},
            "Indiquez le premier jour",
        ),
        ({"start_date": "pas-une-date"}, "Saisissez une date valide."),
    ],
)
def test_invalid_appointment_is_explained_in_french(office, bureau, technicien, data, error):
    request_ = factories.intervention(bureau)
    response = _post(office, request_, workers=[technicien.pk], **data)
    assert response.status_code == 200
    assert error in response.content.decode()
    request_.refresh_from_db()
    assert request_.status == Status.A_PLANIFIER
    assert not request_.assignments.exists()


def test_hours_hidden_by_the_moment_are_dropped_not_refused(office, bureau, technicien):
    """Recette R25-6 (D-627) : « Matin » choisi après des heures, l'écran les a vidées ; une page
    sans script les envoie encore : le serveur les ignore au lieu de refuser des heures cachées."""
    request_ = factories.intervention(bureau)
    response = _post(
        office,
        request_,
        workers=[technicien.pk],
        slot="matin",
        start_time="08:00",
        end_time="09:00",
    )
    assert response.status_code == 302
    request_.refresh_from_db()
    assert request_.status == Status.PLANIFIEE
    assert request_.appointment_slot == "matin"
    assert (request_.start_time, request_.end_time) == (None, None)


def test_a_one_day_appointment_leaves_the_last_day_empty(bureau, technicien):
    """QA de L6, ISSUE-001 : le « Dernier jour » n'est prérempli que s'il diffère du premier."""
    one_day = factories.planned(bureau, [technicien], MONDAY)
    assert PlanForm(intervention=one_day).initial["end_date"] is None
    assert PlanForm(intervention=one_day).initial["start_date"] == MONDAY
    friday = MONDAY + timedelta(days=4)
    several = factories.planned(bureau, [technicien], MONDAY, end=friday)
    assert PlanForm(intervention=several).initial["end_date"] == friday


def test_rescheduling_a_one_day_appointment_to_a_later_day(office, bureau, technicien):
    """« À poursuivre » : seul le premier jour change, comme le bureau remplit l'écran affiché
    (QA de L6, ISSUE-001 : le dernier jour gardait l'ancienne date, l'envoi était refusé).
    Depuis la recette R12-2, les deux jours sont vides et l'ancien rendez-vous est écrit
    au-dessus ; le nouveau jour est à venir (un jour passé est refusé)."""
    intervention = factories.planned(bureau, [technicien], MONDAY)
    factories.force_status(intervention, Status.A_POURSUIVRE)
    page = office.get(_plan_url(intervention)).content.decode()
    assert "Reprogrammer l'intervention" in page  # texte du gabarit, non échappé
    assert "Était prévu lundi 14.12, " in page
    assert 'name="start_date" value=' not in page
    assert 'name="end_date" value=' not in page
    later = planning.today() + timedelta(days=7)
    response = _post(office, intervention, start_date=later.isoformat(), workers=[technicien.pk])
    assert response.status_code == 302
    intervention.refresh_from_db()
    assert intervention.status == Status.PLANIFIEE
    assert (intervention.appointment_start_date, intervention.appointment_end_date) == (
        later,
        later,
    )


def test_clearing_the_date_removes_the_appointment(office, bureau, technicien):
    request_ = factories.planned(bureau, [technicien], MONDAY)
    response = _post(office, request_, start_date="", workers=[technicien.pk])
    assert response.status_code == 302
    request_.refresh_from_db()
    assert request_.status == Status.A_PLANIFIER
    assert Appointment.of(request_) == Appointment()
    page = office.get(response.url).content.decode()
    assert "reste à planifier" in page


def test_partial_planning_says_what_is_missing(office, bureau):
    request_ = factories.intervention(bureau)
    response = _post(office, request_)
    page = office.get(response.url).content.decode()
    assert f"Intervention {request_.number} enregistrée : elle reste à planifier" in page
    assert "il manque un intervenant" in page


def test_simultaneous_change_is_shown_and_nothing_is_overwritten(
    office, bureau, direction, technicien, technicien_b
):
    request_ = factories.intervention(bureau)
    seen = request_.version
    factories.planned(direction, [technicien], MONDAY, intervention_=request_)
    response = _post(office, request_, version=seen, slot="journee", workers=[technicien_b.pk])
    assert response.status_code == 200
    assert "modifiée par quelqu&#x27;un d&#x27;autre" in response.content.decode()
    request_.refresh_from_db()
    assert request_.appointment_slot == "matin"
    assert set(request_.assignments.values_list("worker", flat=True)) == {technicien.pk}


def test_saving_the_same_planning_changes_nothing(office, bureau, technicien):
    request_ = factories.planned(bureau, [technicien], MONDAY)
    response = _post(office, request_, workers=[technicien.pk])
    assert "Aucune modification." in office.get(response.url).content.decode()
    request_.refresh_from_db()
    assert request_.version == 2


def test_deactivated_worker_stays_offered_while_assigned(office, bureau, technicien):
    request_ = factories.planned(bureau, [technicien], MONDAY)
    technicien.is_active = False
    technicien.save()
    page = office.get(_plan_url(request_)).content.decode()
    assert "Tom Terrain (compte désactivé)" in page
    assert (
        "compte désactivé"
        in office.get(reverse("interventions:detail", args=[request_.number])).content.decode()
    )


def test_worker_no_longer_on_the_field_is_named_as_such(office, bureau, technicien):
    """Compte actif sans « intervient sur le terrain » : il ne voit plus l'intervention (D-033)."""
    request_ = factories.planned(bureau, [technicien], MONDAY)
    technicien.is_field_worker = False
    technicien.save()
    pages = {
        "planifier": office.get(_plan_url(request_)),
        "fiche": office.get(reverse("interventions:detail", args=[request_.number])),
        "planning": office.get(reverse("planning:week"), {"semaine": "2026-12-14"}),
    }
    for screen, response in pages.items():
        page = response.content.decode()
        assert "Tom Terrain" in page, screen
        assert "(n&#x27;intervient plus sur le terrain)" in page, screen
        assert "compte désactivé" not in page, screen


def test_status_changed_meanwhile_is_explained(office, bureau, monkeypatch):
    """Statut changé entre l'ouverture et l'enregistrement (FR-047) : rien n'est écrit."""
    request_ = factories.intervention(bureau)

    def started_meanwhile(intervention, **kwargs):
        raise services.NotPlannableError(services.not_plannable_message(intervention))

    monkeypatch.setattr(services, "plan_intervention", started_meanwhile)
    response = _post(office, request_)
    assert response.status_code == 302
    assert "ne se planifie plus" in office.get(response.url).content.decode()


def test_overlap_is_a_warning_after_saving(office, bureau, technicien):
    first = factories.planned(bureau, [technicien], MONDAY, "matin")
    request_ = factories.intervention(bureau)
    response = _post(office, request_, slot="journee", workers=[technicien.pk])
    assert response.status_code == 302
    page = office.get(response.url).content.decode()
    assert f"Attention : Tom Terrain a déjà l&#x27;intervention {first.number}" in page
    assert 'class="message warning"' in page
    request_.refresh_from_db()
    assert request_.status == Status.PLANIFIEE


@pytest.mark.parametrize("method", ["get", "post"])
def test_intervention_that_can_no_longer_be_planned_is_explained(
    office, bureau, technicien, method
):
    request_ = factories.planned(bureau, [technicien], MONDAY)
    Intervention.objects.filter(pk=request_.pk).update(status="terminee")
    if method == "get":
        response = office.get(_plan_url(request_))
    else:
        response = _post(office, request_, start_date="")
    assert response.status_code == 302
    assert response.url == reverse("interventions:detail", args=[request_.number])
    assert "ne se planifie plus" in office.get(response.url).content.decode()
    request_.refresh_from_db()
    assert request_.status == "terminee"
    assert Appointment.of(request_).start_date == MONDAY


def test_detail_shows_the_appointment_workers_and_plan_button(office, bureau, technicien):
    planned = factories.planned(bureau, [technicien], MONDAY)
    unplanned = factories.intervention(bureau)
    page = office.get(reverse("interventions:detail", args=[planned.number])).content.decode()
    assert "Lundi 14.12.2026, le matin" in page  # en début de ligne (D-393)
    assert "Tom Terrain" in page
    assert _plan_url(planned) in page
    page = office.get(reverse("interventions:detail", args=[unplanned.number])).content.decode()
    assert "Pas encore fixé" in page
    assert _plan_url(unplanned) in page


# --- « À planifier » ------------------------------------------------------------------------


def test_to_plan_lists_urgent_first_then_the_oldest(office, bureau, technicien):
    old = _aged(factories.intervention(bureau, description="Ancienne"), 10)
    recent = _aged(factories.intervention(bureau, description="Récente"), 1)
    urgent = _aged(factories.intervention(bureau, priority="urgent", description="Urgente"), 2)
    planned = factories.planned(bureau, [technicien], MONDAY)
    page = office.get(reverse("interventions:list")).content.decode()
    assert _order(page, [old, recent, urgent]) == [urgent, old, recent]
    assert planned.number not in page
    assert page.count('class="badge urgent"') == 2  # la carte et la rangée du bureau (R-131)
    assert _plan_url(old) in page


def test_to_plan_shows_partial_planning(office, bureau, technicien):
    date_only = factories.intervention(bureau)
    services.plan_intervention(
        date_only,
        appointment=Appointment(MONDAY, MONDAY, "matin"),
        workers=[],
        version=1,
        actor=bureau,
    )
    worker_only = factories.intervention(bureau)
    services.plan_intervention(
        worker_only, appointment=Appointment(), workers=[technicien], version=1, actor=bureau
    )
    untouched = factories.intervention(bureau)
    page = office.get(reverse("interventions:list")).content.decode()
    # Sous le numéro, au bureau, seulement quand il y a déjà quelque chose (N-G14).
    assert page.count('<span class="hint">Date fixée, sans intervenant</span>') == 1
    assert page.count('<span class="hint">Intervenant choisi, sans date</span>') == 1
    row = page[page.index(f">{untouched.number}</a>") :]
    row = row[: row.index("</tr>")]
    assert "Date fixée" not in row and "Intervenant choisi" not in row
    # La carte du téléphone donne le rendez-vous déjà fixé.
    assert "<span>14.12.2026, " in page


def test_to_plan_is_paginated_by_fifty(office, bureau):
    location = factories.location()
    requester = factories.requester()
    for _ in range(51):
        factories.intervention(bureau, requester_=requester, location_=location)
    first = office.get(reverse("interventions:list")).content.decode()
    second = office.get(reverse("interventions:list"), {"page": 2}).content.decode()
    assert first.count('class="number"') == 50
    assert second.count('class="number"') == 1


def test_to_plan_empty_says_where_they_come_from(office):
    """Liste vide (B-F13, D-535) : la carte avec l'icône de sa rubrique (point 11 de f4), la
    phrase et l'autre source des interventions ; « Nouvelle intervention » n'est qu'une fois,
    dans la barre."""
    page = office.get(reverse("interventions:list")).content.decode()
    assert (
        '<div class="card empty-state"><span class="row-icon i-clipboard" aria-hidden="true">'
        "</span><p>Aucune intervention à planifier. Chaque nouvelle intervention arrive ici,"
    ) in page
    inbox = reverse("intake:inbox")
    assert f'<a class="button secondary" href="{inbox}">Voir les bons reçus</a></div>' in page
    assert page.count(">Nouvelle intervention</a>") == 1


# --- Planning de la semaine -----------------------------------------------------------------


def test_week_planning_page(office, bureau, technicien, technicien_b):
    shared = factories.planned(bureau, [technicien, technicien_b], MONDAY, "matin")
    page = office.get(reverse("planning:week"), {"semaine": "2026-12-16"}).content.decode()
    assert "Semaine du 14.12.2026 au 20.12.2026" in page
    # Une barre par intervenant dans la grille ; au téléphone, une seule ligne au lundi (R-135).
    grid, days = page.split('<div class="plan-days">')
    assert grid.count(f">{shared.number}<") == 2
    assert days.count(f">{shared.number}<") == 1
    assert "Tom Terrain" in page
    assert "Lou Lavabo" in page
    assert "?semaine=2026-12-07" in page
    assert "?semaine=2026-12-21" in page


def test_week_planning_marks_a_deactivated_worker(office, bureau, technicien):
    factories.planned(bureau, [technicien], MONDAY)
    technicien.is_active = False
    technicien.save()
    page = office.get(reverse("planning:week"), {"semaine": "2026-12-14"}).content.decode()
    assert "Tom Terrain" in page
    assert "compte désactivé" in page


def test_week_planning_without_field_workers_explains_why(office):
    page = office.get(reverse("planning:week")).content.decode()
    assert "Aucun intervenant" in page
    assert "intervient sur le terrain" in page


# --- Accueil du bureau ----------------------------------------------------------------------


def test_office_home_shows_the_summary_before_the_week(office, bureau, technicien):
    factories.intervention(bureau)
    today_planned = factories.planned(bureau, [technicien], planning.today())
    page = office.get("/").content.decode()
    assert page.index('class="summary"') < page.index('class="planning planning--compact"')
    assert today_planned.number in page
    # Tableau de bord (M4, D-131 ; s1-13, D-220) : quatre tuiles ; les urgentes ont leur carte.
    for label in ("Interventions du jour", "Chantiers en cours", "À planifier", "À facturer"):
        assert label in page, label
    assert "Interventions urgentes&nbsp;(0)</span></h2>" in page
    assert f'href="{reverse("interventions:list")}"' in page
    assert f'href="{reverse("billing:to_invoice")}"' in page


def test_summary_counts_are_on_the_home_page(office, bureau):
    factories.intervention(bureau)
    factories.intervention(bureau)
    page = office.get("/").content.decode()
    assert re.search(r'<span class="count">2</span>\s*<span class="label">À planifier', page)


def test_office_navigation_links(office):
    """« Planning » ouvre le mois et la tuile « Aujourd'hui » le jour (002, FR-005, R9)."""
    page = office.get("/").content.decode()
    assert f'href="{reverse("interventions:list")}"' in page
    assert f'href="{reverse("planning:month")}"' in page
    assert f'href="{reverse("planning:day")}"' in page


def test_field_worker_home_is_their_planning(login_client, bureau, technicien):
    planned = factories.planned(bureau, [technicien], planning.today())
    page = login_client(technicien).get("/").content.decode()
    assert "Bonjour Tom" in page
    assert "Mes interventions du jour" in page
    assert planned.number in page
    pages.assert_absent(page, "À facturer")
    assert 'class="summary"' not in page


def test_basic_home_for_an_account_without_field_work(login_client, make_user):
    user = make_user("tech.bureau", role="technicien", is_field_worker=False, first_name="Sam")
    page = login_client(user).get("/").content.decode()
    assert "Bonjour Sam" in page
    assert "Mon planning" not in page
    assert "Mes interventions du jour" not in page
    assert 'class="summary"' not in page


def test_the_to_plan_button_carries_its_count(office, bureau):
    """Lot F8 (D-282, FR-024) : le nombre sur le bouton « À planifier » du planning."""
    url = reverse("planning:week")
    assert "nav-badge--neutral" not in office.get(url).content.decode()
    for _ in range(3):
        factories.intervention(bureau)
    page = office.get(url).content.decode()
    assert (
        'À planifier<span class="visually-hidden"> (3)</span>'
        '<span class="nav-badge nav-badge--neutral" aria-hidden="true">3</span></a>'
    ) in page
