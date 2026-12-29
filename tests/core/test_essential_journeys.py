"""Parcours essentiels de la préproduction (spec 013, T020, T027 ; contracts/ops-preprod.md,
« Commande manage.py essential_journeys » ; revue R6, R8).

HTTP réel contre ``live_server`` (un serveur dans un fil du processus de test), avec les
comptes de ``seed_demo`` et des secrets fictifs, comme ``config/demo.env`` en préproduction.
L'heure du client est figée au début du test : une attente l'avance sans dormir, d'une période
au plus, ce que le serveur admet (période voisine).
"""

import io
import re
import time
from email.message import Message
from urllib.parse import urlsplit

import pyotp
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse

from apps.core import journeys
from apps.interventions.models import Intervention

pytestmark = pytest.mark.django_db(transaction=True)

# Valeurs fictives en base 32, sans forme de vrai secret.
TOTP_DIRECTION = "DIRECTIONDEMO" + "A" * 19
TOTP_BUREAU = "BUREAUDEMO" + "B" * 22
DEMO = "Demo-Fictif-2026!"
OK_LINE = re.compile(r"ok [a-z]+:[a-z]+")
# Adresse où rien n'écoute : une requête partie par erreur échouerait (« injoignable »).
NOWHERE = "http://127.0.0.1:9"

ALL_STEPS = [
    "ok direction:connexion",
    "ok direction:code",
    "ok direction:accueil",
    "ok direction:menu",
    "ok direction:ressources",
    "ok direction:deconnexion",
    "ok bureau:connexion",
    "ok bureau:code",
    "ok bureau:accueil",
    "ok bureau:menu",
    "ok bureau:ressources",
    "ok bureau:ecriture",
    "ok bureau:relecture",
    "ok bureau:deconnexion",
    "ok technicien:connexion",
    "ok technicien:accueil",
    "ok technicien:menu",
    "ok technicien:ressources",
    "ok technicien:refus",
    "ok technicien:deconnexion",
]


@pytest.fixture
def demo_env(monkeypatch):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    monkeypatch.setenv("FILDEAU_DEMO_PASSWORD", DEMO)
    monkeypatch.setenv("FILDEAU_DEMO_TOTP_DIRECTION", TOTP_DIRECTION)
    monkeypatch.setenv("FILDEAU_DEMO_TOTP_BUREAU", TOTP_BUREAU)


@pytest.fixture
def seeded(demo_env):
    call_command("seed_demo", stdout=io.StringIO())


class FakeClock:
    """Heure du client figée au début du test ; ``sleep`` l'avance sans attendre."""

    def __init__(self):
        self.value = time.time()
        self.sleeps: list[tuple[float, float]] = []  # (heure, durée)

    def now(self) -> float:
        return self.value

    def sleep(self, seconds: float) -> None:
        self.sleeps.append((self.value, seconds))
        self.value += seconds


@pytest.fixture
def clock(monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr(journeys, "CLOCK", fake)
    return fake


@pytest.fixture
def sent(monkeypatch):
    """Échanges du client des parcours, dans l'ordre : (méthode, chemin, données)."""
    calls = []
    original = journeys.Client.send

    def spy(self, method, path, data=None):
        calls.append((method, urlsplit(path).path, dict(data or {})))
        return original(self, method, path, data)

    monkeypatch.setattr(journeys.Client, "send", spy)
    return calls


def essential_journeys(base_url: str) -> tuple[list[str], int, str]:
    """(lignes de la sortie standard, code de sortie, message d'erreur)."""
    out, err = io.StringIO(), io.StringIO()
    try:
        call_command("essential_journeys", "--base-url", base_url, stdout=out, stderr=err)
    except CommandError as error:
        return out.getvalue().splitlines(), error.returncode, str(error)
    return out.getvalue().splitlines(), 0, ""


def posts(sent) -> list[str]:
    return [path for method, path, _data in sent if method == "POST"]


def by_role(sent) -> list[list[tuple]]:
    """Échanges coupés à chaque envoi du mot de passe : un parcours par rôle."""
    roles: list[list[tuple]] = []
    for call in sent:
        if call[0] == "POST" and call[1] == reverse("accounts:login"):
            roles.append([])
        if roles:
            roles[-1].append(call)
    return roles


# --- Parcours réussis ------------------------------------------------------------------------


def test_each_role_passes_every_step(live_server, seeded, clock, sent):
    lines, code, _message = essential_journeys(live_server.url)
    assert code == 0
    assert lines == ALL_STEPS
    assert all(OK_LINE.fullmatch(line) for line in lines)
    # Un seul envoi par mot de passe et par code ; déconnexion par le formulaire (POST).
    assert posts(sent).count(reverse("accounts:login")) == 3
    assert posts(sent).count(reverse("accounts:login_code")) == 2
    assert posts(sent).count(reverse("accounts:logout")) == 3
    # Demande fictive écrite par le bureau, puis relue.
    assert "Demande fictive des parcours essentiels" in Intervention.objects.get().description


def test_menu_links_and_resources_are_visited_once_per_role(live_server, seeded, clock, sent):
    essential_journeys(live_server.url)
    direction, bureau, technicien = by_role(sent)
    gets = [path for method, path, _data in direction if method == "GET"]
    # Liens des <nav> de l'accueil : menu, barre du haut (compte), onglets du téléphone.
    for name in ("planning:month", "intake:inbox", "site_settings", "accounts:password_change"):
        assert reverse(name) in gets
    assert reverse("accounts:logout") not in gets
    for role in (direction, bureau, technicien):
        static = [path for method, path, _data in role if path.startswith("/static/")]
        assert static
        assert len(static) == len(set(static))
    # Technicien : le suivi des interventions refusé, jamais ses rubriques du bureau.
    tech_gets = [path for method, path, _data in technicien if method == "GET"]
    assert tech_gets.count(reverse("billing:tracking")) == 1
    assert reverse("intake:inbox") not in tech_gets


def test_first_code_is_typed_at_the_start_of_a_new_period(live_server, seeded, clock, sent):
    lines, code, _message = essential_journeys(live_server.url)
    assert code == 0
    assert len(clock.sleeps) == 1
    at, waited = clock.sleeps[0]
    assert 0 < waited <= journeys.PERIOD
    step = round((at + waited) / journeys.PERIOD)
    assert abs((at + waited) - step * journeys.PERIOD) < 1e-3
    code_path = reverse("accounts:login_code")
    codes = [data["code"] for method, path, data in sent if (method, path) == ("POST", code_path)]
    assert codes[0] == pyotp.HOTP(TOTP_DIRECTION).at(step)


# --- Échecs : arrêt à la première étape en échec, code 14 ------------------------------------


def test_refused_code_stops_without_a_second_try(live_server, seeded, clock, sent, monkeypatch):
    monkeypatch.setenv("FILDEAU_DEMO_TOTP_DIRECTION", "WRONGDEMO" + "C" * 23)
    lines, code, _message = essential_journeys(live_server.url)
    assert (lines, code) == (["ok direction:connexion", "failed direction:code status=refuse"], 14)
    assert posts(sent) == [reverse("accounts:login"), reverse("accounts:login_code")]
    assert sent[-1][:2] == ("POST", reverse("accounts:login_code"))


def test_wrong_password_is_sent_once(live_server, seeded, clock, sent, monkeypatch):
    monkeypatch.setenv("FILDEAU_DEMO_PASSWORD", "Autre-Fictif-2026!")
    lines, code, _message = essential_journeys(live_server.url)
    assert (lines, code) == (["failed direction:connexion status=refuse"], 14)
    assert posts(sent) == [reverse("accounts:login")]


def test_menu_link_in_error_gives_its_status(live_server, seeded, clock, monkeypatch):
    """Une rubrique du menu en panne (ici « Tableaux », lot F15, dont le lien mène par une
    redirection au premier tableau) arrête le contrôle avec son code."""
    from apps.tables import views

    def broken(request, slug):
        raise RuntimeError("panne simulée d'une rubrique")

    monkeypatch.setattr(views, "_page", broken)
    lines, code, _message = essential_journeys(live_server.url)
    assert code == 14
    assert lines == [*ALL_STEPS[:3], "failed direction:menu status=500"]


def test_office_account_without_second_factor_fails_at_code(live_server, demo_env, clock):
    """Comptes semés sans les secrets : aucun code demandé, le contrôle le signale."""
    from apps.accounts.models import TwoFactor

    call_command("seed_demo", stdout=io.StringIO())
    TwoFactor.objects.all().delete()
    lines, code, _message = essential_journeys(live_server.url)
    assert (lines, code) == (["ok direction:connexion", "failed direction:code status=absent"], 14)


def test_preprod_asks_for_no_code(live_server, seeded, clock, sent, settings):
    """Préproduction (D-863) : tous les parcours passent, sans l'étape du code."""
    settings.PREPROD = True
    lines, code, _message = essential_journeys(live_server.url)
    assert (lines, code) == ([line for line in ALL_STEPS if not line.endswith(":code")], 0)
    assert reverse("accounts:login_code") not in posts(sent)


def test_unreachable_site_is_reported_without_its_address(seeded, clock):
    lines, code, message = essential_journeys(NOWHERE)
    assert (lines, code) == (["failed direction:connexion status=injoignable"], 14)
    assert "127.0.0.1" not in message


# --- Refus avant toute requête (T027) : code 2 -----------------------------------------------


@pytest.mark.parametrize(
    "variable", ["FILDEAU_DEMO_PASSWORD", "FILDEAU_DEMO_TOTP_DIRECTION", "FILDEAU_DEMO_TOTP_BUREAU"]
)
def test_missing_variable_is_refused_without_any_request(demo_env, sent, monkeypatch, variable):
    monkeypatch.delenv(variable)
    lines, code, message = essential_journeys(NOWHERE)
    assert (lines, code, sent) == ([], 2, [])
    assert variable in message


def test_unusable_secret_is_refused_without_any_request(demo_env, sent, monkeypatch):
    monkeypatch.setenv("FILDEAU_DEMO_TOTP_BUREAU", "pas-du-base-32!")
    lines, code, message = essential_journeys(NOWHERE)
    assert (lines, code, sent) == ([], 2, [])
    assert "pas-du-base-32" not in message


def test_real_data_environment_is_refused_without_any_request(seeded, sent, monkeypatch):
    monkeypatch.setenv("FILDEAU_DATA_PROTECTED", "1")
    lines, code, message = essential_journeys(NOWHERE)
    assert (lines, code, sent) == ([], 2, [])
    assert message.startswith("Refusé")


def test_an_account_added_by_a_tester_changes_nothing(live_server, seeded, clock, make_user):
    """D-869 : un testeur ajoute qui il veut ; les parcours gardent leurs comptes."""
    make_user("jean")
    lines, code, message = essential_journeys(live_server.url)
    assert (code, message) == (0, "")
    assert all(line.startswith("ok ") for line in lines)


def test_base_url_must_be_a_web_address(demo_env, sent):
    lines, code, message = essential_journeys("caddy")
    assert (lines, code) == ([], 2)
    assert message == "--base-url : adresse http:// ou https:// attendue."
    assert sent == []


# --- Lecture des pages -----------------------------------------------------------------------

PAGE = """<!doctype html><html><head>
<link rel="stylesheet" href="/static/a.css"><link rel="icon" href="/static/i.png">
<script src="/static/b.js"></script><script src="https://cdn.example.invalid/c.js"></script>
<script>/* en ligne */</script><link rel="stylesheet" href="/static/a.css">
</head><body><a href="/hors-menu/">hors menu</a>
<nav><a href="/a/">a</a><a href="/a/#haut">a encore</a><a href="#contenu">ancre</a>
<a href="tel:0000">téléphone</a><a href="mailto:x@example.invalid">courriel</a>
<a href="javascript:void(0)">script</a><a href="https://example.invalid/">ailleurs</a>
<a href="/deconnexion/">sortie</a><a href="?vue=a-venir">vue</a></nav>
<nav><a href="http://localhost/b/">même site</a></nav>
<form method="post" action="/deconnexion/"><input type="hidden" name="csrfmiddlewaretoken"
value="jeton-sortie"></form><form method="post"><input type="hidden"
name="csrfmiddlewaretoken" value="jeton-page"></form></body></html>"""


class RecordingClient(journeys.Client):
    def __init__(self):
        super().__init__("http://caddy", "localhost")
        self.fetched: list[str] = []

    def get(self, path):
        self.fetched.append(path)
        return journeys.Response(status=200, path=path)


def journey_on(client) -> journeys.Journey:
    run = journeys.Run(write=lambda line: None, clock=journeys.Clock())
    return journeys.Journey(journeys.ROLES[0], client, {}, run)


def page_at(path: str) -> journeys.Response:
    page = journeys.Response(status=200, path=path, body=PAGE, html=journeys._Page())
    page.html.feed(PAGE)
    return page


def test_menu_keeps_same_site_links_of_every_nav_once():
    journey = journey_on(RecordingClient())
    assert journey.menu_paths(page_at("/")) == ["/a/", "/?vue=a-venir", "/b/"]


def test_resources_are_style_sheets_and_scripts_of_the_site_once():
    client = RecordingClient()
    journey_on(client).resources([page_at("/"), page_at("/a/")])
    assert client.fetched == ["/static/a.css", "/static/b.js"]


def test_form_token_is_the_one_of_the_form_that_posts_there():
    page = page_at("/demandes/nouvelle/")
    assert journeys.Journey.token(page, "/deconnexion/") == "jeton-sortie"
    assert journeys.Journey.token(page, "/demandes/nouvelle/") == "jeton-page"
    assert journeys.Journey.token(page) == "jeton-sortie"
    with pytest.raises(journeys.StepFailed, match="absent"):
        journeys.Journey.token(page, "/ailleurs/")


def test_cookies_are_kept_secure_ones_included_and_dropped_when_cleared():
    client = journeys.Client("http://caddy", "localhost")
    message = Message()
    message["Set-Cookie"] = "sessionid=abc123; HttpOnly; Path=/; SameSite=Lax; Secure"
    message["Set-Cookie"] = 'messages="W1siX19qc29uX21lc3NhZ2UiXV0:1v"; Path=/; Secure'
    client._keep_cookies(message)
    assert client.cookies == {"sessionid": "abc123", "messages": '"W1siX19qc29uX21lc3NhZ2UiXV0:1v"'}
    cleared = Message()
    cleared["Set-Cookie"] = (
        'sessionid=""; expires=Thu, 01 Jan 1970 00:00:00 GMT; Max-Age=0; Path=/; SameSite=Lax'
    )
    client._keep_cookies(cleared)
    assert client.cookies == {"messages": '"W1siX19qc29uX21lc3NhZ2UiXV0:1v"'}
