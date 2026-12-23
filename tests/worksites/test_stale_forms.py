"""Deux personnes corrigent le même chantier (recette du 22.12.2026, R31-9 ; D-661, D-671) : la
deuxième n'écrase jamais la première en silence.

Le Bureau passait le devis à 12'500, la Direction changeait ensuite un téléphone sur sa page déjà
ouverte : le devis revenait à 12'000, sans un mot. Chaque page qui corrige quelque chose de déjà
enregistré a ici son cas ; la règle elle-même est dans ``tests/core/test_seen.py``. Comptes et
données fictifs.
"""

import re
from datetime import timedelta
from decimal import Decimal
from html import escape

import pytest
from django.db import transaction
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.core.seen import LATEST
from apps.directory.models import Requester
from apps.worksites import extras, files, finance, notify, services, usual
from apps.worksites.models import Deposit, ExtraWorkState, LabourCost
from tests import factories
from tests import files as test_files
from tests.locks import race
from tests.seen import opened, second_one_is_told
from tests.subcontractors.conftest import activate_two_factor
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def boss(login_client, direction):
    """La deuxième personne : la Direction, connectée de son côté."""
    return login_client(direction)


@pytest.fixture
def site(bureau, technicien):
    with transaction.atomic():  # l'essai des deux envois au même instant n'en a pas
        return make.worksite(bureau, team=[technicien], contact_phone="000 000 00 01")


@pytest.fixture
def step(site, bureau, technicien):
    start = make.today() + timedelta(days=3)
    with transaction.atomic():
        return make.step(site, bureau, start=start, team=[technicien])


def _sheet(site) -> str:
    return reverse("worksites:edit", args=[site.number])


def _step(step) -> str:
    return reverse("worksites:step_edit", args=[step.worksite.number, step.pk])


def _journal(action: str) -> list[str]:
    found = AuditEntry.objects.filter(action=action).order_by("at", "id")
    return [entry.field for entry in found]


def _seen(client, page_url: str, action: str) -> str:
    """L'empreinte cachée d'un petit formulaire de la fiche, celui qui envoie à ``action``."""
    page = client.get(page_url).content.decode()
    form = re.search(rf'<form[^>]*action="{re.escape(action)}"[^>]*>(.*?)</form>', page, re.S)
    assert form, action
    field = re.search(r'<input[^>]*name="seen"[^>]*>', form[1])
    assert field and 'type="hidden"' in field[0], action
    return re.search(r'value="([^"]+)"', field[0])[1]


# Fiche du chantier --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "other", "label"),
    [
        # Le constat : le devis corrigé par l'un, le téléphone par l'autre.
        ({"quote_amount": "12'500.00"}, {"contact_phone": "000 000 00 02"}, "Montant du devis"),
        ({"contact_phone": "000 000 00 02"}, {"quote_amount": "12'500.00"}, "Téléphone"),
        ({"hours_budget": "80"}, {"name": "Villa des Essais, étage"}, "Budget d'heures"),
        ({"team": []}, {"contact_name": "Concierge Essai"}, "Équipe par défaut"),
    ],
)
def test_the_second_person_never_overwrites_the_sheet(office, boss, site, change, other, label):
    url = _sheet(site)
    second_one_is_told(office, boss, url, change=change, other=other, label=label)
    now = opened(office, url)
    for name, value in change.items():
        assert now.get(name, []) == value or value == str(now[name])
    for name, value in other.items():
        assert now.get(name) != value
    assert _journal("worksite.update") == list(change)


def test_another_client_or_place_is_named_in_the_message(office, boss, site):
    """Le client et le lieu n'ont pas de libellé de champ : la page les nomme quand même."""
    client, place = factories.requester(name="Client Deux"), factories.building(number="99")
    change = {"requester_id": client.pk, "building_id": place.pk}
    other = {"contact_phone": "000 000 00 02"}
    page = second_one_is_told(
        office, boss, _sheet(site), change=change, other=other, label="Client"
    )
    assert "(Client, Lieu)" in page


def test_a_client_typed_on_a_refused_sheet_is_not_left_in_the_directory(office, boss, site):
    """« Rien n'est enregistré » vaut aussi pour le client saisi sur cette fiche."""
    url = _sheet(site)
    data = opened(boss, url)
    office.post(url, opened(office, url) | {"name": "Villa des Essais, étage"})
    before = Requester.objects.count()
    typed = {"requester_id": "", "requester_name": "Client Nouveau", "requester_kind": "prive"}
    response = boss.post(url, data | typed)
    assert response.status_code == 200 and LATEST in response.content.decode()
    assert Requester.objects.count() == before


def test_a_step_or_an_invoice_noted_meanwhile_does_not_refuse_the_sheet(office, bureau, site):
    """Seul ce que cette page porte compte : une étape finie ou une facture notée, non."""
    url = _sheet(site)
    data = opened(office, url)
    make.finish(make.step(site, bureau), bureau)
    services.set_invoice(site, "FA-1", actor=bureau)
    assert office.post(url, data | {"contact_phone": "000 000 00 02"}).status_code == 302


def test_a_new_worksite_opened_with_starting_values_is_created(office, site):
    """À la création rien n'est encore enregistré : aucune empreinte, aucun refus."""
    url = reverse("worksites:create")
    page = office.get(url, {"nom": "Atelier Essai", "devis": "DEV-9"}).content.decode()
    assert 'name="seen"' not in page
    data = {"name": "Autre nom", "requester_id": site.requester_id}
    assert office.post(url, data | {"building_id": site.building_id}).status_code == 302


# Étape --------------------------------------------------------------------------------------


def test_the_second_person_never_overwrites_the_step(
    office, boss, step, monkeypatch, django_capture_on_commit_callbacks
):
    """Le constat : la fin avancée par l'un, le nom changé par l'autre ; l'ouvrier n'est prévenu
    que du vrai changement."""
    heard = []
    monkeypatch.setattr(notify, "_listeners", [lambda changes, actor: heard.append(changes)])
    moved = (step.start_date + timedelta(days=14)).isoformat()
    with django_capture_on_commit_callbacks(execute=True):
        second_one_is_told(
            office,
            boss,
            _step(step),
            change={"start_date": moved, "end_date": moved},
            other={"label": "Dépose complète"},
            label="Début, Fin",
        )
    step.refresh_from_db()
    assert (step.label, step.start_date.isoformat()) == ("Gros œuvre", moved)
    assert _journal("worksite.step_update") == ["start_date", "end_date"]
    assert len(heard) == 1


def test_the_second_person_never_overwrites_the_hours_of_the_step(office, boss, step):
    second_one_is_told(
        office,
        boss,
        _step(step),
        change={"slot": "matin"},
        other={"label": "Dépose complète"},
        label="Moment",
    )
    step.refresh_from_db()
    assert step.slot == "matin"


@pytest.mark.django_db(transaction=True)
def test_two_steps_saved_at_the_same_moment_never_erase_each_other(office, boss, step):
    """Le deuxième envoi attend le verrou du chantier, puis lit ce que le premier a enregistré."""
    url = _step(step)
    first, second = opened(office, url), opened(boss, url)
    end = (step.end_date + timedelta(days=2)).isoformat()
    outcome = race(
        lambda: office.post(url, first | {"end_date": end}).status_code,
        lambda: boss.post(url, second | {"label": "Dépose complète"}).status_code,
    )
    assert outcome == {"first": 302, "second": 200}
    step.refresh_from_db()
    assert (step.label, step.end_date.isoformat()) == ("Gros œuvre", end)


def test_the_second_person_never_overwrites_the_announced_end(login_client, bureau, site):
    firm = factories.company(bureau)
    first, second = factories.subcontractor(firm), factories.subcontractor(firm)
    for person in (first, second):
        activate_two_factor(person)
    step = make.step(site, bureau, label="Carrelage", team=[first, second])
    url = reverse("worksites:step_announce", args=[site.number, step.pk])
    end = make.today() + timedelta(days=5)
    second_one_is_told(
        login_client(first),
        login_client(second),
        url,
        change={"fin": end.isoformat()},
        other={"fin": (end + timedelta(days=4)).isoformat()},
        label="Fin prévue de vos travaux",
    )
    step.refresh_from_db()
    assert (step.announced_end, step.announced_by_id) == (end, first.pk)


# Document -----------------------------------------------------------------------------------


def test_the_second_person_never_overwrites_the_document(office, boss, bureau, site):
    document = files.add_document(
        site,
        test_files.pdf("schema.pdf"),
        actor=bureau,
        kind="document",
        label="",
        has_prices=False,
        team_visible=False,
    )
    second_one_is_told(
        office,
        boss,
        reverse("worksites:document_edit", args=[site.number, document.pk]),
        change={"visibility": "equipe"},
        other={"label": "Schéma"},
        label="Visibilité",
    )
    document.refresh_from_db()
    assert (document.label, document.team_visible) == ("", True)


# Travail supplémentaire ---------------------------------------------------------------------


def test_the_second_person_never_reverses_a_decision_unseen(office, boss, site, technicien):
    work = extras.add(site, actor=technicien, text="Pose d'un siphon")
    sheet = reverse("worksites:detail", args=[site.number])
    classify = reverse("worksites:extra_classify", args=[site.number, work.pk])
    seen = _seen(boss, sheet, classify)
    office.post(classify, {"state": "billable", "seen": _seen(office, sheet, classify)})

    response = boss.post(classify, {"state": "not_billable", "seen": seen}, follow=True)

    said = "Quelqu'un vient de classer ce travail « À facturer » : rien n'est changé."
    assert escape(said) in response.content.decode()
    work.refresh_from_db()
    assert work.state == ExtraWorkState.BILLABLE
    # Le même choix que la première personne n'efface rien : il passe.
    assert boss.post(classify, {"state": "billable", "seen": seen}).status_code == 302
    # Depuis la fiche à jour, la décision se change en connaissance de cause.
    boss.post(classify, {"state": "not_billable", "seen": _seen(boss, sheet, classify)})
    work.refresh_from_db()
    assert work.state == ExtraWorkState.NOT_BILLABLE


def test_a_work_classified_meanwhile_is_not_removed_by_the_office(office, bureau, site):
    work = extras.add(site, actor=bureau, text="Pose d'un siphon")
    sheet = reverse("worksites:detail", args=[site.number])
    remove = reverse("worksites:extra_remove", args=[site.number, work.pk])
    seen = _seen(office, sheet, remove)
    extras.classify(work, ExtraWorkState.BILLABLE, actor=bureau)
    response = office.post(remove, {"seen": seen}, follow=True)
    assert "Quelqu&#x27;un vient de classer ce travail" in response.content.decode()
    work.refresh_from_db()
    assert work.removed_at is None
    office.post(remove, {"seen": _seen(office, sheet, remove)})
    work.refresh_from_db()
    assert work.removed_at is not None


def test_the_team_gets_no_mark_of_a_state_it_may_not_read(field, technicien, bureau, site):
    """Le terrain n'apprend jamais l'état d'un travail (D-330) : son retrait refusé garde sa
    phrase, et la page n'a aucune empreinte qui changerait avec l'état."""
    work = extras.add(site, actor=technicien, text="Pose d'un siphon")
    page = field.get(reverse("worksites:detail", args=[site.number])).content.decode()
    assert 'name="seen"' not in page
    extras.classify(work, ExtraWorkState.BILLABLE, actor=bureau)
    remove = reverse("worksites:extra_remove", args=[site.number, work.pk])
    said = field.post(remove, follow=True).content.decode()
    assert escape(extras.NO_LONGER_REMOVABLE) in said and "classer" not in said


# Acompte et facture -------------------------------------------------------------------------


def test_a_deposit_noted_meanwhile_is_not_noted_twice(office, boss, site):
    """Deux personnes notent le même acompte : la deuxième voit d'abord celui de la première."""
    url = reverse("worksites:deposit_add", args=[site.number])
    page = second_one_is_told(
        office,
        boss,
        url,
        change={"amount": "3'000.00", "reference": "AC-1"},
        other={"amount": "3'000.00", "reference": "AC-01"},
        label="(Déjà versé)",
    )
    assert "<dt>Déjà versé</dt><dd>CHF 3&#x27;000.00</dd>" in page
    assert Deposit.objects.count() == 1
    # C'en était bien un autre : depuis la page à jour, il passe.
    assert boss.post(url, opened(boss, url) | {"amount": "3'000.00"}).status_code == 302
    assert Deposit.objects.count() == 2


def test_a_deposit_removed_meanwhile_is_also_told(office, bureau, site):
    deposit = finance.add_deposit(site, actor=bureau, amount=Decimal("10.00"), day=make.today())
    url = reverse("worksites:deposit_add", args=[site.number])
    data = opened(office, url)
    finance.remove_deposit(deposit, actor=bureau)
    response = office.post(url, data | {"amount": "10"})
    assert response.status_code == 200 and LATEST in response.content.decode()
    del data["seen"]  # une page ouverte avant la mise en ligne (D-071)
    assert office.post(url, data | {"amount": "10"}).status_code == 302


def test_a_page_left_open_until_tomorrow_still_adds_its_deposit(office, site, monkeypatch):
    """Le jour proposé change à minuit : ce n'est pas la correction de quelqu'un."""
    url = reverse("worksites:deposit_add", args=[site.number])
    data = opened(office, url)
    tomorrow = make.today() + timedelta(days=1)
    monkeypatch.setattr("apps.worksites.views_finance.timezone.localdate", lambda: tomorrow)
    assert office.post(url, data | {"amount": "10"}).status_code == 302


@pytest.mark.parametrize(
    ("page_name", "sent_to"),
    [("worksites:detail", "worksites:invoice"), ("worksites:recap", "worksites:recap")],
)
def test_the_second_person_never_overwrites_the_invoice(
    office, boss, bureau, site, step, page_name, sent_to
):
    make.finish(step, bureau)
    page = reverse(page_name, args=[site.number])
    invoice = reverse(sent_to, args=[site.number])
    seen = _seen(boss, page, invoice)
    first = {"invoice_reference": "FA-1", "seen": _seen(office, page, invoice)}
    office.post(invoice, first)

    response = boss.post(invoice, {"invoice_reference": "FA-2", "seen": seen}, follow=True)

    said = "Quelqu'un vient de noter la facture « FA-1 » : « FA-2 » n'est pas enregistrée."
    assert escape(said) in response.content.decode()
    site.refresh_from_db()
    assert site.invoice_reference == "FA-1"
    boss.post(invoice, {"invoice_reference": "FA-2", "seen": _seen(boss, page, invoice)})
    site.refresh_from_db()
    assert site.invoice_reference == "FA-2"


# Paramètres ---------------------------------------------------------------------------------


def test_the_second_person_never_overwrites_the_usual_steps(office, boss):
    second_one_is_told(
        office,
        boss,
        reverse("usual_steps:settings"),
        change={"labels": "Dépose\nFinitions"},
        other={"labels": "Colonnes"},
        label="Étapes habituelles",
    )
    assert usual.labels() == ["Dépose", "Finitions"]


def test_the_second_person_never_overwrites_the_hourly_cost(login_client, make_user, boss):
    other = make_user("direction.b.test", role="direction")
    finance.set_rate(Decimal("60.00"), actor=other)
    second_one_is_told(
        login_client(other),
        boss,
        reverse("hourly_cost:settings"),
        change={"hourly_rate": "65.00", "confirmed": "65.00"},
        other={"hourly_rate": "70.00", "confirmed": "70.00"},
        label="Coût horaire moyen",
    )
    assert LabourCost.objects.get().hourly_rate == Decimal("65.00")
