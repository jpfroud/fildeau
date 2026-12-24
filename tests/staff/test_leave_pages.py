"""« Congés / Vacances » : le solde sous chaque demande, la saisie avec le choix de la personne et
les droits de toute l'équipe (E-G2, E-G8, D-426)."""

import re
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from apps.core.models import AuditEntry
from apps.interventions.schedules import ALL
from apps.staff import balance, leave
from apps.staff.models import LeaveEntitlement, LeaveRequest
from tests import factories
from tests.staff.conftest import leave_data, next_monday

pytestmark = pytest.mark.django_db

NEW, RIGHTS = "/conges/ajouter/", "/conges/droits/"


def _right(person, year, days, by, carryover="0"):
    return LeaveEntitlement.objects.create(
        employee=person, year=year, days=Decimal(days), carryover=Decimal(carryover), updated_by=by
    )


def _text(response) -> str:
    """Le texte de la page, sans balises et sur une ligne."""
    main = response.content.decode().split("<main", 1)[1]
    text = strip_tags(main).replace("&#x27;", "'").replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", text)


# Solde sous chaque demande -----------------------------------------------------------------------


def test_a_request_says_what_is_left_after_it(login_client, direction, bureau, technicien, monday):
    """E-G2 : la décision se prend sans chercher le solde ; le congé en attente n'en est pas encore
    déduit."""
    _right(technicien, monday.year, "20", direction)
    leave.request_leave(leave_data(monday, monday + timedelta(days=3)), actor=technicien)
    told = f"Restant {monday.year} : 20 jours, 16 après ce congé"
    for user in (direction, bureau):
        assert told in _text(login_client(user).get(reverse("staff:leave")))
    mine = login_client(technicien).get(reverse("staff:my_leave"), {"annee": monday.year})
    assert told in _text(mine)


def test_missing_days_are_said_before_the_decision(login_client, direction, technicien, monday):
    _right(technicien, monday.year, "2", direction)
    leave.request_leave(leave_data(monday, monday + timedelta(days=3)), actor=technicien)
    page = _text(login_client(direction).get(reverse("staff:leave")))
    assert f"Restant {monday.year} : 2 jours, il manque 2 jours pour ce congé" in page


def test_a_right_not_entered_leads_the_direction_to_it(
    login_client, direction, bureau, technicien, monday
):
    leave.request_leave(leave_data(monday), actor=technicien)
    target = f'<a href="{RIGHTS}?annee={monday.year}">Droit {monday.year} à saisir</a>'
    assert target in login_client(direction).get(reverse("staff:leave")).content.decode()
    page = login_client(bureau).get(reverse("staff:leave"))
    assert f"Jours {monday.year} pas encore notés" in _text(page)
    assert RIGHTS not in page.content.decode()
    # À la personne elle-même (R60) : « vos jours », jamais « droit ».
    mine = login_client(technicien).get(reverse("staff:my_leave"), {"annee": monday.year})
    assert f"Vos jours {monday.year} ne sont pas encore notés" in _text(mine)


def test_a_special_leave_says_it_is_not_taken_from_the_balance(
    login_client, direction, technicien, monday
):
    _right(technicien, monday.year, "20", direction)
    leave.request_leave(leave_data(monday, kind="conge"), actor=technicien)
    page = _text(login_client(direction).get(reverse("staff:leave")))
    assert "pas pris sur le solde" in page and "après ce congé" not in page


def test_a_leave_over_new_year_shows_both_years(direction, technicien):
    _right(technicien, 2026, "10", direction)
    _right(technicien, 2027, "20", direction)
    found = balance.balances_by_year([technicien.pk], [2026, 2027])
    start, end = date(2026, 12, 28), date(2027, 1, 8)
    lines = balance.years_after(found, technicien.pk, start, end, "journee", {}, lambda day: ALL)
    assert [(line.year, line.days, line.after) for line in lines] == [(2026, 4, 6), (2027, 6, 14)]


def test_many_requests_take_fixed_reads(login_client, direction, make_user):
    client = login_client(direction)
    client.get(reverse("staff:leave"))

    def reads() -> int:
        with CaptureQueriesContext(
            connection,
        ) as captured:
            assert client.get(reverse("staff:leave")).status_code == 200
        return len(captured)

    def ask(number):
        person = make_user(f"conge{number}.test", "technicien")
        _right(person, next_monday().year, "20", direction)
        leave.request_leave(leave_data(next_monday()), actor=person)

    ask(1)
    before = reads()
    for number in range(2, 6):
        ask(number)
    assert reads() == before


def test_my_leave_names_what_it_lists(login_client, technicien, direction, monday):
    """Constat 6 des captures iPad (D-612) : une demande en attente reste montrée quelle que soit
    l'année ouverte ; le titre le dit, avec les mots de la page de la Direction."""
    leave.request_leave(leave_data(monday), actor=technicien)
    other = monday.year + 1
    page = _text(login_client(technicien).get(reverse("staff:my_leave"), {"annee": other}))
    assert f"Demandes en attente et congés {other}" in page and "Mes demandes et congés" not in page
    assert f"Le {monday:%d.%m.%Y}" in page
    url = reverse("staff:employee_leave", args=[technicien.pk])
    seen = _text(login_client(direction).get(url, {"annee": other}))
    assert f"Demandes en attente et congés {other}" in seen
    LeaveRequest.objects.all().delete()
    page = _text(login_client(technicien).get(reverse("staff:my_leave"), {"annee": other}))
    assert f"Aucune demande en attente, aucun congé en {other}." in page


def test_the_overview_has_a_single_choice_of_year(login_client, direction, bureau):
    """Constat 12 des captures iPhone (D-612) : avec les congés de toute l'année, le choix d'année
    de leur carte change aussi les soldes ; deux choix du même réglage n'avaient pas le même
    effet. Avec les congés des deux prochains mois, celui des soldes."""
    for user in (direction, bureau):
        client = login_client(user)
        year = {"annee": 2027, "conges": "annee"}
        page = client.get(reverse("staff:leave"), year).content.decode()
        assert page.count('class="week-step ') == 2
        for shown in (2026, 2028):
            assert f'href="?annee={shown}&conges=annee#a-venir"' in page
        assert '<h2 id="soldes" class="week-title">Soldes 2027</h2>' in page
        page = client.get(reverse("staff:leave"), {"annee": 2027}).content.decode()
        assert page.count('class="week-step ') == 2
        for shown in (2026, 2028):
            assert f'href="?annee={shown}#soldes"' in page


# Saisir un congé, la personne d'abord ------------------------------------------------------------


def test_the_direction_enters_a_leave_from_the_overview(
    login_client, direction, technicien, geneva
):
    """E-G8 : on choisit la personne, et l'on revient à l'année du congé."""
    client = login_client(direction)
    assert f'href="{NEW}"' in client.get(reverse("staff:leave")).content.decode()
    day = next_monday(date(timezone.localdate().year + 1, 2, 1))
    response = client.post(
        NEW,
        {
            "employee": technicien.pk,
            "kind": "vacances",
            "start_date": day.isoformat(),
            "period": "journee",
        },
    )
    assert response.url == f"{reverse('staff:leave')}?annee={day.year}"
    item = LeaveRequest.objects.get()
    assert (item.employee, item.status, item.decided_by) == (technicien, "accepted", direction)
    told = f"Congé de {technicien.display_name} enregistré et accepté, le {day:%d.%m.%Y}."
    assert told in _text(client.get(response.url))
    # Au-delà de deux mois, « Toute l'année » le montre ; la page seule ne le dit pas.
    whole = client.get(reverse("staff:leave"), {"annee": day.year, "conges": "annee"})
    assert f"Le {day:%d.%m.%Y}" in _text(whole)


@pytest.mark.parametrize("who", ["sous_traitant", "ancien", "inconnu"])
def test_only_the_active_staff_can_be_chosen(login_client, direction, make_user, who):
    if who == "inconnu":
        chosen = 999999
    else:
        person = (
            factories.subcontractor(factories.company(direction))
            if who == "sous_traitant"
            else make_user("ancien.test", "technicien", is_active=False)
        )
        chosen = person.pk
        page = login_client(direction).get(NEW).content.decode()
        assert f'value="{person.pk}"' not in page
    response = login_client(direction).post(
        NEW,
        {
            "employee": chosen,
            "kind": "vacances",
            "start_date": next_monday().isoformat(),
            "period": "journee",
        },
    )
    assert response.status_code == 200 and not LeaveRequest.objects.exists()


def test_the_balance_beside_the_form_follows_the_choice(
    login_client, direction, technicien, monday
):
    """Décision 14 : le solde de la personne choisie, avant et après les jours choisis ; rien n'est
    enregistré tant que l'on n'enregistre pas."""
    _right(technicien, monday.year, "20", direction)
    client = login_client(direction)
    assert "Choisissez la personne : son solde se lit ici." in _text(client.get(NEW))
    chosen = {
        "employee": technicien.pk,
        "kind": "vacances",
        "start_date": monday.isoformat(),
        "end_date": (monday + timedelta(days=1)).isoformat(),
        "period": "matin",
    }
    page = _text(client.get(NEW, chosen))
    assert f"Solde : {technicien.display_name}" in page
    assert "1 jour à prendre sur le solde" in page
    assert f"Restant {monday.year} : 20 jours, 19 après ce congé" in page
    special = _text(client.get(NEW, chosen | {"kind": "conge"}))
    assert "pas pris sur le solde" in special and "après ce congé" not in special
    assert not LeaveRequest.objects.exists()


@pytest.mark.parametrize(
    "query",
    [
        {"employee": "abc", "start_date": "demain"},
        {"employee": "9" * 40},
        {"employee": "²", "start_date": "2026-13-45", "end_date": "x"},
        {"start_date": "0001-01-01", "end_date": "9999-12-31", "kind": "vacances"},
    ],
)
def test_an_unreadable_choice_shows_the_plain_form(login_client, direction, technicien, query):
    client = login_client(direction)
    assert client.get(NEW, query).status_code == 200
    page = reverse("staff:leave_add", args=[technicien.pk])
    assert client.get(page, query).status_code == 200


def test_the_note_never_leaves_in_the_address(login_client, direction, technicien):
    """Le solde se redemande sans la remarque ni le jeton du formulaire (vie privée)."""
    page = login_client(direction).get(NEW).content.decode()
    sent = re.search(r'hx-include="([^"]+)"', page).group(1)
    assert "note" not in sent and "csrf" not in sent and "employee" in sent


# Droits annuels ----------------------------------------------------------------------------------


def _lines(*people, **values) -> dict:
    """Ce qu'envoie la page : la saisie de chacun et les valeurs lues à l'ouverture."""
    data = {"year": "2027"}
    for person, (days, carryover, seen_days, seen_carryover) in people:
        data |= {
            f"e{person.pk}-days": days,
            f"e{person.pk}-carryover": carryover,
            f"initial-e{person.pk}-days": seen_days,
            f"initial-e{person.pk}-carryover": seen_carryover,
        }
    return data | values


def test_the_rights_of_the_whole_team_in_one_go(login_client, direction, technicien, technicien_b):
    client = login_client(direction)
    page = client.get(RIGHTS, {"annee": 2027}).content.decode()
    assert f'name="e{technicien.pk}-days"' in page and "Restant 2026" in page
    response = client.post(
        RIGHTS,
        _lines((technicien, ("25", "2.5", "", "")), (technicien_b, ("20", "", "", ""))),
    )
    assert response.url == f"{reverse('staff:leave')}?annee=2027#soldes"
    rows = {row.employee: (row.days, row.carryover) for row in LeaveEntitlement.objects.all()}
    assert rows == {technicien: (Decimal("25"), Decimal("2.5")), technicien_b: (20, 0)}
    assert AuditEntry.objects.filter(action="leave.entitlement").count() == 2
    told = _text(client.get(reverse("staff:leave"), {"annee": 2027}))
    assert "Droits 2027 enregistrés pour 2 personnes." in told and "27,5 jours" in told


def test_an_empty_line_stays_to_enter(login_client, direction, technicien, technicien_b):
    client = login_client(direction)
    response = client.post(
        RIGHTS, _lines((technicien, ("", "", "", "")), (technicien_b, ("20", "0", "", "")))
    )
    assert response.status_code == 302
    assert LeaveEntitlement.objects.get().employee == technicien_b
    page = client.get(RIGHTS, {"annee": 2027}).content.decode()
    # Sans zéro inutile : « 20 », pas « 20,0 ».
    assert re.search(rf'name="e{technicien_b.pk}-days" value="20"', page)


@pytest.mark.parametrize(
    ("days", "carryover", "told"),
    [
        ("", "2", "Écrivez le droit annuel (0 s'il n'y en a pas)."),
        ("25.3", "0", "Saisissez des jours entiers ou des demi-journées (0,5)."),
        ("-1", "0", "supérieure ou égale à 0"),
        ("beaucoup", "0", "Saisissez un nombre."),
    ],
)
def test_one_wrong_line_saves_nothing(
    login_client, direction, technicien, technicien_b, days, carryover, told
):
    response = login_client(direction).post(
        RIGHTS, _lines((technicien, ("20", "", "", "")), (technicien_b, (days, carryover, "", "")))
    )
    assert response.status_code == 200 and not LeaveEntitlement.objects.exists()
    page = _text(response)
    assert "Rien n'est enregistré : corrigez la ligne signalée." in page and told in page


def test_a_line_left_alone_never_overwrites_a_newer_value(
    login_client, direction, technicien, technicien_b
):
    """Deux personnes de la Direction à la fois : seule la ligne changée part, l'autre garde la
    valeur saisie entre-temps."""
    _right(technicien, 2027, "25", direction)
    seen = _lines(
        (technicien, ("20", "0", "20", "0")),  # lu avant la correction à 25
        (technicien_b, ("22", "0", "", "")),
    )
    assert login_client(direction).post(RIGHTS, seen).status_code == 302
    rows = {row.employee: row.days for row in LeaveEntitlement.objects.all()}
    assert rows == {technicien: 25, technicien_b: 22}


@pytest.mark.parametrize("role", ["bureau", "technicien", "sous_traitant"])
@pytest.mark.parametrize("address", [NEW, RIGHTS])
def test_only_the_direction_enters_leave_and_rights(
    login_client, make_user, direction, technicien, role, address
):
    user = (
        factories.subcontractor(factories.company(direction))
        if role == "sous_traitant"
        else make_user(f"autre-{role}.test", role)
    )
    client = login_client(user)
    assert client.get(address).status_code == 403
    line = _lines((technicien, ("20", "", "", "")), employee=technicien.pk)
    assert client.post(address, line).status_code == 403
    assert not LeaveEntitlement.objects.exists() and not LeaveRequest.objects.exists()


def test_an_overlap_is_explained_in_the_form(login_client, direction, technicien, monday):
    leave.request_leave(leave_data(monday), actor=technicien)
    with pytest.raises(ValidationError):
        leave.request_leave(leave_data(monday), actor=technicien)
    response = login_client(direction).post(
        NEW,
        {
            "employee": technicien.pk,
            "kind": "vacances",
            "start_date": monday.isoformat(),
            "period": "journee",
        },
    )
    assert response.status_code == 200
    assert "Ces jours chevauchent une autre demande" in _text(response)
