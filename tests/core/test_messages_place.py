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
from tests.conftest import PASSWORD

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


def test_the_office_home_repeats_the_message_under_its_phone_greeting():
    """Accueil du bureau : le message suit « Tableau de bord » et sa date, et encore « Bonjour » et
    la date de l'accueil du téléphone, même loin après le tableau de bord ; chaque copie est
    montrée à sa largeur (site.css)."""
    html = (
        '<div class="home-desk"><h1>Tableau de bord</h1><p class="page-date">Lundi</p>'
        '<div class="dashboard">' + "x" * WINDOW + "</div></div>"
        '<div class="home-phone"><h1 class="hello" data-phone-head>Bonjour</h1>'
        '<p class="page-date">Lundi</p><ul class="mini-tiles"></ul></div>'
    )
    out = insert_after_head(html, BLOCK)
    first = out.index(BLOCK)
    second = out.index(BLOCK, first + 1)
    assert out.index("page-date") < first < out.index("dashboard")
    assert out.index("data-phone-head") < out.rindex("page-date") < second < out.index("mini-tiles")
    assert out.count(BLOCK) == 2


def test_the_field_home_has_its_message_once_under_its_greeting():
    """Accueil du technicien : un seul en-tête, celui du téléphone ; un seul message."""
    html = (
        '<h1 class="hello" data-phone-head>Bonjour</h1><p class="page-date">Lundi</p>'
        '<ul class="mini-tiles"></ul><p>data-phone-head cité dans un texte</p>'
    )
    out = insert_after_head(html, BLOCK)
    assert out.count(BLOCK) == 1
    assert out.index("page-date") < out.index(BLOCK) < out.index("mini-tiles")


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
        content.index('class="chat-head-actions"')
        < content.index('class="messages"')
        < content.index('class="chat-thread"')
    )


@pytest.mark.django_db
@pytest.mark.parametrize(("who", "copies"), [("bureau", 2), ("technicien", 1)])
def test_the_home_message_follows_hello_and_the_date(request, login_client, who, copies):
    """Passage final du lot L2 : après un enregistrement qui ramène à l'accueil (mot de passe
    changé), le message suit « Bonjour » et la date de l'accueil du téléphone, pour le bureau comme
    pour le technicien ; le bureau le lit aussi sous « Tableau de bord » sur grand écran (une copie
    par largeur, l'autre cachée par site.css)."""
    user = request.getfixturevalue(who)
    client = login_client(user)
    new = "Nouveau-Siphon-2027!"
    data = {"old_password": PASSWORD, "new_password1": new, "new_password2": new}
    assert client.post("/mot-de-passe/", data).url == "/"
    page = client.get("/").content.decode()
    status = '<div role="status"><ul class="messages">'
    assert page.count(status) == copies
    assert page.count("Votre mot de passe a été modifié.") == copies
    hello = page.index("data-phone-head")
    date = page.index('class="page-date"', hello)
    phone = page.index(status, hello)
    assert date < phone and page.index("</p>", date) < phone
    assert phone < page.index('class="mini-tiles"', hello)
    if copies == 2:
        desk = page.index(status)
        assert page.index("Tableau de bord</h1>") < desk < page.index('class="dashboard"')
