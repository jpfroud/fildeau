"""Pages du bureau : semaine de tous, fiche des heures, validation et réouverture (lot F6,
US2, T020, FR-010 à FR-017, contracts/routes.md)."""

import html
from datetime import date, time, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.core.models import WorkingDay
from apps.interventions.absences import add_absence
from apps.interventions.models import Assignment
from apps.staff.models import Employee
from apps.timesheets import corrections, overtime, weeks
from apps.timesheets.models import CorrectionRequest, WeekValidation
from tests import factories

from .conftest import AFTER_WEEK, WEEK, at, entered, fictitious_week, hours_entry

WEEK_URL = "/heures/"
ALL_URL = "/heures/valider/"
BEFORE_ENTRY = '<span class="status status--off">Avant l\'entrée</span>'
AFTER_LEAVING = '<span class="status status--off">Après le départ</span>'
TO_VALIDATE = '<span class="status status--warn">À valider</span>'


def _person_url(person) -> str:
    return f"/heures/{person.pk}/"


def _page(response) -> str:
    return html.unescape(response.content.decode()).replace("\xa0", " ")


def _post(client, url, monday=WEEK):
    return client.post(url, {"semaine": f"{monday:%Y-%m-%d}"}, follow=True)


def test_the_week_shows_each_tracked_person_with_the_past_week_by_default(
    clock, login_client, bureau, direction, worker, worker_b
):
    fictitious_week(worker, direction)
    page = _page(login_client(bureau).get(WEEK_URL))
    assert "Semaine du </span>21 au 27 décembre 2026" in page
    assert page.count('<tbody class="ts-row" role="rowgroup">') == 2
    # Ordre des noms : Lavabo, puis Terrain.
    assert page.index("Lou Lavabo") < page.index("Tom Terrain")
    assert "27 h, dont 3 h suppl." in page
    assert '<td role="cell" class="ts-num ts-total">27 h</td>' in page
    assert '<td role="cell" class="ts-num ts-extra ts-plus">+ 3 h</td>' in page
    assert f'href="/heures/{worker.pk}/?semaine=2026-12-21"' in page
    assert page.count(">À valider<") == 2
    # Le Bureau lit sans valider.
    assert "Valider" not in page and ALL_URL not in page
    assert 'href="/heures/?semaine=2026-12-14"' in page
    assert 'href="/heures/?semaine=2026-12-28"' in page


def test_the_direction_validates_one_person_or_everyone(
    clock, login_client, direction, worker, worker_b
):
    client = login_client(direction)
    page = _page(client.get(WEEK_URL))
    assert "Valider la semaine pour tous (2)" in page
    assert page.count(f'action="/heures/{worker.pk}/valider/"') == 1
    page = _page(_post(client, f"/heures/{worker.pk}/valider/"))
    assert "1 semaine validée : Tom Terrain." in page
    assert "Validée le 29.12.2026 à 08:00 par Dana Direction" in page
    page = _page(client.get(WEEK_URL))
    assert "Valider la semaine pour tous (1)" in page
    page = _page(_post(client, ALL_URL))
    assert "1 semaine validée : Lou Lavabo." in page
    assert "La semaine de Tom Terrain est déjà validée." in page
    assert WeekValidation.objects.filter(monday=WEEK, reopened_at__isnull=True).count() == 2
    assert "Valider la semaine pour tous" not in _page(client.get(WEEK_URL))


def test_everyone_is_validated_only_after_a_confirmation(
    clock, login_client, bureau, direction, worker, worker_b
):
    """« Valider la semaine pour tous » vient après la liste et ouvre une page de confirmation
    qui nomme les personnes à 0 h et celles qui attendent une correction (D-377) ; rien n'est
    validé avant l'envoi de cette page."""
    add_absence(  # en congé toute la semaine : 0 h, mais à valider
        worker=worker_b,
        start_date=WEEK,
        end_date=WEEK + timedelta(days=4),
        period="journee",
        reason="conge",
        actor=direction,
    )
    corrections.create(worker, day=WEEK + timedelta(days=1), message="Oubli du mardi")
    client = login_client(direction)
    page = _page(client.get(WEEK_URL))
    link = f'href="{ALL_URL}?semaine=2026-12-21"'
    assert page.index('<table class="ts-people ts-people--valid"') < page.index(link)
    assert f'action="{ALL_URL}"' not in page
    confirm = _page(client.get(f"{ALL_URL}?semaine=2026-12-21"))
    assert "Valider la semaine pour tous ?" in confirm
    assert "La semaine sera validée pour 2 personnes." in confirm
    assert "Sans aucune heure notée : Lou Lavabo." in confirm
    assert "Demande de correction en attente : Tom Terrain." in confirm
    assert f'action="{ALL_URL}"' in confirm and 'value="2026-12-21"' in confirm
    assert not WeekValidation.objects.exists()
    response = client.get(f"{ALL_URL}?semaine=pas-une-date", follow=True)
    assert "Semaine introuvable : rien n'est validé." in _page(response)
    assert login_client(bureau).get(f"{ALL_URL}?semaine=2026-12-21").status_code == 403
    assert not WeekValidation.objects.exists()
    _post(client, ALL_URL)
    assert WeekValidation.objects.filter(monday=WEEK, reopened_at__isnull=True).count() == 2


def test_a_week_before_the_entry_is_not_to_validate(
    clock, login_client, bureau, direction, worker, worker_b
):
    """D-611 : une semaine entièrement avant l'entrée est grise, sans bouton ; « Valider la semaine
    pour tous » ne la compte pas, ne la nomme pas et ne la valide pas."""
    entered(worker_b, WEEK + timedelta(days=7))
    client = login_client(direction)
    page = _page(client.get(WEEK_URL))
    assert page.count(TO_VALIDATE) == 1 and page.count(BEFORE_ENTRY) == 1
    assert f'action="/heures/{worker.pk}/valider/"' in page
    assert f'action="/heures/{worker_b.pk}/valider/"' not in page
    assert "Valider la semaine pour tous (1)" in page
    confirm = _page(client.get(f"{ALL_URL}?semaine=2026-12-21"))
    assert "La semaine sera validée pour 1 personne." in confirm
    assert "Lou Lavabo" not in confirm
    for reader in (client, login_client(bureau)):
        sheet = _page(reader.get(_person_url(worker_b)))
        assert BEFORE_ENTRY in sheet and "Rien à valider." in sheet
        assert "Valider la semaine" not in sheet and "La Direction valide" not in sheet
    page = _page(_post(client, ALL_URL))
    assert "1 semaine validée : Tom Terrain." in page
    assert "Lou Lavabo est" not in page
    assert WeekValidation.objects.get().worker == worker


@pytest.mark.parametrize("offset", [3, 6], ids=["jeudi", "dimanche"])
def test_the_week_of_the_entry_is_to_validate(clock, login_client, direction, worker, offset):
    """À cheval sur l'entrée : la semaine se valide comme les autres (D-611)."""
    entered(worker, WEEK + timedelta(days=offset))
    client = login_client(direction)
    page = _page(client.get(WEEK_URL))
    assert TO_VALIDATE in page and "Valider la semaine pour tous (1)" in page
    page = _page(_post(client, f"/heures/{worker.pk}/valider/"))
    assert "1 semaine validée : Tom Terrain." in page


def test_a_week_after_the_departure_is_not_to_validate(clock, login_client, direction, worker):
    """Parti le vendredi : sa dernière semaine se valide sans rouvrir le compte (recette R48,
    D-647) ; la suivante n'attend plus rien (D-611)."""
    worker.is_active = False
    worker.save(update_fields=["is_active"])
    # Date posée par la purge de la nuit qui suit : le dernier jour est la veille.
    Employee.objects.filter(user=worker).update(inactive_since=WEEK + timedelta(days=5))
    clock(at(WEEK + timedelta(days=15)))
    client = login_client(direction)
    last = _page(client.get(_person_url(worker), {"semaine": "2026-12-21"}))
    assert TO_VALIDATE in last and "réactivez-le d'abord" not in last
    assert "ses journées comptent jusqu'à son dernier jour, le 25.12.2026" in last
    gone = _page(client.get(_person_url(worker), {"semaine": "2026-12-28"}))
    assert AFTER_LEAVING in gone and "Rien à valider." in gone
    assert "réactivez-le d'abord" not in gone and "Valider la semaine" not in gone
    page = _page(_post(client, f"/heures/{worker.pk}/valider/", WEEK + timedelta(days=7)))
    assert "La semaine de Tom Terrain est après le départ : rien à valider." in page
    assert not WeekValidation.objects.exists()


def test_a_typed_address_never_validates_a_week_before_the_entry(
    clock, login_client, direction, worker, worker_b
):
    """Le serveur suit la même règle que l'écran, pour une personne comme pour toutes (D-611)."""
    entered(worker, WEEK + timedelta(days=7))
    entered(worker_b, WEEK + timedelta(days=8))
    client = login_client(direction)
    page = _page(_post(client, f"/heures/{worker.pk}/valider/"))
    assert "La semaine de Tom Terrain est avant l'entrée : rien à valider." in page
    nothing = "Personne n'a d'heures à valider cette semaine."
    assert "Valider la semaine pour tous" not in _page(client.get(WEEK_URL))
    assert nothing in _page(client.get(f"{ALL_URL}?semaine=2026-12-21", follow=True))
    page = _page(_post(client, ALL_URL))
    assert nothing in page and "rien à valider" not in page
    assert not WeekValidation.objects.exists()


def test_a_validated_week_stays_so_when_the_entry_moves_later(
    clock, login_client, direction, worker
):
    """La date d'entrée corrigée après coup ne change pas une semaine validée (FR-016) ; rouverte,
    elle n'est plus à valider."""
    client = login_client(direction)
    _post(client, f"/heures/{worker.pk}/valider/")
    entered(worker, WEEK + timedelta(days=7))
    page = _page(client.get(_person_url(worker)))
    assert '<span class="status status--ok">Validée</span>' in page
    page = _page(_post(client, f"/heures/{worker.pk}/rouvrir/"))
    assert BEFORE_ENTRY in page and f'action="/heures/{worker.pk}/valider/"' not in page


def test_a_validated_week_is_reopened_with_its_history(clock, login_client, direction, worker):
    client = login_client(direction)
    _post(client, f"/heures/{worker.pk}/valider/")
    clock(at(WEEK + timedelta(days=8), 9, 30))
    page = _page(_post(client, f"/heures/{worker.pk}/rouvrir/"))
    assert "Semaine de Tom Terrain rouverte : ses heures se corrigent de nouveau." in page
    clock(at(WEEK + timedelta(days=8), 10))
    page = _page(_post(client, f"/heures/{worker.pk}/valider/"))
    history = page[page.index("Historique de la semaine") :]
    assert history.index("Validée le 29.12.2026 à 08:00 par Dana Direction") < history.index(
        "Rouverte le 29.12.2026 à 09:30 par Dana Direction"
    )
    assert "Validée le 29.12.2026 à 10:00 par Dana Direction" in history
    assert f'action="/heures/{worker.pk}/rouvrir/"' in page


def test_the_person_page_shows_the_gap_after_a_later_change(clock, login_client, direction, worker):
    client = login_client(direction)
    _post(client, f"/heures/{worker.pk}/valider/")
    add_absence(
        worker=worker,
        start_date=WEEK + timedelta(days=1),
        end_date=WEEK + timedelta(days=1),
        period="journee",
        reason="formation",
        actor=direction,
    )
    page = _page(client.get(_person_url(worker), {"semaine": "2026-12-21"}))
    assert "Écart avec le calcul du moment : mardi." in page
    # Le relevé reste affiché : le mardi garde sa journée de base.
    assert page.count('ts-day-total">32 h</td>') == 1
    week_page = _page(client.get(WEEK_URL))
    assert "Écart avec le calcul du moment : mardi." in week_page


def test_refusals_give_the_reason_and_the_link(clock, login_client, direction, technicien):
    person = entered(technicien)
    client = login_client(direction)
    WorkingDay.objects.all().delete()
    page = _page(client.get(_person_url(person)))
    # Une phrase par réglage manquant, avec son lien (constat R41-2, D-841).
    assert page.count("Horaires de l'entreprise non saisis") == 1
    assert "ne sont pas saisis" not in page
    assert 'href="/reglages/horaires/">Saisir les horaires de l\'entreprise</a>' in page
    assert f'action="/heures/{person.pk}/valider/"' not in page
    page = _page(_post(client, f"/heures/{person.pk}/valider/"))
    assert "Tom Terrain : Les horaires de l'entreprise ne sont pas saisis" in page
    assert not WeekValidation.objects.exists()
    week_page = _page(client.get(WEEK_URL))
    assert "Valider la semaine pour tous" not in week_page
    assert 'href="/reglages/horaires/"' in week_page


def test_the_canton_refusal_links_to_the_holidays(
    clock, login_client, direction, technicien, company_hours
):
    person = entered(technicien)
    page = _page(login_client(direction).get(_person_url(person)))
    assert page.count("Canton non choisi") == 1 and "Le canton n'est pas choisi" not in page
    assert 'href="/reglages/jours-feries/">Choisir le canton</a>' in page


def test_the_current_week_is_not_validated(clock, login_client, direction, worker):
    clock(at(WEEK + timedelta(days=2)))
    client = login_client(direction)
    page = _page(client.get(_person_url(worker), {"semaine": "2026-12-21"}))
    assert "Seule une semaine terminée se valide : celle-ci finit le dimanche 27.12.2026." in page
    assert ">En cours<" in page
    page = _page(_post(client, f"/heures/{worker.pk}/valider/"))
    assert "Seule une semaine terminée se valide" in page
    assert not WeekValidation.objects.exists()


def test_a_running_timer_is_named_with_a_link_to_stop_it(
    clock, login_client, bureau, direction, worker
):
    clock(at(WEEK - timedelta(days=7)))
    job = factories.planned(bureau, [worker], WEEK)
    clock(AFTER_WEEK)
    Assignment.objects.filter(intervention=job).update(started_at=at(WEEK, 7, 45))
    page = _page(login_client(direction).get(_person_url(worker)))
    assert (
        f"Un chronomètre démarré le 21.12.2026 à 07:45 tourne encore sur l'intervention "
        f"n° {job.number} : terminez-le ou arrêtez-le d'abord."
    ) in page
    assert f'href="/interventions/{job.number}/">Ouvrir l\'intervention n° {job.number}</a>' in page


def test_a_pending_request_shows_next_to_the_button(clock, login_client, direction, worker):
    CorrectionRequest.objects.create(
        worker=worker, day=WEEK + timedelta(days=1), message="Oubli d'une heure fictive."
    )
    page = _page(login_client(direction).get(_person_url(worker)))
    assert "1 demande de correction en attente pour cette semaine." in page
    assert f'action="/heures/{worker.pk}/valider/"' in page
    week_page = _page(login_client(direction).get(WEEK_URL))
    # Le compte mène aux demandes (US5) ; le nom de la personne est lu par les lecteurs d'écran.
    assert (
        '<a class="ts-asks" href="/heures/demandes/">'
        '<span class="badge ts-waiting">1 demande</span>'
        '<span class="visually-hidden"> de correction en attente de Tom Terrain</span></a>'
    ) in week_page


def test_the_person_page_lists_her_requests_pending_first(
    clock, login_client, bureau, direction, worker, worker_b
):
    """FR-011 : la fiche des heures montre ses demandes de correction, en attente d'abord ;
    « Répondre » pour la Direction et pour une demande en attente seulement, jamais « Retirer » ;
    celles d'une autre personne n'y sont pas."""
    answered = corrections.create(worker, day=WEEK, message="Heure fictive oubliée lundi.")
    corrections.answer(answered.pk, actor=direction, text="Corrigée fictivement.")
    pending = corrections.create(
        worker, day=WEEK + timedelta(days=1), message="Oubli fictif du mardi."
    )
    corrections.create(worker_b, day=WEEK, message="Demande fictive d'un collègue.")
    answer_url = f"/heures/demandes/{pending.pk}/repondre/"

    office = _page(login_client(bureau).get(_person_url(worker)))
    assert "Demandes de correction" in office
    assert office.index("Oubli fictif du mardi.") < office.index("Heure fictive oubliée lundi.")
    assert "Corrigée fictivement." in office
    assert "Demande fictive d'un collègue." not in office
    assert answer_url not in office
    assert "Confirmer le retrait" not in office

    boss = _page(login_client(direction).get(_person_url(worker)))
    assert answer_url in boss
    assert f"/heures/demandes/{answered.pk}/repondre/" not in boss
    assert "Confirmer le retrait" not in boss


def test_a_person_without_requests_says_so(clock, login_client, bureau, worker):
    page = _page(login_client(bureau).get(_person_url(worker)))
    assert "Aucune demande de correction." in page


def test_the_person_page_reads_a_fixed_number_of_queries(clock, login_client, direction, worker):
    client = login_client(direction)
    corrections.create(worker, day=WEEK, message="Première demande fictive.")
    client.get(_person_url(worker))

    def count() -> int:
        with CaptureQueriesContext(connection) as queries:
            assert client.get(_person_url(worker)).status_code == 200
        return len(queries)

    few = count()
    for offset in range(1, 4):
        corrections.create(worker, day=WEEK + timedelta(days=offset), message=f"Demande {offset}.")
    fictitious_week(worker, direction)
    assert count() == few


def test_a_disabled_person_keeps_her_weeks_and_a_readable_page(
    clock, login_client, direction, bureau, worker, worker_b
):
    hours_entry(factories.intervention(bureau), worker, WEEK, time(18), time(19))
    worker.is_active = False
    worker.save(update_fields=["is_active"])
    client = login_client(bureau)
    page = _page(client.get(WEEK_URL))
    # Constat T2c-2 (D-848) : encore dans l'équipe de la semaine travaillée.
    assert "Tom Terrain" in page and "Compte désactivé" in page and "Lou Lavabo" in page
    page = _page(client.get(_person_url(worker)))
    # Recette R48 (D-647) : ses semaines se valident sans rouvrir le compte.
    assert "est désactivé : ses journées comptent jusqu'à son dernier jour" in page
    assert "18:00–19:00" in page


def test_a_person_never_tracked_is_not_found(clock, login_client, bureau, direction):
    client = login_client(direction)
    assert client.get(_person_url(bureau)).status_code == 404
    assert (
        client.post(f"/heures/{bureau.pk}/valider/", {"semaine": "2026-12-21"}).status_code == 404
    )
    assert (
        client.post(f"/heures/{bureau.pk}/rouvrir/", {"semaine": "2026-12-21"}).status_code == 404
    )
    assert client.get("/heures/999999/").status_code == 404


@pytest.mark.parametrize("value", ["abc", "9999-12-31", "2026-13-01", ""])
def test_a_wrong_week_shows_the_past_week(clock, login_client, bureau, worker, value):
    client = login_client(bureau)
    for url in (WEEK_URL, _person_url(worker)):
        page = _page(client.get(url, {"semaine": value}))
        assert "Semaine du </span>21 au 27 décembre 2026" in page


def test_a_wrong_posted_week_validates_nothing(clock, login_client, direction, worker):
    client = login_client(direction)
    for url in (ALL_URL, f"/heures/{worker.pk}/valider/", f"/heures/{worker.pk}/rouvrir/"):
        response = client.post(url, {"semaine": "abc"}, follow=True)
        assert "Semaine introuvable" in _page(response)
    assert not WeekValidation.objects.exists()


def test_the_month_card_moves_by_month(clock, login_client, bureau, worker):
    client = login_client(bureau)
    page = _page(client.get(_person_url(worker), {"semaine": "2026-12-21", "mois": "2026-11"}))
    assert "Heures – novembre 2026" in page
    # R-14 (D-546) : la carte est loin sous la semaine ; on y revient après le changement de mois.
    assert f'href="/heures/{worker.pk}/?semaine=2026-12-21&mois=2026-10#mois"' in page
    assert f'href="/heures/{worker.pk}/?semaine=2026-12-21&mois=2026-12#mois"' in page
    assert page.count('id="mois"') == 1
    page = _page(client.get(_person_url(worker), {"mois": "abc"}))
    assert "Heures – décembre 2026" in page


def test_the_month_follows_the_week_shown(clock, login_client, bureau, worker):
    """Recette R44-6 (D-653) : le 08.01.2027, pour les salaires de décembre, la semaine du 14 au
    20 décembre montre et exporte décembre ; la semaine en cours, janvier ; une semaine à cheval
    sur deux mois, le mois de son jeudi."""
    clock(at(date(2027, 1, 8), 10))
    client = login_client(bureau)
    page = _page(client.get(_person_url(worker), {"semaine": "2026-12-14"}))
    assert "Heures – décembre 2026" in page
    assert f"/heures/{worker.pk}/mois.xlsx?mois=2026-12" in page
    page = _page(client.get(_person_url(worker), {"semaine": "2027-01-04"}))
    assert "Heures – janvier 2027" in page
    page = _page(client.get(_person_url(worker), {"semaine": "2026-12-28"}))
    assert "Heures – décembre 2026" in page


def test_roles_and_anonymous(clock, client, login_client, bureau, technicien, worker):
    office_pages = [WEEK_URL, _person_url(worker)]
    direction_posts = [ALL_URL, f"/heures/{worker.pk}/valider/", f"/heures/{worker.pk}/rouvrir/"]
    for url in office_pages:
        response = client.get(url)
        assert response.status_code == 302 and response["Location"].startswith("/connexion/")
    field = login_client(technicien)
    for url in office_pages:
        assert field.get(url).status_code == 403
    office = login_client(bureau)
    for url in direction_posts:
        assert field.post(url, {"semaine": "2026-12-21"}).status_code == 403
        assert office.post(url, {"semaine": "2026-12-21"}).status_code == 403
        assert office.get(url).status_code in (403, 405)
    assert not WeekValidation.objects.exists()


def test_the_week_reads_a_fixed_number_of_queries(
    clock, login_client, make_user, direction, worker
):
    client = login_client(direction)
    client.get(WEEK_URL)

    def count() -> int:
        with CaptureQueriesContext(connection) as queries:
            assert client.get(WEEK_URL).status_code == 200
        return len(queries)

    few = count()
    for index in range(3):
        entered(make_user(f"monteur.{index}", role="technicien", last_name=f"Monteur{index}"))
    fictitious_week(worker, direction)
    assert count() == few
    assert weeks.tracked_people()


def test_a_missing_entry_date_is_said_on_the_person_page(
    clock, login_client, direction, bureau, technicien, company_hours, canton
):
    """B-G10 (D-394) : sans date d'entrée, « Avant l'entrée » se lit avec un avis qui dit d'où
    partent les heures et qui mène la Direction à la fiche."""
    page = _page(login_client(direction).get(_person_url(technicien)))
    assert "Date d'entrée à compléter" in page
    assert reverse("staff:edit", args=[technicien.pk]) in page
    page = _page(login_client(bureau).get(_person_url(technicien)))
    assert "La Direction la complète sur la fiche." in page
    entered(technicien)
    page = _page(login_client(direction).get(_person_url(technicien)))
    assert "Date d'entrée à compléter" not in page


def test_an_intervention_leads_to_its_hours_at_the_office(
    clock, login_client, bureau, direction, worker
):
    """E-G3, D-425 : le numéro d'une intervention mène à la page où ses heures se corrigent."""
    job = fictitious_week(worker, direction)
    target = reverse("interventions:hours", args=[job.number])
    client = login_client(bureau)
    page = _page(client.get(_person_url(worker)))
    assert page.count(f'<a class="ts-item-number" href="{target}">') == 2  # mardi et mercredi
    assert client.get(target).status_code == 200


def test_the_week_and_the_person_page_have_real_table_headers(clock, login_client, bureau, worker):
    """FR-037, D-425 : colonnes et lignes ont leur en-tête, et leurs rôles, que la mise en page
    en grille ne retire pas aux lecteurs d'écran."""
    client = login_client(bureau)
    week = _page(client.get(WEEK_URL))
    assert '<span class="visually-hidden">lundi 21.12.2026</span></th>' in week
    assert week.count('role="columnheader"') == 11  # employé, sept jours, total, suppl., état
    assert week.count('role="rowheader"') == 1
    person = _page(client.get(_person_url(worker)))
    assert person.count('role="columnheader"') == 6
    assert person.count('role="rowheader"') == 8  # sept jours et le total


def test_older_weeks_still_to_validate_are_listed(clock, login_client, direction, worker, worker_b):
    """Constat R41-1 (D-841) : deux semaines oubliées se lisent, chacune avec son lien."""
    overtime.add(worker, actor=direction, day=WEEK, minutes=60)
    clock(at(WEEK + timedelta(days=21)))  # lundi 11.01.2027
    client = login_client(direction)
    page = _page(client.get(WEEK_URL))
    assert "Pas encore validées :" in page
    assert f'href="{WEEK_URL}?semaine=2026-12-21">' in page
    assert f'href="{WEEK_URL}?semaine=2026-12-28">' in page
    assert "2 personnes</span></li>" in page
    weeks.validate([worker.pk, worker_b.pk], WEEK, actor=direction)
    page = _page(client.get(WEEK_URL))
    assert "?semaine=2026-12-21" not in page and "?semaine=2026-12-28" in page


def test_the_confirmation_shows_each_total(clock, login_client, direction, worker):
    """Constat R41-3 : les totaux se relisent avant de valider toute l'équipe."""
    page = _page(login_client(direction).get(ALL_URL, {"semaine": "2026-12-21"}))
    assert "<span>Tom Terrain</span> <strong>32 h</strong>" in page


def test_a_forgotten_timer_shows_everywhere_the_hours_are_read(
    clock, login_client, bureau, direction, worker, worker_b
):
    """Constat R42-1 (D-841) : la demande, sa réponse, la semaine de la personne, « Mes heures » ;
    jamais chez une autre personne ; le lien suit les droits."""
    job = factories.planned(bureau, [worker], WEEK)
    Assignment.objects.filter(intervention=job).update(started_at=at(WEEK, 7, 45))
    asked = corrections.create(worker, day=WEEK, message="Il manque une heure.")
    told = "Un chronomètre démarré le lundi 21.12.2026 à 07:45 tourne encore"
    mine = login_client(worker)
    for url in ("/profil/heures/", "/profil/heures/correction/"):
        assert told in _page(mine.get(url)), url
        assert told not in _page(login_client(worker_b).get(url)), url
    boss = login_client(direction)
    this_week = f"{_person_url(worker)}?semaine=2026-12-28"
    for url in (this_week, f"/heures/demandes/{asked.pk}/repondre/"):
        page = _page(boss.get(url))
        assert told in page, url
        assert f'href="/interventions/{job.number}/">' in page


def test_a_day_with_a_waiting_request_says_so(clock, login_client, worker):
    """Constat R42-5 (D-841) : le lien mène à la demande au lieu d'en ouvrir une autre."""
    asked = corrections.create(worker, day=WEEK, message="Il manque une heure.")
    page = _page(login_client(worker).get("/profil/heures/", {"semaine": "2026-12-21"}))
    assert f'href="#demande-{asked.pk}">Demande en attente' in page
    assert f'id="demande-{asked.pk}"' in page
    assert "correction/?jour=2026-12-21" not in page and "correction/?jour=2026-12-22" in page


def test_a_departed_person_stays_in_the_weeks_she_worked(
    clock, login_client, bureau, direction, worker, worker_b
):
    """Constat T2c-2 (D-848) : partie, elle reste dans « Heures » jusqu'à la semaine de son départ,
    se valide avec les autres, et n'y est plus après."""
    Employee.objects.filter(user=worker_b).update(inactive_since=WEEK + timedelta(days=3))
    worker_b.is_active = False
    worker_b.save(update_fields=["is_active"])
    client = login_client(direction)
    name = worker_b.display_name
    page = _page(client.get(WEEK_URL, {"semaine": f"{WEEK:%Y-%m-%d}"}))
    assert name in page and "Compte désactivé" in page
    after = f"{WEEK + timedelta(days=7):%Y-%m-%d}"
    assert name not in _page(client.get(WEEK_URL, {"semaine": after}))
    confirm = _page(client.get(reverse("timesheets:validate_all"), {"semaine": f"{WEEK}"}))
    assert name in confirm
    client.post(reverse("timesheets:validate_all"), {"semaine": f"{WEEK}"})
    assert WeekValidation.objects.filter(worker=worker_b, monday=WEEK).exists()
