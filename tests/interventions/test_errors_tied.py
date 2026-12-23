"""Chaque erreur de « Nouvelle intervention » reliée à son champ (aria-describedby), pour qu'un
lecteur d'écran la dise en arrivant dessus (contrôle 4.3, constat P43-1)."""

from html.parser import HTMLParser

import pytest

from tests.interventions.test_create import PHONE_CALL

pytestmark = pytest.mark.django_db

URL = "/interventions/nouvelle/"


class _Fields(HTMLParser):
    """Champs marqués en erreur, avec ce qui les décrit (eux-mêmes ou le groupe qui les
    contient), et identifiants des listes d'erreurs de la page."""

    def __init__(self):
        super().__init__()
        self.groups: list[str] = []
        self.invalid: list[tuple[str, set[str]]] = []
        self.error_ids: set[str] = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "fieldset":
            self.groups.append(attrs.get("aria-describedby") or "")
        if tag == "ul" and "errorlist" in (attrs.get("class") or "").split() and attrs.get("id"):
            self.error_ids.add(attrs["id"])
        if attrs.get("aria-invalid") == "true":
            described = set((attrs.get("aria-describedby") or "").split())
            for group in self.groups:
                described |= set(group.split())
            self.invalid.append((attrs.get("name") or "", described))

    def handle_endtag(self, tag):
        if tag == "fieldset" and self.groups:
            self.groups.pop()


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def test_each_error_is_tied_to_its_field(office):
    data = {
        **PHONE_CALL,
        "requester_kind": "",
        "street": "",
        "postal_code": "",
        "city": "",
        "floor": "x" * 60,
        "designation": "",
        "contact_phone": "x" * 60,
        "start_date": "2026-03-10",
        "slot": "heures",
        "start_time": "25:99",
        "end_time": "",
    }
    fields = _Fields()
    fields.feed(office.post(URL, data).content.decode())
    names = {name for name, _ in fields.invalid}
    assert {"requester_kind", "street", "postal_code", "city", "floor", "start_time"} <= names
    for name, described in fields.invalid:
        assert described & fields.error_ids, name


def test_a_wrong_email_is_named_like_its_field(office):
    """« E-mail », pas « courriel » (constat R05-4) ; le même message dans toute l'application."""
    page = office.post(URL, {**PHONE_CALL, "requester_email": "client@exemple"}).content.decode()
    assert "Écrivez une adresse e-mail valide, par exemple nom@example.com." in page
    assert "courriel" not in page


def test_the_common_place_says_it_offers_a_list(office):
    """« Emplacement » d'une partie commune : une aide dit qu'il propose une liste (R05-2)."""
    page = office.get(URL).content.decode()
    hint = page[page.index('<p class="hint for-common">') :][:300]
    assert "propose une liste (Buanderie, Cave…)" in hint
    assert 'list="common-places"' in page
