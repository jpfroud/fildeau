"""Pages de l'import (US6, T037, T038, contracts/routes.md) : modèles à télécharger, relus
par la lecture des fichiers avec exactement les colonnes de leur sorte ; la ligne d'exemple
laissée telle quelle n'est jamais importée."""

import io

import pytest
from django.urls import reverse
from openpyxl import load_workbook

from apps.tables.imports import base, flow, reading, templates

pytestmark = pytest.mark.django_db


def _template(client, kind, fmt):
    return client.get(reverse("tables:import_template", kwargs={"kind": kind, "fmt": fmt}))


@pytest.mark.parametrize("fmt", ["xlsx", "csv"])
@pytest.mark.parametrize("slug", ["repertoire", "chantiers", "articles"])
def test_each_template_reads_back_with_exactly_its_columns(boss, slug, fmt):
    response = _template(boss, slug, fmt)
    assert response.status_code == 200 and response["Cache-Control"] == "no-store"
    assert f"modele-{slug}.{fmt}" in response["Content-Disposition"]
    kind = flow.KINDS[slug]
    assert reading.read(f"modele.{fmt}", response.content).headings == kind.declared
    preview = flow.check(kind, f"modele.{fmt}", response.content)
    assert preview.errors == [flow.Error(2, "", base.EXAMPLE)]


def test_the_xlsx_template_carries_its_instructions(boss):
    book = load_workbook(io.BytesIO(_template(boss, "articles", "xlsx").content))
    assert book.sheetnames == ["Import", "Consignes"]
    notes = [row[0] for row in book["Consignes"].iter_rows(values_only=True)]
    assert templates.EXAMPLE_LINE in notes and templates.LIMITS in notes
    assert "Colonnes obligatoires : Famille, Article, Unité, Stock de départ." in notes


def test_an_unknown_kind_or_format_is_not_found(boss):
    assert _template(boss, "factures", "xlsx").status_code == 404
    assert _template(boss, "articles", "xls").status_code == 404
