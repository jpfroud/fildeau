"""La pastille et le nom court d'une personne, les mêmes sur toutes les pages (R-35, FR-011 de 002,
D-547, D-768).

Calculées pour les seules personnes d'une page, deux personnes portaient « DT » dans « Employés »
et dans l'envoi d'une urgence, « DT » et « DT2 » au planning.
"""

import re
from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.initials import short_name, team_initials
from apps.interventions import planning
from apps.interventions.models import WorkerColor
from tests import factories

pytestmark = pytest.mark.django_db

# Pastilles d'une page : listes et fiche, planning, messages d'un groupe.
MARK = re.compile(
    r'<span class="(?:person-avatar|chip chip--\w+|chat-who)[^"]*" aria-hidden="true">'
    r'(?:<small>|<span class="three">)?([^<]+)<'
)


def _three(mark) -> str:
    """Trois signes, plus petits dans les petits ronds seulement (D-768)."""
    return f'<span class="three">{mark}</span>'


@pytest.fixture
def jean(make_user):
    return make_user("jean", role="technicien", first_name="Jean", last_name="Dupont")


@pytest.fixture
def julie(make_user):
    return make_user("julie", role="technicien", first_name="Julie", last_name="Droz")


def _marks(client, url) -> set[str]:
    response = client.get(url)
    assert response.status_code == 200, url
    return set(MARK.findall(response.content.decode()))


def test_the_same_mark_on_every_page_even_alone(login_client, direction, jean, julie):
    """Le planning du jour et la fiche ne montrent que Julie : sa pastille y reste celle des
    listes, où Jean est à côté d'elle."""
    client = login_client(direction)
    today = timezone.localdate()
    monday = today - timedelta(days=today.weekday())
    factories.planned(direction, [julie], monday)
    request = factories.intervention(direction)
    group = factories.chat_group(direction, julie)
    factories.chat_message(group, julie)
    together = [
        reverse("staff:list"),
        reverse("notifications:dispatch", args=[request.number]),
        reverse("timesheets:week"),
        reverse("planning:week"),
    ]
    for url in together:
        shown = _marks(client, url)
        assert shown >= {"JDu", "JDr"} and "JD" not in shown, url
    alone = [
        f"{reverse('planning:month')}?mois={monday:%Y-%m}",
        f"{reverse('planning:day')}?jour={monday:%Y-%m-%d}",
        reverse("staff:edit", args=[julie.pk]),
        reverse("chat:conversation", args=[group.pk]),
        reverse("chat:members", args=[group.pk]),
    ]
    for url in alone:
        shown = _marks(client, url)
        assert "JDr" in shown and "JD" not in shown, url
    card = client.get(reverse("staff:detail", args=[julie.pk])).content.decode()
    assert f'<span aria-hidden="true">{_three("JDr")}</span>' in card


def test_a_number_in_the_name_stays_in_the_mark(login_client, direction, make_user):
    for n, last in enumerate(("Technicien", "Technicien 2"), start=1):
        make_user(f"demo{n}", role="technicien", first_name="Démo", last_name=last)
    client = login_client(direction)
    request = factories.intervention(direction)
    for url in (reverse("staff:list"), reverse("notifications:dispatch", args=[request.number])):
        assert _marks(client, url) >= {"DT", "DT2"}, url


def test_a_long_mark_is_smaller_in_its_round_frame(login_client, direction, jean, make_user):
    """« JDup » et « JDub » : quatre signes touchaient le bord de la pastille ronde, au planning
    aussi, la semaine, le jour et le mois (D-608 ; réunion de 024 et de 025). Mesuré dans
    tests/e2e/test_staff_forms.py."""
    jules = make_user("jules", role="technicien", first_name="Jules", last_name="Dubois")
    # Le mois ne montre que les personnes qui y ont quelque chose.
    factories.planned(direction, [jean, jules], planning.today(), "matin")
    client = login_client(direction)
    page = client.get(reverse("staff:list")).content.decode()
    ring = '<span class="person-avatar person-ring" aria-hidden="true">'
    for mark in ("JDup", "JDub"):
        assert f"{ring}<small>{mark}</small></span>" in page, mark
    assert f"{ring}DD</span>" in page
    card = client.get(reverse("staff:detail", args=[jean.pk])).content.decode()
    assert '<span aria-hidden="true"><small>JDup</small></span>' in card
    week = client.get(reverse("planning:week")).content.decode()
    for mark in ("JDup", "JDub"):
        assert re.search(
            rf'<span class="chip chip--\w+" aria-hidden="true"><small>{mark}</small></span>', week
        ), mark
    for url in (reverse("planning:day"), reverse("planning:month")):
        page = client.get(url).content.decode()
        for mark in ("JDup", "JDub"):
            assert f"><small>{mark}</small></span>" in page, (url, mark)
            assert f">{mark}</span>" not in page, (url, mark)


def test_the_round_frame_wears_the_planning_colour_everywhere(login_client, direction, jean, julie):
    """B-F15, D-608 : le rond du planning, à la couleur de la personne, dans chaque liste et sur sa
    fiche ; gris pour qui n'en a pas (le bureau, une personne que le planning n'a pas montrée). Lire
    une liste n'en donne aucune."""
    client = login_client(direction)
    group = factories.chat_group(direction, jean)
    factories.chat_message(group, jean)
    client.get(reverse("staff:list"))
    assert not WorkerColor.objects.exists()
    WorkerColor.objects.create(worker=jean, color="pink")
    mark = _three("JDu")
    ringed = f'<span class="person-avatar person-ring chip--pink" aria-hidden="true">{mark}</span>'
    request = factories.intervention(direction)
    for url in (
        reverse("staff:list"),
        reverse("notifications:dispatch", args=[request.number]),
        reverse("timesheets:week"),
        reverse("chat:members", args=[group.pk]),
    ):
        page = client.get(url).content.decode()
        assert ringed in page, url
        assert page.count("person-ring chip--") == 1, url
    page = client.get(reverse("staff:list")).content.decode()
    assert f'<span class="person-avatar person-ring" aria-hidden="true">{_three("JDr")}<' in page
    card = client.get(reverse("staff:detail", args=[jean.pk])).content.decode()
    assert '<span class="emp-portrait person-ring chip--pink">' in card
    talk = client.get(reverse("chat:conversation", args=[group.pk])).content.decode()
    assert f'<span class="chat-who person-ring chip--pink" aria-hidden="true">{mark}<' in talk
    assert WorkerColor.objects.count() == 1


def test_everyone_counts_even_deactivated_or_subcontractor(direction, julie, make_user):
    """Une pastille ne change pas quand quelqu'un part : le planning d'hier montre encore les
    deux, et celui d'aujourd'hui montre aussi les sous-traitants."""
    left = make_user(
        "jean", role="technicien", first_name="Jean", last_name="Dupont", is_active=False
    )
    firm = factories.company(direction)
    outside = factories.subcontractor(firm, first_name="Jules", last_name="Damien")
    found = team_initials()
    marks = [found[user.pk] for user in (julie, left, outside, direction)]
    assert marks == ["JDr", "JDu", "JDa", "DD"]


def test_my_own_mark_is_the_one_others_see(login_client, jean, julie):
    """En haut de l'écran et dans « Profil » (R23-2) : « JDr », comme dans les listes ; « JD » y
    disait deux personnes."""
    page = login_client(julie).get(reverse("accounts:profile")).content.decode()
    assert f'<span class="avatar" aria-hidden="true">{_three("JDr")}</span>' in page
    assert f'<span class="avatar avatar--lg" aria-hidden="true">{_three("JDr")}</span>' in page


def test_two_people_never_share_a_short_name(login_client, direction, jean, make_user):
    """R24-6 : « Jean D. » disait deux personnes au tableau de bord et dans les alertes. Le nom
    court suit un compte ajouté ou renommé, sans attendre."""
    assert short_name(jean) == "Jean D."
    other = make_user("jean.droz", role="technicien", first_name="Jean", last_name="Droz")
    assert (short_name(jean), short_name(other)) == ("Jean Du.", "Jean Dr.")
    page = login_client(direction).get(reverse("home")).content.decode()
    assert ">Jean Du.</span>" in page and ">Jean Dr.</span>" in page and "Jean D." not in page
    other.last_name = "Martin"
    other.save()
    assert (short_name(jean), short_name(other)) == ("Jean D.", "Jean M.")


def test_a_list_reads_the_team_once(login_client, direction, jean, julie, make_user):
    client = login_client(direction)
    url = reverse("staff:list")
    client.get(url)
    with CaptureQueriesContext(connection) as few:
        client.get(url)
    for number in range(4):
        make_user(f"autre{number}", role="technicien", first_name="Autre", last_name=f"Nom{number}")
    with CaptureQueriesContext(connection) as many:
        client.get(url)
    assert len(many) == len(few)
