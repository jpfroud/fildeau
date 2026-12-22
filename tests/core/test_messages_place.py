"""Messages après un enregistrement juste après l'en-tête de la page (defauts.md F8 et G12, D-365).
Données fictives."""

import pytest
from django.contrib.messages import constants
from django.contrib.messages.storage.base import Message
from django.template import Context, Template
from django.urls import reverse
from django.utils.safestring import mark_safe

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


PAGE = (
    "{% load shell %}{% messages_after_head %}<h1>Titre</h1><p>Fin</p>{% endmessages_after_head %}"
)


def test_a_safe_message_keeps_its_link_and_the_others_are_escaped():
    """Comme {{ message }} : un message marqué sûr garde son lien, les autres sont échappés."""
    shown = [
        Message(constants.WARNING, mark_safe('Activez-la : <a href="/profil/">profil</a>.')),
        Message(constants.SUCCESS, "Article <b>enregistré</b>."),
    ]
    html = Template(PAGE).render(Context({"messages": shown}))
    assert '<li class="message warning">Activez-la : <a href="/profil/">profil</a>.</li>' in html
    assert '<li class="message success">Article &lt;b&gt;enregistré&lt;/b&gt;.</li>' in html
    assert html.index("</h1>") < html.index('<div role="status">') < html.index("<p>Fin</p>")
    assert Template(PAGE).render(Context({})) == "<h1>Titre</h1><p>Fin</p>"


def test_a_marked_head_keeps_its_title_and_its_members_line():
    """Un en-tête marqué ``data-page-head`` (conversation d'un groupe) : le message vient après
    lui tout entier, pas entre le nom du groupe et « N membres »."""
    head = (
        '<div class="chat-head" data-page-head><a class="back"></a>'
        '<div class="chat-head-main"><h1>Groupe</h1><p>3 membres</p></div></div>'
    )
    page = f'<div class="chat">{head}<section>Fil</section></div>'
    expected = f'<div class="chat">{head}{BLOCK}<section>Fil</section></div>'
    assert insert_after_head(page, BLOCK) == expected


@pytest.mark.django_db
def test_a_group_message_comes_after_the_whole_head(login_client, bureau):
    group = factories.chat_group(bureau)
    page = login_client(bureau).post(
        reverse("chat:mute", args=[group.pk]), {"muted": "1"}, follow=True
    )
    content = page.content.decode()
    assert "Notifications de ce groupe coupées." in content
    assert (
        content.index('class="chat-subtitle"')
        < content.index('class="messages"')
        < content.index('class="chat-thread"')
    )
