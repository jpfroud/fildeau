"""Fiche d'une intervention au bureau (décision 29, G7, G15 ; relecture de l'iPhone, R-133).

Le travail en titre et le numéro en petit ; les faits d'abord (rendez-vous, intervenants, lieu,
contact), puis les boutons, puis « Urgence » ; « Changer le rendez-vous » quand il y en a un ;
« Annuler l'intervention » avant la fin, « Facturer » une fois terminée ; une carte vide tient en
une ligne avec « Ajouter » ; « Envoyer en urgence » rouge seulement pour une urgence ; « Retour
sans enregistrer » pour quitter une page sans rien changer.
"""

from datetime import date

import pytest
from django.urls import reverse

from apps.interventions.models import MaterialLine, Priority, Status, TimeEntry
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _sheet(client, intervention) -> str:
    return client.get(reverse("interventions:detail", args=[intervention.number])).content.decode()


def _buttons(page: str) -> str:
    return page.split('<div class="actions sheet-actions">')[1].split("</div>")[0]


def test_the_work_is_the_title_and_the_number_is_small(office, bureau):
    """Le travail en titre, avec ses pastilles sur la même ligne (D-408), le numéro lu après."""
    job = factories.intervention(bureau, subject="Robinet qui fuit")
    page = _sheet(office, job)
    assert (
        '<h1 class="i-wrench sheet-title"><span class="title-line"><span>Robinet qui fuit</span>'
        f'</span><span class="visually-hidden">, intervention {job.number}</span></h1>'
    ) in page
    assert f'<span class="head-number" aria-hidden="true">{job.number}</span>' in page
    assert "detail-title" not in page


def test_appointment_place_and_contact_come_before_the_buttons_and_the_urgency(
    office, bureau, technicien
):
    """Au téléphone, la page se lit dans l'ordre du HTML : les faits, les boutons, « Urgence »."""
    job = factories.planned(bureau, [technicien], MONDAY)
    page = _sheet(office, job)
    order = [
        page.index("<dt>Rendez-vous</dt>"),
        page.index("<dt>Intervenants</dt>"),
        page.index("<dt>Lieu</dt>"),
        page.index("<dt>Contact sur place</dt>"),
        page.index("<dt>Description</dt>"),
        page.index('<div class="actions sheet-actions">'),
        page.index('id="urgence-bureau"'),
        page.index('id="heures"'),
    ]
    assert order == sorted(order)


@pytest.mark.parametrize(
    ("status", "plan", "state", "cancel"),
    [
        (Status.A_PLANIFIER, "Planifier", None, True),
        (Status.PLANIFIEE, "Changer le rendez-vous", "Marquer «&nbsp;Terminée&nbsp;»", True),
        (Status.EN_COURS, "Changer le rendez-vous", "Marquer «&nbsp;Terminée&nbsp;»", True),
        (Status.A_POURSUIVRE, "Reprogrammer", "Marquer «&nbsp;Terminée&nbsp;»", True),
        (Status.TERMINEE, None, "Facturer", False),
        (Status.FACTUREE, None, "État et facturation", False),
        (Status.NON_FACTURABLE, None, "État et facturation", False),
        (Status.ANNULEE, None, "État et facturation", False),
    ],
)
def test_each_button_says_what_it_opens(office, bureau, technicien, status, plan, state, cancel):
    """Décision 29 (G15) : chaque bouton dit ce qu'il ouvre. « Marquer « Terminée » » tant que
    le travail a commencé ou est prévu, « Annuler l'intervention » plus discret tant qu'elle
    n'est pas finie (seule action de l'état pour « À planifier »), « Facturer » une fois
    terminée, « État et facturation » ensuite."""
    job = (
        factories.intervention(bureau)
        if status == Status.A_PLANIFIER
        else factories.planned(bureau, [technicien], MONDAY)
    )
    factories.force_status(job, status)
    buttons = _buttons(_sheet(office, job))
    status_url = reverse("interventions:status", args=[job.number])
    if plan:
        plan_url = reverse("interventions:plan", args=[job.number])
        assert f'<a class="button sheet-plan" href="{plan_url}">{plan}</a>' in buttons
    else:
        assert "sheet-plan" not in buttons
    anchor = {"Facturer": "#action-invoice", "Marquer «&nbsp;Terminée&nbsp;»": "#action-complete"}
    states = {"Facturer", "Marquer «&nbsp;Terminée&nbsp;»", "État et facturation"}
    if state:
        style = "button" if state == "Facturer" else "button secondary"
        link = f'<a class="{style}" href="{status_url}{anchor.get(state, "")}">{state}</a>'
        assert link in buttons
    for other in states - {state}:
        assert f">{other}</a>" not in buttons
    discreet = f'<a class="sheet-cancel" href="{status_url}#action-cancel">'
    assert (f"{discreet}Annuler l'intervention</a>" in buttons) is cancel
    assert buttons.count("Annuler l'intervention") == (1 if cancel else 0)


def test_status_page_has_the_anchors_the_sheet_opens(office, bureau, technicien):
    job = factories.planned(bureau, [technicien], MONDAY)
    page = office.get(reverse("interventions:status", args=[job.number])).content.decode()
    assert 'id="action-cancel"' in page
    assert 'id="action-complete"' in page
    factories.force_status(job, Status.TERMINEE)
    page = office.get(reverse("interventions:status", args=[job.number])).content.decode()
    assert 'id="action-invoice"' in page


def test_an_empty_card_holds_one_line_with_add(office, bureau):
    job = factories.intervention(bureau)
    page = _sheet(office, job)
    for title_id, title, missing, url, what in (
        ("heures", "Heures", "Aucune heure", "interventions:hours", "des heures"),
        ("materiel", "Matériel", "Aucun matériel", "interventions:material", "du matériel"),
        ("compte-rendu", "Compte rendu", "Aucun compte rendu", "interventions:report", ""),
    ):
        link = reverse(url, args=[job.number]) + ("" if title_id == "compte-rendu" else "#ajouter")
        assert (
            f'<section class="sheet-empty" aria-labelledby="{title_id}">\n'
            f'        <h2 id="{title_id}" class="visually-hidden">{title}</h2>\n'
            f"        <p>{missing}</p>\n"
            f'        <a class="button secondary" href="{link}">Ajouter'
            f'<span class="visually-hidden"> {what or "un compte rendu"}</span></a>'
        ) in page, title_id
    assert "Corriger le matériel" not in page and "Corriger le compte rendu" not in page


def test_a_card_with_something_keeps_its_correct_link(office, bureau, technicien):
    job = factories.planned(bureau, [technicien], MONDAY)
    TimeEntry.objects.create(
        intervention=job, worker=technicien, entered_by=technicien, day=MONDAY, duration_minutes=60
    )
    MaterialLine.objects.create(
        intervention=job, added_by=technicien, label="Joint fictif", quantity=1, unit="pièce"
    )
    job.report = "Joint changé."
    job.save(update_fields=["report"])
    page = _sheet(office, job)
    assert "sheet-empty" not in page
    for words in (
        "Corriger les heures et la durée comptée",
        "Corriger le matériel",
        "Corriger le compte rendu",
    ):
        assert words in page


def test_a_counted_duration_keeps_the_hours_card(office, bureau, technicien):
    job = factories.planned(bureau, [technicien], MONDAY)
    job.counted_minutes = 90
    job.save(update_fields=["counted_minutes"])
    page = _sheet(office, job)
    assert 'aria-labelledby="heures"' in page and "Corriger les heures et la durée comptée" in page
    assert 'class="sheet-empty" aria-labelledby="heures"' not in page


def test_send_urgently_is_red_only_for_an_urgent_intervention(office, bureau, technicien):
    """Discret sur une intervention normale ; bleu, le premier geste, sur une urgente à planifier
    (constat R16-3) ; rouge une fois l'urgente planifiée."""
    calm = factories.intervention(bureau)
    page = _sheet(office, calm)
    assert '<section class="card urg-box urg-box--calm" aria-labelledby="urgence-bureau">' in page
    assert ">Envoyer en urgence</a>" in page and "urg-send" not in page
    urgent = factories.intervention(bureau, priority=Priority.URGENT)
    planned = factories.planned(bureau, [technicien], MONDAY, "matin", priority=Priority.URGENT)
    for job, kind in ((urgent, "button"), (planned, "button urg-send")):
        page = _sheet(office, job)
        assert '<section class="card urg-box" aria-labelledby="urgence-bureau">' in page
        dispatch = reverse("notifications:dispatch", args=[job.number])
        assert f'<a class="{kind}" href="{dispatch}">Envoyer en urgence</a>' in page


def test_leaving_a_form_is_cancel_back_to_the_sheet(office, bureau):
    """D-409, D-046 (décision 29) : « Annuler » quitte « Modifier » sans rien changer et ramène
    à la fiche ; « Retour sans enregistrer » n'existe plus."""
    job = factories.intervention(bureau)
    page = office.get(reverse("interventions:update", args=[job.number])).content.decode()
    detail = reverse("interventions:detail", args=[job.number])
    assert f'<a class="button secondary" href="{detail}">Annuler</a>' in page
    assert "Retour sans enregistrer" not in page
