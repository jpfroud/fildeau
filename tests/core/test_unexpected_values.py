"""Valeurs inattendues dans une adresse (D-558) : la page habituelle ou « Page introuvable »,
jamais une erreur du serveur.

``²`` est un chiffre pour ``str.isdigit``, pas pour ``int`` ; un caractère nul (``%00``) ne
s'enregistre ni ne se cherche dans la base ; un nombre de plusieurs milliers de chiffres ne se
convertit pas. Chaque page qui s'ouvre en lecture est essayée, celles des prochains lots aussi.
"""

import re
from pathlib import Path

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.directory.models import Requester
from apps.worksites.models import Worksite
from tests.bexio.helpers import connect
from tests.test_access_inventory import ROUTES, _sample
from tests.worksites import make

pytestmark = pytest.mark.django_db

APPS = Path(__file__).resolve().parents[2] / "apps"
# Noms lus dans une adresse ou un formulaire par le code : ``.get("etape")``, ``["jour"]``…
READ = re.compile(r"""(?:\.get(?:list)?\(\s*|GET\[)["']([a-z_]{1,30})["']""")
NAMES = sorted(
    {name for path in APPS.rglob("*.py") for name in READ.findall(path.read_text(encoding="utf-8"))}
)
SUPERSCRIPT = "²²²²"


def _address(name) -> str:
    converters = dict(ROUTES)[name].pattern.converters
    return reverse(name, kwargs={key: _sample(conv) for key, conv in converters.items()})


@pytest.fixture
def site(bureau, technicien):
    """Chantier au numéro d'exemple de l'inventaire : ses pages s'ouvrent vraiment."""
    site = make.worksite(bureau, team=[technicien])
    Worksite.objects.filter(pk=site.pk).update(number="CH-2026-001")
    site.refresh_from_db()
    return site


@pytest.fixture
def bexio(bexio_on, bexio_fake, direction):
    """bexio relié (faux service) et le demandeur n° 1 de l'inventaire : éteint, ses pages ne
    répondraient que « Page introuvable », sans rien lire."""
    connect(bexio_fake, direction)
    Requester.objects.get_or_create(pk=1, defaults={"name": "Régie Fictive SA", "kind": "regie"})


def test_the_names_read_by_the_code_are_found():
    assert {"etape", "annee", "q", "page", "jour", "semaine"} <= set(NAMES)


@pytest.mark.parametrize("value", [SUPERSCRIPT, "9" * 5000], ids=["exposants", "5000 chiffres"])
def test_no_page_fails_on_an_unexpected_number(site, bexio, direction, login_client, value):
    client = login_client(direction)
    client.raise_request_exception = False
    failed, opened = [], set()
    for name, _pattern in ROUTES:
        status = client.get(_address(name), dict.fromkeys(NAMES, value)).status_code
        if status >= 500:
            failed.append(name)
        elif status == 200:
            opened.add(name)
    assert failed == []
    assert {"worksites:detail", "bexio:articles", "bexio:contact_search"} <= opened


@pytest.mark.parametrize("name", ["photo_add", "observation_add"])
def test_an_unknown_step_in_the_address_is_ignored(site, technicien, login_client, name):
    url = reverse(f"worksites:{name}", args=[site.number])
    client = login_client(technicien)
    for value in ("²", "9" * 5000, "-1", "1.5", ""):
        assert client.get(url, {"etape": value}).status_code == 200, value[:5]


@pytest.mark.parametrize("name", ["leave", "my_leave", "holidays", "employee_leave"])
def test_an_unreadable_year_shows_the_current_one(direction, technicien, login_client, name):
    args = [technicien.pk] if name == "employee_leave" else []
    response = login_client(direction).get(
        reverse(f"staff:{name}", args=args), {"annee": SUPERSCRIPT}
    )
    assert response.status_code == 200
    assert str(timezone.localdate().year) in response.content.decode()


@pytest.mark.parametrize(
    ("role", "name"),
    [
        ("direction", "search"),
        ("direction", "interventions:list"),
        ("direction", "worksites:list"),
        ("direction", "staff:list"),
        ("direction", "stock:index"),
        ("direction", "stock:movements"),
        ("technicien", "stock:take"),
        ("direction", "intake:inbox"),
        ("direction", "documents:add"),
        ("direction", "planning:to_plan"),
        ("direction", "billing:to_invoice"),
        ("direction", "billing:to_reschedule"),
    ],
)
def test_an_address_with_a_null_character_does_not_exist(request, login_client, role, name):
    client = login_client(request.getfixturevalue(role))
    for query in ("?q=a%00b", "?tri=%00", "?%00"):
        response = client.get(reverse(name) + query)
        assert response.status_code == 404, query
    assert "Page introuvable" in response.content.decode()
    # « %00 » écrit en toutes lettres dans une recherche est un texte comme un autre.
    assert client.get(reverse(name) + "?q=%2500").status_code in {200, 302}


def test_the_rule_covers_the_path_and_every_visitor(direction, login_client):
    path = "/interventions/2026-0001%00/"
    assert login_client(direction).get(path).status_code == 404
    assert Client().get(path).status_code == 404
    assert Client().get("/connexion/?next=%00").status_code == 404
    assert Client().post("/interventions/nouvelle/?q=%00", {"q": "essai"}).status_code == 404
