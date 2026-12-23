"""« Envoyer en urgence » une intervention déjà planifiée (recette R28-9, R28-10 ; D-631).

La spécification 004 (FR-014) ne l'envoie alors qu'à une personne : la fiche et l'écran ne
proposent plus l'équipe et le disent en une phrase ; un envoi « équipe » forgé est refusé par
une phrase simple, jamais une liste entre crochets. Données fictives seulement.
"""

from datetime import date
from html import unescape

import pytest
from django.urls import reverse

from apps.notifications import urgent
from apps.notifications.forms import TEAM_REFUSED
from apps.notifications.models import Mode
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def planned(bureau, technicien):
    return factories.planned(bureau, [technicien], date(2026, 12, 21), "matin")


def test_the_sheet_and_the_screen_offer_one_person_only(login_client, bureau, planned):
    client = login_client(bureau)
    sheet = unescape(
        client.get(reverse("interventions:detail", args=[planned.number])).content.decode()
    )
    assert "déjà planifiée, elle ne se propose pas à l'équipe" in sheet
    assert "ou proposez-la à l'équipe" not in sheet
    screen = unescape(
        client.get(reverse("notifications:dispatch", args=[planned.number])).content.decode()
    )
    assert f'value="{Mode.TEAM}"' not in screen
    assert "Déjà planifiée, elle ne se propose pas à l'équipe" in " ".join(screen.split())


def test_one_choice_is_a_sentence_and_names_the_replaced_appointment(
    login_client, bureau, technicien, planned
):
    """Un seul choix : une phrase, pas un sélecteur à moitié vide (P43-14) ; le rendez-vous et
    les personnes que l'envoi remplace se lisent avant d'envoyer (FR-015)."""
    url = reverse("notifications:dispatch", args=[planned.number])
    screen = unescape(login_client(bureau).get(url).content.decode())
    assert "urg-switch" not in screen
    assert f'<input type="hidden" name="mode" value="{Mode.DESIGNATED}">' in screen
    assert (
        "Son rendez-vous actuel (lundi 21.12.2026, le matin, avec "
        f"{technicien.display_name}) est remplacé."
    ) in screen


def test_a_request_never_planned_replaces_nothing(login_client, bureau, open_request):
    screen = login_client(bureau).get(reverse("notifications:dispatch", args=[open_request.number]))
    assert "est remplacé" not in screen.content.decode()


def test_a_forged_team_send_is_refused_in_a_plain_sentence(login_client, bureau, planned):
    response = login_client(bureau).post(
        reverse("notifications:dispatch", args=[planned.number]),
        {"mode": Mode.TEAM, "duration": 60, "version": planned.version},
    )
    page = unescape(response.content.decode())
    assert response.status_code == 200
    assert TEAM_REFUSED in page
    assert "['" not in page and '["' not in page
    assert not urgent.open_dispatch(planned)


def test_a_request_still_to_plan_keeps_the_team(login_client, bureau, open_request):
    screen = login_client(bureau).get(reverse("notifications:dispatch", args=[open_request.number]))
    assert f'value="{Mode.TEAM}"' in screen.content.decode()


def test_a_refusal_after_the_screen_opened_is_one_plain_sentence(
    login_client, bureau, open_request, monkeypatch
):
    """Planifiée par quelqu'un d'autre entre l'ouverture de l'écran et l'envoi : la phrase du
    refus seule, sans crochets ni guillemets techniques (R28-10)."""
    from apps.interventions.services import NotPlannableError

    sentence = (
        f"L'intervention {open_request.number} ne s'envoie plus en urgence : "
        "elle est « Planifiée »."
    )

    def refused(*args, **kwargs):
        raise NotPlannableError(sentence)

    monkeypatch.setattr(urgent, "propose_to_team", refused)
    response = login_client(bureau).post(
        reverse("notifications:dispatch", args=[open_request.number]),
        {"mode": Mode.TEAM, "duration": 60, "version": open_request.version},
    )
    page = unescape(response.content.decode())
    assert f"<p>{sentence}</p>" in page or f"<li>{sentence}</li>" in page
    assert f"['{sentence}']" not in page
