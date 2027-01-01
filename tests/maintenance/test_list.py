"""Liste « Entretiens » et bloc de la fiche d'un lieu (US6, FR-014, D-256, revue technique R14)."""

import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.core.audit import record
from apps.maintenance import services
from apps.maintenance.models import State
from tests import factories, pages

pytestmark = pytest.mark.django_db

D = datetime.date


def _row(page: str, rule) -> str:
    start = page.index(f'href="{reverse("maintenance:detail", args=[rule.pk])}"')
    return page[start : page.index("</a>", start)]


def _list(client, **params) -> str:
    return pages.as_read(client.get(reverse("maintenance:list"), params).content.decode())


def test_actives_by_default_sorted_by_next_due(login_client, bureau, today):
    later = factories.maintenance_rule(
        bureau, subject="Ramonage", every=1, unit="year", first_due=D(2027, 12, 1)
    )
    sooner = factories.maintenance_rule(bureau, subject="Détartrage", first_due=D(2027, 8, 31))
    paused = factories.maintenance_rule(bureau, subject="Vidange", state=State.SUSPENDED)
    office = login_client(bureau)
    page = _list(office)
    assert page.index(_row(page, sooner)) < page.index(_row(page, later))
    assert "Vidange" not in page
    assert "Actifs (2)" in page and "Suspendus (1)" in page
    assert "Arrêtés et terminés (0)" in page
    # V-B3 (D-432) : la date à faire, le jour où la demande arrive, le demandeur.
    row = _row(page, sooner)
    assert "Tous les 6 mois · à faire pour le 31.08.2027 · demande prévue le 01.08.2027" in row
    assert sooner.requester.name in row and sooner.location.place in row
    assert "Actif" in _row(page, sooner)
    suspended = _list(office, etat="suspendus")
    assert "Suspendu" in _row(suspended, paused) and "Ramonage" not in suspended
    # Filtre inconnu : les actifs.
    unknown = _list(office, etat="tous")
    assert 'aria-current="page">Actifs (2)</a>' in unknown and "Vidange" not in unknown


def test_late_finished_and_fresh_rows(login_client, bureau, today):
    # Jour de création (15.06) passé d'au moins un jour sans demande : en retard.
    late = factories.maintenance_rule(
        bureau, subject="En retard", first_due=D(2027, 7, 15), counts_from=D(2027, 6, 1)
    )
    # Dernière échéance servie : terminé.
    done = factories.maintenance_rule(
        bureau,
        subject="Fini",
        first_due=D(2027, 3, 31),
        ends_on=D(2027, 3, 31),
        counts_from=D(2027, 3, 1),
    )
    factories.occurrence(done, D(2027, 3, 31))
    # Jour de création aujourd'hui : le passage de 7 h n'a peut-être pas encore tourné.
    fresh = factories.maintenance_rule(
        bureau, subject="Du jour", first_due=D(2027, 7, 31), counts_from=D(2027, 7, 1)
    )
    # Même jour, mais le passage a noté un échec : en retard tout de suite (FR-018).
    failed = factories.maintenance_rule(
        bureau, subject="Échec", first_due=D(2027, 7, 31), counts_from=D(2027, 7, 1)
    )
    record(
        "maintenance.failed",
        object_type=services.OBJECT_TYPE,
        object_id=failed.pk,
        field="due_date",
        new_value="2027-07-31",
    )
    office = login_client(bureau)
    page = _list(office)
    assert "Demande en retard" in _row(page, late)
    assert "status--late" in _row(page, late)
    assert "Actif" in _row(page, fresh)
    assert "Demande en retard" in _row(page, failed)
    # Terminé (R08-11) : avec les arrêtés, et plus compté parmi les actifs.
    assert "Fini" not in page
    ended = _list(office, etat="arretes")
    assert "Terminé" in _row(ended, done) and "prochaine échéance" not in _row(ended, done)
    assert "Actifs (3)" in ended and "Arrêtés et terminés (1)" in ended and "Du jour" not in ended


def test_an_ended_contract_joins_the_stopped_ones_once_its_last_visit_is_served(
    login_client, bureau, today
):
    """R08-11 : une fin passée ne suffit pas ; tant que la dernière demande manque, l'entretien
    est en retard, donc encore actif. Arrêté : il reste où il était."""
    last = D(2027, 6, 30)
    rule = factories.maintenance_rule(
        bureau, subject="Contrat fini", first_due=last, ends_on=last, counts_from=D(2027, 6, 1)
    )
    factories.maintenance_rule(
        bureau, subject="Arrêté", state=State.STOPPED, ends_on=last, first_due=D(2027, 1, 5)
    )
    office = login_client(bureau)
    page = _list(office)
    assert "Demande en retard" in _row(page, rule)
    assert "Actifs (1)" in page and "Arrêtés et terminés (1)" in page
    factories.occurrence(rule, last)
    page = _list(office, etat="arretes")
    assert "Actifs (0)" in page and "Arrêtés et terminés (2)" in page
    # Par objet : aucun des deux n'a de prochaine échéance.
    assert page.index("Arrêté<") < page.index("Contrat fini")


def test_a_rule_saved_today_is_not_late_before_the_next_pass(
    login_client, bureau, today, monkeypatch
):
    """Enregistré aujourd'hui (01.07), échéance le 15.07 : son jour de création (15.06) est déjà
    passé, mais aucun passage n'a encore pu la servir ; le prochain la crée. Pas « en retard »
    ce jour-là ; le lendemain sans demande, si (le passage de 7 h aurait dû la créer)."""
    from django.utils import timezone

    saved = factories.maintenance_rule(
        bureau, subject="Enregistré", first_due=D(2027, 7, 15), counts_from=D(2027, 7, 1)
    )
    office = login_client(bureau)
    assert "Actif" in _row(_list(office), saved)
    monkeypatch.setattr(timezone, "localdate", lambda *args, **kwargs: D(2027, 7, 2))
    assert "Demande en retard" in _row(_list(office), saved)


def test_an_empty_list_says_so(login_client, bureau, today):
    """B-F13 : une carte, le calendrier des entretiens, une phrase, puis l'action suivante."""
    office = login_client(bureau)
    card = '<div class="card empty-state"><span class="row-icon i-calendar" aria-hidden="true">'
    empty = _list(office)
    assert card + "</span><p>Aucun entretien. Ajoutez-en un" in empty
    create = reverse("maintenance:create")
    assert f'<a class="button secondary" href="{create}">Nouvel entretien</a></div>' in empty
    actives = f'<a class="button secondary" href="{reverse("maintenance:list")}">'
    for key, said in (("suspendus", "suspendu"), ("arretes", "arrêté ni terminé")):
        html = _list(office, etat=key)
        assert f"{card}</span><p>Aucun entretien {said}.</p>{actives}" in html
        assert "Voir les entretiens actifs</a></div>" in html


def test_the_list_reads_a_fixed_number_of_times(login_client, bureau, today):
    office = login_client(bureau)
    factories.maintenance_rule(bureau)

    def count():
        with CaptureQueriesContext(connection) as queries:
            _list(office)
        return len(queries)

    few = count()
    for number in range(12):
        rule = factories.maintenance_rule(bureau, subject=f"Entretien {number}")
        factories.occurrence(rule, D(2027, 8, 31))
    assert count() == few


def test_the_location_page_lists_its_rules(login_client, bureau, rule, today):
    stopped = factories.maintenance_rule(
        bureau, rule.location, subject="Ancien contrôle", state=State.STOPPED
    )
    office = login_client(bureau)
    page = office.get(reverse("directory:location", args=[rule.location.pk])).content.decode()
    assert 'id="entretiens-lieu"' in page and rule.subject in page
    assert f"{reverse('maintenance:create')}?lieu={rule.location.pk}" in page
    assert stopped.subject not in page
    building = office.get(
        reverse("directory:building", args=[rule.location.building.pk])
    ).content.decode()
    assert 'id="entretiens-lieu"' not in building


def test_the_requests_section_has_the_maintenance_tab(login_client, bureau, today):
    page = _list(login_client(bureau))
    assert f'href="{reverse("maintenance:list")}" aria-current="page">Entretiens</a>' in page


def test_a_request_day_already_come_is_never_a_date_to_come(login_client, bureau, today):
    """Comme la fiche (ISSUE-001 de F14) : un entretien enregistré dix-neuf jours avant son
    échéance a sa demande au prochain passage du serveur, la liste ne montre pas une date passée."""
    rule = factories.maintenance_rule(bureau, first_due=D(2027, 7, 20), counts_from=today)
    row = _row(_list(login_client(bureau)), rule)
    assert "à faire pour le 20.07.2027 · demande au plus tard demain matin" in row
    assert "20.06.2027" not in row


def test_fifty_rows_a_page_in_order(login_client, bureau, today):
    """Cinquante par page, comme les autres listes ; l'ordre et l'état suivent (D-909)."""
    place, requester = factories.location(), factories.requester()
    rules = [
        factories.maintenance_rule(
            bureau,
            place,
            requester,
            subject=f"Contrôle {rank:02d}",
            first_due=D(2027, 9, 1) + datetime.timedelta(days=rank),
        )
        for rank in range(51)
    ]
    office = login_client(bureau)
    first, second = _list(office), _list(office, page="2")
    assert "Contrôle 00" in first and "Contrôle 49" in first and "Contrôle 50" not in first
    assert "Contrôle 50" in second and "Contrôle 49" not in second
    assert "Page 1 sur 2" in first and "Actifs (51)" in first and "Actifs (51)" in second
    type(rules[0]).objects.update(state=State.SUSPENDED)
    assert "?etat=suspendus&amp;page=2" in _list(office, etat="suspendus")
    assert "Contrôle 50" in _list(office, etat="suspendus", page="2")
    assert "Contrôle 50" in _list(office, etat="suspendus", page="99")  # la dernière
