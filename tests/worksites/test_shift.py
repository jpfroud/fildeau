"""« Décaler la suite » (recette R32-1, D-801) : une étape prend un nouveau début, elle et les
suivantes suivent d'autant de jours ouvrés, durées gardées ; un aperçu avant d'enregistrer, une
seule alerte par personne, un jour fermé sur le chemin se dit et ne bloque pas."""

import re
from datetime import UTC, date, datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import absences, closures
from apps.worksites import notify, services
from tests import factories, pages
from tests.subcontractors.conftest import activate_two_factor

from . import make

pytestmark = pytest.mark.django_db

# Lundi 14.12.2026, 9 h à Zurich. Les deux semaines suivantes : lundi 21.12, lundi 28.12.
MONDAY = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def frozen(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


def _december(day: int) -> date:
    return date(2026, 12, day)


def _january(day: int) -> date:
    return date(2027, 1, day)


@pytest.fixture
def site(bureau, technicien, technicien_b):
    """Dépose (faite), colonnes jeudi et vendredi, mise en eau lundi, pose de mardi à jeudi."""
    site = make.worksite(bureau, name="Villa des Reports")
    done = make.step(site, bureau, label="Dépose", start=MONDAY, team=[technicien])
    make.finish(done, technicien)
    both = [technicien, technicien_b]
    make.step(
        site, bureau, label="Colonnes", start=_december(17), end=_december(18), team=[technicien]
    )
    make.step(site, bureau, label="Mise en eau", start=_december(21), team=both)
    make.step(site, bureau, label="Pose", start=_december(22), end=_december(24), team=both)
    return site


def _address(site) -> str:
    return reverse("worksites:steps_shift", args=[site.number])


def _step(site, label):
    return site.steps.get(label=label)


def _dates(site) -> dict:
    return {step.label: (step.start_date, step.end_date) for step in site.steps.all()}


def _read(response) -> str:
    """La page comme on la lit : apostrophes et espaces insécables remis en texte."""
    text = pages.as_read(response.content.decode()).replace("&#x27;", "'")
    return text.replace("&nbsp;", " ").replace("\u00a0", " ")


def _choice(site, label, start) -> dict:
    return {"etape": _step(site, label).pk, "debut": start.isoformat()}


def _seen(response) -> str:
    """Ce que l'aperçu a montré, comme la page le renvoie à l'envoi."""
    return re.search(r'name="vu" value="([^"]+)"', response.content.decode())[1]


def _shift(client, site, label, start):
    """L'aperçu, puis l'enregistrement de ce qu'il montre."""
    choice = _choice(site, label, start)
    preview = client.get(_address(site), choice)
    return client.post(_address(site), {**choice, "vu": _seen(preview)}, follow=True)


# Le calcul --------------------------------------------------------------------------------------


def test_the_step_and_the_next_ones_move_by_as_many_working_days(office, site):
    page = _read(_shift(office, site, "Colonnes", _december(21)))
    assert _dates(site) == {
        "Dépose": (MONDAY, MONDAY),  # terminée : elle ne bouge pas
        "Colonnes": (_december(21), _december(22)),  # deux jours ouvrés plus tard
        "Mise en eau": (_december(23), _december(23)),
        "Pose": (_december(24), _december(28)),  # trois jours de travail, un week-end au milieu
    }
    assert "3 étapes décalées." in page


def test_the_steps_before_the_chosen_one_stay(office, site):
    _shift(office, site, "Mise en eau", _december(23))
    dates = _dates(site)
    assert dates["Colonnes"] == (_december(17), _december(18))
    assert dates["Mise en eau"] == (_december(23), _december(23))
    assert dates["Pose"] == (_december(24), _december(28))


def test_they_come_forward_too(office, site):
    _shift(office, site, "Colonnes", _december(15))
    dates = _dates(site)
    assert dates["Colonnes"] == (_december(15), _december(16))
    assert dates["Mise en eau"] == (_december(17), _december(17))
    assert dates["Pose"] == (_december(18), _december(22))


def test_a_closure_on_the_way_is_skipped_and_said(office, site):
    closed = dict.fromkeys([_december(28), _december(29)], "Fermeture annuelle")
    with closures.use(lambda start, end: closures.ClosedDays(closed)):
        preview = _read(office.get(_address(site), _choice(site, "Mise en eau", _december(23))))
        assert "Fermeture annuelle" in preview
        assert "du 28.12 au 29.12" in preview
        _shift(office, site, "Mise en eau", _december(23))
    assert _dates(site)["Pose"] == (_december(24), _december(30))  # trois jours de travail


def test_a_closed_day_chosen_gives_the_next_open_one_and_says_it(office, site):
    preview = _read(office.get(_address(site), _choice(site, "Pose", _december(26))))
    assert "Samedi 26.12 est fermé : l'étape commence lundi 28.12." in preview
    _shift(office, site, "Pose", _december(26))
    assert _dates(site)["Pose"] == (_december(28), _december(30))


def test_steps_on_closed_days_find_open_days_one_after_the_other(office, site):
    """« Tous ses jours sont fermés : à déplacer » (D-684) : elles se suivent encore après."""
    names = {date(2026, 12, day): "Fermeture annuelle" for day in range(21, 32)}
    with closures.use(lambda start, end: closures.ClosedDays(names)):
        _shift(office, site, "Mise en eau", _january(4))
    dates = _dates(site)
    assert dates["Mise en eau"] == (_january(4), _january(4))
    assert dates["Pose"] == (_january(5), _january(7))


# L'aperçu ---------------------------------------------------------------------------------------


def test_the_preview_shows_each_step_before_and_after_and_writes_nothing(office, site):
    before = _dates(site)
    page = _read(office.get(_address(site), _choice(site, "Colonnes", _december(21))))
    for text in ("17.12 – 18.12.2026", "21.12 – 22.12.2026", "24.12 – 28.12.2026"):
        assert text in page
    assert "Dépose" not in page  # terminée : ni à choisir, ni à décaler
    assert _dates(site) == before


def test_without_a_preview_nothing_is_saved(office, site):
    """Sans script : le premier envoi montre l'aperçu, le second enregistre."""
    before = _dates(site)
    choice = _choice(site, "Colonnes", _december(21))
    first = office.post(_address(site), choice)
    assert first.status_code == 200
    assert "Rien n'est encore enregistré" in _read(first)
    assert _dates(site) == before
    office.post(_address(site), {**choice, "vu": _seen(first)})
    assert _dates(site)["Colonnes"] == (_december(21), _december(22))


def test_a_step_changed_since_the_preview_is_shown_again(office, login_client, direction, site):
    choice = _choice(site, "Colonnes", _december(21))
    seen = _seen(office.get(_address(site), choice))
    services.update_step(_step(site, "Pose"), actor=direction, end_date=_december(23))
    before = _dates(site)
    refused = office.post(_address(site), {**choice, "vu": seen})
    assert "Les dates ont changé depuis cet aperçu" in _read(refused)
    assert _dates(site) == before
    office.post(_address(site), {**choice, "vu": _seen(refused)})
    assert _dates(site)["Pose"] == (_december(24), _december(25))


def test_the_preview_says_who_is_away_on_the_new_days(office, bureau, technicien_b, site):
    absences.add_absence(
        worker=technicien_b,
        start_date=_december(28),
        end_date=_december(30),
        period="journee",
        reason="conge",
        actor=bureau,
    )
    page = _read(office.get(_address(site), _choice(site, "Mise en eau", _december(23))))
    assert "Attention : absence de" in page
    assert "« Pose »" in page


@pytest.mark.parametrize(
    ("debut", "message"),
    [
        ("", "Indiquez le nouveau début."),
        ("bientôt", "Date invalide."),
        ("2036-01-05", "Choisissez une date à moins d'un an du début actuel."),
    ],
)
def test_a_wrong_date_is_said_under_its_field(office, site, debut, message):
    data = {"etape": _step(site, "Pose").pk, "debut": debut}
    response = office.post(_address(site), data)
    assert response.status_code == 200
    assert message in _read(response)


def test_the_same_day_moves_nothing(office, site):
    choice = _choice(site, "Pose", _december(22))
    assert "commence déjà ce jour-là" in _read(office.get(_address(site), choice))
    before = _dates(site)
    office.post(_address(site), choice)
    assert _dates(site) == before


def test_a_finished_or_unknown_step_is_not_a_choice(office, bureau, site):
    other = make.step(make.worksite(bureau, name="Autre villa"), bureau)
    for pk in (_step(site, "Dépose").pk, other.pk, 0):
        data = {"etape": pk, "debut": _december(28).isoformat()}
        assert "Choisissez une étape de la liste." in _read(office.post(_address(site), data))


# L'équipe prévenue une fois ---------------------------------------------------------------------


def test_one_alert_per_person_with_all_her_steps(
    office, site, technicien, technicien_b, monkeypatch, django_capture_on_commit_callbacks
):
    heard = []
    monkeypatch.setattr(notify, "_listeners", [lambda changes, actor: heard.append(changes)])
    with django_capture_on_commit_callbacks(execute=True):
        _shift(office, site, "Colonnes", _december(21))
    (changes,) = heard
    assert [(change.person_id, change.kind) for change in changes] == sorted(
        [(technicien.pk, "crew_moved"), (technicien_b.pk, "crew_moved")]
    )
    facts = {change.person_id: change.facts for change in changes}
    assert facts[technicien.pk] == (
        "étape 2 « Colonnes », du 21.12 au 22.12.2026 ; étape 3 « Mise en eau », le 23.12.2026 ; "
        "étape 4 « Pose », du 24.12 au 28.12.2026"
    )
    assert facts[technicien_b.pk].startswith("étape 3 « Mise en eau »")


# Les droits -------------------------------------------------------------------------------------


def test_only_the_office_shifts(login_client, bureau, direction, technicien, technicien_b, site):
    inside = factories.subcontractor(factories.company(bureau))
    outside = factories.subcontractor(factories.company(bureau, name="Autre Exemple Sàrl"))
    step = _step(site, "Pose")
    services.update_step(step, actor=bureau, team=[*step.team.all(), inside])
    stranger = make.worksite(bureau, name="Autre villa")
    before = _dates(site)
    choice = _choice(site, "Pose", _december(28))
    for person in (direction, bureau):
        assert login_client(person).get(_address(site), choice).status_code == 200
    for guest in (inside, outside):
        activate_two_factor(guest)
    for person in (technicien, technicien_b, inside, outside):
        client = login_client(person)
        for address in (_address(site), _address(stranger)):
            assert client.get(address, choice).status_code == 403
            assert client.post(address, choice).status_code == 403
    assert _dates(site) == before


def test_the_sheet_proposes_it_to_the_office_only(office, field, bureau, technicien, site):
    link = f'href="{_address(site)}"'
    sheet = reverse("worksites:detail", args=[site.number])
    assert link in office.get(sheet).content.decode()
    assert "Décaler" not in field.get(sheet).content.decode()
    for step in site.steps.filter(done_at__isnull=True):
        make.finish(step, technicien)
    assert link not in office.get(sheet).content.decode()  # plus rien à décaler


def test_a_cancelled_or_invoiced_worksite_is_refused(office, bureau, site):
    choice = _choice(site, "Pose", _december(28))
    before = _dates(site)
    services.cancel(site, actor=bureau)
    response = office.post(_address(site), choice, follow=True)
    assert "annulé" in _read(response)
    assert _dates(site) == before


# Une fin annoncée pour les anciennes dates ------------------------------------------------------


def test_an_end_announced_before_the_new_start_is_no_longer_shown(office, bureau, site):
    guest = factories.subcontractor(factories.company(bureau))
    step = _step(site, "Pose")
    services.update_step(step, actor=bureau, team=[*step.team.all(), guest])
    services.announce_end(_step(site, "Pose"), actor=guest, end=_december(24), note="")
    sheet = reverse("worksites:detail", args=[site.number])
    assert "Fin annoncée le 24.12.2026" in _read(office.get(sheet))
    _shift(office, site, "Pose", _december(28))
    assert "Fin annoncée le 24.12.2026" not in _read(office.get(sheet)).split("Historique")[0]
