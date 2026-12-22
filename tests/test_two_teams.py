"""Au terrain, chacun n'ouvre que ses objets et n'y lit ni prix ni client (D-565, TM-124).

Pour le technicien, puis pour le sous-traitant d'une équipe (tests/two_teams.py), l'essai ouvre
toutes les adresses de l'application. Il n'a pas de liste à tenir : une page ajoutée plus tard
est prise d'elle-même, avec les objets de l'autre équipe.

1. L'adresse d'un objet de l'autre équipe est refusée, en lecture comme en envoi. Elle s'ouvre à
   celui à qui il est ; sinon l'essai ne prouverait rien, et il le dit.
2. Tout ce que la personne reçoit (pages, onglets, messages d'erreur, noms de fichiers) ne
   contient que ce qu'elle a le droit de lire (``READS``) : jamais un prix, un mot de
   facturation ni un client, jamais un occupant ni une intervention pour le sous-traitant, et
   rien de l'autre équipe.

bexio est relié (lot F13), avec un contact, des factures et des acomptes pour chaque équipe : le
terrain n'en lit pas même le nom. Un second essai montre que le bureau, lui, les lit tous.

Les règles plus fines (étape d'un collègue, accès terminé, valeurs d'un formulaire) restent
prouvées dans les essais de chaque app ; le visiteur sans compte, dans
``tests/test_access_inventory.py``. Données fictives seulement.
"""

import html
import itertools
import logging
import re
from datetime import UTC, datetime
from urllib.parse import urljoin

import pytest
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.interventions import closures
from apps.notifications import push
from tests import two_teams
from tests.pages import without_random_values
from tests.test_access_inventory import ROUTES

pytestmark = pytest.mark.django_db

REFUSED = {403, 404, 405}
SIGN_OUT = "accounts:logout"
# Ce que chacun lit de son équipe. Tout le reste, et toute l'autre équipe, lui est caché.
READS = {
    "worker": {"INTERVENTION", "OCCUPANT", "CHANTIER", "SUPPLEMENT", "GROUPE", "PERSONNEL"},
    "subcontractor": {"CHANTIER"},
}
MARK = re.compile(rf"\b(?:{'|'.join(two_teams.KINDS)})-[AB]\b", re.IGNORECASE)
# Devis, acompte, acompte relu dans bexio et coût horaire de l'essai, quel que soit le
# séparateur ; mots du bureau.
MONEY = re.compile(
    r"48.{0,8}763|6.{0,8}789[.,]15|5.{0,8}432[.,]10|87[.,]35"
    r"|\bCHF\b|\bprix\b|factur|devis|acompte|rentabilit|demandeur|bexio",
    re.IGNORECASE,
)
# Onglets, filtres, semaines et pages suivantes que propose une page.
LINK = re.compile(r'\b(?:href|src|hx-get)="([^"]*\?[^"]*)"')


@pytest.fixture
def teams(make_user, settings, tmp_path, monkeypatch, bexio_on, bexio_fake):
    """Un mardi matin de travail, bexio relié (faux service), sans calendrier de l'entreprise ni
    envoi aux appareils."""
    settings.MEDIA_ROOT = tmp_path / "media"
    moment = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: moment)
    # Un bon millier de refus attendus : leurs traces ne disent rien et ralentissent l'essai.
    monkeypatch.setattr(logging.getLogger("django.request"), "disabled", True)
    with closures.use(), push.inline():
        yield two_teams.build(make_user, bexio_fake)


class Reader:
    """Une personne connectée : ce qu'elle lit et où elle l'a lu d'abord, les liens proposés."""

    def __init__(self, client):
        self.client = client
        self.read = {}
        self.links = {}

    def get(self, url: str) -> int:
        return self._send("get", url)

    def post(self, url: str) -> int:
        return self._send("post", url)

    def _send(self, method: str, url: str) -> int:
        response = getattr(self.client, method)(url)
        text = _text(response)
        for found in itertools.chain(MARK.finditer(text), MONEY.finditer(text)):
            word = found.group().upper()
            if word not in self.read:
                passage = " ".join(text[max(0, found.start() - 60) : found.end() + 60].split())
                self.read[word] = f"{method.upper()} {url} : …{passage}…"
        for link in LINK.findall(text):
            target = urljoin(url, html.unescape(link))
            if target.startswith("/"):  # jamais une adresse d'un autre site
                self.links[target] = url
        return response.status_code


def _text(response) -> str:
    """Le texte d'une réponse et ses en-têtes ; d'un fichier, les en-têtes seuls."""
    body = b"".join(response) if response.streaming else response.content
    kind = response.headers.get("Content-Type", "")
    shown = body.decode() if "text" in kind or "json" in kind else ""
    return f"{without_random_values(shown)}\n{response.headers}"


def _addresses(name, pattern, *teams):
    """Les adresses d'une route pour les objets de ces équipes, chacune avec l'équipe de son
    dernier objet (la photo d'un chantier, les heures d'une intervention)."""
    converters = pattern.pattern.converters
    choices = [
        [(value, team) for team in teams for value in team.values(converter)]
        for converter in converters.values()
    ]
    for picked in itertools.product(*choices):
        values = [value for value, _ in picked]
        owner = picked[-1][1] if picked else None
        yield reverse(name, kwargs=dict(zip(converters, values, strict=True))), owner


def _opens(client, url) -> bool:
    status = client.get(url).status_code
    if status == 405:  # une adresse qui ne fait que recevoir : essayée, puis défaite
        with transaction.atomic():
            status = client.post(url).status_code
            transaction.set_rollback(True)
    return status not in REFUSED


@pytest.mark.parametrize("role", READS)
def test_everyone_opens_and_reads_only_his_own(teams, login_client, role):
    mine, theirs = teams["A"], teams["B"]
    person = getattr(mine, role)
    reader = Reader(login_client(person))
    owners = [(owner, login_client(owner)) for owner in (theirs.worker, theirs.subcontractor)]
    opened, untried = [], []
    for name, pattern in ROUTES:
        policy = pattern.callback.access_policy
        if name == SIGN_OUT:
            continue
        if policy != "public" and not person.allows(policy):
            # Refusée par sa règle, avant de lire l'identifiant : une adresse suffit.
            for url, _ in itertools.islice(_addresses(name, pattern, theirs), 1):
                assert reader.get(url) == 403, name
            continue
        for url, owner in _addresses(name, pattern, mine, theirs):
            if owner is not theirs:
                reader.get(url)
            elif not {reader.get(url), reader.post(url)} <= REFUSED:
                opened.append(url)
        if pattern.pattern.converters and not any(
            _opens(client, url)
            for owner, client in owners
            if owner.allows(policy)
            for url, _ in _addresses(name, pattern, theirs)
        ):
            untried.append(name)
    for url in list(reader.links):
        reader.get(url)

    assert not opened, "Objets de l'autre équipe ouverts"
    assert not untried, "Aucun objet à ouvrir : ajoutez-en un par équipe dans tests/two_teams.py"
    allowed = {mine.says(kind) for kind in READS[role]}
    surplus = {word: where for word, where in reader.read.items() if word not in allowed}
    assert not surplus, "Lu sans en avoir le droit"
    assert reader.read.keys() == allowed, "Des pages de la personne n'ont pas été ouvertes"


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_the_office_reads_in_bexio_what_the_ground_never_does(teams, login_client, role):
    """Sans quoi le silence du terrain ne prouverait rien : contact, factures et acomptes relus
    sont là pour les deux équipes. Les réglages de bexio s'ouvrent à la Direction seule."""
    person = User.objects.get(role=role)
    client = login_client(person)

    def page(name, *args) -> str:
        return html.unescape(_text(client.get(reverse(name, args=args))))

    for name, pattern in ROUTES:
        if name.startswith("bexio:"):
            allowed = person.allows(pattern.callback.access_policy)
            for team in teams.values():
                opened = [_opens(client, url) for url, _ in _addresses(name, pattern, team)]
                assert any(opened) is allowed, (name, team.letter)

    to_check = page("billing:to_invoice")
    for team in teams.values():
        intervention, _, site, invoiced = team.numbers
        assert team.says("BEXIO") in page("directory:requester", team.first)
        for title in (f"Intervention {intervention}", f"Chantier {site}"):
            shown = rf"{title}</span>.{{0,120}}facture bexio n° {team.says('BEXIO')}"
            assert re.search(shown, to_check), title
        for number in (site, invoiced):
            assert "5'432.10" in page("worksites:detail", number)
    if role == "direction":
        settings_page = page("bexio:settings")
        assert "Compte bexio fictif" in settings_page
        assert "Heures bexio fictives" in settings_page
