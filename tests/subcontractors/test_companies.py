"""Écritures des entreprises (spec 018, T009 ; FR-006, R7 de la revue technique, D-305).

``Company.objects.for_name`` crée l'entreprise ou reprend celle dont le nom a la même clé,
y compris quand deux créations simultanées butent sur l'unicité ; ``company.update_from``
recalcule la clé et refuse le nom d'une autre entreprise. Chaque écriture passe au journal.
Entreprises fictives.
"""

import pytest
from django.core.exceptions import ValidationError

from apps.accounts.models import COMPANY_NAME_EMPTY, COMPANY_NAME_TAKEN, Company
from apps.core.models import AuditEntry
from tests import factories
from tests.locks import race


@pytest.mark.django_db
def test_a_new_name_creates_the_company_and_logs_it(bureau):
    company = Company.objects.for_name("  Sanitaire Exemple SA ", "Sanitaire", actor=bureau)
    assert (company.name, company.name_key, company.trade) == (
        "Sanitaire Exemple SA",
        "sanitaire exemple sa",
        "Sanitaire",
    )
    assert company.created_by == bureau
    entry = AuditEntry.objects.get(action="company.create")
    assert (entry.actor, entry.object_type, entry.object_id, entry.new_value) == (
        bureau,
        "company",
        str(company.pk),
        "Sanitaire Exemple SA",
    )


@pytest.mark.django_db
def test_a_name_with_the_same_key_reuses_the_company(bureau, direction):
    known = Company.objects.for_name("sanitaire exemple", "Sanitaire", actor=bureau)
    again = Company.objects.for_name("Sanitaire  Exemple", "Chauffage", actor=direction)
    assert again.pk == known.pk
    assert again.trade == "Sanitaire"  # l'entreprise reprise garde ses données
    assert Company.objects.count() == 1
    assert AuditEntry.objects.filter(action="company.create").count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize("name", ["", "   ", "--- !!"])
def test_a_name_without_letters_is_refused(bureau, name):
    with pytest.raises(ValidationError) as refused:
        Company.objects.for_name(name, actor=bureau)
    assert refused.value.messages == [COMPANY_NAME_EMPTY]
    assert not Company.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_creations_of_the_same_name_make_one_company(bureau, direction):
    outcomes = race(
        lambda: Company.objects.for_name("Carrelage Exemple Sàrl", actor=bureau).pk,
        lambda: Company.objects.for_name("carrelage exemple sarl", actor=direction).pk,
    )
    company = Company.objects.get()
    assert outcomes == {"first": company.pk, "second": company.pk}
    assert company.name == "Carrelage Exemple Sàrl"
    assert AuditEntry.objects.filter(action="company.create").count() == 1


@pytest.mark.django_db
def test_an_update_recomputes_the_key_and_logs_the_changed_fields(bureau, direction):
    company = factories.company(bureau, name="Sanitaire Exemple SA", trade="Sanitaire")
    changed = company.update_from(
        {"name": "Sanitaire Exemple Genève SA", "trade": "Sanitaire", "phone": "000 000 00 01"},
        actor=direction,
    )
    assert changed == ["name", "phone"]
    company.refresh_from_db()
    assert company.name_key == "sanitaire exemple geneve sa"
    assert company.phone == "000 000 00 01"
    entry = AuditEntry.objects.get(action="company.update")
    assert (entry.actor, entry.object_id, entry.field) == (
        direction,
        str(company.pk),
        "name, phone",
    )


@pytest.mark.django_db
def test_an_update_without_change_writes_nothing(bureau):
    company = factories.company(bureau, name="Sanitaire Exemple SA", trade="Sanitaire")
    assert (
        company.update_from({"name": " Sanitaire Exemple SA ", "trade": "Sanitaire"}, actor=bureau)
        == []
    )
    assert not AuditEntry.objects.filter(action="company.update").exists()


@pytest.mark.django_db
def test_the_name_of_another_company_is_refused_and_nothing_changes(bureau):
    factories.company(bureau, name="Carrelage Exemple Sàrl")
    company = factories.company(bureau, name="Sanitaire Exemple SA", trade="Sanitaire")
    with pytest.raises(ValidationError) as refused:
        company.update_from({"name": "CARRELAGE exemple sarl", "trade": "Carrelage"}, actor=bureau)
    assert refused.value.message_dict == {"name": [COMPANY_NAME_TAKEN]}
    # L'objet en mémoire n'a pas pris les valeurs refusées (la page peut le montrer tel quel).
    assert (company.name, company.trade) == ("Sanitaire Exemple SA", "Sanitaire")
    company.refresh_from_db()
    assert (company.name, company.name_key) == ("Sanitaire Exemple SA", "sanitaire exemple sa")
    assert not AuditEntry.objects.filter(action="company.update").exists()


@pytest.mark.django_db
def test_an_update_to_a_name_without_letters_is_refused(bureau):
    company = factories.company(bureau, name="Sanitaire Exemple SA")
    with pytest.raises(ValidationError) as refused:
        company.update_from({"name": "  ...  "}, actor=bureau)
    assert refused.value.message_dict == {"name": [COMPANY_NAME_EMPTY]}
    assert company.name == "Sanitaire Exemple SA"
