"""Un formulaire n'est enregistré qu'une fois (``apps/core/submissions.py`` ; D-040, D-562).

Six formulaires ajoutent quelque chose hors d'une intervention : photos, observation, travail
supplémentaire et document d'un chantier, heures supplémentaires (pour soi, ou notées par le
bureau), entrée au dépôt. Chacun s'ouvre dans sa vraie page, qui porte un jeton d'envoi ; renvoyé
(réponse perdue, double appui, même au même instant), il n'enregistre rien de plus et le dit.
Données fictives.
"""

import re
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError
from django.db import transaction
from django.test import Client
from django.urls import reverse
from django.utils.html import escape

from apps.core.models import FormSubmission
from apps.core.submissions import ALREADY, USED_ELSEWHERE, AlreadyRecordedError, recorded_once
from apps.stock.models import Article, Kind, Movement
from apps.timesheets.models import Overtime
from apps.worksites.models import Document, ExtraWork, Observation, Photo
from tests import factories
from tests import files as test_files
from tests.locks import race
from tests.worksites import make

pytestmark = pytest.mark.django_db

APPS = Path(__file__).resolve().parent.parent.parent / "apps"
TOKEN = re.compile(r'<input type="hidden" name="token" value="([0-9a-f-]{36})"')
SIX_FORMS = (
    "photos",
    "observation",
    "travail supplémentaire",
    "document",
    "heures supplémentaires",
    "heures supplémentaires (bureau)",
    "entrée au dépôt",
)


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@dataclass
class Page:
    """Une page de formulaire ouverte par une personne : sa saisie, neuve à chaque envoi, ce
    qu'elle enregistre et comment la page d'arrivée le montre."""

    client: Client
    url: str
    entry: object  # rend les champs saisis
    recorded: object  # les lignes enregistrées
    shown: str

    def token(self) -> str:
        """Le jeton que porte la page qui s'ouvre."""
        response = self.client.get(self.url)
        assert response.status_code == 200, self.url
        (token,) = TOKEN.findall(response.content.decode())
        return token

    def send(self, token=None, **changes):
        data = self.entry() | changes | ({"token": token} if token else {})
        return self.client.post(self.url, data)

    def count(self) -> int:
        return self.recorded.count()


@pytest.fixture
def step(bureau, technicien, technicien_b):
    site = make.worksite(bureau, team=[technicien, technicien_b])
    return make.step(site, bureau, label="Colonnes", team=[technicien, technicien_b])


@pytest.fixture
def article(bureau):
    return factories.article(bureau, quantity="10", unit="pce")


@pytest.fixture
def forms(login_client, bureau, technicien, step, article) -> dict[str, Page]:
    field, office = login_client(technicien), login_client(bureau)
    number = [step.worksite.number]

    def hours():
        return {"day": make.today().isoformat(), "duration": "0:30", "note": "Colonne bouchée"}

    return {
        "photos": Page(
            field,
            reverse("worksites:photo_add", args=number),
            lambda: {"step": "", "gallery": [test_files.image("colonne.png", size=(32, 24))]},
            Photo.objects.all(),
            "Photo colonne.jpg",  # réduite en JPEG
        ),
        "observation": Page(
            field,
            reverse("worksites:observation_add", args=number),
            lambda: {"step": step.pk, "text": "Joint à reprendre."},
            Observation.objects.all(),
            "Joint à reprendre.",
        ),
        "travail supplémentaire": Page(
            field,
            reverse("worksites:extra_add", args=number),
            lambda: {"step": step.pk, "text": "Vanne d'arrêt à remplacer."},
            ExtraWork.objects.all(),
            "Vanne d'arrêt à remplacer.",
        ),
        "document": Page(
            field,
            reverse("worksites:document_send", args=number),
            lambda: {"step": step.pk, "label": "Schéma", "file": test_files.pdf("schema.pdf")},
            Document.objects.all(),
            "Schéma",
        ),
        "heures supplémentaires": Page(
            field,
            reverse("timesheets:my_overtime_add"),
            hours,
            Overtime.objects.all(),
            "Colonne bouchée",
        ),
        "heures supplémentaires (bureau)": Page(
            office,
            reverse("timesheets:overtime_add", args=[technicien.pk]),
            hours,
            Overtime.objects.all(),
            "Colonne bouchée",
        ),
        "entrée au dépôt": Page(
            office,
            reverse("stock:entry", args=[article.pk]),
            lambda: {"quantity": "5", "unit": "pce", "note": "Livraison du grossiste"},
            Movement.objects.filter(kind=Kind.ENTRY),
            "Livraison du grossiste",
        ),
    }


def files_in(folder: Path) -> int:
    return sum(1 for path in folder.rglob("*") if path.is_file())


# Les six formulaires ------------------------------------------------------------------------


@pytest.mark.parametrize("name", SIX_FORMS)
def test_a_form_sent_again_records_nothing_more_and_says_so(forms, media, name):
    page = forms[name]
    token = page.token()
    first = page.send(token)
    assert (first.status_code, page.count()) == (302, 1)
    written = files_in(media)
    again = page.send(token)
    assert (again.status_code, again.url) == (302, first.url)
    assert page.count() == 1
    assert files_in(media) == written
    # « Vérifiez ici » : la page montre ce qui a été enregistré.
    arrival = page.client.get(again.url).content.decode()
    assert ALREADY in arrival and escape(page.shown) in arrival
    # La page rouverte porte un autre jeton : un nouvel ajout, même identique, est enregistré.
    fresh = page.token()
    assert fresh != token
    assert page.send(fresh).status_code == 302
    assert page.count() == 2


def test_the_stock_goes_up_once(forms, article):
    page = forms["entrée au dépôt"]
    token = page.token()
    for _ in range(2):
        page.send(token)
    article.refresh_from_db()
    assert article.quantity == 15


def test_a_form_sent_again_by_htmx_leads_to_the_same_sheet(forms):
    """Les formulaires d'un chantier partent par HTMX : la réponse redirige par son en-tête."""
    page = forms["observation"]
    data = page.entry() | {"token": page.token()}
    first, again = (page.client.post(page.url, data, headers={"HX-Request": "true"}) for _ in "ab")
    assert first["HX-Redirect"] == again["HX-Redirect"]
    assert page.count() == 1
    assert ALREADY in page.client.get(again["HX-Redirect"]).content.decode()


def test_a_refused_entry_gives_its_token_back(forms, article):
    """Refusé par le formulaire ou par le service, rien n'est noté : la même page, corrigée,
    s'enregistre."""
    page = forms["observation"]
    token = page.token()
    refused = page.send(token, text=" ")
    assert refused.status_code == 200
    assert TOKEN.findall(refused.content.decode()) == [token]
    assert (page.send(token).status_code, page.count()) == (302, 1)

    page = forms["entrée au dépôt"]
    token = page.token()
    Article.objects.filter(pk=article.pk).update(unit="m")
    refused = page.send(token)
    assert refused.status_code == 200
    assert TOKEN.findall(refused.content.decode()) == [token]
    assert (page.send(token, unit="m").status_code, page.count()) == (302, 1)


def test_a_token_serves_one_person_and_one_form(forms, login_client, technicien_b):
    photos, note = forms["photos"], forms["observation"]
    token = photos.token()
    assert photos.send(token).status_code == 302
    colleague = replace(photos, client=login_client(technicien_b))
    for page, count in ((note, 0), (colleague, 1)):
        refused = page.send(token)
        assert refused.status_code == 200
        assert USED_ELSEWHERE in refused.content.decode()
        assert page.count() == count


@pytest.mark.parametrize("name", SIX_FORMS)
def test_a_page_opened_before_the_update_still_records(forms, name):
    """Sans jeton (D-071), la saisie n'est jamais perdue ; un jeton illisible est refusé."""
    page = forms[name]
    assert (page.send().status_code, page.count()) == (302, 1)
    assert (page.send("illisible").status_code, page.count()) == (200, 1)
    assert not FormSubmission.objects.exists()


# Au même instant ----------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_a_double_tap_records_once(login_client, bureau):
    """Deux envois du même formulaire au même instant, chacun dans sa transaction : le second
    attend le premier, puis reçoit la réponse d'un renvoi, jamais une erreur."""
    item = factories.article(bureau, quantity="10")
    page = Page(
        login_client(bureau),
        reverse("stock:entry", args=[item.pk]),
        lambda: {"quantity": "5", "unit": "pce", "note": "Livraison"},
        Movement.objects.filter(kind=Kind.ENTRY),
        "Livraison",
    )
    other = replace(page, client=login_client(bureau))
    token = page.token()
    outcomes = race(lambda: page.send(token), lambda: other.send(token))
    assert [outcomes[name].status_code for name in ("first", "second")] == [302, 302]
    assert ALREADY in other.client.get(outcomes["second"].url).content.decode()
    item.refresh_from_db()
    assert (page.count(), item.quantity) == (1, 15)


@pytest.mark.django_db(transaction=True)
def test_a_send_that_fails_leaves_its_place_to_the_next(technicien):
    """Le premier envoi n'aboutit pas : le second, qui l'attendait, enregistre."""
    request = SimpleNamespace(user=technicien, path="/essai/")
    form = SimpleNamespace(cleaned_data={"token": uuid.uuid4()})

    def send() -> str:
        try:
            with recorded_once(request, form):
                return "enregistré"
        except AlreadyRecordedError:
            return "déjà"

    def lost() -> str:
        outcome = send()
        transaction.set_rollback(True)
        return outcome

    assert race(lost, send) == {"first": "enregistré", "second": "enregistré"}
    assert FormSubmission.objects.count() == 1
    assert send() == "déjà"


def test_nothing_is_kept_when_the_entry_is_refused(technicien):
    request = SimpleNamespace(user=technicien, path="/essai/")
    form = SimpleNamespace(cleaned_data={"token": uuid.uuid4()})
    with pytest.raises(ValidationError), recorded_once(request, form):
        raise ValidationError("Refusé.")
    assert not FormSubmission.objects.exists()


# La promesse écrite -------------------------------------------------------------------------

# Retirer deux fois ne fait rien de plus : ces formulaires n'ont pas besoin de jeton. Une prise du
# dépôt non plus : la base n'en garde qu'une annulation (``stock_movement_cancels_unique``).
REMOVALS = {"_remove.html", "_remove_photo.html", "_today.html"}

# Deux acomptes égaux sont permis, donc pas de jeton : la page n'écrit jamais la promesse, mais
# « peut-être déjà enregistré », et où regarder (``data-retry``, D-911).
OWN_WORDS = {"deposit_form.html"}


def test_a_form_that_promises_it_carries_a_token():
    """« Votre saisie est gardée : réessayez. Rien ne sera enregistré deux fois. »
    (``core/field.js``) s'écrit dans les formulaires qui ont une place pour ce message : chacun,
    ajouté plus tard compris, porte un jeton d'envoi."""
    promising = []
    for template in sorted(APPS.glob("*/templates/**/*.html")):
        source = template.read_text(encoding="utf-8")
        for form in re.findall(r"<form\b.*?</form>", source, re.DOTALL):
            if ("data-send-error" in form or "_send.html" in form) and (
                template.name not in REMOVALS
            ):
                if template.name in OWN_WORDS:  # pas la promesse : sa propre phrase
                    retry = re.search(r'data-retry="([^"]+)"', form)
                    assert retry and "deux fois" not in retry[1], template
                    continue
                promising.append(template.name)
                assert re.search(r"form\.token \}\}|form\.hidden_fields", form), template
    assert {"photo_form.html", "observation_form.html", "extra_form.html"} <= set(promising)
    assert {"document_send.html", "material.html", "take.html"} <= set(promising)
