"""Étapes habituelles de « Nouveau chantier » (lot L5, rang 10, D-485, spec 011 US8).

La liste se règle dans Paramètres par le bureau (Direction et Bureau) ; au départ, celle du
client : « Dépose », « Colonnes et dérivations », « Appareillage ». « Nouveau chantier » les
propose en rangées, nom modifiable et dates sur le même écran (D-413) : une étape qui a ses deux
dates est créée avec le chantier et son équipe par défaut ; sans date, elle ne l'est pas, sans
erreur, et « Ajouter une étape » la propose ensuite sur la fiche ; une seule date est refusée
sous celle qui manque, et rien n'est créé. Données fictives, horloge figée.
"""

import re
from datetime import UTC, date, datetime, time
from html import unescape

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.notifications.models import CREW_KINDS, Notification
from apps.worksites import services, usual
from apps.worksites.forms import TEAM_READS
from apps.worksites.models import Step, UsualSteps, Worksite
from tests import factories, pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

SETTINGS = "/reglages/etapes-des-chantiers/"
DEFAULTS = ["Dépose", "Colonnes et dérivations", "Appareillage"]
PICKS = re.compile(
    r'<button type="button" class="secondary ws-step-pick" data-fill="id_label" '
    r'data-value="([^"]*)">([^<]*)</button>'
)


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 15, 9, 0, tzinfo=UTC))


def _create_data(requester, building, *rows, team=()):
    """Données de « Nouveau chantier » avec ses lignes d'étapes (nom, début, fin)."""
    data = {
        "name": "Immeuble des Essais – colonnes",
        "requester_id": requester.pk,
        "building_id": building.pk,
        "team": [person.pk for person in team],
        "etapes-TOTAL_FORMS": str(len(rows)),
        "etapes-INITIAL_FORMS": str(len(rows)),
        "etapes-MIN_NUM_FORMS": "0",
        "etapes-MAX_NUM_FORMS": "10",
    }
    for index, (label, start, end) in enumerate(rows):
        data[f"etapes-{index}-label"] = label
        data[f"etapes-{index}-start_date"] = start
        data[f"etapes-{index}-end_date"] = end
    return data


# Réglage dans Paramètres ---------------------------------------------------------------------


def test_the_client_list_is_offered_until_the_office_saves_its_own():
    assert usual.labels() == DEFAULTS
    assert not UsualSteps.objects.exists()


@pytest.mark.parametrize("role", ["direction", "bureau"])
def test_the_office_edits_the_list_in_the_settings(login_client, make_user, role):
    client = login_client(make_user(f"{role}.etapes", role=role))
    page = client.get(SETTINGS).content.decode()
    assert "Dépose\nColonnes et dérivations\nAppareillage" in page
    assert TEAM_READS in unescape(page)  # revue de sécurité, M2
    response = client.post(SETTINGS, {"labels": " Dépose \n\nColonnes  et attentes\nPose\n"})
    assert response.status_code == 302 and response["Location"] == SETTINGS
    assert usual.labels() == ["Dépose", "Colonnes et attentes", "Pose"]
    entry = AuditEntry.objects.get(action="usual_steps.update")
    assert entry.old_value == "Dépose · Colonnes et dérivations · Appareillage"
    assert entry.new_value == "Dépose · Colonnes et attentes · Pose"


def test_an_unchanged_list_is_not_journaled(login_client, bureau):
    client = login_client(bureau)
    client.post(SETTINGS, {"labels": "\n".join(DEFAULTS)})
    assert not AuditEntry.objects.filter(action="usual_steps.update").exists()


def test_an_empty_list_offers_no_step(login_client, bureau):
    client = login_client(bureau)
    client.post(SETTINGS, {"labels": "  \n "})
    assert usual.labels() == []
    page = client.get(reverse("worksites:create")).content.decode()
    assert "Aucune étape habituelle" in page and 'name="etapes-0-label"' not in page


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("\n".join(f"Étape {n}" for n in range(11)), "10 étapes au plus"),
        ("Dépose\n" + "x" * 121, "La ligne 2 dépasse 120 caractères"),
    ],
)
def test_the_list_refuses_too_many_or_too_long_lines(login_client, bureau, text, message):
    client = login_client(bureau)
    response = client.post(SETTINGS, {"labels": text})
    assert response.status_code == 200 and message in response.content.decode()
    assert not UsualSteps.objects.exists()


@pytest.mark.parametrize("role", ["technicien", "sous_traitant"])
def test_the_field_never_opens_the_settings(login_client, make_user, bureau, role):
    if role == "sous_traitant":
        person = factories.subcontractor(factories.company(bureau))
    else:
        person = make_user("technicien.etapes", role=role)
    client = login_client(person)
    assert client.get(SETTINGS).status_code == 403
    assert client.post(SETTINGS, {"labels": "Piratage"}).status_code == 403
    assert usual.labels() == DEFAULTS


def test_the_bureau_reads_a_titled_page_without_a_lone_tab(login_client, bureau):
    """Les autres onglets de Paramètres sont à la Direction (D-345) : le Bureau n'a que celui-ci,
    donc aucun onglet (relecture iOS R-127, D-539), mais un titre clair et une flèche de retour ;
    jamais un lien vers « Coût horaire » ni vers les réglages de l'entreprise."""
    page = login_client(bureau).get(SETTINGS).content.decode()
    assert "section-tabs" not in page
    back = reverse("worksites:list")
    assert re.search(rf'<div class="page-head">\s*<a class="back" href="{back}">', page)
    assert '<h1 class="i-gear">Étapes habituelles des chantiers</h1>' in page
    for name in (
        "site_settings",
        "working_hours",
        "hourly_cost:settings",
        "phrases:list",
        "stock:settings",
    ):
        assert f'href="{reverse(name)}"' not in page, name


def test_the_direction_keeps_the_settings_tabs_on_this_page(login_client, direction):
    page = login_client(direction).get(SETTINGS).content.decode()
    assert '<nav class="tabs section-tabs"' in page and "Coût horaire" in page
    assert "Étapes habituelles des chantiers" in page


def test_the_direction_finds_the_tab_among_the_settings(login_client, direction):
    page = login_client(direction).get(reverse("site_settings")).content.decode()
    # « Chantiers » : les dix onglets tiennent sur une rangée dès 1280 px (D-718).
    assert f'<a href="{SETTINGS}">Chantiers</a>' in page


# « Nouveau chantier » --------------------------------------------------------------------------


def test_new_worksite_offers_the_usual_steps_as_rows(office):
    page = office.get(reverse("worksites:create")).content.decode()
    assert "chosen" not in page and 'type="checkbox" name="etapes' not in page
    for index, label in enumerate(DEFAULTS):
        assert f'name="etapes-{index}-label"' in page and f'value="{label}"' in page
        assert re.search(rf'name="etapes-{index}-start_date"(?![^>]*value=)', page)
        assert re.search(rf'name="etapes-{index}-end_date"(?![^>]*value=)', page)
    hint = "Une étape est créée quand elle a ses dates. Les autres restent proposées sur la fiche."
    assert hint in page
    # Les libellés sont lus par l'équipe, ici comme sur la page d'une étape (revue de sécurité,
    # M2) ; une seule fois pour toutes les lignes (revue GStack, passe 3).
    assert f"proposées sur la fiche. {TEAM_READS}</p>" in unescape(page)
    assert unescape(page).count(TEAM_READS) == 1
    # Ouverte à part : ce qui est tapé reste dans « Nouveau chantier » (relecture iOS R-127).
    assert f'href="{SETTINGS}" target="_blank" rel="noopener"' in page


def test_new_worksite_creates_the_dated_steps_with_the_default_team(
    office, technicien, technicien_b
):
    requester, building = factories.requester(), factories.building()
    data = _create_data(
        requester,
        building,
        ("Dépose des appareils", "2027-01-11", "2027-01-12"),
        ("Colonnes et dérivations", "", ""),
        ("Appareillage", "2027-01-18", "2027-01-22"),
        team=[technicien, technicien_b],
    )
    response = office.post(reverse("worksites:create"), data, follow=True)
    site = Worksite.objects.get()
    steps = list(Step.objects.filter(worksite=site).in_order())
    assert [(s.label, s.start_date, s.end_date) for s in steps] == [
        ("Dépose des appareils", date(2027, 1, 11), date(2027, 1, 12)),
        ("Appareillage", date(2027, 1, 18), date(2027, 1, 22)),
    ]
    for step in steps:
        assert set(step.team.all()) == {technicien, technicien_b}
    page = response.content.decode()
    assert f"Chantier {site.number} créé avec 2 étapes." in page
    assert "Du 11.01.2027 au 22.01.2027" in page
    assert AuditEntry.objects.filter(action="worksite.step_add").count() == 2


def test_new_worksite_tells_each_person_once_in_the_order_of_the_sheet(
    office, technicien, django_capture_on_commit_callbacks
):
    """Spec 024, FR-016 (revue GStack) : un seul message par personne pour le chantier et ses
    étapes, au rang qu'elles ont sur la fiche, même saisies dans un autre ordre."""
    data = _create_data(
        factories.requester(),
        factories.building(),
        ("Appareillage", "2027-01-18", "2027-01-22"),
        ("Dépose des appareils", "2027-01-11", "2027-01-12"),
        team=[technicien],
    )
    with django_capture_on_commit_callbacks(execute=True):
        assert office.post(reverse("worksites:create"), data).status_code == 302
    site = Worksite.objects.get()
    (note,) = Notification.objects.filter(recipient=technicien, kind__in=CREW_KINDS)
    assert note.text == (
        f"Ajout à une étape, chantier n° {site.number} : étape 1 « Dépose des appareils », "
        "du 11.01 au 12.01.2027 ; étape 2 « Appareillage », du 18.01 au 22.01.2027"
    )


def test_steps_without_dates_leave_the_worksite_saved(office):
    """Le bureau crée souvent un chantier avant d'en connaître les dates : les noms seuls ne
    créent rien et ne bloquent rien (D-413)."""
    requester, building = factories.requester(), factories.building()
    rows = [(label, "", "") for label in DEFAULTS]
    response = office.post(reverse("worksites:create"), _create_data(requester, building, *rows))
    assert response.status_code == 302
    assert Worksite.objects.count() == 1 and not Step.objects.exists()


def test_one_date_alone_is_refused_under_the_missing_one(office):
    requester, building = factories.requester(), factories.building()
    data = _create_data(
        requester,
        building,
        ("Dépose", "2027-01-11", "2027-01-12"),
        ("Colonnes et dérivations", "2027-01-13", ""),
        ("Appareillage", "", "2027-01-20"),
    )
    response = office.post(reverse("worksites:create"), data)
    page = response.content.decode()
    assert response.status_code == 200
    assert "Indiquez la date de fin, ou effacez la date de début." in page
    assert "Indiquez la date de début, ou effacez la date de fin." in page
    assert "Le chantier n'est pas enregistré" in page
    # Ce qui était saisi revient tel quel.
    assert 'value="2027-01-13"' in page and 'value="2027-01-20"' in page
    assert not Worksite.objects.exists() and not Step.objects.exists()


def test_a_dated_step_needs_a_name_and_dates_in_order(office):
    requester, building = factories.requester(), factories.building()
    data = _create_data(
        requester,
        building,
        ("   ", "2027-01-11", "2027-01-12"),
        ("Pose", "2027-01-20", "2027-01-19"),
        ("", "", ""),  # sans date : ni nom exigé, ni erreur
    )
    page = office.post(reverse("worksites:create"), data).content.decode()
    assert "Indiquez le nom de l&#x27;étape, ou effacez ses dates." in page
    assert "La fin de l&#x27;étape ne peut pas précéder son début." in page
    assert "Indiquez la date" not in page  # la rangée sans date n'est pas contrôlée
    assert not Worksite.objects.exists()


def test_a_page_opened_before_the_change_is_read_by_its_dates(office):
    """Page ouverte avant la mise en ligne (D-071) : sa case « chosen » est ignorée ; une étape
    cochée sans dates ne bloque plus, une étape datée est créée."""
    requester, building = factories.requester(), factories.building()
    data = _create_data(
        requester, building, ("Dépose", "2027-01-11", "2027-01-12"), ("Appareillage", "", "")
    )
    data.update({"etapes-0-chosen": "on", "etapes-1-chosen": "on"})
    response = office.post(reverse("worksites:create"), data)
    assert response.status_code == 302
    assert list(Step.objects.values_list("label", flat=True)) == ["Dépose"]


def _step_page(office, worksite) -> str:
    response = office.get(reverse("worksites:step_add", args=[worksite.number]))
    return pages.as_read(response.content.decode())


def test_add_step_proposes_the_usual_names_not_yet_used(office, bureau):
    worksite = make.worksite(bureau)
    make.step(worksite, bureau, label="Dépose")
    services.remove_step(make.step(worksite, bureau, label="Appareillage"), actor=bureau)
    page = _step_page(office, worksite)
    assert 'list="ws-usual-steps"' in page
    options = re.findall(r'<option value="([^"]*)"></option>', page)
    assert options == ["Colonnes et dérivations", "Appareillage"]
    # Un bouton par étape habituelle, qui remplit le nom (relecture iOS R-139, D-539) : au
    # téléphone, la liste du champ ne se voit pas.
    assert PICKS.findall(page) == [
        ("Colonnes et dérivations", "Colonnes et dérivations"),
        ("Appareillage", "Appareillage"),
    ]
    assert "Choisissez ci-dessous une étape habituelle pas encore créée" in page


def test_usual_names_typed_in_the_settings_are_escaped_on_the_add_step_page(office, bureau):
    usual.save("<b>Pose</b>\nDépose", actor=bureau)
    worksite = make.worksite(bureau)
    page = _step_page(office, worksite)
    assert "<b>Pose</b>" not in page
    assert PICKS.findall(page)[0] == ("&lt;b&gt;Pose&lt;/b&gt;", "&lt;b&gt;Pose&lt;/b&gt;")


def test_no_usual_name_left_means_no_list(office, bureau):
    usual.save("Dépose", actor=bureau)
    worksite = make.worksite(bureau)
    make.step(worksite, bureau, label="  dépose ")
    page = office.get(reverse("worksites:step_add", args=[worksite.number])).content.decode()
    assert "ws-usual-steps" not in page and "data-fill" not in page
    assert "Choisissez ci-dessous une étape habituelle" not in page


def test_more_rows_than_allowed_are_refused(office):
    requester, building = factories.requester(), factories.building()
    rows = [(f"Étape {n}", "2027-01-11", "2027-01-12") for n in range(11)]
    response = office.post(reverse("worksites:create"), _create_data(requester, building, *rows))
    assert response.status_code == 200
    assert "10 étapes au plus" in response.content.decode()
    assert not Worksite.objects.exists()


def test_a_page_without_the_step_rows_still_creates_the_worksite(office):
    """Page ouverte avant la mise en ligne (D-071) : sans lignes d'étapes, le chantier se crée
    seul, comme avant."""
    requester, building = factories.requester(), factories.building()
    data = {"name": "Sans étapes", "requester_id": requester.pk, "building_id": building.pk}
    response = office.post(reverse("worksites:create"), data)
    assert response.status_code == 302
    assert Worksite.objects.count() == 1 and not Step.objects.exists()


def test_the_field_never_creates_a_worksite_with_steps(field):
    requester, building = factories.requester(), factories.building()
    data = _create_data(requester, building, ("Dépose", "2027-01-11", "2027-01-12"))
    assert field.post(reverse("worksites:create"), data).status_code == 403
    assert not Worksite.objects.exists() and not Step.objects.exists()


def test_the_edit_page_offers_no_usual_step(office, bureau):
    worksite = make.worksite(bureau)
    page = office.get(reverse("worksites:edit", args=[worksite.number])).content.decode()
    assert "etapes-0-label" not in page


# Moment de chaque étape (spec 024, T017) ------------------------------------------------------


def _with_moments(data, *moments):
    """Moment de chaque ligne (créneau, début, fin), comme l'envoie la page de la spec 024."""
    for index, (slot, start, end) in enumerate(moments):
        data[f"etapes-{index}-slot"] = slot
        data[f"etapes-{index}-start_time"] = start
        data[f"etapes-{index}-end_time"] = end
    return data


def test_new_worksite_offers_a_moment_per_row_a_whole_day_first(office):
    page = office.get(reverse("worksites:create")).content.decode()
    for index in range(len(DEFAULTS)):
        select = re.search(rf'<select name="etapes-{index}-slot".*?</select>', page, re.S)
        assert select and '<option value="journee" selected>' in select.group(0)
        assert f'aria-label="Moment de l&#x27;étape {index + 1}"' in select.group(0)
        assert f'name="etapes-{index}-start_time"' in page
        assert f'name="etapes-{index}-end_time"' in page
    # Les heures d'une ligne, dans leur bloc, cachées hors « Heures précises » par la feuille de
    # style, comme dans le formulaire d'une étape : plus de phrase pour le dire (revue GStack,
    # passe 3, design).
    assert page.count('<div class="stp-plan-times">') == len(DEFAULTS)
    assert "Les heures servent seulement" not in page


def test_each_dated_row_is_created_with_its_moment(office):
    requester, building = factories.requester(), factories.building()
    data = _create_data(
        requester,
        building,
        ("Dépose", "2027-01-11", "2027-01-12"),
        ("Colonnes et dérivations", "2027-01-13", "2027-01-14"),
        ("Appareillage", "", ""),  # sans date : ni créée, ni son moment contrôlé
    )
    _with_moments(data, ("matin", "", ""), ("heure", "10:00", "15:30"), ("heure", "", ""))
    assert office.post(reverse("worksites:create"), data).status_code == 302
    steps = {step.label: step for step in Step.objects.all()}
    assert set(steps) == {"Dépose", "Colonnes et dérivations"}
    assert (steps["Dépose"].slot, steps["Dépose"].start_time) == ("matin", None)
    columns = steps["Colonnes et dérivations"]
    assert (columns.slot, columns.start_time, columns.end_time) == ("heure", time(10), time(15, 30))


def test_a_row_sent_without_its_moment_is_a_whole_day(office):
    """Page ouverte avant la mise en ligne de la spec 024 (D-071) : toute la journée."""
    requester, building = factories.requester(), factories.building()
    data = _create_data(requester, building, ("Dépose", "2027-01-11", "2027-01-12"))
    assert office.post(reverse("worksites:create"), data).status_code == 302
    step = Step.objects.get()
    assert (step.slot, step.start_time, step.end_time) == ("journee", None, None)


@pytest.mark.parametrize(
    ("moment", "field", "message"),
    [
        (("heure", "", ""), "start_time", "Indiquez l&#x27;heure de début et l&#x27;heure de fin."),
        (("heure", "15:30", "10:00"), "end_time", "L&#x27;heure de fin doit suivre l&#x27;heure"),
        (("matin", "10:00", "11:00"), "start_time", "ne servent qu&#x27;avec « Heures précises »"),
        (("nuit", "", ""), "slot", "Choisissez un moment."),
    ],
)
def test_a_dated_row_follows_the_rules_of_an_appointment(office, moment, field, message):
    requester, building = factories.requester(), factories.building()
    data = _create_data(requester, building, ("Dépose", "2027-01-11", "2027-01-12"))
    page = office.post(reverse("worksites:create"), _with_moments(data, moment)).content.decode()
    assert message in page
    assert page.index(message) > page.index(f'name="etapes-0-{field}"')  # sous son champ
    assert not Worksite.objects.exists() and not Step.objects.exists()


def test_two_first_saves_at_once_keep_the_first_and_say_so(bureau, monkeypatch):
    """Revue GStack du lot L5 : quand deux personnes enregistrent la première liste au même
    instant, la seconde ne reçoit pas d'erreur serveur ; la première liste reste, et la page dit
    de recharger."""
    UsualSteps.objects.create(pk=1, labels="Dépose", updated_by=bureau)

    class NotYetSaved:  # ce que la seconde personne a lu : aucune liste encore enregistrée
        def filter(self, **_lookups):
            return self

        def first(self):
            return None

    monkeypatch.setattr(UsualSteps.objects, "select_for_update", NotYetSaved)
    with pytest.raises(ValidationError) as caught:
        usual.save("Pose", actor=bureau)
    assert caught.value.messages == [usual.RACED]
    assert UsualSteps.objects.get().labels == "Dépose"
