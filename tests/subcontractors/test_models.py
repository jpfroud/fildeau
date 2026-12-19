"""Modèle des sous-traitants (spec 018, T006 et T010 ; data-model.md, D-303, D-305).

Contraintes en base (rôle, entreprise, fin d'accès), clé du nom d'entreprise, entreprise jamais
supprimée, fin d'accès au jour de Genève (changement d'heure compris), filtres des comptes et
mot de passe provisoire. Comptes et entreprises fictifs.
"""

from datetime import date

import pytest
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from apps.accounts.models import Company, Role, User
from tests import factories

pytestmark = pytest.mark.django_db


# --- Contraintes des comptes -------------------------------------------------------------


@pytest.mark.parametrize(
    "missing",
    ["company", "access_ends_on", "field_work"],
    ids=["sans-entreprise", "sans-fin-d-acces", "sur-le-terrain"],
)
def test_a_subcontractor_without_company_or_end_or_with_field_work_is_refused(firm, missing):
    values = {
        "username": "sous.traitant.refuse",
        "role": Role.SOUS_TRAITANT,
        "company": firm,
        "access_ends_on": date(2027, 1, 31),
        "is_field_worker": False,
    }
    if missing == "field_work":
        values["is_field_worker"] = True
    else:
        values[missing] = None
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(**values)


@pytest.mark.parametrize("role", [Role.DIRECTION, Role.BUREAU, Role.TECHNICIEN])
def test_an_employee_never_has_a_company(firm, role):
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(username=f"employe.{role}", role=role, company=firm)


@pytest.mark.parametrize("role", [Role.DIRECTION, Role.BUREAU, Role.TECHNICIEN])
def test_an_employee_never_has_an_access_end(role):
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(username=f"employe.{role}", role=role, access_ends_on=date(2027, 1, 31))


def test_the_role_constraint_knows_the_subcontractor_and_still_refuses_an_unknown_role(
    firm, bureau
):
    sam = factories.subcontractor(firm)
    assert User.objects.get(pk=sam.pk).role == "sous_traitant"
    assert User.objects.get(pk=sam.pk).get_role_display() == "Sous-traitant"
    # Un employé (sans entreprise ni fin d'accès) : seule la contrainte des rôles peut refuser.
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.filter(pk=bureau.pk).update(role="inconnu")


def test_a_subcontractor_is_created_without_field_work(firm):
    sam = factories.subcontractor(firm)
    assert sam.is_field_worker is False
    assert sam.is_subcontractor is True


def test_the_existing_roles_are_not_subcontractors(direction, bureau, technicien):
    assert not any(user.is_subcontractor for user in (direction, bureau, technicien))


# --- Entreprises -------------------------------------------------------------------------


def test_the_name_key_is_computed_and_unique(bureau):
    first = factories.company(bureau, name="  Sanitaire Exemple SA ")
    assert first.name == "Sanitaire Exemple SA"
    assert first.name_key == "sanitaire exemple sa"
    with pytest.raises(IntegrityError), transaction.atomic():
        factories.company(bureau, name="sanitaire  EXEMPLE, SA")


@pytest.mark.parametrize("name", ["", "   ", "!!! ---"])
def test_the_name_key_is_never_empty(bureau, name):
    with pytest.raises(IntegrityError), transaction.atomic():
        factories.company(bureau, name=name)


def test_companies_are_ordered_by_their_key(bureau):
    factories.company(bureau, name="Zinguerie Exemple")
    factories.company(bureau, name="Électricité Exemple")
    factories.company(bureau, name="carrelage exemple")
    assert [c.name_key for c in Company.objects.all()] == [
        "carrelage exemple",
        "electricite exemple",
        "zinguerie exemple",
    ]


def test_the_company_of_a_subcontractor_is_never_deleted(firm):
    factories.subcontractor(firm)
    with pytest.raises(ProtectedError):
        firm.delete()
    assert Company.objects.filter(pk=firm.pk).exists()


# --- Fin d'accès au jour de Genève (D-303) -----------------------------------------------


@pytest.mark.parametrize(
    ("ends_on", "last_minute", "next_midnight"),
    [
        # Hiver (UTC + 1) : à 0 h le 1er janvier à Genève, il est encore le 31 en UTC.
        (date(2026, 12, 31), (2026, 12, 31, 23, 59), (2027, 1, 1, 0, 0)),
        # Passage à l'heure d'été (nuit du 27 au 28 mars 2027) : jour de 23 heures.
        (date(2027, 3, 28), (2027, 3, 28, 23, 59), (2027, 3, 29, 0, 0)),
        # Retour à l'heure d'hiver (nuit du 24 au 25 octobre 2026) : jour de 25 heures.
        (date(2026, 10, 25), (2026, 10, 25, 23, 59), (2026, 10, 26, 0, 0)),
        (date(2026, 10, 24), (2026, 10, 24, 23, 59), (2026, 10, 25, 0, 0)),
    ],
    ids=["31-decembre", "heure-d-ete", "heure-d-hiver", "veille-heure-d-hiver"],
)
def test_access_stays_open_the_whole_last_day_in_geneva(
    geneva, firm, ends_on, last_minute, next_midnight
):
    sam = factories.subcontractor(firm, ends_on=ends_on)
    geneva.set(*last_minute)
    assert sam.access_open() is True
    geneva.set(*next_midnight)
    assert sam.access_open() is False


def test_access_reads_the_given_day(firm):
    sam = factories.subcontractor(firm, ends_on=date(2027, 1, 31))
    assert sam.access_open(date(2027, 1, 31)) is True
    assert sam.access_open(date(2027, 2, 1)) is False


def test_an_employee_access_is_always_open(geneva, direction, bureau, technicien):
    geneva.set(2030, 1, 1, 0, 0)
    assert all(user.access_open() for user in (direction, bureau, technicien))


# --- Filtres des comptes -----------------------------------------------------------------


@pytest.fixture
def accounts(direction, bureau, technicien, firm):
    today = date(2027, 1, 15)
    return {
        "today": today,
        "employees": {direction, bureau, technicien},
        "open": factories.subcontractor(firm, ends_on=today),
        "ended": factories.subcontractor(firm, ends_on=date(2027, 1, 14)),
        "inactive": factories.subcontractor(firm, ends_on=date(2027, 6, 30), is_active=False),
    }


def test_with_open_access_drops_only_the_ended_subcontractors(accounts):
    found = set(User.objects.with_open_access(accounts["today"]))
    assert found == accounts["employees"] | {accounts["open"], accounts["inactive"]}


def test_reachable_drops_the_inactive_accounts_and_the_ended_subcontractors(accounts, make_user):
    gone = make_user("ancien.employe.test", role="technicien", is_active=False)
    found = set(User.objects.reachable(accounts["today"]))
    assert found == accounts["employees"] | {accounts["open"]}
    assert gone not in found


def test_staff_never_counts_a_subcontractor(accounts):
    assert set(User.objects.staff()) == accounts["employees"]
    assert set(User.objects.filter(is_active=True).staff()) == accounts["employees"]


# --- Mot de passe provisoire (T010, revue R1) --------------------------------------------


def test_a_provisional_password_must_be_changed_and_closes_the_sessions(geneva, firm):
    sam = factories.subcontractor(firm, password="ancien-mot-de-passe-fictif")
    moment = geneva.set(2027, 1, 15, 10, 30)
    sam.set_provisional_password("provisoire-fictif-2027")
    sam.refresh_from_db()
    assert sam.check_password("provisoire-fictif-2027")
    assert not sam.check_password("ancien-mot-de-passe-fictif")
    assert sam.must_change_password is True
    assert sam.sessions_revoked_at == moment
