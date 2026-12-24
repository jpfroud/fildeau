"""Écrans du terrain en L3 : Mon planning, fiche, heures, matériel, photos, compte rendu, fin.

T131 ; US4-1 à US4-11, FR-035 à FR-040, FR-050, SC-008, D-035 à D-042. Les dates suivent le
jour réel du serveur (Zurich) : les heures se saisissent entre la création et aujourd'hui.
"""

import fcntl
import io
import re
import threading
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from PIL import Image, ImageChops, ImageDraw, ImageFile

from apps.core import decoding
from apps.core.submissions import ALREADY
from apps.directory.models import Person
from apps.interventions import attachments, closures, fieldwork, photos, planning
from apps.interventions.models import (
    Assignment,
    Attachment,
    Intervention,
    MaterialLine,
    Status,
    TimeEntry,
)
from tests import factories, field_ends, pages
from tests.worksites import make as worksites

pytestmark = pytest.mark.django_db

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile"
ANDROID = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36"
IPAD = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.0 Mobile"
SITE_CSS = Path(__file__).resolve().parents[2] / "apps" / "core" / "static" / "core" / "site.css"
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 64
# Requêtes à la base par écran : bornées, pour les 2 s sur 4G (SC-008, D-042).
# 17 : son congé du jour (recette R28-12, D-831).
MAX_QUERIES = 17
# Lot F5 (plan 011, T028) : deux de plus pour les étapes de chantier (étapes de la période avec
# leurs équipes ; étapes actives de leurs chantiers, pour « Étape n sur N »), quel que soit leur
# nombre ; à la semaine et à l'accueil du technicien, trois de plus (horaires, jours fériés et
# fermetures) seulement s'il a une étape ces jours-là.
MAX_QUERIES_WITH_SITES = MAX_QUERIES + 2 + 3
# Lot F6 (spec 015, FR-007, revue technique 4.1) : à l'accueil du technicien, dix de plus pour
# le compteur « Heures du jour » : la journée comptée, lue en onze requêtes au lieu d'une (dont
# deux pour le premier jour des heures, recette P50-1, D-788).
HOME_HOURS_QUERIES = 10
# Spécification 025 (R12) : les rendez-vous simples de la personne, une requête pour la période
# (« Ma semaine », planning du technicien) ; deux à l'accueil (ceux du jour, puis « À venir »),
# quel que soit leur nombre.
MEETING_QUERIES = 1
HOME_MEETING_QUERIES = 2
# Lot F8 (spec 016, T031) : une de plus à la fiche, les documents rangés de l'intervention, de
# son lieu et de son immeuble, en une lecture quel que soit leur nombre
# (tests/documents/test_boxes.py::test_the_worker_tiles_are_read_in_one_query).
DOCUMENTS_ON_DETAIL = 1
# Recette, D-768 : une de plus là où des collègues sont nommés (fiche, passage, planning) :
# l'équipe, lue une fois par page, pour des initiales et des noms courts jamais pareils.
TEAM_QUERIES = 1


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def today():
    return timezone.localdate()


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def planned(bureau, technicien, technicien_b, today):
    """Intervention d'aujourd'hui, le matin, à deux, avec un contact qui a un téléphone."""
    return factories.planned(
        bureau,
        [technicien, technicien_b],
        today,
        onsite_contact=factories.person(name="Camille Contact", phone="000 222 22 22"),
        onsite_contact_role="occupant",
    )


def _when(slot: str, day: str = "") -> str:
    """Créneau d'une carte : le jour devant au besoin ; les heures ne passent jamais à la ligne."""
    prefix = f"{day} · " if day else ""
    time = f'<span class="job-time">{slot}</span>'
    return f'<span class="job-when i-clock"><span>{prefix}{time}</span></span>'


def _url(name, intervention, *args):
    return reverse(f"field:{name}", args=[intervention.number, *args])


def _token():
    return str(uuid.uuid4())


def _post(client, name, intervention, data=None, *, htmx=False, args=(), **extra):
    data = {"token": _token(), **(data or {})}
    if htmx:
        extra["HTTP_HX_REQUEST"] = "true"
    return client.post(_url(name, intervention, *args), data, **extra)


def _page(response):
    return pages.as_read(response.content.decode())


def _end(client, intervention, data, **extra):
    """« Terminer et envoyer le rapport » (F1) avec la mention « Client absent »."""
    values = {"shown": field_ends.shown(intervention), "proof": "absent", **data}
    return _post(client, "visit", intervention, values, **extra)


def _messages(client, response):
    """Messages affichés après la redirection."""
    return _page(client.get(response.url))


def _status(intervention):
    intervention.refresh_from_db()
    return intervention.status


# Mon planning -------------------------------------------------------------------------------


def test_my_planning_lists_today_upcoming_and_unfinished(
    field, bureau, technicien, technicien_b, planned, today
):
    tomorrow = factories.planned(bureau, [technicien], today + timedelta(days=1))
    later = factories.planned(bureau, [technicien], today + timedelta(days=9), "apres_midi")
    late = factories.planned(bureau, [technicien], today - timedelta(days=1))
    done = factories.planned(bureau, [technicien], today - timedelta(days=2))
    Intervention.objects.filter(pk=done.pk).update(status=Status.TERMINEE)
    someone_else = factories.planned(bureau, [technicien_b], today)
    page = _page(field.get(reverse("field:planning")))
    sections = re.split(r"<h2[^>]*>", page)
    today_part = next(s for s in sections if s.startswith("Aujourd'hui"))
    upcoming_part = next(s for s in sections if s.startswith("À venir"))
    late_part = next(s for s in sections if s.startswith("Pas encore terminées"))
    assert planned.number in today_part
    assert _when("Matin") in today_part
    assert tomorrow.number in upcoming_part and later.number in upcoming_part
    assert upcoming_part.index(tomorrow.number) < upcoming_part.index(later.number)
    assert late.number in late_part
    assert done.number not in page
    assert someone_else.number not in page
    assert f'href="{reverse("field:week")}"' in page


def test_upcoming_is_limited(field, bureau, technicien, today, monkeypatch):
    monkeypatch.setattr(planning, "UPCOMING", 2)
    numbers = [
        factories.planned(bureau, [technicien], today + timedelta(days=n)).number for n in (3, 1, 2)
    ]
    page = _page(field.get(reverse("field:planning")))
    assert numbers[1] in page and numbers[2] in page
    assert numbers[0] not in page


def test_status_is_shown_without_billing(field, planned):
    factories.force_status(planned, Status.FACTUREE)
    page = _page(field.get(reverse("field:planning")))
    assert "Terminée" in page
    # La pastille garde aussi la teinte et la coche de « Terminée » (D-087, recette R10-14).
    assert '<span class="status status--ok status--check">Terminée</span>' in page
    pages.assert_absent(page, ("Factur", "status--off", "status--due"))
    factories.force_status(planned, Status.TERMINEE)
    assert '<span class="status status--ok status--check">Terminée</span>' in _page(
        field.get(reverse("field:planning"))
    )


def test_home_of_a_field_worker_is_my_planning(field, planned):
    page = _page(field.get("/"))
    assert "Bonjour Tom" in page
    assert "Aujourd'hui" in page
    assert _when("Matin") in page
    assert f", intervention {planned.number}</span>" in page
    # Le mot de passe se change depuis le menu du compte, comme sur la maquette (s1-07).
    assert page.count("Changer mon mot de passe") == 1


def test_home_shows_my_numbers_of_the_day(field, bureau, technicien, planned, today):
    """Quatre chiffres en tête de l'accueil (maquette de l'accueil du technicien, D-087) ;
    « Chantier » à la place de « À venir » (s1-07, lot F5, D-119) : les interventions à venir
    ne sont comptées nulle part."""
    for days in (1, 2, 3):
        factories.planned(bureau, [technicien], today + timedelta(days=days))
    factories.planned(bureau, [technicien], today - timedelta(days=1))
    fieldwork.record_hours(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        day=today,
        workers=[technicien],
        duration_minutes=90,
    )
    page = _page(field.get("/"))
    pattern = r'<span class="count">([^<]+)</span> <span class="label">([^<]+)</span>'
    tiles = {label: count for count, label in re.findall(pattern, page)}
    assert tiles == {
        "Inter&shy;vention": "1",
        "Chantier": "0",
        "Heures du jour": "1 h 30",
        "Pas terminées": "1",
    }


def test_home_without_hours_today(field, planned):
    page = _page(field.get("/"))
    assert '<span class="count">0 h</span> <span class="label">Heures du jour</span>' in page


def test_nothing_planned(field):
    page = _page(field.get(reverse("field:planning")))
    assert "Rien de prévu aujourd'hui." in page
    assert "Rien de prévu pour l'instant." in page
    assert "Pas encore terminées" not in page


def test_home_switches_between_today_and_upcoming(field, bureau, technicien, planned, today):
    """« Aujourd'hui » ou « À venir », comme l'accueil de la maquette (s1-07, D-146)."""
    tomorrow = factories.planned(bureau, [technicien], today + timedelta(days=1))
    page = _page(field.get("/"))
    assert "Mes interventions du jour" in page
    assert planned.number in page and tomorrow.number not in page
    assert '<a class="switch-link i-calendar" href="/" aria-current="true">' in page
    upcoming = _page(field.get("/", {"vue": "a-venir"}))
    assert "Mes prochaines interventions" in upcoming
    assert tomorrow.number in upcoming and planned.number not in upcoming
    assert 'href="/?vue=a-venir" aria-current="true"' in upcoming
    # Les jours s'affichent dans « À venir ».
    day = planning.short_date(tomorrow.appointment_start_date).capitalize()
    assert _when("matin", day) in upcoming
    # Toute autre valeur revient à « Aujourd'hui ».
    assert "Mes interventions du jour" in _page(field.get("/", {"vue": "<b>autre</b>"}))


def test_home_starts_the_next_planned_job(field, bureau, technicien, planned, today):
    """Le bouton vert de la maquette (s1-07) sur la prochaine à démarrer du jour, et lui seul."""
    factories.planned(bureau, [technicien], today, "apres_midi")
    page = _page(field.get("/"))
    assert page.count('class="go i-play">Démarrer l\'intervention') == 1
    action = re.search(r'<form method="post" action="([^"]+)" class="job-start"', page).group(1)
    assert action == _url("start", planned)
    token = re.search(r'name="token" value="([^"]+)"', page).group(1)
    response = field.post(action, {"token": token})
    assert response.status_code == 302
    assert _status(planned) == Status.EN_COURS
    # Une intervention est en cours : plus de bouton « Démarrer » à l'accueil.
    assert "Démarrer l'intervention" not in _page(field.get("/"))


def test_home_offers_no_start_once_the_day_is_done(field, planned):
    factories.force_status(planned, Status.TERMINEE)
    page = _page(field.get("/"))
    assert "Démarrer l'intervention" not in page
    assert '<span class="status status--ok status--check">Terminée</span>' in page


def test_cards_show_the_short_subject_kind_and_street(field, bureau, technicien, today):
    description = "Remplacement du mitigeur. Le joint fuit depuis lundi."
    job = factories.planned(bureau, [technicien], today, description=description)
    for page in (_page(field.get("/")), _page(field.get(reverse("field:week")))):
        assert (
            '<span class="job-subject">Remplacement du mitigeur'
            f'<span class="visually-hidden">, intervention {job.number}</span></span>'
        ) in page
        assert '<span class="job-kind"><span>Dépannage</span></span>' in page
        building = job.location.building
        assert escape(f"{building.street_line}, {building.city}") + "</span>" in page
        assert "Le joint fuit" not in page


# Fiche --------------------------------------------------------------------------------------


def test_detail_shows_the_slot_of_the_day_in_short(field, planned):
    """Créneau court à l'écran (maquette M1), rendez-vous complet pour les lecteurs d'écran."""
    page = _page(field.get(_url("detail", planned)))
    assert '<span aria-hidden="true">Matin</span>' in page
    assert f"Rendez-vous : {planned.appointment.label()}" in page


def test_detail_offers_the_actions_while_open(field, planned):
    page = _page(field.get(_url("detail", planned)))
    assert f'action="{_url("start", planned)}"' in page
    for name in ("hours", "material", "photos", "report", "visit"):
        assert f'href="{_url(name, planned)}"' in page, name
    assert 'href="tel:0002222222"' in page
    assert "https://www.google.com/maps/dir/?api=1&amp;destination=" in page


def test_the_contact_number_is_plain_and_the_button_calls(field, planned):
    """Recette R10-17 (maquette s1-08) : le numéro se lit en blanc sous le nom ; un seul lien
    appelle, « Appeler ». Un numéro sans chiffre n'a pas de bouton."""
    contact = planned.onsite_contact
    page = _page(field.get(_url("detail", planned)))
    assert f"<p>{contact.name}<br>{contact.phone}</p>" in page
    assert page.count('href="tel:') == 1 and 'class="tel"' not in page
    Person.objects.filter(pk=contact.pk).update(phone="voir la loge")
    page = _page(field.get(_url("detail", planned)))
    assert f"<p>{contact.name}<br>voir la loge</p>" in page
    assert ">Appeler" not in page


def test_an_absent_contact_and_no_file_take_one_line_each(field, planned, bureau):
    """Relecture du Safari d'iPhone (R-99) : sans contact ni fichier, une ligne chacun, pour que
    la première rangée de tuiles tienne à l'écran ; la maquette s1-08 quand ils y sont."""
    document = factories.document(bureau, intervention=planned, team_visible=True)
    page = _page(field.get(_url("detail", planned)))
    assert "info-card--line" not in page and "media-card--line" not in page
    assert "media-tile--add" in page and "Documents / Photos (1)" in page
    document.delete()
    Intervention.objects.filter(pk=planned.pk).update(onsite_contact=None, onsite_contact_role="")
    page = _page(field.get(_url("detail", planned)))
    assert (
        '<h2 id="contact" class="info-label">Contact sur place : '
        '<span class="info-value">aucun</span></h2>'
    ) in page
    assert '<section class="media-card media-card--line"' in page
    assert "media-tile--add" not in page and 'class="media-tiles"' not in page
    photos = _url("photos", planned)
    assert f'<a class="media-add i-plus-circle" href="{photos}">Ajouter une photo</a>' in page


def test_detail_columns_keep_the_order_of_the_mockup(field, planned):
    """TAB-G5 et G1 (D-400) : le lieu, le contact, la description et les photos dans une colonne ;
    les tuiles et la grande action dans l'autre. Dans la page, l'ordre de s1-08 au téléphone."""
    page = _page(field.get(_url("detail", planned)))
    marks = [
        '<div class="sheet-columns">',
        '<div class="sheet-main">',
        'class="job-card"',
        'id="contact"',
        'id="description"',
        'id="documents"',
        '<div class="sheet-side">',
        'class="field-menu"',
        'class="field-actions"',
    ]
    places = [page.index(mark) for mark in marks]
    assert places == sorted(places)


def test_route_opens_google_maps_on_every_phone(login_client, technicien, planned):
    """Demande B5 du client, D-480 : Google Maps partout, iPhone et iPad compris."""
    for agent in (IPHONE, IPAD, ANDROID):
        page = _page(login_client(technicien).get(_url("detail", planned), HTTP_USER_AGENT=agent))
        assert "https://www.google.com/maps/dir/?api=1&amp;destination=" in page, agent
        assert "maps.apple.com" not in page, agent


def test_every_tile_of_the_sheet_has_its_icon(field, planned):
    """Chaque tuile de la fiche a son icône : une classe, ou une règle de site.css sur la fin de son
    adresse (la tuile « Rapport d'intervention » visait encore l'ancienne adresse `/fin/`)."""
    page = _page(field.get(_url("detail", planned)))
    menu = re.search(r'<nav class="field-menu".*?</nav>', page, re.S).group(0)
    css = SITE_CSS.read_text(encoding="utf-8")
    tiles = re.findall(r'<a class="([^"]*)" href="([^"]+)"', menu)
    assert len(tiles) >= 6
    for classes, href in tiles:
        end = "/" + href.split("?")[0].rstrip("/").rsplit("/", 1)[1] + "/"
        assert " i-" in f" {classes}" or f'.field-menu a[href$="{end}"]' in css, href


def test_detail_shows_what_was_entered(field, technicien, technicien_b, planned, today):
    fieldwork.record_hours(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        day=today,
        workers=[technicien, technicien_b],
        duration_minutes=90,
    )
    fieldwork.add_material(
        planned, actor=technicien_b, token=uuid.uuid4(), quantity=2, unit="pce", label="Joint"
    )
    planned.refresh_from_db()
    fieldwork.save_report(
        planned,
        actor=technicien_b,
        token=uuid.uuid4(),
        text="Joint changé.",
        base=fieldwork.fingerprint(""),
    )
    # Ouverte (T-E3) : l'état dans les tuiles, aucune carte qui les répète ; le détail sur la
    # page de chaque saisie.
    page = _page(field.get(_url("detail", planned)))
    # 1 h 30 chacun : le total des deux, comme la « Durée » du rapport.
    states = {"etat-heures": "3 h", "etat-materiel": "1 ligne", "etat-compte-rendu": "Écrit"}
    for state, text in states.items():
        assert f'id="{state}" aria-hidden="true">{text}</span>' in page
        assert f'aria-describedby="{state}"' in page
    for card in ('id="heures"', 'id="materiel"', 'id="compte-rendu"', "Joint changé."):
        assert card not in page
    hours = _page(field.get(_url("hours", planned)))
    assert "Lou Lavabo" in hours and "saisi par Tom Terrain" in hours
    assert "modifié par Lou Lavabo" in _page(field.get(_url("report", planned)))
    # Fermée : plus de tuiles, ce qui a été saisi reste sur la fiche.
    factories.force_status(planned, Status.TERMINEE)
    page = _page(field.get(_url("detail", planned)))
    assert 'class="field-menu"' not in page
    for text in ("1 h 30", "saisi par Tom Terrain", "2 pce · Joint", "Joint changé."):
        assert text in page
    assert "modifié par Lou Lavabo" in page


def test_tiles_say_when_nothing_is_entered(field, planned):
    page = _page(field.get(_url("detail", planned)))
    states = {"etat-heures": "Aucune", "etat-materiel": "Aucun", "etat-compte-rendu": "À écrire"}
    for state, text in states.items():
        assert f'id="{state}" aria-hidden="true">{text}</span>' in page


# Démarrer et heures -------------------------------------------------------------------------


def test_start_then_finish_prefills_the_hours(field, technicien, planned):
    ask_later = "Fini, ou à poursuivre : vous le direz ensuite."  # recette R60-5
    assert ask_later not in _page(field.get(_url("detail", planned)))
    response = _post(field, "start", planned)
    assert response.status_code == 302
    assert response.url == _url("detail", planned)
    assert _status(planned) == Status.EN_COURS
    started = Assignment.objects.get(intervention=planned, worker=technicien).started_at
    page = _messages(field, response)
    assert f"démarrée à {timezone.localtime(started):%H:%M}" in page
    assert f'href="{_url("hours", planned)}?terminer=1"' in page
    assert ask_later in page
    form = _page(field.get(_url("hours", planned), {"terminer": "1"}))
    assert f'value="{timezone.localtime(started):%H:%M}"' in form
    assert 'name="from_timer"' in form


def test_htmx_success_redirects_by_header(field, planned, today):
    data = {"day": today.isoformat(), "start_time": "08:00", "end_time": "09:30"}
    data["workers"] = [planned.assignments.get(worker__last_name="Terrain").worker_id]
    response = _post(field, "hours", planned, data, htmx=True)
    assert response.status_code == 200
    assert response["HX-Redirect"] == _url("detail", planned)
    assert TimeEntry.objects.get(intervention=planned).minutes == 90


def test_invalid_hours_keep_the_input(field, technicien, planned, today):
    data = {"day": today.isoformat(), "start_time": "10:00", "end_time": "09:00"}
    response = _post(field, "hours", planned, {**data, "workers": [technicien.pk]}, htmx=True)
    assert response.status_code == 200
    assert "HX-Redirect" not in response
    page = _page(response)
    assert "La fin doit suivre le début." in page
    assert 'value="10:00"' in page and 'value="09:00"' in page
    assert not TimeEntry.objects.exists()


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"start_time": "08:00"}, "début et la fin"),
        ({"duration": "1:30", "start_time": "08:00", "end_time": "09:00"}, "pas les deux"),
        ({}, "Indiquez le début et la fin, ou une durée."),
        ({"duration": "abc"}, "Durée"),
        ({"duration": "25"}, "24 heures"),
        # Exposants démesurés : refusés avant tout calcul, sans erreur 500 (revue de la PR 11).
        ({"duration": "1e999999"}, "Durée : entre 1 minute et 24 heures."),
        ({"duration": "-1e999999"}, "Durée : entre 1 minute et 24 heures."),
    ],
)
def test_hours_form_explains_mistakes(field, technicien, planned, today, data, expected):
    payload = {"day": today.isoformat(), "workers": [technicien.pk], **data}
    page = _page(_post(field, "hours", planned, payload))
    assert expected in page
    assert not TimeEntry.objects.exists()


@pytest.mark.parametrize(
    ("typed", "minutes"),
    [
        ({"duration_h": "1", "duration_min": "30"}, 90),
        ({"duration_h": "1,5", "duration_min": ""}, 90),
        ({"duration_h": "2", "duration_min": ""}, 120),
        ({"duration_h": "", "duration_min": "45"}, 45),
        ({"duration": "1:30"}, 90),  # page ouverte avant la mise à jour : un seul champ (D-071)
    ],
)
def test_duration_can_be_typed_in_several_ways(field, technicien, planned, today, typed, minutes):
    payload = {"day": today.isoformat(), "workers": [technicien.pk], **typed}
    assert _post(field, "hours", planned, payload).status_code == 302
    assert TimeEntry.objects.get().minutes == minutes


def test_hours_for_a_colleague_then_removed(field, technicien, technicien_b, planned, today):
    payload = {
        "day": today.isoformat(),
        "start_time": "08:00",
        "end_time": "10:00",
        "workers": [technicien.pk, technicien_b.pk],
    }
    _post(field, "hours", planned, payload)
    assert TimeEntry.objects.filter(intervention=planned).count() == 2
    page = _page(field.get(_url("hours", planned)))
    colleague = TimeEntry.objects.get(worker=technicien_b)
    remove = _url("hours_remove", planned, colleague.pk)
    assert f'action="{remove}"' in page
    response = field.post(remove)
    assert response.status_code == 302
    colleague.refresh_from_db()
    assert colleague.is_removed
    assert "Heures retirées." in _messages(field, response)


def _ticked(page: str) -> set[int]:
    return {int(pk) for pk in re.findall(r'name="workers" value="(\d+)"[^>]*checked', page)}


def test_the_colleagues_of_the_last_entry_stay_ticked(field, technicien, technicien_b, planned):
    """Recette R14-3 (D-763) : le matin à deux, puis l'après-midi (deux saisies à cause de la
    pause de midi) : le collègue du matin est encore coché, et le message dit pour qui."""
    day = timezone.localdate().isoformat()
    both = [technicien.pk, technicien_b.pk]
    assert _ticked(_page(field.get(_url("hours", planned)))) == {technicien.pk}
    morning = {"day": day, "start_time": "07:40", "end_time": "12:00", "workers": both}
    response = _post(field, "hours", planned, morning)
    colleague = technicien_b.display_name
    assert f"Heures enregistrées : 4 h 20 pour vous et {colleague}." in _messages(field, response)
    assert _ticked(_page(field.get(_url("hours", planned)))) == set(both)
    afternoon = {"day": day, "start_time": "13:00", "end_time": "16:00", "workers": both[:1]}
    response = _post(field, "hours", planned, afternoon)
    assert "Heures enregistrées : 3 h pour vous seulement." in _messages(field, response)
    assert _ticked(_page(field.get(_url("hours", planned)))) == {technicien.pk}
    evening = {"day": day, "start_time": "16:00", "end_time": "16:30", "workers": both[1:]}
    response = _post(field, "hours", planned, evening)
    assert f"Heures enregistrées : 30 min pour {colleague}." in _messages(field, response)
    assert _ticked(_page(field.get(_url("hours", planned)))) == {technicien_b.pk}
    # Les saisies d'hier ne comptent pas : le lendemain, « (vous) » seul, comme d'habitude.
    yesterday = timezone.now() - timedelta(days=1)
    TimeEntry.objects.filter(intervention=planned).update(created_at=yesterday)
    assert _ticked(_page(field.get(_url("hours", planned)))) == {technicien.pk}


# Matériel -----------------------------------------------------------------------------------


def test_material_with_suggestions(field, bureau, technicien, technicien_b, planned, today):
    other = factories.planned(bureau, [technicien], today)
    for intervention in (other, planned):
        fieldwork.add_material(
            intervention,
            actor=technicien_b if intervention == planned else technicien,
            token=uuid.uuid4(),
            quantity=1,
            unit="pce",
            label="Siphon PVC 40",
        )
    page = _page(field.get(_url("material", planned)))
    assert '<option value="Siphon PVC 40">' in page
    assert 'inputmode="decimal"' in page
    response = _post(field, "material", planned, {"quantity": "1,5", "unit": "m", "label": "Tube"})
    assert response.status_code == 302
    line = MaterialLine.objects.get(label="Tube")
    assert (str(line.quantity), line.unit, line.added_by) == ("1.50", "m", technicien)


@pytest.mark.parametrize(("quantity", "expected"), [("0", "plus grande que 0"), ("abc", "nombre")])
def test_material_mistakes_keep_the_input(field, planned, quantity, expected):
    response = _post(
        field, "material", planned, {"quantity": quantity, "unit": "pce", "label": "Té"}
    )
    page = _page(response)
    assert expected in page
    assert 'value="Té"' in page
    assert not MaterialLine.objects.exists()


def test_own_material_is_removed(field, technicien, planned):
    _post(field, "material", planned, {"quantity": "2", "unit": "pce", "label": "Joint"})
    line = MaterialLine.objects.get()
    response = field.post(_url("material_remove", planned, line.pk))
    assert response.status_code == 302
    line.refresh_from_db()
    assert line.is_removed


# Photos -------------------------------------------------------------------------------------


def _jpeg(name="photo.jpg", size=(64, 48)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, format="JPEG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


def test_photo_inputs_for_the_camera_and_the_gallery(field, planned):
    page = _page(field.get(_url("photos", planned)))
    assert re.search(r'<input[^>]*name="camera"[^>]*capture="environment"', page)
    assert re.search(r'<input[^>]*name="gallery"[^>]*multiple', page)
    assert 'accept="image/jpeg,' in page
    assert 'enctype="multipart/form-data"' in page


def test_photos_from_the_camera_and_the_gallery(field, technicien, planned):
    data = {"camera": _jpeg("camera.jpg"), "gallery": [_jpeg("a.jpg"), _jpeg("b.jpg")]}
    response = _post(field, "photos", planned, data)
    assert response.status_code == 302
    added = Attachment.objects.filter(intervention=planned, kind="photo")
    assert sorted(a.original_name for a in added) == ["a.jpg", "b.jpg", "camera.jpg"]
    assert "3 photos ajoutées." in _messages(field, response)


def test_heic_photo_is_refused_with_advice(field, planned):
    data = {"gallery": [SimpleUploadedFile("IMG_0005.HEIC", HEIC), _jpeg()]}
    page = _page(_post(field, "photos", planned, data))
    assert "IMG_0005.heic" in page and "HEIC" in page
    assert not Attachment.objects.exists()


def test_at_most_ten_photos_at_once(field, planned):
    data = {"gallery": [_jpeg(f"{n}.jpg") for n in range(11)]}
    assert "10 photos au plus" in _page(_post(field, "photos", planned, data))
    assert "Choisissez au moins une photo." in _page(_post(field, "photos", planned, {}))
    assert not Attachment.objects.exists()


def _forbid_decoding(monkeypatch):
    """Tout décodage d'image échoue : rien ne doit être décodé (revue de sécurité de L6, M1)."""

    def load(image):
        raise AssertionError("une photo a été décodée")

    monkeypatch.setattr(ImageFile.ImageFile, "load", load)


@pytest.mark.parametrize(
    ("status", "said"),
    [
        (Status.A_POURSUIVRE, "vous ne pouvez plus la modifier"),
        (Status.FACTUREE, "Cette intervention est close : dites-le au bureau."),  # D-809
    ],
)
def test_no_photo_is_decoded_for_a_closed_intervention(field, planned, monkeypatch, status, said):
    factories.force_status(planned, status)
    _forbid_decoding(monkeypatch)
    response = _post(field, "photos", planned, {"camera": _jpeg()})
    assert response.status_code == 302
    assert said in _messages(field, response)
    assert not Attachment.objects.exists()


def test_no_photo_is_decoded_without_a_token(field, planned, monkeypatch):
    _forbid_decoding(monkeypatch)
    response = field.post(_url("photos", planned), {"camera": _jpeg()})
    assert response.status_code == 200
    assert not Attachment.objects.exists()


def test_no_photo_is_decoded_for_a_form_already_received(field, planned, monkeypatch):
    token = _token()
    first = field.post(_url("photos", planned), {"token": token, "camera": _jpeg()})
    assert first.status_code == 302
    _forbid_decoding(monkeypatch)
    again = field.post(_url("photos", planned), {"token": token, "camera": _jpeg()})
    assert again.status_code == 302
    assert "Déjà enregistré" in _messages(field, again)
    assert Attachment.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_photos_are_decoded_without_locking_the_intervention(field, planned, monkeypatch):
    """Pendant le décodage, l'intervention n'est pas verrouillée : un collègue peut y écrire
    (revue de sécurité de L6, M1, D-065). Rien n'est enregistré avant la fin du décodage."""
    reduce = photos.reduce
    seen = []

    def probe():
        try:
            with transaction.atomic():
                Intervention.objects.select_for_update(nowait=True).get(pk=planned.pk)
            seen.append(("libre", Attachment.objects.count()))
        except DatabaseError:
            seen.append(("verrouillée", None))
        finally:
            connection.close()

    def reduce_while_probing(uploaded):
        other = threading.Thread(target=probe)  # autre connexion à la base, comme un collègue
        other.start()
        other.join()
        return reduce(uploaded)

    monkeypatch.setattr(photos, "reduce", reduce_while_probing)
    response = _post(field, "photos", planned, {"gallery": [_jpeg("a.jpg"), _jpeg("b.jpg")]})
    assert response.status_code == 302
    assert seen == [("libre", 0), ("libre", 0)]
    assert Attachment.objects.count() == 2


def test_a_busy_server_is_explained_once_for_the_whole_sending(
    field, planned, monkeypatch, tmp_path
):
    """Un seul décodage à la fois dans le conteneur (revue de la PR 14, D-065) : si le tour ne
    vient pas, l'envoi est refusé avec un message sous le champ, après une seule attente pour
    toutes ses photos, et rien n'est enregistré."""
    lock = tmp_path / "decodage.lock"
    monkeypatch.setattr(decoding, "DECODING_LOCK", lock)
    monkeypatch.setattr(decoding, "DECODING_WAIT", 0.1)
    reduce, tried = photos.reduce, []

    def counted(uploaded):
        tried.append(uploaded.name)
        return reduce(uploaded)

    monkeypatch.setattr(photos, "reduce", counted)
    with open(lock, "a", encoding="utf-8") as other:
        fcntl.flock(other, fcntl.LOCK_EX)  # un autre processus de l'application décode
        data = {"gallery": [_jpeg("a.jpg"), _jpeg("b.jpg"), _jpeg("c.jpg")]}
        response = _post(field, "photos", planned, data)
    assert response.status_code == 200
    assert tried == ["a.jpg"]
    (error,) = response.context["form"].errors["gallery"]
    assert "« a.jpg » n'a pas pu être traitée" in error
    assert "Réessayez dans une minute." in _page(response)
    assert not Attachment.objects.exists()


def test_a_damaged_photo_is_explained_under_its_field(field, planned):
    """Illisible au décodage, qui vient après le jeton : l'erreur reste sous le champ."""
    buffer = io.BytesIO()
    Image.effect_noise((400, 300), 64).convert("RGB").save(buffer, format="JPEG")
    data = buffer.getvalue()  # coupé au milieu : en-têtes lisibles, pas les points
    damaged = SimpleUploadedFile("abime.jpg", data[: len(data) // 2])
    response = _post(field, "photos", planned, {"gallery": [_jpeg("a.jpg"), damaged]})
    assert response.status_code == 200
    errors = response.context["form"].errors
    assert list(errors) == ["gallery"]
    assert "« abime.jpg » est abîmée ou incomplète" in errors["gallery"][0]
    assert "« abime.jpg » est abîmée ou incomplète" in _page(response)
    assert not Attachment.objects.exists()


def test_own_photo_is_removed(field, technicien, planned, django_capture_on_commit_callbacks):
    _post(field, "photos", planned, {"camera": _jpeg()})
    photo = Attachment.objects.get()
    page = _page(field.get(_url("photos", planned)))
    assert f'action="{_url("photo_remove", planned, photo.pk)}"' in page
    assert reverse("attachments:photo_open", args=[photo.pk]) in page
    # Une grille de vignettes (R10-11, D-819) : ni nom de fichier, ni taille.
    assert photo.original_name not in page and "Kio" not in page
    assert "Photo 1 sur 1, ajoutée par" in page
    with django_capture_on_commit_callbacks(execute=True):
        response = field.post(_url("photo_remove", planned, photo.pk))
    assert response.status_code == 302
    photo.refresh_from_db()
    assert photo.is_removed


def test_a_photo_hidden_by_the_office_is_gone_from_the_field(field, bureau, planned):
    """Le bureau masque une photo du terrain (D-020) : ni montrée, ni comptée, ni retirable par
    son auteur (FR-027 ; revue de la PR 11)."""
    _post(field, "photos", planned, {"camera": _jpeg("cachee.jpg")})
    photo = Attachment.objects.get()
    attachments.set_visibility(photo, False, actor=bureau)
    shown = reverse("attachments:photo_open", args=[photo.pk])
    page = _page(field.get(_url("photos", planned)))
    assert shown not in page and "Aucune photo." in page
    end = _page(field.get(_url("visit", planned)))
    assert "Photos (0)" in end and "cachee.jpg" not in end
    response = field.post(_url("photo_remove", planned, photo.pk))
    assert response.status_code == 404
    photo.refresh_from_db()
    assert not photo.is_removed


# Compte rendu -------------------------------------------------------------------------------


def test_report_is_saved(field, technicien, planned):
    page = _page(field.get(_url("report", planned)))
    base = re.search(r'name="base" value="([0-9a-f]{64})"', page).group(1)
    response = _post(field, "report", planned, {"text": "Fuite réparée.", "base": base})
    assert response.status_code == 302
    planned.refresh_from_db()
    assert planned.report == "Fuite réparée."


def test_a_report_already_kept_by_a_phrase_says_it_is_saved(field, planned):
    """Une phrase type enregistre déjà le texte : l'envoi suivant, sans changement, dit
    « Compte rendu enregistré. », jamais « Aucune modification. » (constat R10-3)."""
    page = _page(field.get(_url("report", planned)))
    base = re.search(r'name="base" value="([0-9a-f]{64})"', page).group(1)
    _post(field, "report", planned, {"text": "Fuite réparée.", "base": base})
    base = fieldwork.fingerprint("Fuite réparée.")
    response = _post(field, "report", planned, {"text": "Fuite réparée.", "base": base})
    shown = _messages(field, response)
    assert "Compte rendu enregistré." in shown
    assert "Aucune modification." not in shown


def test_simultaneous_report_keeps_my_text(field, technicien_b, planned):
    page = _page(field.get(_url("report", planned)))
    base = re.search(r'name="base" value="([0-9a-f]{64})"', page).group(1)
    planned.refresh_from_db()
    fieldwork.save_report(
        planned, actor=technicien_b, token=uuid.uuid4(), text="Version de Lou.", base=base
    )
    response = _post(field, "report", planned, {"text": "Ma version.", "base": base})
    assert response.status_code == 200
    page = _page(response)
    assert "rien n&#x27;est enregistré" in page
    assert "Version de Lou." in page and "Lou Lavabo" in page
    assert "Ma version.</textarea>" in page
    planned.refresh_from_db()
    assert planned.report == "Version de Lou."
    # La nouvelle empreinte est proposée : un second envoi enregistre le texte repris.
    new_base = re.search(r'name="base" value="([0-9a-f]{64})"', page).group(1)
    assert new_base == fieldwork.fingerprint("Version de Lou.")


# Fin de l'intervention ----------------------------------------------------------------------


def test_end_page_warns_then_finishes(field, planned):
    page = _page(field.get(_url("visit", planned)))
    assert "Aucune heure n&#x27;est saisie." in page
    assert "Le compte rendu est vide." in page
    response = _end(field, planned, {"outcome": "terminee"})
    assert response.status_code == 302
    assert _status(planned) == Status.TERMINEE
    detail = _messages(field, response)
    assert f"Rapport envoyé au bureau. {escape("L'intervention est terminée.")}" in detail
    assert _url("hours", planned) not in detail
    assert _url("start", planned) not in detail
    # Une seule bonne nouvelle, sans avertissement dessous (recette R10-14) ; la carte
    # « Un oubli ? » dit ce qui s'ajoute encore (recette R60-1, D-809).
    assert "notice" not in detail and "ce qui doit changer" not in detail
    assert "Un oubli ?" in detail


def test_end_page_fills_the_hours_of_a_colleague_who_started(
    field, technicien, technicien_b, planned, today
):
    """« Terminée » efface les démarrages de tous (D-035 ; revue de la PR 11). Depuis la recette
    R10-5, le travail encore en marche donne ses heures au rapport, pour qui n'en a pas encore :
    le collègue qui a démarré est nommé à la place du rappel ; rien n'est empêché."""
    fieldwork.start(planned, actor=technicien_b, token=uuid.uuid4())
    fieldwork.record_hours(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        day=today,
        workers=[technicien],
        duration_minutes=60,
    )
    started = Assignment.objects.get(intervention=planned, worker=technicien_b).started_at
    page = _page(field.get(_url("visit", planned)))
    assert (
        f"Démarré à {timezone.localtime(started):%H:%M} : ces heures partent avec le rapport, "
        "pour Lou Lavabo"
    ) in page
    assert "sans saisir ses heures" not in page
    assert "Vous avez démarré" not in page
    assert _end(field, planned, {"outcome": "terminee"}).status_code == 302


def test_end_page_lists_the_material_lines(field, technicien, planned):
    """Matériel utilisé ligne par ligne, comme la maquette s1-09 (D-148) ; rien noté : une rangée
    « Aucun matériel noté » qui mène à la saisie (T-E6).

    Remplace le comptage « 0 ligne / 1 ligne / 2 lignes » de la QA de L3 (ISSUE-002) : le
    rapport montre les lignes elles-mêmes (« Joint × 1 »), chacune menant au matériel, d'où
    l'on revient au rapport.
    """
    page = _page(field.get(_url("visit", planned)))
    material = _url("material", planned)
    assert f'<a class="row-link" href="{material}?retour=fin">Aucun matériel noté<span' in page
    for label in ("Joint", "Siphon"):
        fieldwork.add_material(
            planned, actor=technicien, token=uuid.uuid4(), quantity=1, unit="pce", label=label
        )
    page = _page(field.get(_url("visit", planned)))
    assert "Aucun matériel noté" not in page
    for label in ("Joint", "Siphon"):
        link = f'<a class="row-link" href="{material}?retour=fin">{label} × 1<span'
        assert link in page


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({}, "Choisissez le motif."),
        ({"kind": "autre", "reason": ""}, "Précisez le motif."),
    ],
)
def test_to_continue_needs_a_reason(field, planned, data, expected):
    page = _page(_end(field, planned, {"outcome": "a_poursuivre", **data}))
    assert expected in page
    assert _status(planned) == Status.PLANIFIEE


def test_to_continue_with_a_reason(field, planned):
    data = {
        "outcome": "a_poursuivre",
        "kind": "acces_impossible",
        "access": "acces_refuse",
        "reason": "Porte fermée",
    }
    response = _end(field, planned, data)
    assert _status(planned) == Status.A_POURSUIVRE
    detail = _messages(field, response)
    # En tête de la fiche, avec la date du passage (recette R12-1, D-759).
    found = r"À poursuivre depuis le \d\d\.\d\d : accès impossible \(accès refusé\), Porte fermée\."
    assert re.search(found, detail)


WRITES = ["start", "hours", "report", "visit"]


@pytest.mark.parametrize("name", WRITES)
def test_nothing_is_editable_after_the_end(field, technicien, planned, today, name):
    """Le matériel et les photos oubliés font exception (recette R60-1, D-809) : leurs essais sont
    dans ``test_forgotten.py``."""
    _post(field, "material", planned, {"quantity": "1", "unit": "pce", "label": "Joint"})
    _end(field, planned, {"outcome": "terminee"})
    before = (TimeEntry.objects.count(), MaterialLine.objects.count())
    if name != "start":
        response = field.get(_url(name, planned))
        assert response.status_code == 302
        assert response.url == _url("detail", planned)
    data = {
        "day": today.isoformat(),
        "duration": "1",
        "workers": [technicien.pk],
        "quantity": "1",
        "unit": "pce",
        "label": "Té",
        "text": "Encore",
        "base": fieldwork.fingerprint(""),
        "outcome": "a_poursuivre",
        "kind": "autre",
        "reason": "Texte",
        "proof": "absent",
        "shown": "0" * 64,
        "camera": _jpeg(),
    }
    response = _post(field, name, planned, data)
    assert response.status_code == 302
    assert "dites au bureau ce qui doit changer." in _messages(field, response)
    assert (TimeEntry.objects.count(), MaterialLine.objects.count()) == before
    assert not Attachment.objects.exists()
    assert _status(planned) == Status.TERMINEE
    line = MaterialLine.objects.get()
    field.post(_url("material_remove", planned, line.pk))
    line.refresh_from_db()
    assert not line.is_removed


# Formulaire renvoyé (D-040, D-566) ----------------------------------------------------------

# Chaque saisie, et la tuile de la fiche qui en montre le détail (T-E3) ; les photos y sont en
# vignettes.
RESENT = [
    ("hours", "Saisir des heures"),
    ("material", "Matériel"),
    ("report", "Compte rendu"),
    ("photos", ""),
]
# La première saisie, comme une page la montre : « vérifiez » n'est vrai que là.
SHOWN = {
    "hours": r"Tom Terrain · [^<]*\b1\sh\b",
    "material": r"2 pce · Joint|Joint × 2",
    "report": r"Joint changé\.<",
    "photos": r'alt="Photo photo\.jpg"',
}
ARRIVED = "Déjà enregistré : votre premier envoi était bien arrivé."


def _resend(client, name, intervention, worker, today):
    """Le même formulaire, à renvoyer autant de fois qu'on veut, avec des changements ou non."""
    token = _token()

    def send(**changes):
        data = {
            "token": token,
            "day": today.isoformat(),
            "duration": "1",
            "workers": [worker.pk],
            "quantity": "2",
            "unit": "pce",
            "label": "" if name == "photos" else "Joint",
            "text": "Joint changé.",
            "base": fieldwork.fingerprint(""),
            "camera": _jpeg(),
        }
        response = client.post(_url(name, intervention), data | changes)
        assert response.status_code == 302
        return response

    return send


def _recorded(intervention) -> dict:
    intervention.refresh_from_db()
    return {
        "hours": [entry.minutes for entry in TimeEntry.objects.all()],
        "material": [str(line) for line in MaterialLine.objects.all()],
        "report": intervention.report,
        "photos": Attachment.objects.count(),
    }


@pytest.mark.parametrize(("name", "tile"), RESENT)
def test_a_resent_form_says_where_to_check(field, technicien, planned, today, name, tile):
    """Une saisie changée entre les deux envois n'est ni comparée ni enregistrée : le message le
    dit et mène à ce qui l'est. La fiche n'en montre que l'état ; le rapport montre tout."""
    send = _resend(field, name, planned, technicien, today)
    assert send().url == _url("detail", planned)
    before = _recorded(planned)
    assert before[name]
    changes = {"duration": "2", "quantity": "9", "text": "Joint changé, siphon à revoir."}

    page = _messages(field, send(**changes))
    where = f"ouvrez « {tile} », vérifiez" if tile else "vérifiez ici"
    assert (
        f"{ARRIVED} Si vous avez changé quelque chose depuis, {where} et ajoutez ce qui manque."
    ) in page
    if tile:
        assert re.search(rf'<a class="button secondary"[^>]*>{tile}<', page)
        page = _page(field.get(_url(name, planned)))
    assert re.search(SHOWN[name], page)

    again = send(retour="fin", **changes)
    assert again.url == _url("visit", planned)
    page = _messages(field, again)
    assert ALREADY in page
    assert re.search(SHOWN[name], page)
    assert _recorded(planned) == before


@pytest.mark.parametrize("name", [name for name, _ in RESENT])
def test_a_form_resent_after_the_end_leads_to_the_office(field, technicien, planned, today, name):
    """L'intervention s'est terminée entre les deux envois : l'intervenant n'y ajoute plus rien,
    la fiche fermée montre tout ce qui a été noté."""
    send = _resend(field, name, planned, technicien, today)
    send()
    factories.force_status(planned, Status.TERMINEE)
    page = _messages(field, send())
    assert (
        f"{ARRIVED} Si vous avez changé quelque chose depuis, "
        "vérifiez ici et dites au bureau ce qui manque."
    ) in page
    assert re.search(SHOWN[name], page)


def test_a_start_sent_again_only_says_it_arrived(field, planned):
    """« Démarrer » n'a rien à saisir : rien n'a pu changer entre les deux envois."""
    data = {"token": _token()}
    field.get(field.post(_url("start", planned), data).url)
    page = _messages(field, field.post(_url("start", planned), data))
    assert ARRIVED in page
    assert "Si vous avez changé" not in page


# Envoi par HTMX et réseau faible (D-040) ----------------------------------------------------


REFUSED = [
    ("hours", {"start_time": "10:00", "end_time": "09:00"}),
    ("material", {"quantity": "0", "unit": "pce", "label": "Joint"}),
    ("photos", {}),
    ("report", {"text": "Ma version.", "base": "0" * 64}),
    ("visit", {"outcome": "a_poursuivre"}),
]


@pytest.mark.parametrize(("name", "data"), REFUSED)
def test_a_refused_send_keeps_the_address(field, planned, name, data):
    """HTMX 2.0.10 ignore hx-push-url="false" sur un formulaire « boosté » : sans l'en-tête,
    un envoi refusé ajoute l'adresse du formulaire à l'historique et perd « ?terminer=1 »
    (QA de L3)."""
    response = _post(field, name, planned, data, htmx=True)
    assert response.status_code == 200
    assert "HX-Redirect" not in response
    assert response["HX-Push-Url"] == "false"
    assert "HX-Push-Url" not in _post(field, name, planned, data)


@pytest.mark.parametrize("name", WRITES[1:])
def test_field_forms_are_sent_by_htmx_with_a_message_on_failure(field, planned, name):
    page = _page(field.get(_url(name, planned)))
    assert 'hx-boost="true"' in page
    assert "data-send-error" in page
    assert 'name="token"' in page
    assert "core/field.js" in page


def test_field_script_is_served_and_needs_no_eval():
    from django.contrib.staticfiles import finders

    script = open(finders.find("core/field.js"), encoding="utf-8").read()  # noqa: SIM115
    assert "htmx:sendError" in script and "htmx:timeout" in script
    assert "eval(" not in script and "innerHTML" not in script


# Écran d'accueil du téléphone (FR-050, D-041) -----------------------------------------------


def test_pages_point_to_the_manifest_and_the_touch_icon(client, field):
    for page in (_page(client.get(reverse("accounts:login"))), _page(field.get("/"))):
        assert re.search(
            r'<link rel="manifest" href="/static/core/manifest[^"]*\.webmanifest">', page
        )
        assert re.search(r'<link rel="apple-touch-icon" href="/static/core/icons/apple-touch', page)
        assert '<meta name="apple-mobile-web-app-title" content="Fildeau">' in page


def test_manifest_and_icons_are_complete(client):
    import json

    from django.contrib.staticfiles import finders

    with open(finders.find("core/manifest.webmanifest"), encoding="utf-8") as source:
        manifest = json.load(source)
    assert manifest["name"] == "Fildeau" and manifest["lang"] == "fr"
    assert manifest["display"] == "standalone" and manifest["start_url"] == "/"
    sizes = {"icons/icon-192.png": (192, 192), "icons/icon-512.png": (512, 512)}
    assert {icon["src"] for icon in manifest["icons"]} == set(sizes)
    # Un lancement sans changement de couleur (D-728) : le fond de la page au téléphone, celui des
    # icônes, l'écran de lancement et la barre du navigateur.
    colour = manifest["background_color"]
    assert manifest["theme_color"] == colour
    assert f'<meta name="theme-color" content="{colour}">' in _page(
        client.get(reverse("accounts:login"))
    )
    phone = Path(finders.find("core/site.css")).read_text(encoding="utf-8")
    phone = phone.split("@media (max-width: 63.99rem) {\n  :root {", 1)[1].split("}", 1)[0]
    assert f"--bg: {colour};" in phone
    for name, size in {**sizes, "icons/apple-touch-icon.png": (180, 180)}.items():
        with Image.open(finders.find(f"core/{name}")) as icon:
            assert icon.format == "PNG" and icon.size == size
            assert icon.mode == "RGB"  # opaque : iOS remplirait la transparence de noir
            assert "#{:02x}{:02x}{:02x}".format(*icon.getpixel((0, 0))) == colour


def test_the_round_icon_of_android_keeps_the_whole_drop():
    """Icône « maskable » : un téléphone Android peut n'en garder que le cercle du milieu (80 % du
    côté). La goutte y tient ; dehors, il ne reste que son halo, presque noir (D-728)."""
    from django.contrib.staticfiles import finders

    with Image.open(finders.find("core/icons/icon-512.png")) as icon:
        outside = Image.new("L", icon.size, 255)
        ImageDraw.Draw(outside).ellipse((51, 51, 460, 460), fill=0)
        light = icon.convert("L")
        assert ImageChops.multiply(light, outside).getextrema()[1] < 32
        assert light.getpixel((256, 250)) > 90  # la goutte, au milieu


@pytest.mark.parametrize("name", ["hours", "material", "photos", "report"])
def test_an_entry_page_says_which_job_under_its_title(field, planned, name):
    """T-A2 : sur chaque saisie, l'objet de l'intervention et sa rue sous le titre, pour ne
    jamais saisir sur la mauvaise après une interruption ; jamais son état chez le technicien."""
    html = field.get(_url(name, planned)).content.decode()
    start = html.index('<p class="head-context">')
    line = html[start : html.index("</p>", start)]
    assert html.index("</h1>") < start < html.index("</div>", start)
    assert escape(planned.subject or planned.kind_label) in line
    assert escape(planned.location.building.street_line) in line
    assert planned.get_status_display() not in line


# Écrans légers (SC-008, D-042) --------------------------------------------------------------


@pytest.mark.parametrize("name", ["detail", *WRITES[1:]])
def test_each_screen_reads_few_queries(
    field, technicien, planned, today, name, django_assert_max_num_queries
):
    fieldwork.record_hours(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        day=today,
        workers=[technicien],
        duration_minutes=60,
    )
    fieldwork.add_material(
        planned, actor=technicien, token=uuid.uuid4(), quantity=1, unit="pce", label="Joint"
    )
    budget = MAX_QUERIES + (DOCUMENTS_ON_DETAIL if name == "detail" else 0)
    budget += TEAM_QUERIES if name in {"detail", "visit"} else 0
    with django_assert_max_num_queries(budget):
        assert field.get(_url(name, planned)).status_code == 200


def test_planning_reads_few_queries(
    field, bureau, technicien, today, django_assert_max_num_queries
):
    for offset in range(-2, 6):
        factories.planned(bureau, [technicien], today + timedelta(days=offset))
    with django_assert_max_num_queries(MAX_QUERIES + MEETING_QUERIES + TEAM_QUERIES):
        assert field.get(reverse("field:planning")).status_code == 200


def _queries(client, url) -> int:
    with CaptureQueriesContext(connection) as queries:
        assert client.get(url).status_code == 200
    return len(queries)


@pytest.mark.parametrize("name", ["home", "field:planning", "field:week"])
def test_screens_with_worksites_read_a_fixed_number_of_queries(
    field, bureau, technicien, today, name
):
    """Avec des étapes de chantier (lot F5, T028) : un nombre fixe, quel que soit leur nombre,
    jours fériés et fermetures de l'app des employés compris."""
    from apps.staff.holidays import closed_days

    def busy(n):
        site = worksites.worksite(bureau, name=f"Immeuble {n}", team=[technicien])
        worksites.step(site, bureau, start=today, end=today + timedelta(days=n), team=[technicien])
        worksites.step(
            site, bureau, label="Retard", start=today - timedelta(days=8), team=[technicien]
        )
        factories.planned(bureau, [technicien], today + timedelta(days=n))

    url = reverse(name)
    with closures.use(closed_days):
        busy(0)
        _queries(field, url)  # couleurs et fiches créées une fois
        one = _queries(field, url)
        for n in range(1, 5):
            busy(n)
        assert _queries(field, url) == one
    extra = HOME_HOURS_QUERIES + HOME_MEETING_QUERIES if name == "home" else MEETING_QUERIES
    assert one <= MAX_QUERIES_WITH_SITES + extra
