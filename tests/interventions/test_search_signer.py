"""Retrouver un travail par le nom de la personne qui a signé (recette du 23.12.2026, R60-3, D-797).

Quelqu'un qui découvrait Fildeau a tapé le nom lu sur un rapport signé : « Aucun résultat ». Le nom
de signature se cherche comme les autres, au bureau et à la Direction ; la ligne trouvée dit
pourquoi. Noms et rues inventés.
"""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.interventions.models import Visit, VisitOutcome, VisitProof
from tests import factories

from .searches import SUIVI, group, tracking

pytestmark = pytest.mark.django_db

SEARCH = reverse("search")
SAID = "Signé par"


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _signed(by, name, *, street="Avenue des Démos", number="12", **extra):
    location = factories.location(factories.building(street=street, number=number))
    job = factories.intervention(by, location_=location, **extra)
    _visit(job, by, name)
    return job


def _visit(job, by, name="", proof=VisitProof.SIGNATURE, **extra) -> None:
    Visit.objects.create(
        intervention=job,
        recorded_by=by,
        outcome=VisitOutcome.TERMINEE,
        proof=proof,
        signer_name=name,
        summary="{}",
        **extra,
    )


@pytest.fixture
def signed(bureau):
    job = _signed(bureau, "Mme Camille Öztürk-Démo")
    _signed(bureau, "Paul Modèle", street="Rue des Essais", number="3")
    return job


@pytest.mark.parametrize(
    "typed",
    [
        "Camille Öztürk-Démo",
        "camille ozturk",
        "OZTURK Camille",
        "Mme Öztürk",
        "ozt",
        "Camille avenue des Démos 12",
    ],
)
def test_the_name_of_who_signed_finds_the_work(office, bureau, signed, typed):
    assert group(bureau, typed) == [signed.number] == tracking(office, typed)


def test_the_found_line_says_why_and_the_others_do_not(office, bureau, signed):
    factories.intervention(bureau, location_=signed.location)
    said = f"{SAID} Mme Camille Öztürk-Démo"
    # Une carte dans la recherche ; dans « Suivi », la carte du téléphone et la rangée du bureau.
    for url, times in ((SEARCH, 1), (SUIVI, 2)):
        found = office.get(url, {"etat": "toutes", "q": "camille"}).content.decode()
        assert found.count(said) == times == found.count(SAID), url
        # Trouvé par son objet, son numéro ou sa régie : la signature n'y est pour rien.
        for typed in ("évier", signed.number, signed.requester.name):
            page = office.get(url, {"etat": "toutes", "q": typed}).content.decode()
            assert signed.number in page and SAID not in page, (url, typed)
    page = office.get(SUIVI, {"etat": "toutes"}).content.decode()
    assert signed.number in page and SAID not in page


def test_the_last_who_signed_with_that_name(office, bureau, signed):
    """Deux passages : le nom écrit est celui qu'on cherche, pas celui de l'autre passage."""
    _visit(signed, bureau, "Gustave Autre")
    page = office.get(SEARCH, {"q": "camille"}).content.decode()
    assert f"{SAID} Mme Camille Öztürk-Démo" in page and "Gustave Autre" not in page
    assert f"{SAID} Gustave Autre" in office.get(SEARCH, {"q": "gustave"}).content.decode()


def test_a_remark_is_not_a_signature(bureau):
    job = factories.intervention(bureau)
    _visit(job, bureau, proof=VisitProof.REFUS, remark="Camille refuse")
    assert group(bureau, "camille") == []


@pytest.mark.parametrize(
    "url", ["interventions:list", "billing:to_invoice", "billing:to_reschedule"]
)
def test_the_other_office_lists_say_why_too(office, bureau, signed, url):
    """Même règle de recherche dans les listes de travail (``tracking.searched``)."""
    states = {"billing:to_invoice": "terminee", "billing:to_reschedule": "a_poursuivre"}
    if state := states.get(url):
        factories.force_status(signed, state)
    page = office.get(reverse(url), {"q": "camille"}).content.decode()
    assert signed.number in page and SAID in page
    assert SAID not in office.get(reverse(url), {"q": signed.number}).content.decode()


@pytest.mark.parametrize("role", ["technicien", "sous_traitant"])
def test_nobody_outside_the_office_finds_a_signer(
    login_client, bureau, direction, technicien, signed, role
):
    """Même sur son propre travail : ni la page, ni « Suivi », ni les fichiers, ni le groupe."""
    worker = technicien
    if role == "sous_traitant":
        worker = factories.subcontractor(factories.company(direction))
    else:
        factories.planned(bureau, [worker], signed.created_at.date(), intervention_=signed)
    client = login_client(worker)
    pages = ["search", "billing:tracking", "interventions:list", "exports:list_csv"]
    for url in [*map(reverse, pages), reverse("exports:list_xlsx")]:
        response = client.get(url, {"q": "camille", "etat": "toutes"})
        assert response.status_code == 403 and "Öztürk" not in response.content.decode(), url
    assert group(worker, "camille") == []
    assert group(direction, "camille") == [signed.number]


def test_no_read_more_for_each_line(office, bureau, signed):
    def reads(url) -> int:
        with CaptureQueriesContext(connection) as queries:
            assert SAID in office.get(url, {"etat": "toutes", "q": "camille"}).content.decode()
        return len(queries)

    few = {url: reads(url) for url in (SEARCH, SUIVI)}
    for number in range(20, 26):
        _signed(bureau, f"Camille Test {number}", number=str(number))
    assert {url: reads(url) for url in (SEARCH, SUIVI)} == few
