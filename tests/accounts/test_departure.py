"""Départ d'un employé (lot L6, FR-040, D-540) : avant de désactiver un compte, la Direction voit
ce qui est encore à son nom, avec le nombre et un lien ; la même liste reste sur la page du compte
désactivé tant qu'elle n'est pas vide. Données fictives, à une date figée."""

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts import open_work
from apps.accounts.initials import short_name
from apps.fleet import services as fleet
from apps.fleet.models import Vehicle
from apps.interventions import closures
from apps.interventions.models import Meeting, Status
from apps.staff.models import Employee, LeaveRequest, LeaveStatus
from apps.timesheets.models import CorrectionRequest, RequestStatus, WeekValidation
from apps.worksites import services as worksites
from apps.worksites.models import Worksite
from tests import factories
from tests.timesheets.conftest import hours_entry
from tests.worksites import make as sites

pytestmark = pytest.mark.django_db

SITE_CSS = Path(__file__).resolve().parents[2] / "apps" / "core" / "static" / "core" / "site.css"

# Le mardi 22.12.2026, à 14:20 ; le compte existe depuis le mardi 08.12.2026.
TODAY = date(2026, 12, 22)
JOINED = date(2026, 12, 8)
MONDAY = date(2026, 12, 21)


def _at(day: date, hour: int = 14, minute: int = 20) -> datetime:
    return timezone.make_aware(datetime(day.year, day.month, day.day, hour, minute))


@pytest.fixture(autouse=True)
def frozen(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: _at(TODAY))
    with closures.use():
        yield


@pytest.fixture
def leaving(technicien):
    """Un technicien dont le compte existe depuis deux semaines."""
    technicien.date_joined = _at(JOINED, 9, 0)
    technicien.save(update_fields=["date_joined"])
    return technicien


def _leave(person, start: date, status=LeaveStatus.PENDING, **extra) -> LeaveRequest:
    if status != LeaveStatus.PENDING:
        extra.setdefault("decided_at", timezone.now())
    return LeaveRequest.objects.create(
        employee=person,
        created_by=person,
        kind="vacances",
        start_date=start,
        end_date=start + timedelta(days=4),
        period="journee",
        status=status,
        **extra,
    )


def _validated(person, monday: date, actor) -> WeekValidation:
    return WeekValidation.objects.create(
        worker=person, monday=monday, validated_by=actor, snapshot={"days": [], "totals": {}}
    )


def _vehicle(name: str, plate: str, driver=None) -> Vehicle:
    return Vehicle.objects.create(name=name, plate=plate, driver=driver)


def _everything(person, direction, colleague) -> dict:
    """Deux interventions, une étape, un chantier (responsable et équipe par défaut), un véhicule,
    une demande et trois semaines encore à son nom ; à côté, ce qui est fini, retiré, annulé, ou à
    quelqu'un d'autre."""
    late = factories.planned(direction, [person], TODAY - timedelta(days=1))
    coming = factories.planned(direction, [person, colleague], TODAY + timedelta(days=2))
    done = factories.planned(direction, [person], TODAY - timedelta(days=3))
    factories.force_status(done, "terminee")
    factories.planned(direction, [colleague], TODAY + timedelta(days=3))
    site = sites.worksite(
        direction, name="Villa des Essais", manager=person, team=[person, colleague]
    )
    step = sites.step(site, direction, label="Sanitaires", start=TODAY, team=[person])
    finished = sites.step(site, direction, label="Démolition", start=TODAY, team=[person])
    sites.finish(finished, direction)
    gone = sites.step(site, direction, label="Étape retirée", start=TODAY, team=[person])
    worksites.remove_step(gone, actor=direction)
    cancelled = sites.worksite(direction, name="Chantier annulé", manager=person, team=[person])
    sites.step(cancelled, direction, label="Jamais faite", start=TODAY, team=[person])
    worksites.cancel(cancelled, actor=direction)
    van = _vehicle("Fourgon 1", "GE 111111", person)
    fleet.retire(_vehicle("Fourgon retiré", "GE 222222", person).pk, actor=direction)
    _vehicle("Fourgon du collègue", "GE 333333", colleague)
    leave = _leave(person, date(2027, 1, 11))
    _leave(person, date(2027, 2, 1), LeaveStatus.REFUSED, decided_by=direction)
    _leave(colleague, date(2027, 1, 11))
    return {
        "late": late,
        "coming": coming,
        "site": site,
        "step": step,
        "van": van,
        "leave": leave,
    }


def _groups(person) -> dict:
    return {group.anchor: group for group in open_work.of(person)}


def _box(page: str) -> str:
    """L'encadré de confirmation de « Désactiver le compte »."""
    start = page.index('<summary class="button danger">Désactiver le compte</summary>')
    return page[start : page.index("</details>", start)]


# Ce qui est compté ----------------------------------------------------------------------------


def test_what_is_still_in_the_name_of_a_person(direction, leaving, technicien_b):
    made = _everything(leaving, direction, technicien_b)
    groups = _groups(leaving)
    assert list(groups) == [
        "interventions",
        "etapes",
        "responsable",
        "equipe",
        "vehicules",
        "conges",
        "heures",
    ]
    assert [group.count for group in groups.values()] == [2, 1, 1, 1, 1, 1, 3]
    assert [group.label for group in groups.values()] == [
        "interventions à venir ou en cours",
        "étape de chantier",
        "chantier sous sa responsabilité",
        "chantier avec son nom dans l'équipe par défaut",
        "véhicule",
        "demande de congé en attente",
        "semaines d'heures pas encore validées",
    ]
    # La plus ancienne d'abord : celle d'hier, encore « Planifiée », n'a jamais été faite.
    assert [item.url for item in groups["interventions"].items] == [
        reverse("interventions:detail", args=[made["late"].number]),
        reverse("interventions:detail", args=[made["coming"].number]),
    ]
    first = groups["interventions"].items[0]
    assert first.text.startswith(f"{made['late'].number} · ")
    assert first.detail == "Lundi 21.12.2026, le matin · Planifiée"
    (step,) = groups["etapes"].items
    assert step.url == reverse("worksites:step_edit", args=[made["site"].number, made["step"].pk])
    assert "Villa des Essais" in step.text and "Sanitaires" in step.text
    (leave,) = groups["conges"].items
    assert leave.url == reverse("staff:employee_leave", args=[leaving.pk])
    assert (leave.text, leave.detail) == ("Vacances", "Du 11.01.2027 au 15.01.2027")


def test_every_open_state_counts_and_no_other(direction, leaving):
    """« À venir ou en cours » : tout ce qui attend encore quelqu'un, « À poursuivre » compris."""
    for state in Status.values:
        factories.force_status(factories.planned(direction, [leaving], TODAY), state)
    group = _groups(leaving)["interventions"]
    assert group.count == 4  # à planifier, planifiée, en cours, à poursuivre


@pytest.mark.parametrize(
    ("anchor", "whose"),
    [
        ("responsable", lambda person: {"manager": person}),
        ("equipe", lambda person: {"team": [person]}),
    ],
    ids=["responsable", "equipe"],
)
def test_only_open_worksites_are_to_hand_over(direction, leaving, technicien_b, anchor, whose):
    """Responsable, ou dans l'équipe par défaut : en préparation et en cours, sans étape compris ;
    ni terminé, ni facturé, ni annulé, ni celui d'un collègue. La même fiche règle les deux."""

    def site(name, person=leaving, start=None):
        made = sites.worksite(direction, name=name, **whose(person))
        return made, sites.step(made, direction, start=start) if start else None

    running, step = site("A en cours", start=TODAY - timedelta(days=4))
    sites.step(running, direction, label="Finitions", start=TODAY + timedelta(days=9))
    sites.finish(step, direction)
    site("B à venir", start=TODAY + timedelta(days=10))
    site("C sans étape")
    finished, step = site("D terminé", start=TODAY)
    sites.finish(step, direction)
    invoiced, step = site("E facturé", start=TODAY)
    sites.finish(step, direction)
    worksites.set_invoice(invoiced, "FA-ESSAI-1", actor=direction)
    worksites.cancel(site("F annulé")[0], actor=direction)
    site("G du collègue", technicien_b, start=TODAY)
    group = _groups(leaving)[anchor]
    assert group.count == 3
    assert [item.text.partition(" · ")[2] for item in group.items] == [
        "A en cours",
        "B à venir",
        "C sans étape",
    ]
    assert [item.detail for item in group.items] == [
        "Du 18.12.2026 au 31.12.2026 · En cours",
        "Le 01.01.2027 · En préparation",
        "Dates à fixer · En préparation",
    ]
    assert group.items[0].text.startswith(f"{running.number} · ")
    assert group.items[0].url == reverse("worksites:edit", args=[running.number])
    # Une étape rouverte rouvre le chantier : il attend de nouveau quelqu'un.
    worksites.reopen_step(finished.steps.get(), actor=direction)
    assert _groups(leaving)[anchor].count == 4


def test_a_worksite_leaves_the_list_once_someone_else_has_it(direction, leaving, technicien_b):
    made = sites.worksite(direction, manager=leaving, team=[leaving, technicien_b])
    assert {"responsable", "equipe"} <= set(_groups(leaving))
    worksites.update_worksite(made, actor=direction, manager=technicien_b)
    assert "responsable" not in _groups(leaving)
    assert _groups(leaving)["equipe"].count == 1
    worksites.update_worksite(made, actor=direction, team=[technicien_b])
    assert "equipe" not in _groups(leaving)


def test_only_the_vehicles_of_the_fleet_are_to_hand_over(direction, leaving, technicien_b):
    mine = _vehicle("Fourgon 2", "GE 200", leaving)
    _vehicle("Fourgon 1", "GE 100", leaving)
    gone = _vehicle("Fourgon 0", "GE 300", leaving)
    fleet.retire(gone.pk, actor=direction)
    _vehicle("Fourgon du collègue", "GE 400", technicien_b)
    _vehicle("Fourgon libre", "GE 500")
    group = _groups(leaving)["vehicules"]
    assert (group.count, group.label) == (2, "véhicules")
    assert [(item.text, item.detail) for item in group.items] == [
        ("Fourgon 1", "GE 100"),
        ("Fourgon 2", "GE 200"),
    ]
    assert group.items[1].url == reverse("fleet:vehicle_edit", args=[mine.pk])
    # Repris par quelqu'un, il quitte la liste ; remis au parc, l'ancien y revient.
    fleet.update(mine.pk, {"driver": technicien_b}, actor=direction)
    assert _groups(leaving)["vehicules"].count == 1
    fleet.restore(gone.pk, actor=direction)
    assert _groups(leaving)["vehicules"].count == 2


def test_every_icon_is_drawn_on_the_account_pages(direction, leaving, technicien_b):
    """Ces pages ne chargent que ``site.css``, comme la recherche : une icône définie ailleurs n'y
    serait qu'un point."""
    _everything(leaving, direction, technicien_b)
    factories.chat_group(direction, leaving, technicien_b)
    icons = {group.icon for group in open_work.of(leaving)}
    assert "i-van" in icons
    css = SITE_CSS.read_text(encoding="utf-8")
    assert [icon for icon in sorted(icons) if f"\n.{icon} {{ --icon: " not in css] == []


def test_weeks_run_from_the_account_to_the_current_one(direction, leaving):
    group = _groups(leaving)["heures"]
    assert [item.text for item in group.items] == [
        "Semaine du 07 au 13.12.2026",
        "Semaine du 14 au 20.12.2026",
        "Semaine du 21 au 27.12.2026",
    ]
    person = reverse("timesheets:person", args=[leaving.pk])
    assert group.items[0].url == f"{person}?semaine=2026-12-07"
    assert group.advice == (
        "Elles se valident aussi après le départ : ses journées de base comptent jusqu'à son "
        "dernier jour. Celle en cours se valide dès le lundi 28.12.2026, ou dès son départ."
    )


def test_a_validated_week_leaves_the_list_and_a_reopened_one_comes_back(direction, leaving):
    first = _validated(leaving, date(2026, 12, 7), direction)
    _validated(leaving, date(2026, 12, 14), direction)
    group = _groups(leaving)["heures"]
    assert (group.count, group.label) == (1, "semaine d'heures pas encore validée")
    assert group.advice == (
        "Elle se valide aussi après le départ : ses journées de base comptent jusqu'à son "
        "dernier jour. Celle en cours se valide dès le lundi 28.12.2026, ou dès son départ."
    )
    first.reopened_at, first.reopened_by = timezone.now(), direction
    first.save()
    assert [item.text for item in _groups(leaving)["heures"].items] == [
        "Semaine du 07 au 13.12.2026",
        "Semaine du 21 au 27.12.2026",
    ]


def test_weeks_before_the_account_or_before_the_entry_are_not_asked(leaving):
    """Entrée en fonction en 2015, compte ouvert cette année : personne n'a à valider onze ans de
    semaines. Entrée plus tard que le compte : rien avant elle."""
    employee = Employee.objects.get(user=leaving)
    employee.start_date = date(2015, 3, 1)
    employee.save()
    assert _groups(leaving)["heures"].count == 3
    employee.start_date = date(2026, 12, 16)
    employee.save()
    assert _groups(leaving)["heures"].count == 2
    employee.start_date = date(2027, 1, 4)
    employee.save()
    assert "heures" not in _groups(leaving)


def test_the_hours_pages_follow_the_same_rule(direction, leaving, login_client):
    """D-611 : une semaine que la liste ne demande pas n'est pas à valider non plus sur les pages
    des heures, avant l'entrée comme après le départ."""
    Employee.objects.filter(user=leaving).update(
        start_date=date(2026, 12, 16), inactive_since=date(2026, 12, 19)
    )
    leaving.is_active = False
    leaving.save(update_fields=["is_active"])
    assert [item.text for item in _groups(leaving)["heures"].items] == [
        "Semaine du 14 au 20.12.2026"
    ]
    client = login_client(direction)
    states = {
        day: client.get(f"/heures/{leaving.pk}/", {"semaine": day}).context["week"].state
        for day in ("2026-12-07", "2026-12-14", "2026-12-21")
    }
    assert [(state.label, state.due) for state in states.values()] == [
        ("Avant l'entrée", False),
        ("À valider", True),
        ("Après le départ", False),
    ]


def test_many_weeks_are_counted_and_the_oldest_shown(leaving):
    leaving.date_joined = _at(date(2026, 1, 5), 9, 0)
    leaving.save(update_fields=["date_joined"])
    group = _groups(leaving)["heures"]
    assert group.count == 51 and len(group.items) == 12 and group.more == 39
    assert group.items[0].text == "Semaine du 05 au 11.01.2026"


def test_a_deactivated_account_counts_until_its_last_day(leaving):
    """Désactivé la semaine passée (noté par la purge de la nuit suivante) : les semaines d'après
    ne sont pas à valider, les autres se valident sans rouvrir le compte (recette R48, D-647)."""
    leaving.is_active = False
    leaving.save(update_fields=["is_active"])
    assert _groups(leaving)["heures"].count == 3  # désactivé aujourd'hui, purge pas encore passée
    Employee.objects.filter(user=leaving).update(inactive_since=date(2026, 12, 19))
    group = _groups(leaving)["heures"]
    assert [item.text for item in group.items] == [
        "Semaine du 07 au 13.12.2026",
        "Semaine du 14 au 20.12.2026",
    ]
    assert group.advice == (
        "Elles se valident sans rouvrir le compte : ses journées de base comptent jusqu'à son "
        "dernier jour, le 18.12.2026."
    )


def test_every_week_the_hours_page_asks_is_listed(direction, leaving, login_client):
    """Constat R48-2 (D-847) : toutes les semaines « À valider » de « Heures », depuis l'entrée et
    le début du suivi, aussi celles d'avant la création du compte sans une seule saisie ; jamais
    une semaine d'avant le suivi."""
    Employee.objects.filter(user=leaving).update(start_date=date(2024, 8, 12))
    hours_entry(factories.intervention(direction), leaving, date(2026, 12, 1), minutes=90)
    group = _groups(leaving)["heures"]
    assert [item.text for item in group.items] == [
        "Semaine du 30.11 au 06.12.2026",
        "Semaine du 07 au 13.12.2026",
        "Semaine du 14 au 20.12.2026",
        "Semaine du 21 au 27.12.2026",
    ]
    client = login_client(direction)
    for item in group.items:
        assert client.get(item.url).context["week"].state.label in ("À valider", "En cours")
    hours_entry(factories.intervention(direction), leaving, date(2026, 11, 3), minutes=90)
    assert _groups(leaving)["heures"].count == 9  # suivi dès le 01.11, sans trou


def test_an_account_that_never_goes_on_site_has_no_weeks(direction, bureau):
    assert open_work.of(bureau) == ()


def test_reading_costs_the_same_whatever_the_number(
    direction, leaving, technicien_b, django_assert_num_queries
):
    _everything(leaving, direction, technicien_b)
    factories.chat_group(direction, leaving, technicien_b)
    short_name(leaving)  # l'équipe, lue une fois par page (D-768)
    # Rendez-vous et demandes de correction (R48-3, D-652) : une lecture chacun ; le premier jour
    # des heures, deux (recette P50-1, D-788).
    with django_assert_num_queries(15):
        open_work.of(leaving)
    site = Worksite.objects.get(name="Villa des Essais")
    for number in range(3):
        _vehicle(f"Fourgon {number}", f"GE {number + 1}", leaving)
        sites.worksite(direction, name=f"Villa {number}", manager=leaving, team=[leaving])
        factories.chat_group(direction, leaving, technicien_b)
        factories.planned(direction, [leaving], TODAY + timedelta(days=10 + number))
        sites.step(site, direction, label=f"Étape {number}", start=TODAY, team=[leaving])
        _meeting(direction, f"Atelier {number}", TODAY + timedelta(days=10 + number), [leaving])
        CorrectionRequest.objects.create(
            worker=leaving, day=TODAY - timedelta(days=1 + number), message=f"Demande {number}"
        )
    with django_assert_num_queries(15):
        open_work.of(leaving)


# La confirmation, la page du compte et la liste -------------------------------------------------


def test_the_confirmation_shows_the_numbers_and_links(
    direction, leaving, technicien_b, login_client
):
    _everything(leaving, direction, technicien_b)
    page = login_client(direction).get(f"/comptes/{leaving.pk}/").content.decode()
    box = _box(page)
    listing = f"/comptes/{leaving.pk}/a-son-nom/"
    assert "Encore à son nom" in box
    for anchor, count, label in (
        ("interventions", 2, "interventions à venir ou en cours"),
        ("etapes", 1, "étape de chantier"),
        ("responsable", 1, "chantier sous sa responsabilité"),
        ("equipe", 1, "chantier avec son nom dans l&#x27;équipe par défaut"),
        ("vehicules", 1, "véhicule"),
        ("conges", 1, "demande de congé en attente"),
        ("heures", 3, "semaines d&#x27;heures pas encore validées"),
    ):
        assert f'href="{listing}#{anchor}"' in box
        assert f"<strong>{count}</strong> {label}" in box
    assert "aussi après le départ" in box
    # Un compte actif n'affiche cette liste que là : la page ne parle pas de départ.
    assert page.count("Encore à son nom") == 1
    assert box.count('type="submit"') == 1  # désactiver reste possible


def test_nothing_left_means_no_list(direction, bureau, login_client):
    client = login_client(direction)
    page = client.get(f"/comptes/{bureau.pk}/").content.decode()
    assert "Désactiver le compte ?" in _box(page)
    assert "Encore à son nom" not in page
    listing = client.get(f"/comptes/{bureau.pk}/a-son-nom/").content.decode()
    assert "Plus rien n'est à son nom." in listing.replace("&#x27;", "'")


def test_deactivating_stays_possible_and_the_list_stays_until_empty(
    direction, leaving, technicien_b, login_client
):
    made = _everything(leaving, direction, technicien_b)
    client = login_client(direction)
    page = client.post(f"/comptes/{leaving.pk}/desactiver/", follow=True).content.decode()
    leaving.refresh_from_db()
    assert not leaving.is_active
    card = page[page.index('<div class="page-head">') : page.index('<div class="emp-two">')]
    assert "Encore à son nom" in card
    assert "<strong>2</strong> interventions à venir ou en cours" in card
    assert "Elles se valident sans rouvrir le compte" in card.replace("&#x27;", "'")
    # Chaque point réglé quitte la liste ; vide, elle disparaît de la page du compte.
    for name in ("late", "coming"):
        factories.force_status(made[name], "terminee")
    sites.finish(made["step"], direction)  # le chantier est terminé : lui non plus n'attend plus
    fleet.update(made["van"].pk, {"driver": technicien_b}, actor=direction)
    LeaveRequest.objects.filter(pk=made["leave"].pk).update(
        status=LeaveStatus.REFUSED, decided_by=direction, decided_at=timezone.now()
    )
    for monday in (date(2026, 12, 7), date(2026, 12, 14), MONDAY):
        _validated(leaving, monday, direction)
    page = client.get(f"/comptes/{leaving.pk}/").content.decode()
    assert "Encore à son nom" not in page


def test_the_listing_leads_to_each_thing(direction, leaving, technicien_b, login_client):
    made = _everything(leaving, direction, technicien_b)
    page = login_client(direction).get(f"/comptes/{leaving.pk}/a-son-nom/").content.decode()
    assert leaving.display_name in page
    for anchor in _groups(leaving):
        assert f'id="{anchor}"' in page
    for url in (
        reverse("interventions:detail", args=[made["late"].number]),
        reverse("worksites:step_edit", args=[made["site"].number, made["step"].pk]),
        reverse("worksites:edit", args=[made["site"].number]),
        reverse("fleet:vehicle_edit", args=[made["van"].pk]),
        reverse("staff:employee_leave", args=[leaving.pk]),
        f"{reverse('timesheets:person', args=[leaving.pk])}?semaine=2026-12-14",
    ):
        assert f'href="{url}"' in page
    assert f'href="/comptes/{leaving.pk}/"' in page  # retour à la page du compte


def test_every_link_opens_for_a_person_who_has_left(direction, leaving, technicien_b, login_client):
    _everything(leaving, direction, technicien_b)
    leaving.is_active = False
    leaving.save(update_fields=["is_active"])
    client = login_client(direction)
    for group in open_work.of(leaving):
        for item in group.items:
            assert client.get(item.url).status_code == 200, item.url


# Droits ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("role_fixture", ["bureau", "technicien_b"])
def test_only_the_direction_reads_the_listing(request, leaving, login_client, role_fixture):
    client = login_client(request.getfixturevalue(role_fixture))
    for person in (leaving, request.getfixturevalue(role_fixture)):
        assert client.get(f"/comptes/{person.pk}/a-son-nom/").status_code == 403


def test_the_listing_is_read_only_and_ignores_subcontractors(direction, leaving, login_client):
    client = login_client(direction)
    assert client.post(f"/comptes/{leaving.pk}/a-son-nom/").status_code == 405
    assert client.get("/comptes/999999/a-son-nom/").status_code == 404
    outside = factories.subcontractor(factories.company(direction))
    assert client.get(f"/comptes/{outside.pk}/a-son-nom/").status_code == 404


def test_nobody_leaves_from_his_own_page(direction, login_client):
    """Son propre compte ne se désactive pas : aucune confirmation, aucune liste."""
    direction.is_field_worker = True
    direction.save(update_fields=["is_field_worker"])
    factories.planned(direction, [direction], TODAY)
    page = login_client(direction).get(f"/comptes/{direction.pk}/").content.decode()
    assert "Désactiver le compte" not in page
    assert "Encore à son nom" not in page


# Inscription des apps du dessus -----------------------------------------------------------------


def test_the_registry_keeps_order_and_ignores_what_is_empty(technicien):
    def full(account):
        item = open_work.Item("Une chose", "/une-chose/")
        return open_work.Group("a", "i-file", 1, "chose", "choses", (item,))

    def empty(account):
        return open_work.Group("b", "i-file", 0, "chose", "choses", ())

    def nothing(account):
        return None

    with open_work.use(empty, full, nothing):
        assert [group.anchor for group in open_work.of(technicien)] == ["a"]
        open_work.register(1, full)  # inscrite deux fois : une seule ligne
        assert len(open_work.of(technicien)) == 1
    assert "a" not in _groups(technicien)


def _meeting(direction, title, day, people, **fields):
    kind = fields.pop("kind", "atelier")
    meeting = Meeting.objects.create(
        title=title,
        kind=kind,
        slot=fields.pop("slot", "" if kind == "offre" else "journee"),
        start_date=day,
        end_date=day,
        created_by=direction,
        **fields,
    )
    meeting.people.set(people)
    return meeting


def test_meetings_to_come_and_pending_corrections_stay_in_his_name(
    direction, leaving, technicien_b
):
    """Recette R48-3 (D-652) : un rendez-vous « Atelier ou dépôt » à venir, une offre pas encore
    rendue et une demande de correction en attente restent à son nom, avec la page où chacun se
    règle ; un rendez-vous passé, retiré ou d'un autre, une offre rendue, une demande traitée ou
    retirée n'y sont pas."""
    today = timezone.localdate()
    later = today + timedelta(days=13)
    workshop = _meeting(direction, "Atelier du dépôt", later, [leaving, technicien_b])
    offer = _meeting(direction, "Offre de la cuisine", later, [leaving], kind="offre")
    _meeting(direction, "Atelier passé", today - timedelta(days=2), [leaving])
    _meeting(
        direction,
        "Atelier retiré",
        later,
        [leaving],
        removed_at=timezone.now(),
        removed_by=direction,
    )
    _meeting(direction, "Atelier du collègue", later, [technicien_b])
    _meeting(
        direction,
        "Offre rendue",
        later,
        [leaving],
        kind="offre",
        handed_at=timezone.now(),
        handed_by=direction,
    )
    pending = CorrectionRequest.objects.create(
        worker=leaving, day=today - timedelta(days=1), message="Il manque une heure mardi"
    )
    for status, fields in (
        (RequestStatus.ANSWERED, {"answered_at": timezone.now(), "answered_by": direction}),
        (RequestStatus.WITHDRAWN, {"withdrawn_at": timezone.now()}),
    ):
        CorrectionRequest.objects.create(
            worker=leaving,
            day=today - timedelta(days=1),
            message="Déjà réglée",
            status=status,
            **fields,
        )

    groups = _groups(leaving)
    meetings = groups["rendez-vous"]
    assert (meetings.count, meetings.label) == (2, "rendez-vous à venir")
    assert [(item.text, item.url) for item in meetings.items] == [
        ("Atelier du dépôt", reverse("planning:meeting", args=[workshop.pk])),
        ("Offre de la cuisine", reverse("planning:meeting", args=[offer.pk])),
    ]
    assert "Atelier ou dépôt" in meetings.items[0].detail
    corrections = groups["corrections"]
    assert (corrections.count, corrections.label) == (1, "demande de correction en attente")
    assert [(item.text, item.url, item.detail) for item in corrections.items] == [
        (
            f"Demande de correction du {pending.day:%d.%m.%Y}",
            reverse("timesheets:request_answer", args=[pending.pk]),
            "Il manque une heure mardi",
        )
    ]
    # Le collègue garde son rendez-vous partagé ; il n'a aucune demande.
    assert [item.text for item in _groups(technicien_b)["rendez-vous"].items] == [
        "Atelier du dépôt",
        "Atelier du collègue",
    ]
    assert "corrections" not in _groups(technicien_b)
