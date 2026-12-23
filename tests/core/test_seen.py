"""Deux personnes corrigent la même fiche (``apps/core/seen.py``, D-661 ; recette du 22.12.2026).

La deuxième envoyait toute sa page : la correction de la première disparaissait sans un mot. Une
fiche porte maintenant l'empreinte de ce qu'elle montrait. Les fiches du Répertoire servent
d'exemple ; les autres pages ont leur cas auprès de leurs essais (``tests/seen.py``). Données
fictives.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.messages import get_messages
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.core.seen import LATEST, _mark, _plain
from apps.directory.models import Building, Person, Requester
from tests import factories
from tests.locks import race
from tests.seen import opened, second_one_is_told

PHONE, EMAIL = "000 111 22 33", "accueil@exemple.invalid"


@pytest.fixture
def two(login_client, bureau, direction):
    """Le Bureau et la Direction, chacun dans son navigateur."""
    return login_client(bureau), login_client(direction)


def _page(kind: str, bureau) -> tuple[str, dict, dict, str]:
    """Une page de correction du Répertoire : adresse, première et deuxième correction, champ."""
    if kind == "client":
        found = factories.requester()
        url = reverse("directory:requester_update", args=[found.pk])
        return url, {"phone": PHONE}, {"email": EMAIL}, "Téléphone"
    if kind == "immeuble":
        found = factories.building()
        url = reverse("directory:building_update", args=[found.pk])
        return url, {"postal_code": "1299"}, {"city": "Exempleville-le-Haut"}, "NPA"
    if kind == "logement":
        found = factories.location()
        url = reverse("directory:location_update", args=[found.pk])
        return url, {"floor": "4"}, {"designation": "C"}, "Étage"
    if kind == "personne":
        found = factories.person()
        url = reverse("directory:person_update", args=[found.pk])
        return url, {"phone": PHONE}, {"email": EMAIL}, "Téléphone"
    if kind == "sous-traitant":  # D-825
        found = factories.subcontractor(factories.company(bureau))
        url = reverse("subcontractors:edit", args=[found.pk])
        return url, {"telephone": PHONE}, {"email": EMAIL}, "Téléphone"
    found = factories.company(bureau)
    url = reverse("directory:company_update", args=[found.pk])
    return url, {"telephone": PHONE}, {"email": EMAIL}, "Téléphone"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "kind", ["client", "immeuble", "logement", "personne", "entreprise", "sous-traitant"]
)
def test_the_second_correction_never_erases_the_first(two, bureau, kind):
    url, change, other, label = _page(kind, bureau)

    second_one_is_told(*two, url, change=change, other=other, label=label)

    now = opened(two[0], url)
    assert {name: now[name] for name in change} == change  # la première correction est restée
    for name, value in other.items():
        assert now.get(name) != value  # rien de la deuxième n'est enregistré


@pytest.mark.django_db
def test_reopened_the_page_saves_the_second_correction_too(two, bureau):
    url, change, other, _ = _page("client", bureau)
    page = second_one_is_told(*two, url, change=change, other=other, label="Téléphone")
    assert f'<a href="">{LATEST}</a>' in page

    assert two[1].post(url, opened(two[1], url) | other).status_code == 302

    found = Requester.objects.get()
    assert (found.phone, found.email) == (PHONE, EMAIL)


@pytest.mark.django_db
def test_a_second_press_or_the_same_correction_passes(two, bureau):
    """Rien ne serait effacé : le deuxième envoi dit seulement que rien n'a changé."""
    url, change, _, _ = _page("client", bureau)
    first, second = two
    data, same = opened(first, url), opened(second, url)
    first.post(url, data | change)

    for client, sent in ((first, data), (second, same)):
        response = client.post(url, sent | change)
        assert response.status_code == 302
        said = [str(message) for message in get_messages(response.wsgi_request)]
        assert "Aucune modification." in said
    assert AuditEntry.objects.filter(object_type="requester").count() == 1


@pytest.mark.django_db
def test_a_change_elsewhere_on_the_sheet_only_names_what_would_be_lost(two, bureau):
    url, change, other, _ = _page("client", bureau)
    page = second_one_is_told(*two, url, change=change, other=other, label="(Téléphone)")
    assert "E-mail)" not in page


@pytest.mark.django_db
def test_a_page_opened_before_the_update_still_saves(two, bureau):
    """D-071 : pas d'empreinte dans une page déjà ouverte ; sa saisie passe comme avant."""
    url, change, other, _ = _page("client", bureau)
    data = opened(two[1], url)
    two[0].post(url, opened(two[0], url) | change)
    del data["seen"]

    assert two[1].post(url, data | other).status_code == 302
    assert Requester.objects.get().email == EMAIL


@pytest.mark.django_db
def test_a_refused_entry_keeps_the_mark_of_the_opening(two, bureau):
    """La saisie refusée se renvoie telle quelle : elle est refusée de nouveau, jamais écrite."""
    url, change, other, _ = _page("client", bureau)
    first, second = two
    data = opened(second, url)
    first.post(url, opened(first, url) | change)

    page = second.post(url, data | other).context["form"]
    again = second.post(url, data | other | {"seen": page["seen"].value()})

    assert again.status_code == 200
    assert Requester.objects.get().phone == PHONE


@pytest.mark.django_db
def test_the_page_never_shows_what_a_mark_stands_for(two, bureau):
    url, _, _, _ = _page("client", bureau)
    marks = dict(part.split(":") for part in opened(two[0], url)["seen"].split())
    assert set(marks) == {"kind", "name", "phone", "email", "address", "notes"}
    assert all(len(mark) == 12 for mark in marks.values())
    assert _mark("phone", "1") != _mark("notes", "1")  # deux champs égaux ne se reconnaissent pas


@pytest.mark.django_db(transaction=True)
def test_two_corrections_at_the_same_moment_never_erase_each_other(two, bureau):
    """Le deuxième envoi attend le verrou du premier, puis lit ce qu'il a enregistré."""
    url, change, other, _ = _page("client", bureau)
    first, second = two
    data_first, data_second = opened(first, url), opened(second, url)

    outcome = race(
        lambda: first.post(url, data_first | change).status_code,
        lambda: second.post(url, data_second | other).status_code,
    )

    assert outcome == {"first": 302, "second": 200}
    found = Requester.objects.get()
    assert (found.phone, found.email) == (PHONE, "")


def test_a_value_is_always_written_the_same_way():
    assert _plain(None) == _plain("") == ""
    assert _plain(date(2026, 12, 22)) == "2026-12-22"
    assert _plain(Decimal("12.50")) == "12.50"
    assert _plain([3, 1]) == _plain((1, 3)) == "1\n3"
    assert _plain({"b": 2, "a": None}) == "a=\nb=2"
    assert _plain(Building(pk=7)) == _plain(Person(pk=7)) == "7"
