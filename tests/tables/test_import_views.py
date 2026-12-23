"""Pages de l'import (US6, T037, T038, contracts/routes.md) : modèles à télécharger, relus
par la lecture des fichiers avec exactement les colonnes de leur sorte ; la ligne d'exemple
laissée telle quelle n'est jamais importée."""

import io
import re

import pytest
from django.test import Client
from django.urls import reverse
from django.utils.html import escape
from openpyxl import load_workbook

from apps.directory import services as directory
from apps.stock.models import Article
from apps.tables.imports import base, flow, reading, templates, uploads
from tests.tables import files
from tests.worksites import make

pytestmark = pytest.mark.django_db


def _seen(response) -> str:
    """La page comme on la lit : l'espace insécable d'un guillemet y est une espace."""
    return response.content.decode().replace("\u00a0", " ")


def _template(client, kind, fmt):
    return client.get(reverse("tables:import_template", kwargs={"kind": kind, "fmt": fmt}))


@pytest.mark.parametrize("fmt", ["xlsx", "csv"])
@pytest.mark.parametrize("slug", list(flow.KINDS))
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


def test_a_template_refuses_head(boss):
    url = reverse("tables:import_template", kwargs={"kind": "articles", "fmt": "csv"})
    response = boss.head(url)
    assert response.status_code == 405 and not response.content


def test_an_unknown_kind_or_format_is_not_found(boss):
    assert _template(boss, "factures", "xlsx").status_code == 404
    assert _template(boss, "articles", "xls").status_code == 404


HEAD = ("Famille", "Article", "Unité", "Stock de départ")
ROWS = [("Joints", "Joint ½", "pièce", "10"), ("Joints", "Joint ¾", "pièce", "5")]


def _articles(*rows):
    return files.upload(files.csv_bytes([HEAD, *rows]), "articles.csv")


def _check(client, *rows, **extra):
    data = {"sorte": "articles", "fichier": _articles(*rows)}
    return client.post(reverse("tables:import_check"), data, **extra)


def test_the_import_page_shows_each_kind_and_its_templates(boss):
    page = boss.get(reverse("tables:import")).content.decode()
    assert "Interventions sans bon" in page  # quatrième sorte (lot L7, FR-030)
    # Décision 5 (D-366) : la pilule bleue avec la coche ; la phrase rassurante sous elle.
    assert re.search(r'<button type="submit" class="cta i-check" [^>]*>Vérifier</button>', page)
    assert "Rien n'est encore enregistré à cette étape." in page
    # Titre sans nombre (T061) : il reste juste quand une sorte s'ajoute.
    assert '<h2 id="import-sortes">Fichiers à importer</h2>' in page
    assert "Trois sortes" not in page and "Quatre sortes" not in page
    for kind in flow.KINDS.values():
        assert kind.title in page
        for fmt in ("xlsx", "csv"):
            assert reverse("tables:import_template", kwargs={"kind": kind.slug, "fmt": fmt}) in page
    # D-646 : sous le formulaire, la limite plus courte des interventions.
    assert (
        "Au plus 5\u202f000 lignes (2\u202f000 pour «\u00a0Interventions sans bon\u00a0») "
        "et 5\u00a0Mo, un fichier Excel ou CSV."
    ) in page


def test_check_shows_each_error_and_no_import_button(boss):
    response = _check(boss, ("Joints", "Joint", "pièce", "-1"))
    page = _seen(response)
    assert response.status_code == 200
    assert "Stock de départ « -1 » : la quantité doit être 0 ou plus</li>" in page
    assert "formaction" not in page and 'name="jeton"' not in page
    assert not Article.objects.exists()


def test_check_then_import_creates_the_lines_and_says_so(boss):
    page = _check(boss, *ROWS).content.decode()
    assert escape(views_text("choose")) in page
    assert re.search(r'class="cta i-check" formaction="[^"]+">Importer 2 lignes</button>', page)
    token = re.search(r'name="jeton" value="([^"]+)"', page)[1]
    data = {"sorte": "articles", "fichier": _articles(*ROWS), "jeton": token}
    response = boss.post(reverse("tables:import_run"), data, follow=True)
    assert response.redirect_chain[-1][0] == reverse("tables:import")
    assert "2 articles créés, 0 déjà présent" in response.content.decode()
    assert Article.objects.count() == 2


def test_the_htmx_check_answers_with_the_preview_zone_only(boss):
    page = _check(boss, *ROWS, headers={"HX-Request": "true"}).content.decode()
    assert "<html" not in page and "Importer 2 lignes</button>" in page
    assert escape(views_text("choose")) not in page  # le fichier reste choisi


NO_FILE = "Choisissez un fichier."
HTMX = {"HX-Request": "true"}


@pytest.mark.parametrize("route", ["tables:import_check", "tables:import_run"])
def test_a_check_without_a_file_answers_under_its_field(boss, route):
    """Constat P43-4 : « Vérifier » sans fichier répondait par un morceau de page vide."""
    page = boss.post(reverse(route), {"sorte": "articles"}, headers=HTMX).content.decode()
    assert "<html" not in page and page.count(NO_FILE) == 1
    # La tuile du fichier revient seule, à sa place, bordée de rouge et sous le clavier.
    field = page.split('<div class="field has-error" id="champ-fichier" hx-swap-oob="true">')[1]
    tile, message = field.split('class="errorlist"')
    assert 'type="file"' in tile and 'aria-invalid="true"' in tile and " autofocus" in tile
    assert NO_FILE in message and not Article.objects.exists()


def test_without_script_the_whole_page_says_which_file_is_missing(boss):
    page = boss.post(reverse("tables:import_check"), {"sorte": "articles"}).content.decode()
    assert "<html" in page and page.count(NO_FILE) == 1 and "hx-swap-oob" not in page
    assert '<div class="field has-error" id="champ-fichier">' in page
    assert '<option value="articles" selected>' in page  # la sorte choisie reste


def test_an_empty_file_is_said_empty(boss):
    data = {"sorte": "articles", "fichier": files.upload(b"", "articles.csv")}
    page = boss.post(reverse("tables:import_check"), data, headers=HTMX).content.decode()
    assert "Ce fichier est vide." in page and 'id="champ-fichier"' in page


def test_an_unknown_kind_of_file_is_refused_in_words(boss):
    """Jamais proposé par la page : seulement une adresse ou un envoi fabriqué."""
    data = {"sorte": "factures", "fichier": _articles(*ROWS)}
    page = boss.post(reverse("tables:import_check"), data, headers=HTMX).content.decode()
    assert "Choisissez la sorte de fichier." in page and 'name="jeton"' not in page


SITE = {
    "Nom du chantier": "Villa Exemple",
    "Type de client": "Particulier",
    "Nom du client": "Camille Exemple",
    "Rue": "Chemin des Essais",
    "Numéro": "5",
    "NPA": "1200",
    "Localité": "Genève",
    "Référence du devis": "",
    "Montant du devis": "",
    "Budget d'heures": "",
    "Responsable": "",
}


def _sites(*names):
    rows = [list(SITE), *([name, *list(SITE.values())[1:]] for name in names)]
    return files.upload(files.csv_bytes(rows), "chantiers.csv")


def _import_sites(client, *names):
    data = {"sorte": "chantiers", "fichier": _sites(*names)}
    page = client.post(reverse("tables:import_check"), data).content.decode()
    token = re.search(r'name="jeton" value="([^"]+)"', page)[1]
    data = {"sorte": "chantiers", "fichier": _sites(*names), "jeton": token}
    return client.post(reverse("tables:import_run"), data, follow=True)


def test_after_a_worksite_import_the_waiting_worksites_are_counted_with_a_link(
    boss, direction, bureau
):
    """Cahier de recette V13 : un chantier importé n'a ni étape ni équipe, il n'est dans aucun
    planning ; la page le dit après l'import, avec le lien vers les chantiers en préparation.
    Un chantier qui a une étape active, ou annulé, ne compte pas."""
    directory.find_or_create_requester(kind="particulier", name="Camille Exemple", actor=direction)
    started = make.worksite(bureau, name="Villa Faite")
    make.step(started, bureau, label="Carrelage", team=[])
    response = _import_sites(boss, "Villa Exemple", "Villa Seconde")
    assert response.redirect_chain[-1][0] == reverse("tables:import") + "?importe=chantiers"
    page = response.content.decode()
    assert "2 chantiers créés" in page
    assert "2 chantiers attendent leurs étapes" in page
    assert reverse("worksites:list") + "?etat=preparation" in page


def test_the_waiting_line_appears_only_after_a_worksite_import(boss, bureau):
    make.worksite(bureau, name="Villa Vide")
    assert "attend ses étapes" not in boss.get(reverse("tables:import")).content.decode()
    page = boss.get(reverse("tables:import") + "?importe=articles").content.decode()
    assert "attend ses étapes" not in page
    page = boss.get(reverse("tables:import") + "?importe=chantiers").content.decode()
    assert "1 chantier attend ses étapes" in page


def test_an_import_without_its_preview_imports_nothing(boss):
    data = {"sorte": "articles", "fichier": _articles(*ROWS)}
    response = boss.post(reverse("tables:import_run"), data)
    assert response.status_code == 200 and escape(flow.NOT_VERIFIED) in _seen(response)
    assert not Article.objects.exists()


def test_a_file_over_5_mb_is_refused_with_a_message(boss):
    big = files.upload(b"x" * int(5.1 * 1024 * 1024), "articles.csv")
    response = boss.post(reverse("tables:import_check"), {"sorte": "articles", "fichier": big})
    assert response.status_code == 200 and escape(uploads.TOO_BIG) in _seen(response)


def test_the_csrf_token_is_required_on_both_posts(direction):
    client = Client(enforce_csrf_checks=True)
    client.force_login(direction)
    for name in ("tables:import_check", "tables:import_run"):
        assert client.post(reverse(name), {"sorte": "articles"}).status_code == 403


def views_text(which):
    from apps.tables import views_import

    return {"choose": views_import.CHOOSE_AGAIN}[which]
