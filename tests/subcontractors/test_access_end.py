"""Fin d'accès à minuit, heure de Genève (spec 018, T013 ; FR-011, SC-003, R4, D-303, TM-072).

Fin au 31.12.2026 : le 31 à 23:59 il passe le mot de passe ; le 1er janvier à 0:00, réponse
403 et message de FR-011 après un mot de passe juste seulement ; une connexion qui attendait
son code est abandonnée avec ce message ; une session ouverte est fermée à la requête
suivante (HTMX compris) ; un envoi de photo arrivé à 0:00 n'enregistre rien. Données fictives.
"""

from datetime import date

import pyotp
import pytest
from django.contrib.auth import SESSION_KEY
from django.test import Client
from django.urls import reverse

from apps.accounts.forms import INVALID_LOGIN
from apps.worksites.models import Photo
from tests import factories
from tests import files as test_files
from tests.conftest import PASSWORD, post_login
from tests.subcontractors.conftest import activate_two_factor
from tests.worksites import make

pytestmark = pytest.mark.django_db

ENDED = "Votre accès a pris fin le 31.12.2026. Demandez au bureau de le prolonger."
LAST_MINUTE = (2026, 12, 31, 23, 59)
MIDNIGHT = (2027, 1, 1, 0, 0)


@pytest.fixture
def sam(firm):
    user = factories.subcontractor(
        firm, password=PASSWORD, ends_on=date(2026, 12, 31), first_name="Sam", last_name="Exemple"
    )
    user.two_factor_secret = activate_two_factor(user)
    return user


def _messages(response) -> str:
    return " ".join(str(message) for message in response.context["messages"])


# --- Connexion -----------------------------------------------------------------------------


def test_the_last_minute_still_passes_the_password(geneva, sam):
    geneva.set(*LAST_MINUTE)
    response = post_login(Client(), sam.username, PASSWORD)
    assert response.status_code == 302
    assert response["Location"] == reverse("accounts:login_code")


def test_at_midnight_a_right_password_is_refused_with_the_end_date(geneva, sam):
    geneva.set(*MIDNIGHT)
    client = Client()
    response = post_login(client, sam.username, PASSWORD)
    assert response.status_code == 403
    assert ENDED in response.content.decode()
    assert SESSION_KEY not in client.session
    # Rien n'attend un code : la page du code renvoie à la connexion.
    assert client.get(reverse("accounts:login_code")).status_code == 302


def test_at_midnight_a_wrong_password_gets_the_usual_message_and_reveals_nothing(geneva, sam):
    geneva.set(*MIDNIGHT)
    response = post_login(Client(), sam.username, "mauvais-mot-de-passe-fictif")
    assert response.status_code == 200
    content = response.content.decode()
    assert INVALID_LOGIN.replace("'", "&#x27;") in content or INVALID_LOGIN in content
    assert "a pris fin" not in content
    assert "31.12.2026" not in content


def test_a_login_waiting_for_its_code_is_dropped_at_midnight(geneva, sam):
    client = Client()
    geneva.set(*LAST_MINUTE)
    assert post_login(client, sam.username, PASSWORD)["Location"] == reverse("accounts:login_code")
    geneva.set(*MIDNIGHT)
    code = pyotp.TOTP(sam.two_factor_secret).now()
    response = client.post(reverse("accounts:login_code"), {"code": code}, follow=True)
    assert response.redirect_chain[0] == (reverse("accounts:login"), 302)
    assert ENDED in _messages(response)
    assert SESSION_KEY not in client.session


# --- Session ouverte -----------------------------------------------------------------------


def test_an_open_session_is_closed_at_the_next_request_after_midnight(geneva, sam, login_client):
    geneva.set(*LAST_MINUTE)
    client = login_client(sam)
    assert client.get(reverse("accounts:profile")).status_code == 200
    geneva.set(*MIDNIGHT)
    response = client.get(reverse("accounts:profile"), follow=True)
    assert response.redirect_chain[0][0].startswith(reverse("accounts:login"))
    assert ENDED in _messages(response)
    assert SESSION_KEY not in client.session


def test_an_htmx_request_after_midnight_goes_to_the_login_page(geneva, sam, login_client):
    geneva.set(*LAST_MINUTE)
    client = login_client(sam)
    geneva.set(*MIDNIGHT)
    response = client.get(reverse("accounts:profile"), HTTP_HX_REQUEST="true")
    login = reverse("accounts:login")
    assert response["HX-Redirect"] == f"{login}?next={reverse('accounts:profile')}"
    assert SESSION_KEY not in client.session
    page = client.get(reverse("accounts:login"))
    assert ENDED in _messages(page)


def test_an_access_ended_by_hand_says_the_day_of_the_gesture(geneva, sam, login_client, bureau):
    """Recette R40-6 (D-685) : l'accès coupé le 28.12 à 15 h disait « a pris fin le 27.12 », un
    jour où il travaillait encore. La fiche, la liste et la connexion disent le jour du geste."""
    geneva.set(2026, 12, 28, 15, 0)
    office = login_client(bureau)
    office.post(reverse("subcontractors:end_access", args=[sam.pk]))
    sam.refresh_from_db()
    assert sam.access_ends_on == date(2026, 12, 27)  # fermé tout de suite, le jour même
    refused = post_login(Client(), sam.username, PASSWORD)
    assert refused.status_code == 403
    assert "Votre accès a pris fin le 28.12.2026." in refused.content.decode()
    sheet = reverse("subcontractors:detail", args=[sam.pk])
    listed = reverse("subcontractors:list") + "?etat=termines"
    company = reverse("directory:company", args=[sam.company_id])
    for page in (sheet, listed, company):
        assert "Accès terminé le 28.12.2026" in office.get(page).content.decode(), page
    # Le lendemain aussi ; et une fin atteinte d'elle-même garde son dernier jour.
    geneva.set(2026, 12, 29, 8, 0)
    assert "Accès terminé le 28.12.2026" in office.get(sheet).content.decode()
    sam.access_ends_on = date(2026, 12, 25)
    sam.save(update_fields=["access_ends_on"])
    assert "Accès terminé le 25.12.2026" in office.get(sheet).content.decode()


def test_a_photo_arriving_at_midnight_saves_nothing(geneva, sam, login_client, bureau):
    site = make.worksite(bureau)
    geneva.set(*LAST_MINUTE)
    client = login_client(sam)
    geneva.set(*MIDNIGHT)
    response = client.post(
        reverse("worksites:photo_add", args=[site.number]),
        {"gallery": [test_files.image(name="arrivee-a-minuit.png", size=(32, 24))]},
    )
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("accounts:login"))
    assert not Photo.objects.exists()
    assert SESSION_KEY not in client.session


def test_an_employee_session_is_never_closed_by_the_access_rule(geneva, technicien, login_client):
    geneva.set(*LAST_MINUTE)
    client = login_client(technicien)
    geneva.set(*MIDNIGHT)
    assert client.get(reverse("accounts:profile")).status_code == 200
    assert SESSION_KEY in client.session
