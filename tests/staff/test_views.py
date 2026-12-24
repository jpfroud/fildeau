"""Pages des employés, des congés et des jours fériés : droits et parcours (contracts/routes.md).

Droits contrôlés côté serveur : le technicien ne voit que « Mes congés » (403 ailleurs, 404 pour
la demande d'un autre) ; le Bureau lit, la Direction décide ; le Bureau ne voit jamais un
compte désactivé (404, revue R10).
"""

import re
from datetime import UTC, date, datetime, time, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions.models import WorkerColor
from apps.staff import holidays, hours, leave
from apps.staff.forms import PHONE_HELP, PHONE_WRONG
from apps.staff.models import Closure, Employee, LeaveRequest
from tests import factories, pages
from tests.staff.conftest import leave_data

pytestmark = pytest.mark.django_db


@pytest.fixture
def pending(technicien, monday):
    return leave.request_leave(
        leave_data(monday) | {"note": "Rendez-vous chez le notaire"}, actor=technicien
    )


def _office_pages(person):
    return [
        reverse("staff:list"),
        reverse("staff:leave"),
        reverse("staff:detail", args=[person.pk]),
        reverse("staff:employee_leave", args=[person.pk]),
        reverse("staff:employee_absences", args=[person.pk]),
    ]


def _direction_pages(person):
    return [
        reverse("staff:new"),
        reverse("staff:edit", args=[person.pk]),
        reverse("staff:leave_add", args=[person.pk]),
        reverse("staff:leave_new"),
        reverse("staff:entitlements"),
        reverse("staff:holidays"),
        reverse("staff:retention"),
    ]


def _direction_actions(person, item, closure):
    return [
        reverse("staff:new"),
        reverse("staff:edit", args=[person.pk]),
        reverse("staff:photo_set", args=[person.pk]),
        reverse("staff:photo_remove", args=[person.pk]),
        reverse("staff:entitlement", args=[person.pk]),
        reverse("staff:leave_add", args=[person.pk]),
        reverse("staff:leave_new"),
        reverse("staff:entitlements"),
        reverse("staff:leave_accept", args=[item.pk]),
        reverse("staff:leave_refuse", args=[item.pk]),
        reverse("staff:leave_withdraw", args=[item.pk]),
        reverse("staff:retention"),
        reverse("staff:holidays"),
        reverse("staff:closure_add"),
        reverse("staff:closure_remove", args=[closure.pk]),
    ]


@pytest.fixture
def closure(direction):
    return holidays.add_closure(
        start_date=date(2026, 12, 24), end_date=date(2026, 12, 24), label="Veille", actor=direction
    )


def test_a_technician_only_reaches_his_own_leave(
    login_client, technicien, technicien_b, pending, closure
):
    client = login_client(technicien_b)
    journal = AuditEntry.objects.count()
    for url in _office_pages(technicien) + _direction_pages(technicien):
        assert client.get(url).status_code == 403, url
    for url in _direction_actions(technicien, pending, closure):
        assert client.post(url, {"year": 2026, "days": 25, "canton": "GE"}).status_code == 403, url
    assert client.get(reverse("staff:my_leave")).status_code == 200
    # La demande d'un autre n'existe pas pour lui.
    assert client.post(reverse("staff:my_leave_cancel", args=[pending.pk])).status_code == 404
    pending.refresh_from_db()
    assert pending.status == "pending"
    assert AuditEntry.objects.count() == journal
    assert Closure.objects.filter(pk=closure.pk).exists()


def test_the_office_reads_but_never_decides(login_client, bureau, technicien, pending, closure):
    client = login_client(bureau)
    for url in _office_pages(technicien):
        assert client.get(url).status_code == 200, url
    for url in _direction_pages(technicien):
        assert client.get(url).status_code == 403, url
    for url in _direction_actions(technicien, pending, closure):
        assert client.post(url, {"year": 2026, "days": 25}).status_code == 403, url
    pending.refresh_from_db()
    assert pending.status == "pending"
    page = client.get(reverse("staff:leave")).content.decode()
    assert technicien.display_name in page
    assert "Rendez-vous chez le notaire" not in page  # la remarque : Direction et l'employé
    assert "La Direction accepte ou refuse les demandes." in page
    assert reverse("staff:leave_accept", args=[pending.pk]) not in page
    card = client.get(reverse("staff:detail", args=[technicien.pk])).content.decode()
    assert "Demandes en attente (1)" in card
    assert "Rendez-vous chez le notaire" not in card
    assert reverse("staff:leave_accept", args=[pending.pk]) not in card


def test_the_direction_decides_from_the_card(login_client, direction, technicien, pending):
    """Fiche (s1-14) : solde de l'année et demandes en attente ; la décision revient à la fiche."""
    client = login_client(direction)
    detail = reverse("staff:detail", args=[technicien.pk])
    page = client.get(detail).content.decode()
    # Le solde de l'année en cours (spec 010) : fin décembre, la demande tombe l'année suivante.
    assert f"Congés / Vacances {timezone.localdate().year}" in page and "Solde annuel" in page
    assert "Demandes en attente (1)" in page and "Rendez-vous chez le notaire" in page
    assert '<input type="hidden" name="back" value="detail">' in page
    accept = reverse("staff:leave_accept", args=[pending.pk])
    response = client.post(accept, {"back": "detail"})
    assert response.status_code == 302 and response.url == detail
    assert "Aucune demande en attente" in client.get(detail).content.decode()
    # Une page de retour inconnue ramène à « Congés / Vacances ».
    withdraw = reverse("staff:leave_withdraw", args=[pending.pk])
    response = client.post(withdraw, {"back": "https://ailleurs.example"})
    assert response.status_code == 302 and response.url == reverse("staff:leave")


def test_what_is_missing_on_the_card_is_said(login_client, direction, bureau, technicien):
    """E-G4 (D-424) : un téléphone ou une date d'entrée manquants se voient ; la Direction les
    complète d'ici, le Bureau n'a pas de lien vers une page fermée pour lui."""
    detail = reverse("staff:detail", args=[technicien.pk])
    edit = reverse("staff:edit", args=[technicien.pk])
    page = login_client(direction).get(detail).content.decode()
    assert f'href="{edit}#id_work_phone">Téléphone à compléter</a>' in page
    assert f'href="{edit}#id_start_date">À compléter</a>' in page
    page = login_client(bureau).get(detail).content.decode()
    assert "Téléphone à compléter" in page and "À compléter" in page and edit not in page
    Employee.objects.update_or_create(
        user=technicien, defaults={"work_phone": "000 000 00 00", "start_date": date(2020, 1, 1)}
    )
    page = login_client(direction).get(detail).content.decode()
    assert "emp-missing" not in page and "01.01.2020" in page


def test_the_hours_tile_and_card_come_from_the_hours_app(login_client, bureau, technicien):
    """Lot F6 (s1-14, FR-036) : une personne suivie a sa carte « Heures – <mois> » et sa tuile
    mène à sa fiche des heures ; sans heures, ni carte, et la tuile mène à la semaine de tous."""
    client = login_client(bureau)
    page = client.get(reverse("staff:detail", args=[technicien.pk])).content.decode()
    assert "Heures effectuées" in page and "Heures supplémentaires" in page
    assert f'<a class="staff-tile i-clock" href="/heures/{technicien.pk}/">Heures</a>' in page
    # Comme la maquette : une ligne par chiffre ; aucun commentaire du gabarit n'est montré.
    assert '<section class="card ts-month-card" aria-labelledby="heures-mois">' in page
    assert '<dl class="ts-month-figures ts-month-rows">' in page
    assert "{#" not in page and "#}" not in page
    page = client.get(reverse("staff:detail", args=[bureau.pk])).content.decode()
    assert "Heures effectuées" not in page
    assert '<a class="staff-tile i-clock" href="/heures/">Heures</a>' in page


def test_without_the_hours_app_there_is_no_card(login_client, bureau, technicien):
    with hours.use():
        page = login_client(bureau).get(reverse("staff:detail", args=[technicien.pk]))
    page = page.content.decode()
    assert "Heures effectuées" not in page
    assert '<a class="staff-tile i-clock" href="/heures/">Heures</a>' in page


def test_the_office_never_sees_a_deactivated_employee(login_client, bureau, direction, technicien):
    technicien.is_active = False
    technicien.save()
    office, boss = login_client(bureau), login_client(direction)
    for url in _office_pages(technicien)[2:]:
        assert office.get(url).status_code == 404, url
        assert boss.get(url).status_code == 200, url
    assert technicien.display_name not in office.get(reverse("staff:list")).content.decode()
    page = boss.get(reverse("staff:list")).content.decode()
    row = page[page.index(technicien.display_name) :]
    assert 'status status--off">Désactivé<' in row[: row.index("</li>")]


def test_the_list_and_the_page_say_the_state_of_the_moment(
    login_client, monkeypatch, bureau, technicien
):
    """B-G12 (look-c n° 6) : pendant le rendez-vous, « En intervention » et sa fin en petit
    dessous, sur la liste comme sur la fiche ; plus « En intervention » toute la journée."""
    day = date(2027, 1, 11)
    factories.planned(
        bureau, [technicien], day, "heure", start_time=time(10), end_time=time(11, 30)
    )
    pill = (
        '<span class="status status--live status--moment"><span class="status-moment">'
        "En intervention <small>jusqu&#x27;à 11:30</small></span></span>"
    )
    # 10:15 à Genève ; la connexion après l'horloge, sinon la session aurait expiré.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2027, 1, 11, 9, 15, tzinfo=UTC))
    client = login_client(bureau)
    page = client.get(reverse("staff:list")).content.decode()
    row = page[page.index(technicien.display_name) :]
    assert pill in row[: row.index("</li>")]
    assert pill in client.get(reverse("staff:detail", args=[technicien.pk])).content.decode()
    monkeypatch.setattr(timezone, "now", lambda: datetime(2027, 1, 11, 18, 0, tzinfo=UTC))
    page = login_client(bureau).get(reverse("staff:list")).content.decode()
    row = page[page.index(technicien.display_name) :]
    assert "En intervention" not in row[: row.index("</li>")]


def test_the_list_follows_the_mockup_with_fixed_reads(login_client, direction, make_user):
    client = login_client(direction)
    client.get(reverse("staff:list"))
    with CaptureQueriesContext(connection) as few:
        client.get(reverse("staff:list"))
    for index in range(4):
        user = make_user(f"monteur.{index}", role="technicien", last_name=f"Monteur{index}")
        Employee.objects.filter(user=user).update(job_title="Monteur sanitaire")
    with CaptureQueriesContext(connection) as many:
        page = client.get(reverse("staff:list")).content.decode()
    assert len(many) == len(few)
    assert page.count("Monteur sanitaire") == 4
    # Rangée de s1-16, même pour la Direction : photo ou initiales, nom, fonction, état,
    # chevron ; identifiant et connexion sont dans « Compte et accès » (D-201).
    for detail in ("Identifiant", "monteur.0", "Connexion le", "Aucune connexion"):
        assert detail not in page, detail
    assert 'placeholder="Rechercher un employé…"' in page
    assert ">Ajouter un employé</a>" in page
    for name in ("planning:month", "timesheets:week", "staff:leave", "planning:absences"):
        assert f'href="{reverse(name)}"' in page, name


def test_the_list_searches_the_function(login_client, bureau, technicien, technicien_b):
    Employee.objects.filter(user=technicien).update(job_title="Chef d'équipe")
    page = login_client(bureau).get(reverse("staff:list"), {"q": "chef"}).content.decode()
    assert technicien.display_name in page and technicien_b.display_name not in page
    # Le Bureau ne cherche pas par identifiant, ni n'ajoute d'employé.
    page = login_client(bureau).get(reverse("staff:list"), {"q": "technicien.b"}).content.decode()
    assert technicien_b.display_name not in page
    assert "Ajouter un employé" not in page


def test_the_direction_completes_the_card(login_client, direction, technicien):
    client = login_client(direction)
    response = client.post(
        reverse("staff:edit", args=[technicien.pk]),
        {
            "job_title": "  Monteur   sanitaire ",
            "work_phone": "+41 22 000 00 00",
            "work_email": " tom+pro@exemple.test ",
            "start_date": "2022-03-01",
            "activity_rate": "80",
            "color": "",
        },
    )
    assert response.status_code == 302
    assert response.url == reverse("staff:detail", args=[technicien.pk])
    card = Employee.objects.get(user=technicien)
    assert (card.job_title, card.work_phone, card.start_date, card.activity_rate) == (
        "Monteur sanitaire",
        "+41 22 000 00 00",
        date(2022, 3, 1),
        80,
    )
    journal = {
        entry.field: entry.new_value
        for entry in AuditEntry.objects.filter(action="employee.update")
    }
    assert journal == {
        "job_title": "Monteur sanitaire",
        "work_phone": "",  # le changement est noté, jamais le numéro ni l'adresse
        "work_email": "",
        "start_date": "2022-03-01",
        "activity_rate": "80",
    }
    page = client.get(response.url).content.decode()
    assert "Monteur sanitaire" in page and "80 %" in page and "01.03.2022" in page
    assert 'href="tel:+41220000000"' in page
    assert '<a href="mailto:tom%2Bpro@exemple.test">tom+pro<wbr>@exemple.test</a>' in page


def test_the_office_writes_from_the_card_and_a_missing_address_shows_nothing(
    login_client, bureau, technicien, technicien_b
):
    """FR-025 : la Direction et le Bureau écrivent depuis la fiche ; rien si l'adresse manque."""
    Employee.objects.filter(user=technicien).update(work_email="tom@exemple.test")
    client = login_client(bureau)
    page = client.get(reverse("staff:detail", args=[technicien.pk])).content.decode()
    assert '<p class="emp-email i-mail"><a href="mailto:tom@exemple.test">' in page
    page = client.get(reverse("staff:detail", args=[technicien_b.pk])).content.decode()
    assert "mailto:" not in page and "emp-email" not in page
    # La liste et la recherche ne la montrent pas : elle se lit sur la fiche.
    assert "exemple.test" not in client.get(reverse("staff:list")).content.decode()


def test_an_incomplete_address_stays_on_the_form(login_client, direction, technicien):
    response = login_client(direction).post(
        reverse("staff:edit", args=[technicien.pk]),
        {"job_title": "Monteur", "work_email": "tom@exemple", "activity_rate": "100"},
    )
    assert response.status_code == 200
    page = response.content.decode()
    assert "Écrivez une adresse e-mail valide, par exemple" in page
    assert 'value="tom@exemple"' in page
    assert Employee.objects.get(user=technicien).job_title == ""


def test_a_bad_phone_stays_on_the_form(login_client, direction, technicien):
    response = login_client(direction).post(
        reverse("staff:edit", args=[technicien.pk]),
        {"job_title": "", "work_phone": "appelez-moi", "activity_rate": "100"},
    )
    assert response.status_code == 200
    page = response.content.decode()
    assert PHONE_WRONG in page and page.count(PHONE_HELP) == 1  # l'aide, puis l'erreur (R45-3)
    assert not AuditEntry.objects.filter(action="employee.update").exists()


def test_the_direction_chooses_a_colour_and_hears_when_it_is_shared(
    login_client, direction, technicien, technicien_b
):
    WorkerColor.objects.update_or_create(worker=technicien_b, defaults={"color": "green"})
    client = login_client(direction)
    response = client.post(
        reverse("staff:edit", args=[technicien.pk]),
        {"job_title": "", "work_phone": "", "activity_rate": "100", "color": "green"},
        follow=True,
    )
    assert WorkerColor.objects.get(worker=technicien).color == "green"
    page = response.content.decode()
    assert f"est aussi celle de {technicien_b.display_name}" in page
    entry = AuditEntry.objects.get(action="planning_color.change")
    assert (entry.object_id, entry.new_value) == (str(technicien.pk), "green")


@pytest.mark.parametrize("role", ["technicien", "bureau", "direction"])
def test_the_profile_leads_everyone_to_their_leave(login_client, make_user, role):
    """« Profil » mène à « Mes congés » pour chacun (D-189, après la partie C2 du look)."""
    page = login_client(make_user(f"profil.{role}", role)).get(reverse("accounts:profile"))
    assert f'href="{reverse("staff:my_leave")}">Mes congés</a>' in page.content.decode()


@pytest.mark.parametrize("name", ["staff:my_leave", "staff:my_leave_new"])
def test_my_leave_lights_the_profile_tab(login_client, technicien, name):
    """Au téléphone, « Mes congés » et sa demande allument l'onglet « Profil » (sa rubrique)."""
    page = login_client(technicien).get(reverse(name)).content.decode()
    tabbar = page[page.index('<nav class="tabbar"') :]
    tabbar = tabbar[: tabbar.index("</nav>")]
    current = re.findall(r'href="([^"]+)" aria-current="page"', tabbar)
    assert current == [reverse("accounts:profile")]


def test_a_missing_entitlement_tells_the_direction_where_to_enter_it(
    login_client, direction, bureau, technicien
):
    """B-G8 (D-394), R-78 (D-548) : la Direction a un bouton, « Saisir le droit annuel … », qui mène
    au formulaire ; le Bureau lit qui le saisit."""
    url = reverse("staff:detail", args=[technicien.pk])
    leaves = reverse("staff:employee_leave", args=[technicien.pk])
    target = f"{leaves}?annee={date.today().year}#droit"
    page = login_client(direction).get(url).content.decode()
    button = f'<a class="button secondary emp-wide emp-right-missing i-pen" href="{target}">'
    assert f"{button}Saisir le droit annuel {date.today().year}</a>" in page
    page = login_client(bureau).get(url).content.decode()
    assert "pas encore notés par la Direction" in page and target not in page


def test_leave_texts_say_which_leave_comes_off_the_balance(login_client, technicien, monday):
    # Pour un employé, tout est un « congé » : le type « Congé » se lit « Congé spécial », et
    # la règle du solde le dit en clair (D-202). Les choix enregistrés ne changent pas.
    client = login_client(technicien)
    page = client.get(reverse("staff:my_leave")).content.decode()
    assert "Seules les vacances acceptées sont déduites du solde" in page
    assert "Les congés spéciaux (déménagement, naissance…) ne sont pas déduits." in page
    assert "un congé ne compte pas" not in page
    form = client.get(reverse("staff:my_leave_new")).content.decode()
    assert re.search(r'value="conge"[^>]*>\s*Congé spécial</label>', form)
    assert "Seules les vacances sont déduites du solde." in form
    leave.request_leave(leave_data(monday, kind="conge"), actor=technicien)
    page = client.get(reverse("staff:my_leave")).content.decode()
    assert "Congé spécial</span>" in page and "pas pris sur le solde" in page


def test_my_leave_request_waits_for_the_direction(login_client, technicien, direction, monday):
    client = login_client(technicien)
    response = client.post(
        reverse("staff:my_leave_new"),
        {
            "kind": "vacances",
            "start_date": monday.isoformat(),
            "end_date": "",
            "period": "matin",
            "note": "Déménagement",
        },
    )
    # On revient à l'année du congé, où la demande se lit (E-G8, D-426).
    mine = f"{reverse('staff:my_leave')}?annee={monday.year}"
    assert response.status_code == 302 and response.url == mine
    item = LeaveRequest.objects.get()
    assert (item.employee, item.end_date, item.period) == (technicien, monday, "matin")
    page = client.get(mine).content.decode()
    assert "En attente" in page and "Déménagement" in page
    assert reverse("staff:my_leave_cancel", args=[item.pk]) in page
    # La Direction lit la remarque et décide depuis « Congés / Vacances ».
    boss = login_client(direction)
    overview = boss.get(reverse("staff:leave")).content.decode()
    assert "Déménagement" in overview and "Demandes en attente (1)" in overview
    response = boss.post(reverse("staff:leave_accept", args=[item.pk]), {"back": "list"})
    assert response.url == reverse("staff:leave")
    item.refresh_from_db()
    assert item.status == "accepted" and item.absence.reason == "conge"
    response = boss.post(reverse("staff:leave_withdraw", args=[item.pk]), {"back": "employee"})
    page = reverse("staff:employee_leave", args=[technicien.pk])
    assert response.url == f"{page}?annee={monday.year}"
    told = f"Congé de {technicien.display_name} retiré, le {monday:%d.%m.%Y} : il a quitté"
    assert told in boss.get(response.url).content.decode()


def test_the_direction_enters_its_own_leave_accepted_at_once(login_client, direction, monday):
    """E-F9 (D-394) : la Direction ne s'envoie pas une demande à elle-même ; son congé est
    accepté tout de suite, comme sur la fiche d'un employé (FR-009)."""
    client = login_client(direction)
    assert "Saisir un congé" in client.get(reverse("staff:my_leave")).content.decode()
    form = client.get(reverse("staff:my_leave_new")).content.decode()
    assert ">Saisir un congé</h1>" in form and "Enregistrer le congé" in form
    assert "La Direction accepte ou refuse" not in form
    response = client.post(
        reverse("staff:my_leave_new"),
        {"kind": "vacances", "start_date": monday.isoformat(), "end_date": "", "period": "journee"},
        follow=True,
    )
    assert "Congé enregistré et accepté." in response.content.decode()
    item = LeaveRequest.objects.get()
    assert (item.employee, item.status, item.decided_by) == (direction, "accepted", direction)


def test_a_past_day_is_explained_under_its_field(login_client, technicien):
    yesterday = date.today() - timedelta(days=2)
    response = login_client(technicien).post(
        reverse("staff:my_leave_new"),
        {"kind": "conge", "start_date": yesterday.isoformat(), "period": "journee"},
    )
    assert response.status_code == 200
    assert leave.PAST in response.content.decode().replace("&#x27;", "'")
    assert not LeaveRequest.objects.exists()


def test_a_refusal_shows_its_reason_to_the_employee(login_client, direction, technicien, pending):
    response = login_client(direction).post(
        reverse("staff:leave_refuse", args=[pending.pk]),
        {"note": "Semaine de forte demande", "back": "employee"},
    )
    page = reverse("staff:employee_leave", args=[technicien.pk])
    assert response.url == f"{page}?annee={pending.start_date.year}"
    mine = login_client(technicien).get(
        reverse("staff:my_leave"), {"annee": pending.start_date.year}
    )
    page = mine.content.decode()
    assert "Refusée" in page and "Motif : Semaine de forte demande" in page
    assert reverse("staff:my_leave_cancel", args=[pending.pk]) not in page


def test_a_withdrawal_shows_its_reason_to_the_employee(
    login_client, direction, technicien, pending
):
    """Constat R46-6 (D-641) : retirer un congé accepté, avec un motif facultatif, lu par la
    personne sur « Mes congés » comme celui d'un refus ; jamais au journal."""
    leave.accept(pending.pk, actor=direction)
    head = login_client(direction)
    listed = reverse("staff:employee_leave", args=[technicien.pk])
    year = {"annee": pending.start_date.year}
    assert "Motif du retrait" in head.get(listed, year).content.decode()
    head.post(
        reverse("staff:leave_withdraw", args=[pending.pk]),
        {"note": "Chantier imprévu", "back": "employee"},
    )
    pending.refresh_from_db()
    assert pending.status == "withdrawn" and pending.decision_note == "Chantier imprévu"
    page = login_client(technicien).get(reverse("staff:my_leave"), year).content.decode()
    assert "Retirée" in page and "Motif : Chantier imprévu" in page
    assert not AuditEntry.objects.filter(new_value__contains="imprévu").exists()


def test_only_the_employee_and_the_direction_read_a_refusal_reason(
    login_client, bureau, direction, technicien, pending
):
    """D-183, FR-009, D-560 : le motif suit la règle de la remarque sur toutes les pages des
    congés ; le Bureau y lit la demande et son état, sans l'un ni l'autre."""
    head = login_client(direction)
    head.post(
        reverse("staff:leave_refuse", args=[pending.pk]),
        {"note": "Semaine de forte demande", "back": "employee"},
    )
    year = {"annee": pending.start_date.year}
    listed = reverse("staff:employee_leave", args=[technicien.pk])
    office = login_client(bureau)
    for url in _office_pages(technicien):
        page = office.get(url, year).content.decode()
        assert "Semaine de forte demande" not in page and "Motif :" not in page, url
        assert "Rendez-vous chez le notaire" not in page, url
    assert "Refusée" in office.get(listed, year).content.decode()
    for client, url in (
        (head, listed),
        (login_client(technicien), reverse("staff:my_leave")),
    ):
        page = client.get(url, year).content.decode()
        assert "Motif : Semaine de forte demande" in page, url
        assert "Remarque : Rendez-vous chez le notaire" in page, url


def test_an_unknown_leave_is_not_found(login_client, direction):
    response = login_client(direction).post(reverse("staff:leave_accept", args=[999999]))
    assert response.status_code == 404


def test_the_direction_records_the_yearly_entitlement(login_client, direction, technicien):
    client = login_client(direction)
    url = reverse("staff:entitlement", args=[technicien.pk])
    response = client.post(url, {"year": "2027", "days": "25.5", "carryover": "0"})
    assert response.url == f"{reverse('staff:employee_leave', args=[technicien.pk])}?annee=2027"
    page = client.get(response.url).content.decode()
    assert "25,5 jours" in page
    response = client.post(url, {"year": "2027", "days": "25.25", "carryover": "0"})
    assert response.status_code == 200
    assert "Le droit annuel n'est pas enregistré" in response.content.decode()


def test_the_direction_adds_a_leave_directly(login_client, direction, technicien, monday):
    response = login_client(direction).post(
        reverse("staff:leave_add", args=[technicien.pk]),
        {"kind": "vacances", "start_date": monday.isoformat(), "period": "journee"},
    )
    page = reverse("staff:employee_leave", args=[technicien.pk])
    assert response.url == f"{page}?annee={monday.year}"
    item = LeaveRequest.objects.get()
    assert item.status == "accepted" and item.absence is not None


def test_holiday_settings_and_closures(login_client, direction):
    client = login_client(direction)
    page = client.get(reverse("staff:holidays"), {"annee": 2026}).content.decode()
    assert "Canton pas encore choisi" in page
    response = client.post(f"{reverse('staff:holidays')}?annee=2026", {"canton": "GE"})
    assert response.url == f"{reverse('staff:holidays')}?annee=2026"
    page = pages.as_read(client.get(response.url).content.decode())
    assert "Jours fériés 2026 · Genève" in page and "Jeûne genevois" in page
    assert "Canton pas encore choisi" not in page
    response = client.post(
        reverse("staff:closure_add"),
        {"start_date": "2026-12-28", "end_date": "2026-12-30", "label": "  Vacances   de Noël "},
    )
    closure = Closure.objects.get()
    assert closure.label == "Vacances de Noël"
    page = client.get(response.url).content.decode()
    assert "Vacances de Noël" in page
    client.post(reverse("staff:closure_remove", args=[closure.pk]))
    assert not Closure.objects.exists()


def test_a_chosen_canton_is_never_emptied(login_client, direction):
    """I-11 : la liste vide effaçait le canton et répondait « Canton enregistré ». Une fois un
    canton choisi, elle est refusée sur son champ, et rien ne change."""
    client = login_client(direction)
    url = f"{reverse('staff:holidays')}?annee=2026"
    # Rien de choisi encore : la liste vide ne change rien et n'est pas une erreur.
    page = client.post(url, {"canton": ""}, follow=True).content.decode()
    assert "Aucune modification." in page and "Canton pas encore choisi" in page
    client.post(url, {"canton": "GE"}, follow=True)  # son message est lu ici
    entries = AuditEntry.objects.count()
    response = client.post(url, {"canton": ""})
    assert response.status_code == 200
    page = pages.as_read(response.content.decode())
    assert "Choisissez un canton." in page and 'aria-invalid="true"' in page
    assert "Les jours fériés ne sont pas enregistrés" in page
    assert "Canton enregistré" not in page and "Canton pas encore choisi" not in page
    assert "Jours fériés 2026 · Genève" in page and "Jeûne genevois" in page
    assert holidays.current_settings().canton == "GE"
    assert AuditEntry.objects.count() == entries


def test_the_direction_chooses_how_long_absences_are_kept(login_client, direction):
    """« Conservation », onglet de Paramètres (D-428) : plus au bas de « Congés / Vacances »."""
    client = login_client(direction)
    url = reverse("staff:retention")
    page = client.get(url).content.decode()
    # L'écran dit ce qui s'efface, documents d'un employé parti compris (FR-032).
    assert f'<a href="{url}" aria-current="page">Conservation</a>' in page
    assert "absences, les demandes de congé et les droits annuels" in page
    assert "documents d'un employé parti" in page and "désactivation de son compte" in page
    assert '<option value="" selected>' in page
    response = client.post(url, {"retention_years": "5"}, follow=True)
    assert response.redirect_chain == [(url, 302)]
    page = response.content.decode()
    assert "Durée de conservation enregistrée." in page and '<option value="5" selected>' in page
    assert holidays.current_settings().retention_years == 5
    refused = client.post(url, {"retention_years": "4"})
    assert refused.status_code == 200 and "n'est pas enregistrée" in refused.content.decode()
    assert holidays.current_settings().retention_years == 5
    assert "retention_years" not in client.get(reverse("staff:leave")).content.decode()
