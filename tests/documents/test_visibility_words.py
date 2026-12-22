"""Qui voit un document, en mots (lot L5, C-G2).

Un document à prix reste « Bureau seulement » : la pastille le dit, avec la petite marque
« Prix » à côté (lue « Contient des prix » par un lecteur d'écran), sur la liste, sur sa fiche et
dans l'onglet « Documents » d'un chantier. « Montré à l'équipe » partout, jamais « Visible par
l'équipe ». Sous le choix de la visibilité, une phrase dit qui verra le document. Le terrain ne
voit ni pastille ni marque. Données fictives.
"""

import pytest
from django.urls import reverse

from apps.worksites import files as worksite_files
from apps.worksites.models import DocumentKind
from tests import factories
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db

MARK = (
    '<span class="doc-price-mark"><span class="visually-hidden">Contient des prix</span>'
    '<span aria-hidden="true">Prix</span></span>'
)
# Aide et pastilles écrites dans le gabarit : l'apostrophe reste telle quelle.
WHO_SEES = (
    "Montré à l'équipe : pour notre entreprise, tous les techniciens ; pour une intervention, "
    "ceux qui y travaillent."
)


def _row(page: str, title: str) -> str:
    start = page.index(title)
    return page[page.rindex("<li", 0, start) : page.index("</li>", start)]


def test_a_priced_document_reads_office_only_with_the_price_mark(office, bureau):
    factories.document(bureau, label="Devis fictif signé", has_prices=True)
    factories.document(bureau, label="Notice fictive", team_visible=True)
    page = office.get(reverse("documents:list")).content.decode()
    priced = _row(page, "Devis fictif signé")
    assert "Bureau seulement" in priced and MARK in priced
    assert "status--warn" not in priced
    shown = _row(page, "Notice fictive")
    assert "Montré à l&#x27;équipe" in shown and "doc-price-mark" not in shown


def test_the_sheet_of_a_priced_document_has_the_mark(office, bureau):
    priced = factories.document(bureau, label="Devis fictif signé", has_prices=True)
    page = office.get(reverse("documents:detail", args=[priced.pk])).content.decode()
    assert "Bureau seulement" in page and MARK in page


def test_the_add_form_says_who_will_see_the_document(office):
    page = office.get(reverse("documents:add")).content.decode()
    assert WHO_SEES in page


def test_from_a_worksite_the_help_speaks_of_the_address_only(office, bureau):
    """Le fichier va sur l'immeuble : une phrase, sans parler d'intervention (R-64)."""
    site = make.worksite(bureau, name="Villa Une")
    page = office.get(reverse("documents:add"), {"chantier": site.number}).content.decode()
    assert "Montré à l'équipe : les techniciens qui travaillent à cette adresse." in page
    assert WHO_SEES not in page and "intervention" not in page.split("Visibilité")[1][:400]


def test_the_field_sees_neither_pill_nor_mark(field, bureau, technicien):
    mine = factories.planned(bureau, [technicien], make.today())
    factories.document(bureau, label="Notice fictive", intervention=mine, team_visible=True)
    page = field.get(reverse("documents:list")).content.decode()
    assert "Notice fictive" in page
    assert "doc-price-mark" not in page and "Montré à l&#x27;équipe" not in page


def test_the_worksite_tab_uses_the_same_words(office, bureau):
    site = make.worksite(bureau)
    for name, prices, visible in (
        ("devis-fictif.pdf", True, False),
        ("schema-fictif.pdf", False, True),
    ):
        worksite_files.add_document(
            site,
            test_files.pdf(name),
            actor=bureau,
            kind=DocumentKind.DOCUMENT,
            label="",
            has_prices=prices,
            team_visible=visible,
        )
    detail = reverse("worksites:detail", args=[site.number])
    page = office.get(detail, {"onglet": "documents"}).content.decode()
    assert "Visible par l" not in page
    # « Contient des prix » : lu par un lecteur d'écran seulement, une fois, dans la marque.
    assert page.count("Contient des prix") == page.count(MARK) == 1
    priced = _row(page, "devis-fictif.pdf")
    assert "Bureau seulement" in priced and MARK in priced
    assert "Montré à l'équipe" in _row(page, "schema-fictif.pdf")


def test_the_worksite_document_form_says_shown_to_the_team(office, bureau):
    site = make.worksite(bureau)
    page = office.get(reverse("worksites:document_add", args=[site.number])).content.decode()
    assert "Montré à l&#x27;équipe" in page and "Visible par l" not in page
    assert "Montré à l'équipe : l'équipe du chantier le voit au téléphone." in page
