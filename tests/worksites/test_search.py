"""Groupe « Chantiers » de la recherche globale et liste des chantiers (lot F8, T038).

Même règle que la liste sur « Tous » : chaque mot est un morceau du nom, du numéro, de la rue ou
de la localité, ou le début du numéro de rue ou du NPA ; pour le bureau seulement, aussi du client,
du devis ou de la facture (R36-1, R38-11, D-678). Accents ignorés ; le nombre du groupe est celui
de la liste. Données fictives seulement.
"""

import re
from urllib.parse import urlencode

import pytest
from django.urls import reverse

from apps.core import search
from apps.worksites import services
from tests import factories
from tests.pages import without_random_values as pages_without_random
from tests.subcontractors.conftest import activate_two_factor
from tests.worksites import make

pytestmark = pytest.mark.django_db

LIST = reverse("worksites:list")


def _group(user, text):
    return dict(search.providers())["chantiers"].search(user, text)


def _listed(client, text) -> set[str]:
    page = client.get(LIST, {"etat": "tous", "q": text}).content.decode()
    return set(re.findall(r'class="ws-row" href="/chantiers/([^/"]+)/"', page))


@pytest.mark.parametrize("typed", ["pâquis", "PAQUIS", "aquis", "essai pâq"])
def test_accents_are_ignored_in_the_list_and_the_group(office, bureau, typed):
    found = make.worksite(bureau, name="Villa des Pâquis")
    assert found.number in _listed(office, typed)
    (hit,) = _group(bureau, typed).hits
    assert hit.title == f"{found.number} · Villa des Pâquis"


def test_the_group_counts_like_the_list(office, bureau):
    for index in range(12):
        make.worksite(bureau, name=f"Immeuble Témoin {index}")
    make.worksite(bureau, name="Autre maison")
    group = _group(bureau, "temoin")
    assert group.total == len(_listed(office, "temoin")) == 12
    assert len(group.hits) == search.SHOWN
    assert group.more_url == f"{LIST}?{urlencode({'etat': 'tous', 'q': 'temoin'})}"


def test_a_hit_shows_the_place_and_the_client_to_the_office(bureau):
    found = make.worksite(bureau, name="Villa Témoin")
    (hit,) = _group(bureau, "temoin").hits
    assert hit.detail == f"{make.STREET} {found.building.number}, {make.CITY} · {make.CLIENT}"
    assert hit.url == reverse("worksites:detail", args=[found.number])
    assert hit.icon == "i-helmet"


def test_cancelled_worksites_come_last_and_say_so(bureau):
    cancelled = make.worksite(bureau, name="Villa Témoin annulée")
    services.cancel(cancelled, actor=bureau)
    make.worksite(bureau, name="Villa Témoin active")
    hits = _group(bureau, "temoin").hits
    assert [hit.title.split(" · ")[1] for hit in hits] == [
        "Villa Témoin active",
        "Villa Témoin annulée",
    ]
    assert hits[1].detail.endswith("annulé")


def test_the_field_worker_never_searches_by_the_client(bureau, technicien):
    """Le fournisseur suit les droits de la liste : ses chantiers seulement, sans le client."""
    mine = make.worksite(bureau, name="Villa Témoin", team=[technicien])
    make.worksite(bureau, name="Villa Témoin ailleurs")
    (hit,) = _group(technicien, "temoin").hits
    assert hit.url == reverse("worksites:detail", args=[mine.number])
    assert make.CLIENT not in hit.detail
    assert _group(technicien, "chantier essai") is None  # le nom du client


def test_one_query_for_the_group(bureau, django_assert_num_queries):
    make.worksite(bureau, name="Villa Témoin")
    with django_assert_num_queries(1):
        _group(bureau, "temoin")


# L'adresse entière, le devis et la facture (R36-1, R38-11, D-678) ---------------------------


@pytest.fixture
def invoiced(bureau, technicien):
    """Un chantier facturé d'une vraie forme : devis, facture et adresse complète, plus un autre
    chantier du même client, dans la même rue."""
    client = factories.requester(name="Gérance Fictive Sàrl")
    street = {"street": "Rue de l'Exemple", "postal_code": "1000", "city": "Exempleville"}
    found = services.create_worksite(
        actor=bureau,
        name="Villa des Exemples",
        requester=client,
        building=factories.building(number="12", **street),
        team=[technicien],
        quote_reference="DE-2026-0147",
    )
    make.finish(make.step(found, bureau, team=[technicien]), bureau)
    services.set_invoice(found, "RE-2027-0031", actor=bureau)
    services.create_worksite(
        actor=bureau,
        name="Villa des Modèles",
        requester=client,
        building=factories.building(number="4", **street),
        team=[technicien],
        quote_reference="DE-2026-0148",
    )
    return found


ADDRESSES = (
    "Rue de l'Exemple 12",
    "Exemple 12",
    "12 exemple",
    "1000 Exempleville 12",
    "Rue de l’Exemple 12, 1000 Exempleville",  # l'apostrophe du clavier de l'iPhone
    "exempleville rue 12",
)


@pytest.mark.parametrize("typed", ADDRESSES)
def test_the_whole_address_finds_the_worksite_in_any_order(office, field, invoiced, typed):
    assert _listed(office, typed) == {invoiced.number}
    assert _listed(field, typed) == {invoiced.number}


@pytest.mark.parametrize("typed", ADDRESSES)
def test_the_top_search_reads_the_same_address(bureau, invoiced, typed):
    (hit,) = _group(bureau, typed).hits
    assert hit.url == reverse("worksites:detail", args=[invoiced.number])


def test_the_client_and_the_number_mix_with_the_address(office, invoiced):
    assert _listed(office, "gerance exemple 12") == {invoiced.number}
    assert _listed(office, f"{invoiced.number} fictive") == {invoiced.number}
    assert len(_listed(office, "1000 Exempleville")) == 2


def test_a_house_number_or_a_postal_code_is_read_from_its_start(bureau, invoiced):
    """« 000 » n'est pas la fin de « 1000 » ; le numéro du chantier, lui, se lit partout."""
    assert _group(bureau, "000 Exempleville") is None
    assert _group(bureau, "100 Exempleville").total == 2


@pytest.mark.parametrize("typed", ["RE-2027-0031", "re-2027-0031", "2027-0031", "DE-2026-0147"])
def test_the_office_finds_the_quote_and_the_invoice(office, bureau, invoiced, typed):
    assert _listed(office, typed) == {invoiced.number}
    (hit,) = _group(bureau, typed).hits
    assert hit.url == reverse("worksites:detail", args=[invoiced.number])
    said = "facture RE-2027-0031" if "2027" in typed else "devis DE-2026-0147"
    assert hit.detail.endswith(f" · {said}")


def test_a_search_in_the_active_ones_leads_to_the_worksite_found_elsewhere(office, invoiced):
    """La liste s'ouvre sur « Actifs » : un chantier facturé n'y est pas, la page le dit."""
    page = office.get(LIST, {"q": "RE-2027-0031"}).content.decode()
    said = "Aucun chantier ne correspond à «&nbsp;RE-2027-0031&nbsp;» dans «&nbsp;Actifs&nbsp;»."
    assert said in page
    assert 'href="?etat=tous&amp;q=RE-2027-0031"' in page
    assert "1 chantier" in page
    nothing = office.get(LIST, {"q": "RE-2027-9999"}).content.decode()
    assert "?etat=tous&amp;q=RE-2027-9999\">Voir" not in nothing
    assert "Aucun chantier ne correspond à «&nbsp;RE-2027-9999&nbsp;»." in nothing


def test_the_reference_is_written_only_when_it_was_searched(bureau, invoiced):
    hits = _group(bureau, "villa des").hits
    assert len(hits) == 2
    assert not any("devis" in hit.detail or "facture" in hit.detail for hit in hits)


@pytest.mark.parametrize("typed", ["RE-2027-0031", "DE-2026-0147", "2027-0031", "0147"])
def test_the_field_never_finds_a_quote_nor_an_invoice(field, technicien, invoiced, typed):
    """D-221 : rien ne sort, et la page est la même que pour un numéro qui n'existe pas."""
    unknown = "9" * len(typed)
    pages = []
    for text in (typed, unknown):
        assert _listed(field, text) == set()
        assert _group(technicien, text) is None
        for url in (LIST, reverse("search")):
            page = field.get(url, {"q": text}).content.decode()
            pages.append(pages_without_random(page).replace(text, "?"))
    assert pages[:2] == pages[2:]


@pytest.mark.parametrize("typed", ["RE-2027-0031", "DE-2026-0147"])
def test_a_subcontractor_never_finds_a_quote_nor_an_invoice(login_client, bureau, typed):
    person = factories.subcontractor(factories.company(bureau))
    activate_two_factor(person)
    site = make.worksite(bureau, name="Villa des Exemples", quote_reference="DE-2026-0147")
    make.finish(make.step(site, bureau, team=[person]), bureau)
    services.set_invoice(site, "RE-2027-0031", actor=bureau)
    client = login_client(person)
    assert _listed(client, "Villa des Exemples") == {site.number}
    assert _listed(client, typed) == set()
    page = client.get(LIST, {"q": typed}).content.decode()
    other = client.get(LIST, {"q": "9" * len(typed)}).content.decode()
    assert pages_without_random(page).replace(typed, "?") == pages_without_random(other).replace(
        "9" * len(typed), "?"
    )
