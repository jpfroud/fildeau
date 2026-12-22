"""Messages après un enregistrement juste après l'en-tête de la page (defauts.md F8 et G12, D-365).
Données fictives."""

import pytest
from django.urls import reverse

from apps.core.messages_place import WINDOW, insert_after_head
from tests import factories

BLOCK = '<div role="status">M</div>'


def test_after_the_page_head_and_its_nested_elements():
    html = (
        '<div class="page-head"><a class="back" href="/x/"><span>Retour</span></a>'
        '<h1 class="page-title">Titre</h1><div class="head-context"><p>Rue</p></div></div>'
        '<section class="card">Fiche</section>'
    )
    out = insert_after_head(html, BLOCK)
    assert out.index("head-context") < out.index(BLOCK) < out.index('<section class="card">')


def test_after_a_lone_title_and_its_date():
    html = (
        '<h1 class="page-title">Bonjour</h1>\n  <p class="page-date">Lundi</p>\n'
        '<div class="tiles"></div>'
    )
    out = insert_after_head(html, BLOCK)
    assert out.index("page-date") < out.index(BLOCK) < out.index("tiles")


def test_a_date_further_down_is_not_part_of_the_head():
    html = '<h1>Titre</h1><div class="list-bar"></div><p class="page-date">Plus bas</p>'
    out = insert_after_head(html, BLOCK)
    assert out.index("</h1>") < out.index(BLOCK) < out.index("list-bar")


def test_inside_a_wrapper_and_across_lines():
    html = (
        '<div class="doc-page">\n  <div class="page-head">\n    <h1>Doc</h1>\n  </div>\n'
        "  <form></form>\n</div>"
    )
    out = insert_after_head(html, BLOCK)
    assert out.index("    <h1>Doc</h1>\n  </div>") < out.index(BLOCK) < out.index("<form>")


def test_without_a_head_the_messages_come_first():
    assert insert_after_head("<p>Rien</p>", BLOCK) == BLOCK + "<p>Rien</p>"
    late = "<p>" + "x" * WINDOW + "</p><h1>Trop loin</h1>"
    assert insert_after_head(late, BLOCK).startswith(BLOCK)


@pytest.mark.django_db
def test_a_saved_page_shows_its_message_under_the_head(login_client, bureau):
    office = login_client(bureau)
    item = factories.article(bureau, factories.family(bureau))
    html = office.post(reverse("stock:archive", args=[item.pk]), follow=True).content.decode()
    status = html.index('<div role="status"><ul class="messages">')
    head = html.index('<div class="page-head">')
    assert head < html.index("</h1>", head) < status
    assert status < html.index("<section", status)
    assert '<li class="message success">Article archivé' in html
    # Une page sans message n'a pas de zone vide.
    page = office.get(reverse("stock:article", args=[item.pk])).content.decode()
    assert 'class="messages"' not in page
