"""Absences d'une personne et du planning : une ligne chacune, ajout et retrait depuis la fiche
(E-G6, E-G7, D-429) ; jours fériés avec leur jour de la semaine (E-F4, D-428)."""

import re
from datetime import date, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from apps.interventions.absences import add_absence
from apps.interventions.models import Absence
from apps.staff import holidays, leave, views
from apps.staff.models import Closure
from tests.staff.conftest import leave_data

pytestmark = pytest.mark.django_db

PLANNING = "/planning/absences/"
# La liste du planning s'arrête à 30 jours : elle dit où sont les autres (D-429).
OLDER = (
    "Les absences finies depuis plus de 30 jours sont sur la fiche de l'employé, page « Absences »."
)


def _note(person, start, end=None, *, actor, period="journee", reason="formation"):
    return add_absence(
        worker=person, start_date=start, end_date=end or start, period=period, reason=reason,
        actor=actor,
    ).absence  # fmt: skip


def _lines(response) -> list[str]:
    """Le texte de chaque ligne d'absence, sans balises, ni encadré, ni texte caché."""
    page = response.content.decode()
    texts = re.findall(r'<p class="emp-line-text">(.*?)</p>', page, re.S)
    return [re.sub(r"\s+", " ", strip_tags(text)).strip() for text in texts]


def test_an_absence_is_one_line_on_both_pages(login_client, direction, technicien, monday):
    _note(technicien, monday, monday + timedelta(days=2), actor=direction)
    _note(technicien, monday + timedelta(days=9), actor=direction, period="matin", reason="conge")
    client = login_client(direction)
    first = f"Du {monday:%d.%m.%Y} au {monday + timedelta(days=2):%d.%m.%Y} Toute la journée"
    second = f"Le {monday + timedelta(days=9):%d.%m.%Y} Matin Congé (pas déduit des vacances)"
    name = technicien.display_name
    assert _lines(client.get(PLANNING)) == [f"{name} {first} Formation", f"{name} {second}"]
    mine = client.get(reverse("staff:employee_absences", args=[technicien.pk]))
    assert _lines(mine) == [second, f"{first} Formation"]  # la plus récente d'abord
    # La grille des rendez-vous reste au planning du jour.
    assert 'class="appointments"' not in mine.content.decode()


def test_an_absence_is_added_from_the_employee_page(login_client, bureau, technicien, monday):
    """E-G7 : la personne est déjà choisie, et l'on revient à ses absences."""
    client = login_client(bureau)
    sheet = reverse("staff:employee_absences", args=[technicien.pk])
    page = client.get(sheet).content.decode()
    asked = f"{PLANNING}?intervenant={technicien.pk}"
    assert f'href="{asked}">Ajouter une absence</a>' in page
    page = client.get(asked).content.decode()
    assert f'<option value="{technicien.pk}" selected>' in page
    assert f'href="{sheet}">Annuler</a>' in page
    data = {
        "worker": technicien.pk,
        "start_date": monday.isoformat(),
        "period": "journee",
        "reason": "autre",
    }
    response = client.post(asked, data)
    assert response.status_code == 302 and response.url == sheet
    assert "Absence enregistrée." in client.get(sheet).content.decode()
    assert Absence.objects.get().worker == technicien


def test_the_planning_page_still_comes_back_to_itself(login_client, bureau, technicien, monday):
    data = {
        "worker": technicien.pk,
        "start_date": monday.isoformat(),
        "period": "journee",
        "reason": "autre",
    }
    client = login_client(bureau)
    assert client.post(PLANNING, data).url == PLANNING
    absence = Absence.objects.get()
    assert client.post(reverse("planning:absence_remove", args=[absence.pk])).url == PLANNING


@pytest.mark.parametrize("asked", ["", "0", "abc", "-1", "٣", "9" * 25, "bureau"])
def test_an_unknown_person_is_not_chosen(login_client, bureau, technicien, asked):
    """Un numéro inconnu, mal écrit ou celui de quelqu'un qui n'est pas sur le terrain : la page
    s'ouvre sans personne choisie, jamais d'erreur."""
    value = bureau.pk if asked == "bureau" else asked
    response = login_client(bureau).get(PLANNING, {"intervenant": value})
    assert response.status_code == 200
    page = response.content.decode()
    assert '<option value="" selected>Choisir un intervenant</option>' in page
    assert ">Annuler</a>" not in page


def test_an_absence_is_removed_from_the_employee_page(login_client, bureau, technicien, monday):
    absence = _note(technicien, monday, actor=bureau)
    client = login_client(bureau)
    sheet = reverse("staff:employee_absences", args=[technicien.pk])
    remove = reverse("planning:absence_remove", args=[absence.pk])
    page = client.get(sheet).content.decode()
    assert f'action="{remove}"' in page and 'name="back" value="employee"' in page
    response = client.post(remove, {"back": "employee"})
    assert response.url == sheet
    assert "Absence retirée." in client.get(sheet).content.decode()
    absence.refresh_from_db()
    assert absence.is_removed
    assert (
        client.post(reverse("planning:absence_remove", args=[0]), {"back": "x"}).status_code == 404
    )


def test_the_absence_of_a_leave_opens_the_leave(login_client, direction, technicien, monday):
    """E-G7 : « Retirer » répondait toujours non ; « Voir le congé » mène là où il se retire."""
    item = leave.request_leave(leave_data(monday), actor=technicien)
    leave.accept(item.pk, actor=direction)
    item.refresh_from_db()
    client = login_client(direction)
    seen = f"/employes/{technicien.pk}/conges/?annee={monday.year}#demandes"
    remove = reverse("planning:absence_remove", args=[item.absence_id])
    for address in (PLANNING, reverse("staff:employee_absences", args=[technicien.pk])):
        page = client.get(address).content.decode()
        assert f'href="{seen}">Voir le congé<' in page, address
        assert remove not in page
    assert f"Du {monday:%d.%m.%Y}" not in page and _lines(client.get(PLANNING)) == [
        f"{technicien.display_name} Le {monday:%d.%m.%Y} Toute la journée Vacances"
    ]


def test_an_absence_of_last_year_is_added_then_removed_from_the_sheet(
    login_client, bureau, technicien
):
    """D-429 : une faute d'année se corrige. « Retirer » reste sur la page de la personne quel que
    soit l'âge de l'absence ; la liste du planning, limitée à 30 jours, dit où la trouver."""
    client = login_client(bureau)
    sheet = reverse("staff:employee_absences", args=[technicien.pk])
    asked = f"{PLANNING}?intervenant={technicien.pk}"
    day = timezone.localdate() - timedelta(days=365)
    data = {
        "worker": technicien.pk,
        "start_date": day.isoformat(),
        "period": "journee",
        "reason": "formation",
    }
    assert client.post(asked, data).url == sheet
    remove = reverse("planning:absence_remove", args=[Absence.objects.get().pk])
    page = client.get(PLANNING).content.decode()
    assert remove not in page and OLDER in page
    assert "retirez-la d&#x27;abord" in client.post(asked, data).content.decode()
    response = client.get(sheet)
    assert _lines(response) == [f"Le {day:%d.%m.%Y} Toute la journée Formation, passée"]
    assert f'action="{remove}"' in response.content.decode()
    assert client.post(remove, {"back": "employee"}).url == sheet
    response = client.get(sheet)
    assert "Absence retirée." in response.content.decode() and _lines(response) == []
    assert client.post(asked, data).url == sheet


def test_an_old_absence_of_a_leave_still_opens_the_leave(login_client, direction, technicien):
    day = timezone.localdate() - timedelta(days=365)
    leave.add_leave(technicien, leave_data(day), actor=direction)
    sheet = reverse("staff:employee_absences", args=[technicien.pk])
    page = login_client(direction).get(sheet).content.decode()
    assert f"/conges/?annee={day.year}#demandes" in page and ">Voir le congé<" in page
    assert reverse("planning:absence_remove", args=[Absence.objects.get().pk]) not in page


def test_no_absence_of_a_person_is_out_of_reach(login_client, direction, technicien, monkeypatch):
    """Au-delà de la première page, les plus anciennes restent à portée et se retirent aussi."""
    monkeypatch.setattr(views, "ABSENCES_SHOWN", 2)
    today = timezone.localdate()
    oldest, _, _ = (
        _note(technicien, today - timedelta(days=days), actor=direction) for days in (900, 60, 5)
    )
    client = login_client(direction)
    sheet = reverse("staff:employee_absences", args=[technicien.pk])
    remove = f'action="{reverse("planning:absence_remove", args=[oldest.pk])}"'
    first = client.get(sheet)
    assert len(_lines(first)) == 2 and remove not in first.content.decode()
    # Le changement de page au-dessus de la liste et sous elle, chacun à son nom (D-606).
    text = first.content.decode()
    assert text.count('href="?page=2">Suivante →</a>') == 2
    assert text.index('aria-label="Pages, en haut de la liste"') < text.index('aria-label="Pages"')
    second = client.get(sheet, {"page": 2})
    assert len(_lines(second)) == 1 and remove in second.content.decode()


def test_the_office_gets_no_link_to_a_closed_sheet(
    login_client, direction, bureau, technicien, monday
):
    """La fiche d'un compte désactivé répond 404 au Bureau (revue R10) : le nom n'y mène pas."""
    _note(technicien, monday, actor=direction)
    type(technicien).objects.filter(pk=technicien.pk).update(is_active=False)
    link = f'href="/employes/{technicien.pk}/"'
    assert link in login_client(direction).get(PLANNING).content.decode()
    page = login_client(bureau).get(PLANNING).content.decode()
    assert technicien.display_name in page and link not in page


def test_the_absences_of_someone_not_in_the_field(login_client, direction, bureau):
    page = login_client(direction).get(reverse("staff:employee_absences", args=[bureau.pk]))
    text = page.content.decode()
    assert "n'intervient pas sur le terrain" in text and "Ajouter une absence" not in text
    assert f'href="{reverse("staff:employee_leave", args=[bureau.pk])}"' in text


def test_the_queries_do_not_grow_with_the_absences(login_client, direction, technicien, monday):
    client = login_client(direction)
    counts = []
    for turn in range(2):
        for step in range(3):
            _note(technicien, monday + timedelta(days=7 * (turn * 3 + step)), actor=direction)
        found = []
        for address in (PLANNING, reverse("staff:employee_absences", args=[technicien.pk])):
            with CaptureQueriesContext(
                connection,
            ) as seen:
                client.get(address)
            found.append(len(seen))
        counts.append(found)
    assert counts[0] == counts[1]


def test_a_holiday_says_its_day_of_the_week(login_client, direction):
    """E-F4 : « ven 03.04.2026 Vendredi saint » ; un jour férié de week-end est en gris, et la page
    dit pourquoi (D-612). L'année change avec les deux flèches rondes des congés."""
    holidays.save_settings(canton="GE", observed=[], actor=direction)
    page = login_client(direction).get(reverse("staff:holidays"), {"annee": 2026})
    text = page.content.decode()
    row = '<span class="emp-feast{}"><span class="emp-day">{}</span> <span>{}</span></span>'
    assert row.format("", "ven 03.04.2026", "Vendredi saint") in text
    why = 'Fête nationale <span class="emp-feast-why">(tombe un samedi)</span>'
    assert row.format(" emp-feast--weekend", "sam 01.08.2026", why) in text
    # Un jour de la semaine n'a rien à expliquer.
    assert text.count("emp-feast-why") == text.count("emp-feast--weekend") > 0
    assert "Décochez les jours où l'entreprise travaille." in text
    title = '<h2 id="jours-feries" class="week-title">Jours fériés 2026<span class="dot"'
    assert title in text and "Genève</h2>" in text
    assert text.count('class="week-step i-chevron-left" href="?annee=2025#jours-feries"') == 1
    assert text.count('class="week-step i-chevron-right" href="?annee=2027#jours-feries"') == 1


def test_a_refused_closure_keeps_its_tab_open(login_client, direction):
    page = login_client(direction).post(reverse("staff:closure_add"), {}).content.decode()
    assert "La fermeture n'est pas enregistrée" in page
    tab = f'<a href="{reverse("staff:holidays")}" aria-current="page">Jours fériés</a>'
    assert tab in page


def test_a_closure_of_more_than_a_year_says_what_to_do(login_client, direction):
    """R57-11 : le refus parlait d'une demande de congé (« Une demande couvre 366 jours »)."""
    year_and_a_day = {"start_date": "2027-01-01", "end_date": "2028-01-02", "label": "Travaux"}
    client = login_client(direction)
    page = client.post(reverse("staff:closure_add"), year_and_a_day).content.decode()
    assert "Une fermeture couvre 366\u00a0jours au plus\u00a0: faites-en deux." in page
    assert "Une demande couvre" not in page and not Closure.objects.exists()
    client.post(reverse("staff:closure_add"), year_and_a_day | {"end_date": "2028-01-01"})
    assert Closure.objects.count() == 1


def test_closures_are_one_line_each(login_client, direction):
    start = date(2026, 12, 28)
    holidays.add_closure(start_date=start, end_date=start, label="Inventaire", actor=direction)
    holidays.add_closure(
        start_date=start, end_date=date(2026, 12, 31), label="Fin d'année", actor=direction
    )
    page = login_client(direction).get(reverse("staff:holidays"), {"annee": 2026})
    assert _lines(page) == [
        "Inventaire Le 28.12.2026",
        "Fin d&#x27;année Du 28.12.2026 au 31.12.2026",
    ]
