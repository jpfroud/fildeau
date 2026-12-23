"""Le résultat d'un fichier se montre seul (constats R56-8, R56-9 et R56-11, D-736) : un titre qui
prend le clavier, trois tuiles, un seul bouton bleu ; un refus dans l'encadré rouge commun ; pendant
l'attente, le bouton éteint et une phrase. Fichiers fictifs, construits en mémoire.
"""

import re

import pytest
from django.urls import reverse
from django.utils.html import escape

from apps.stock.models import Article
from apps.tables.imports import articles, flow, reading, uploads
from tests.tables import files

pytestmark = pytest.mark.django_db

PAGE, CHECK, RUN = "/tableaux/import/", "/tableaux/import/verifier/", "/tableaux/import/importer/"
HTMX = {"HX-Request": "true"}
HEAD = ("Famille", "Article", "Unité", "Stock de départ")
OTHER = (
    '<a class="button secondary tbl-import-other" href="/tableaux/import/?sorte={}#champ-fichier"'
    ' hx-get="/tableaux/import/?autre=1"'
)
TILE = '<div class="field" id="champ-fichier" hx-swap-oob="true">'


def _article(name="Joint ½", count="10"):
    return ("Joints", name, "pièce", count)


def _data(*rows, name="stock.csv", **extra):
    content = files.csv_bytes([HEAD, *rows])
    return {"sorte": "articles", "fichier": files.upload(content, name), **extra}


def _seen(response) -> str:
    """La page comme on la lit : l'espace insécable d'un guillemet y est une espace."""
    return response.content.decode().replace("\u00a0", " ")


def _check(client, *rows, headers=HTMX, **extra) -> str:
    response = client.post(CHECK, _data(*rows, **extra), headers=headers)
    assert response.status_code == 200
    return _seen(response)


def _title(page: str) -> str:
    found = re.findall(r'<h3 id="apercu-titre" tabindex="-1" autofocus>([^<]+)</h3>', page)
    assert len(found) == 1, found
    return found[0]


def _tiles(page: str) -> list[tuple[str, str, str]]:
    """Chaque tuile : sa couleur, son nombre, son nom."""
    block = page[page.index('<ul class="summary tbl-import-counts"') :]
    return re.findall(
        r'<span class="tile tbl-tile--(\w+)"><span class="count">([^<]+)</span> '
        r'<span class="label">([^<]+)</span></span>',
        block[: block.index("</ul>")],
    )


def _blue(page: str) -> list[str]:
    return re.findall(r'<button type="submit" class="cta i-check"[^>]*>([^<]+)</button>', page)


# Prêt, à corriger, rien à faire -------------------------------------------------------------------


def test_what_is_ready_has_its_title_its_tiles_and_one_blue_button(boss):
    page = _check(boss, _article(), _article("Joint ¾"))
    assert _title(page) == "Prêt à importer : 2 lignes"
    assert _tiles(page) == [
        ("ready", "2", "À créer"),
        ("known", "0", "Déjà présentes"),
        ("none", "0", "Erreurs"),
    ]
    assert _blue(page) == ["Importer 2 lignes"] and f'formaction="{RUN}"' in page
    assert OTHER.format("articles") in page and "Vérifier un autre fichier</a>" in page
    # Le fichier vérifié reste choisi : c'est lui que « Importer » renvoie.
    assert 'id="champ-fichier"' not in page and 'name="jeton"' in page


def test_one_line_is_written_in_the_singular(boss):
    page = _check(boss, _article())
    assert _title(page) == "Prêt à importer : 1 ligne" and _blue(page) == ["Importer 1 ligne"]


def test_errors_are_red_and_nothing_can_be_imported(boss):
    page = _check(boss, _article(count="beaucoup"), _article("Joint ¾"))
    assert _title(page) == "À corriger : 1 erreur"
    assert _tiles(page) == [
        ("new", "1", "À créer"),
        ("known", "0", "Déjà présentes"),
        ("wrong", "1", "Erreurs"),
    ]
    assert _blue(page) == [] and 'name="jeton"' not in page and RUN not in page
    assert OTHER.format("articles") in page
    # Le même fichier, corrigé, se choisit de nouveau : sa tuile revient vide.
    assert TILE in page and "has-error" not in page


def test_nothing_to_create_offers_no_import(boss, direction):
    content = files.csv_bytes([HEAD, _article()])
    token = flow.verify(articles.KIND, "stock.csv", content, direction).token
    flow.run(articles.KIND, "stock.csv", content, direction, token)
    page = _check(boss, _article())
    assert _title(page) == "Rien à importer : tout est déjà dans Fildeau"
    assert _tiles(page)[0] == ("new", "0", "À créer")
    assert _tiles(page)[1] == ("known", "1", "Déjà présentes")
    assert _blue(page) == [] and 'name="jeton"' not in page
    assert OTHER.format("articles") in page and TILE in page


def test_the_result_names_the_file_cut_and_escaped(boss):
    page = _check(boss, _article(count="x"), name=f"<b>stock<i>{'x' * 60}.csv")
    assert "Fichier «&nbsp;&lt;b&gt;stock&lt;i&gt;x" in page and "x" * 41 not in page


# Un refus -----------------------------------------------------------------------------------------


def test_a_file_that_cannot_be_read_is_refused_in_the_red_box(boss):
    data = {"sorte": "articles", "fichier": files.upload(b"PK pas un classeur", "stock.xlsx")}
    page = _seen(boss.post(CHECK, data, headers=HTMX))
    box = re.search(r'<div class="errors" role="alert"[^>]*>(.*?)</div>', page, re.S)
    assert escape(reading.BROKEN) in box[1] and "tbl-empty" not in page
    assert _blue(page) == ["Vérifier"] and "apercu-titre" not in page and TILE in page


def test_a_file_too_big_is_refused_once(boss):
    """Rien n'est gardé d'un fichier trop gros : sa tuile revient vide, sans dire qu'il manque."""

    def answer(**extra) -> str:
        big = files.upload(b"x" * (uploads.MAX_BYTES + 1), "stock.csv")
        return _seen(boss.post(CHECK, {"sorte": "articles", "fichier": big}, **extra))

    page = answer(headers=HTMX)
    assert escape(uploads.TOO_BIG) in page and "Choisissez un fichier." not in page
    assert TILE in page and _blue(page) == ["Vérifier"]
    page = answer()
    assert escape(uploads.TOO_BIG) in page and '<option value="articles" selected>' in page


def test_a_check_without_a_file_never_moves_the_page(boss):
    response = boss.post(CHECK, {"sorte": "articles"}, headers=HTMX)
    # La faute est au-dessus, dans la tuile : l'écran ne descend pas vers un résultat absent.
    assert response["HX-Reswap"] == "innerHTML"
    page = response.content.decode()
    assert _blue(page) == ["Vérifier"] and "apercu-titre" not in page
    assert "HX-Reswap" not in boss.post(CHECK, _data(_article()), headers=HTMX)


def test_a_refused_import_shows_the_preview_up_to_date(boss):
    page = _seen(boss.post(RUN, _data(_article(), jeton="faux"), headers=HTMX))
    assert '<div class="errors" role="alert"' in page and escape(flow.INVALID_PREVIEW) in page
    assert _title(page) == "Prêt à importer : 1 ligne" and not Article.objects.exists()


# Pendant l'attente, puis après --------------------------------------------------------------------


def test_the_wait_is_told_and_the_button_is_off(boss):
    page = boss.get(PAGE).content.decode()
    form = re.search(r'<form[^>]*class="request-form tbl-import-form"[^>]*>', page)[0]
    assert f'hx-post="{CHECK}"' in form and "data-own-send" in form
    assert 'hx-disabled-elt="find button, #id_sorte, #id_fichier"' in form
    assert 'hx-swap="innerHTML show:#apercu:top"' in form
    waiting = r'data-sending="{}… Jusqu&#x27;à une minute pour 5\u202f000 lignes\."'
    assert re.search(waiting.format("Vérification en cours"), page)
    assert re.search(waiting.format("Import en cours"), _check(boss, _article()))
    for shown in (page, _check(boss, _article())):
        assert shown.count("data-sending=") == shown.count("data-send-error") == 1
        # Avant le bouton : au petit téléphone, ce qui le suit passe sous la barre du bas.
        assert shown.index("data-sending=") < shown.index("data-send-error")
        assert shown.index("data-send-error") < shown.index('<button type="submit" class="cta')


def test_another_file_erases_the_result(boss):
    result = _check(boss, _article())
    listener = re.search(r'<div[^>]*hx-trigger="change from:closest form"[^>]*>', result)[0]
    assert f'hx-get="{PAGE}"' in listener and 'hx-sync="closest form:abort"' in listener
    erased = boss.get(PAGE, headers=HTMX).content.decode()
    assert _blue(erased) == ["Vérifier"] and "<html" not in erased
    for gone in ("apercu-titre", "tbl-import-counts", "champ-fichier", "hx-trigger"):
        assert gone not in erased, gone


def test_after_the_import_the_page_opens_again_with_the_summary(boss):
    token = re.search(r'name="jeton" value="([^"]+)"', _check(boss, _article()))[1]
    done = boss.post(RUN, _data(_article(), jeton=token), headers=HTMX)
    assert (done.status_code, done["HX-Redirect"]) == (200, PAGE)
    page = boss.get(PAGE).content.decode()
    assert "1 article créé" in page and _blue(page) == ["Vérifier"]


def test_the_kind_already_chosen_comes_back(boss):
    page = boss.get(PAGE, {"sorte": "articles"}).content.decode()
    assert '<option value="articles" selected>' in page
    assert " selected>" not in boss.get(PAGE, {"sorte": "autre"}).content.decode()


# Sans script --------------------------------------------------------------------------------------


def test_without_script_a_wrong_file_can_be_checked_again(boss):
    page = _check(boss, _article(count="x"), headers={})
    assert _title(page) == "À corriger : 1 erreur" and _blue(page) == ["Vérifier"]
    assert "hx-swap-oob" not in page and f'action="{CHECK}#apercu"' in page


def test_without_script_a_ready_file_is_imported_by_the_only_blue_button(boss):
    page = _check(boss, _article(), headers={})
    assert _blue(page) == ["Importer 1 ligne"] and OTHER.format("articles") in page


def test_only_the_direction_receives_it(login_client, bureau, technicien):
    for user in (bureau, technicien):
        client = login_client(user)
        for method, url in ((client.get, PAGE), (client.post, CHECK), (client.post, RUN)):
            assert method(url, headers=HTMX).status_code == 403, (user, url)


def test_the_large_counts_are_grouped():
    assert flow.counted(5_000, "ligne") == "5\u202f000 lignes"
    assert [flow.counted(n, "erreur") for n in (0, 1, 2)] == ["0 erreur", "1 erreur", "2 erreurs"]


def test_each_address_of_the_page_is_the_one_of_the_app():
    names = ("tables:import", "tables:import_check", "tables:import_run")
    assert tuple(reverse(name) for name in names) == (PAGE, CHECK, RUN)
