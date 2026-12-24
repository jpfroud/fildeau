"""L'équipe d'une étape et ses jours (recette R28-2, R46-2, R39-2, R40-4 ; D-684) : jours tous
fermés, absences, accès d'un sous-traitant. Tout se dit, rien ne bloque, aucune alerte de plus."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse

from apps.interventions import absences, closures, schedules
from apps.worksites import services
from tests import factories, pages

from . import make

pytestmark = pytest.mark.django_db

CLOSED = "Tous ses jours sont fermés"


def _day(after: int):
    return make.workday(after)


def _closed(*days, name="Fermeture annuelle"):
    return closures.use(lambda start, end: closures.ClosedDays(dict.fromkeys(days, name)))


def _away(worker, start, end, actor, *, period="journee", reason="conge"):
    absences.add_absence(
        worker=worker, start_date=start, end_date=end, period=period, reason=reason, actor=actor
    )


def _data(start, end, *team, label="Pose des appareils", **extra):
    return {
        "label": label,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "slot": "journee",
        "team": [person.pk for person in team],
        **extra,
    }


def _read(response) -> str:
    """La page comme on la lit : apostrophes, séparateurs et espaces insécables en texte."""
    text = pages.as_read(response.content.decode()).replace("&#x27;", "'")
    return text.replace("&nbsp;", " ").replace("\u00a0", " ")


def _sheet(client, site) -> str:
    return _read(client.get(reverse("worksites:detail", args=[site.number])))


def _add(client, site, *args, **extra) -> str:
    """La page qui suit l'ajout d'une étape, avec ses messages."""
    address = reverse("worksites:step_add", args=[site.number])
    return _read(client.post(address, _data(*args, **extra), follow=True))


# Tous ses jours fermés (R28-2, complète D-629) --------------------------------------------------


def test_a_step_on_closed_days_only_is_told_on_the_sheet(office, field, bureau, technicien):
    site = make.worksite(bureau)
    monday = _day(14)
    make.step(site, bureau, start=monday, end=monday, team=[technicien])
    with _closed(monday):
        for client in (office, field):
            page = _sheet(client, site)
            assert "Tous ses jours sont fermés (Fermeture annuelle) : à déplacer." in page
    assert CLOSED not in _sheet(office, site)


def test_one_open_day_is_enough(office, bureau):
    site = make.worksite(bureau)
    first = _day(14)
    second = make.workday((first - make.today()).days + 1)
    make.step(site, bureau, start=first, end=second)
    with _closed(first):
        assert CLOSED not in _sheet(office, site)


def test_a_finished_step_or_a_cancelled_site_is_not_to_move(office, bureau, technicien):
    day = _day(0)
    site = make.worksite(bureau)
    done = make.step(site, bureau, start=day, end=day, team=[technicien])
    make.finish(done, technicien)
    cancelled = make.worksite(bureau, name="Atelier annulé")
    make.step(cancelled, bureau, start=day, end=day)
    services.cancel(cancelled, actor=bureau)
    with _closed(day):
        assert CLOSED not in _sheet(office, site)
        assert CLOSED not in _sheet(office, cancelled)


def test_saving_a_step_on_closed_days_says_it(office, bureau):
    site = make.worksite(bureau)
    day = _day(14)
    with _closed(day):
        page = _add(office, site, day, day)
    assert "Étape « Pose des appareils » ajoutée." in page
    assert (
        "Attention : tous les jours de l'étape « Pose des appareils » sont fermés "
        "(Fermeture annuelle) : déplacez-la."
    ) in page


# Les absences de l'équipe (R46-2) ----------------------------------------------------------------


def test_saving_a_step_tells_who_is_away(office, bureau, technicien, technicien_b):
    site = make.worksite(bureau)
    start, end = _day(14), _day(16)
    _away(technicien_b, start, end, bureau)
    page = _add(office, site, start, end, technicien, technicien_b)
    assert "Attention : absence de Lou Lavabo pendant l'étape « Pose des appareils »" in page
    assert "(journée)." in page and "(congé" not in page  # jamais le motif (D-771)
    assert "Tom Terrain pendant" not in page


def test_an_absence_beside_the_step_is_not_told(office, bureau, technicien):
    """L'après-midi libre d'une étape « Matin », et les jours d'à côté."""
    site = make.worksite(bureau)
    day = _day(14)
    _away(technicien, day, day, bureau, period="apres_midi")
    page = _add(office, site, day, day, technicien, slot="matin")
    assert "Attention" not in page
    _away(technicien, day + timedelta(days=30), day + timedelta(days=31), bureau)
    page = _add(office, site, day, day, technicien, label="Finitions", slot="matin")
    assert "Attention" not in page


def test_a_part_timer_is_told_only_if_no_day_is_worked(office, bureau, technicien):
    site = make.worksite(bureau)
    first = _day(14)
    second = make.workday((first - make.today()).days + 1)

    class Plans:
        def of(self, worker_id, day):
            off = worker_id == technicien.pk and day == first
            return schedules.HalfDays(not off, not off)

    with schedules.use(lambda ids, start, end: Plans()):
        assert "Attention" not in _add(office, site, first, second, technicien)
        page = _add(office, site, first, first, technicien, label="Finitions")
    assert "Attention : Tom Terrain ne travaille aucun jour de l'étape « Finitions »." in page


def test_changing_a_step_warns_too_and_changing_nothing_does_not(office, bureau, technicien):
    site = make.worksite(bureau)
    start, end = _day(14), _day(16)
    step = make.step(site, bureau, label="Pose des appareils", start=start, end=end)
    _away(technicien, start, end, bureau)
    address = reverse("worksites:step_edit", args=[site.number, step.pk])
    opened = office.get(address).content.decode()
    seen = opened.split('name="seen" value="')[1].split('"')[0]
    data = _data(start, end, technicien, seen=seen)
    page = _read(office.post(address, data, follow=True))
    assert "Attention : absence de Tom Terrain" in page
    opened = office.get(address).content.decode()
    data["seen"] = opened.split('name="seen" value="')[1].split('"')[0]
    page = _read(office.post(address, data, follow=True))
    assert "Aucune modification." in page and "Attention" not in page


# La journée de chacun, au choix de l'équipe (R46-2) ---------------------------------------------


def _team(client, site, start, end, **query) -> str:
    return _read(
        client.get(
            reverse("worksites:step_team", args=[site.number]),
            {"start_date": start.isoformat(), "end_date": end.isoformat(), **query},
        )
    )


def _under(page: str, name: str) -> str:
    """Ce qui est écrit sous un nom, dans la liste de l'équipe."""
    part = page.split(f">{name}</span>", 1)[1].split("</label>", 1)[0]
    return re.sub(r"<[^>]*>", "", part).replace("\u00a0", " ")


def test_the_team_shows_what_each_person_already_has(office, bureau, technicien, technicien_b):
    site = make.worksite(bureau)
    other = make.worksite(bureau, name="Atelier Exemple")
    start, end = _day(14), _day(16)
    job = factories.planned(bureau, [technicien], start, "matin")
    make.step(other, bureau, label="Dépose", start=start, end=end, team=[technicien])
    _away(technicien_b, start, end, bureau)
    page = _team(office, site, start, end)
    tom, lou = _under(page, "Tom Terrain"), _under(page, "Lou Lavabo")
    assert f"Intervention {job.number}" in tom
    assert f"Étape « Dépose » du chantier {other.number}" in tom
    assert "Absent" in lou and "congé" not in lou.lower()  # jamais le motif (D-462)
    assert "Rien de planifié" not in tom and "Rien de planifié" not in lou


def test_nothing_planned_is_written_too(office, bureau, technicien):
    site = make.worksite(bureau)
    assert "Rien de planifié" in _under(_team(office, site, _day(14), _day(15)), "Tom Terrain")


def test_many_jobs_are_counted_not_listed(office, bureau, technicien):
    site = make.worksite(bureau)
    start, end = _day(14), _day(16)
    for slot in ("matin", "apres_midi"):
        for day in (start, end):
            factories.planned(bureau, [technicien], day, slot)
    assert "4 interventions" in _under(_team(office, site, start, end), "Tom Terrain")


def test_the_corrected_step_is_not_listed_against_itself(office, bureau, technicien):
    site = make.worksite(bureau)
    start, end = _day(14), _day(16)
    step = make.step(site, bureau, label="Pose", start=start, end=end, team=[technicien])
    address = reverse("worksites:step_edit", args=[site.number, step.pk])
    page = _read(office.get(address))
    assert "Rien de planifié" in _under(page, "Tom Terrain")
    assert "Étape « Pose »" in _under(_team(office, site, start, end), "Tom Terrain")
    assert "Rien de planifié" in _under(
        _team(office, site, start, end, etape=step.pk), "Tom Terrain"
    )


def test_checked_boxes_come_back_checked(office, bureau, technicien, technicien_b):
    site = make.worksite(bureau)
    page = _team(office, site, _day(14), _day(15), team=[technicien_b.pk])
    assert page.count(" checked>") == 1
    lou = page.split(f'value="{technicien_b.pk}"', 1)[1]
    assert lou.index(" checked>") < lou.index("Lou Lavabo")


@pytest.mark.parametrize("query", [{}, {"start_date": "2026-13-45"}, {"start_date": "0001-01-01"}])
def test_dates_missing_or_impossible_show_the_names_alone(office, bureau, technicien, query):
    site = make.worksite(bureau)
    response = office.get(reverse("worksites:step_team", args=[site.number]), query)
    page = _read(response)
    assert response.status_code == 200
    assert "Tom Terrain" in page and "Rien de planifié" not in page
    assert "Choisissez les deux dates" in page


# Un sous-traitant dans l'équipe (R39-2, R40-4) ---------------------------------------------------


@pytest.fixture
def carlo(bureau):
    return factories.subcontractor(
        factories.company(bureau, name="Carrelage Exemple SA", trade="Carrelage"),
        first_name="Carlo",
        last_name="Carreau",
        ends_on=make.today() + timedelta(days=10),
    )


def test_the_sheet_names_his_company_for_the_office_only(office, field, bureau, technicien, carlo):
    site = make.worksite(bureau)
    make.step(site, bureau, start=_day(1), end=_day(2), team=[technicien, carlo])
    page = _sheet(office, site)
    assert "Carlo Carreau" in page and "Carrelage Exemple SA" in page
    assert "Prolonger l'accès" not in page  # son accès couvre l'étape
    assert "Carrelage Exemple SA" not in _sheet(field, site)


def test_an_access_ending_before_the_step_is_told_with_a_link(office, field, bureau, carlo):
    site = make.worksite(bureau)
    edit = reverse("subcontractors:edit", args=[carlo.pk])
    start, end = _day(5), _day(20)
    page = _add(office, site, start, end, carlo)
    until = carlo.access_ends_on
    assert (
        f"L'accès de Carlo Carreau finit le {until:%d.%m.%Y}, avant la fin de l'étape "
        "« Pose des appareils »."
    ) in page
    assert page.count(f'href="{edit}"') == 2  # dans le message, et à côté de son nom
    assert f"accès jusqu'au {until:%d.%m}" in _sheet(office, site)
    carlo.access_ends_on = make.today() - timedelta(days=1)
    carlo.save(update_fields=["access_ends_on"])
    assert "accès terminé" in _sheet(office, site)


def test_a_finished_step_no_longer_asks_for_an_access(office, bureau, technicien, carlo):
    site = make.worksite(bureau)
    step = make.step(site, bureau, start=_day(0), end=_day(20), team=[technicien, carlo])
    make.finish(step, bureau)
    page = _sheet(office, site)
    assert "Prolonger" not in page and "accès jusqu" not in page


def test_the_list_of_subcontractors_says_it_too(office, bureau, carlo):
    site = make.worksite(bureau)
    listed = reverse("subcontractors:list")
    make.step(site, bureau, start=_day(1), end=_day(2), team=[carlo])
    assert "Prolonger" not in office.get(listed).content.decode()
    make.step(site, bureau, label="Finitions", start=_day(5), end=_day(20), team=[carlo])
    page = office.get(listed).content.decode()
    assert "Une étape finit après son accès" in page
    assert f'href="{reverse("subcontractors:edit", args=[carlo.pk])}"' in page


def test_a_new_site_with_its_steps_warns_once(office, bureau, technicien):
    """« Nouveau chantier » avec deux étapes : une phrase par étape concernée."""
    start, end = _day(14), _day(16)
    _away(technicien, start, end, bureau)
    building = factories.building(street="Rue des Essais Neufs")
    response = office.post(
        reverse("worksites:create"),
        {
            "name": "Villa neuve",
            "requester_id": factories.requester(name="Régie Neuve SA").pk,
            "building_id": building.pk,
            "team": [technicien.pk],
            "etapes-TOTAL_FORMS": "1",
            "etapes-INITIAL_FORMS": "0",
            "etapes-0-label": "Dépose",
            "etapes-0-start_date": start.isoformat(),
            "etapes-0-end_date": end.isoformat(),
            "etapes-0-slot": "journee",
        },
        follow=True,
    )
    page = _read(response)
    assert "Villa neuve" in page
    assert page.count("Attention : absence de Tom Terrain") == 1
