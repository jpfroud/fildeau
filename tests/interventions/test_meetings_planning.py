"""Rendez-vous simples (spécification 025) au planning, aux accueils, aux échéances et aux
notifications : barres exactes, lignes de la semaine, jour, mois, disponibilité, urgences,
« Planifier », accueils du terrain et du bureau, offres à rendre. Données fictives.

FR-003a, FR-006 à FR-010, FR-012, FR-016, R3 à R8, R12, R13.
"""

from datetime import UTC, date, datetime, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import WorkingDay
from apps.interventions import absences, agenda, meetings, planning
from apps.interventions.models import Meeting
from apps.notifications import services as alerts
from apps.notifications import urgent
from apps.notifications.models import Kind, Notification
from apps.staff.models import LeaveRequest, LeaveStatus
from apps.worksites import provider
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 21)
TUESDAY = date(2026, 12, 22)
WEDNESDAY = date(2026, 12, 23)


@pytest.fixture(autouse=True)
def frozen(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 22, 7, 0, tzinfo=UTC))
    monkeypatch.setattr(planning, "today", lambda: TUESDAY)


def note(actor, people, day=WEDNESDAY, slot="heure", start=time(10), end=time(11, 30), **extra):
    values = {
        "title": "Séance de chantier",
        "kind": "seance",
        "start_date": day,
        "end_date": None,
        "slot": slot,
        "start_time": start if slot == "heure" else None,
        "end_time": end if slot == "heure" else None,
        "place": "Chemin Fictif 4",
        "note": "",
    }
    values.update(extra)
    return meetings.create_meeting(actor=actor, people=people, **values).meeting


def offer(actor, day, title="Offre fictive"):
    return meetings.create_meeting(
        actor=actor,
        people=[],
        title=title,
        kind="offre",
        start_date=day,
        end_date=None,
        slot="",
        start_time=None,
        end_time=None,
        place="",
        note="",
    ).meeting


def row_of(week, person):
    return next(row for row in week.rows if row.worker.pk == person.pk)


# Semaine du bureau ------------------------------------------------------------------------------


def test_a_bar_covers_exactly_its_half_days(bureau, technicien):
    note(bureau, [technicien])  # mercredi 10:00–11:30 : le matin seul
    note(bureau, [technicien], day=MONDAY, slot="apres_midi", title="Passage au dépôt")
    note(bureau, [technicien], day=TUESDAY, slot="journee", title="Formation fictive")

    bars = {bar.meeting.title: bar for bar in row_of(planning.office_week(MONDAY), technicien).bars}
    assert (bars["Séance de chantier"].start, bars["Séance de chantier"].length) == (5, 1)
    assert (bars["Passage au dépôt"].start, bars["Passage au dépôt"].length) == (2, 1)
    assert (bars["Formation fictive"].start, bars["Formation fictive"].length) == (3, 2)
    # Décision 28 : la séance du mercredi matin s'allonge pour son libellé (la place à côté est
    # libre) ; sa vraie durée reste d'une demi-journée, la rallonge est pâle. Les deux autres
    # touchent la barre suivante : leur vraie longueur.
    assert bars["Séance de chantier"].span > 1 and bars["Séance de chantier"].fill == 1
    assert bars["Passage au dépôt"].fill == bars["Formation fictive"].fill == 0
    assert bars["Séance de chantier"].label == "Séance – Séance de chantier"
    assert bars["Séance de chantier"].meeting_time == ("10:00", "–11:30")


def test_a_lengthened_intervention_bar_keeps_its_real_length_in_full(bureau, technicien):
    """Décision 28 : deux heures le lundi matin ne prennent pas l'air d'une demi-journée de plus ;
    la rallonge du libellé est marquée (``fill``), la page n'y dessine que le texte (D-633)."""
    factories.planned(bureau, [technicien], MONDAY, "heure", start_time=time(8), end_time=time(10))
    bar = row_of(planning.office_week(MONDAY), technicien).bars[0]
    assert (bar.start, bar.length, bar.fill) == (1, 1, 1)
    assert bar.span > bar.length


def test_a_person_without_a_planning_row_gets_one_the_weeks_of_a_meeting(bureau, direction):
    note(bureau, [direction])
    week = planning.office_week(MONDAY)
    assert row_of(week, direction).bars[0].meeting.title == "Séance de chantier"
    # Son rôle, jamais « n'intervient plus sur le terrain », qu'elle n'a peut-être jamais fait.
    assert row_of(week, direction).note == "Direction"
    later = planning.office_week(date(2026, 12, 28))
    assert all(row.worker.pk != direction.pk for row in later.rows)


def test_an_office_row_shows_an_accepted_leave(bureau, direction):
    """Relecture de f4 n° 7 : le congé accepté de la Direction n'a pas d'absence au planning ; sa
    ligne, ouverte par un rendez-vous, le montre quand même, comme celui d'un intervenant."""
    note(bureau, [direction])
    LeaveRequest.objects.create(
        employee=direction,
        kind="vacances",
        start_date=WEDNESDAY + timedelta(days=1),
        end_date=WEDNESDAY + timedelta(days=1),
        period="journee",
        status=LeaveStatus.ACCEPTED,
        created_by=direction,
        decided_by=direction,
        decided_at=timezone.now(),
    )
    bars = row_of(planning.office_week(MONDAY), direction).bars
    assert [bar.away.label for bar in bars if bar.away] == ["Congé"]


def test_the_phone_week_shows_a_meeting_once_with_all_its_people(bureau, technicien, direction):
    note(bureau, [technicien, direction])
    days = {day.day: day for day in planning.office_week(MONDAY).by_day}
    [held] = days[WEDNESDAY].visits
    assert held.meeting.title == "Séance de chantier"
    assert {marker.worker.pk for marker in held.people} == {technicien.pk, direction.pk}
    assert days[WEDNESDAY].summary == "1 rendez-vous"


def test_the_week_page_draws_the_meeting(login_client, bureau, technicien):
    meeting = note(bureau, [technicien])
    page = login_client(bureau).get(reverse("planning:week") + "?semaine=2026-12-21")
    html = page.content.decode()
    assert "meeting-bar" in html
    assert reverse("planning:meeting", args=[meeting.pk]) in html
    assert "Nouveau rendez-vous" in html


# Jour, mois et disponibilité --------------------------------------------------------------------


def test_the_day_view_lists_offers_first_and_meetings_at_their_hour(bureau, technicien):
    note(bureau, [technicien])
    offer(bureau, WEDNESDAY)
    job = factories.planned(
        bureau, [technicien], WEDNESDAY, "heure", start_time=time(8), end_time=time(9)
    )
    view = agenda.day(WEDNESDAY)
    assert [found.title for found in view.offers] == ["Offre fictive"]
    assert [
        visit.meeting.title if visit.meeting else visit.intervention.number for visit in view.visits
    ] == [
        job.number,
        "Séance de chantier",
    ]
    [worker] = [w for w in view.workers if w.marker.worker.pk == technicien.pk]
    meeting_lines = [line for line in worker.lines if line.kind == "meeting-busy"]
    assert [line.text for line in meeting_lines] == ["En rendez-vous 10:00–11:30"]
    assert meeting_lines[0].number == "Séance"


def test_the_month_marks_people_in_a_meeting_and_counts_offers(bureau, technicien):
    note(bureau, [technicien])
    offer(bureau, WEDNESDAY)
    offer(bureau, WEDNESDAY, title="Deuxième offre")
    month = agenda.month(date(2026, 12, 1))
    cell = next(day for week in month.weeks for day in week if day.day == WEDNESDAY)
    assert [marker.worker.pk for marker in cell.meeting] == [technicien.pk]
    assert cell.offers == 2
    assert "en rendez-vous" in cell.sentence
    assert "2 offres à rendre" in cell.sentence


def test_the_month_page_writes_the_offer_word_apart_from_its_icon(login_client, bureau):
    # Retouche 7 de look-c : au téléphone, la feuille de style n'en garde que l'icône.
    offer(bureau, WEDNESDAY)
    page = login_client(bureau).get(reverse("planning:month"), {"mois": "2026-12"})
    marker = (
        '<span class="meeting-offer i-file" aria-hidden="true">'
        '<span class="meeting-offer-word">Offre</span></span>'
    )
    assert page.content.decode().count(marker) == 1
    assert "offre à rendre" in page.content.decode()


def test_an_urgency_is_not_proposed_to_someone_in_a_meeting(bureau, technicien, technicien_b):
    note(bureau, [technicien], day=TUESDAY, start=time(7), end=time(10))
    at_eight = datetime(2026, 12, 22, 7, 30, tzinfo=UTC)  # 08:30 à Zurich
    found = {person.pk for person in urgent.available_workers(at_eight)}
    assert technicien.pk not in found
    assert technicien_b.pk in found


def test_an_absence_warns_about_the_meeting_it_covers(bureau, technicien):
    """Relecture de f4 n° 8 : une absence posée sur un rendez-vous le signale, comme une
    intervention."""
    note(bureau, [technicien], title="Visite du toit")
    added = absences.add_absence(
        worker=technicien,
        start_date=WEDNESDAY,
        end_date=WEDNESDAY,
        period="journee",
        reason="formation",
        actor=bureau,
    )
    assert any("« Visite du toit »" in alert for alert in added.alerts)


def test_a_morning_meeting_takes_the_companys_morning(bureau, technicien):
    """Relecture de f4 n° 13 : à 12:15, quand le matin de l'entreprise finit à 12:30, la personne
    d'un rendez-vous du matin n'est pas proposée pour une urgence ; la vue du jour la dit prise."""
    WorkingDay.objects.bulk_create(
        WorkingDay(
            weekday=weekday,
            morning_start=time(7, 30),
            morning_end=time(12, 30),
            afternoon_start=time(13, 30),
            afternoon_end=time(17),
        )
        for weekday in range(7)
    )
    note(bureau, [technicien], slot="matin")
    assert technicien.pk in meetings.busy_at(WEDNESDAY, 12 * 60 + 15)
    assert technicien.pk not in meetings.busy_at(WEDNESDAY, 12 * 60 + 45)


def test_an_office_rows_empty_cell_opens_a_new_meeting(login_client, bureau, direction):
    """Relecture de f4 n° 12 : le bureau et la Direction n'ont que des rendez-vous ; leur case
    vide ouvre « Nouveau rendez-vous » pour eux, au moment choisi."""
    note(bureau, [direction])
    client = login_client(bureau)
    page = client.get(reverse("planning:week"), {"semaine": "2026-12-21"}).content.decode()
    new = reverse("planning:meeting_new")
    assert f"{new}?jour=2026-12-23&amp;personne={direction.pk}&amp;moment=matin" in page
    job = reverse("interventions:create")
    assert f"{job}?jour=2026-12-23&amp;personne={direction.pk}" not in page
    found = client.get(new, {"jour": "2026-12-23", "personne": direction.pk, "moment": "matin"})
    assert found.context["form"].initial["people"] == [direction.pk]
    assert found.context["form"].initial["slot"] == "matin"


def test_planifier_warns_about_a_meeting_at_the_same_time(bureau, technicien):
    note(bureau, [technicien])
    job = factories.planned(
        bureau, [technicien], WEDNESDAY, "heure", start_time=time(11), end_time=time(12)
    )
    assert any("« Séance de chantier »" in alert for alert in absences.planning_alerts(job))


# Accueils ---------------------------------------------------------------------------------------


def test_the_field_home_shows_meetings_today_and_coming_never_as_late(bureau, technicien):
    note(bureau, [technicien], day=TUESDAY, start=time(13), end=time(14), title="Aujourd'hui")
    note(bureau, [technicien], title="Demain")
    note(bureau, [technicien], day=MONDAY, slot="matin", title="Hier")

    lists = planning.worker_lists(technicien)
    assert [card.meeting.title for card in lists.meetings_today] == ["Aujourd'hui"]
    assert [item.meeting.title for item in lists.coming if hasattr(item, "meeting")] == ["Demain"]
    assert lists.late == [] and lists.late_count == 0


def test_the_field_home_page_has_no_start_button_for_a_meeting(login_client, bureau, technicien):
    meeting = note(bureau, [technicien], day=TUESDAY, start=time(13), end=time(14))
    html = login_client(technicien).get(reverse("home")).content.decode()
    assert reverse("planning:meeting", args=[meeting.pk]) in html
    assert "Démarrer l'intervention" not in html


def test_the_office_home_shows_my_meetings(login_client, bureau, direction, technicien):
    meeting = note(bureau, [direction])
    html = login_client(direction).get(reverse("home")).content.decode()
    assert "Mes rendez-vous" in html
    assert reverse("planning:meeting", args=[meeting.pk]) in html
    assert "Mes rendez-vous" not in login_client(bureau).get(reverse("home")).content.decode()
    # Retouche 3 de look-c : au tableau de bord, dans la colonne de droite sous « Échéances
    # chantiers », jamais au-dessus des tuiles (s1-13 prime) ; au téléphone, après les tuiles.
    desk = (
        html[: html.index('<div class="home-phone')] if '<div class="home-phone' in html else html
    )
    side = desk.index('<div class="dash-side">')
    assert desk.index('class="dash-tiles"') < side < desk.index('id="echeances"')
    assert desk.index('id="echeances"') < desk.index('id="mes-rendez-vous"')
    assert desk.index('id="mes-rendez-vous"') < desk.index('<div class="dash-bottom">')
    link = reverse("planning:meeting", args=[meeting.pk])
    assert f'<a class="dash-row dash-row--meeting i-meeting" href="{link}"' in desk
    phone = html[html.index('<div class="home-phone') :]
    assert phone.index('class="mini-tiles"') < phone.index('id="mes-rendez-vous-tel"')


def test_the_field_week_has_the_meeting_day(bureau, technicien):
    note(bureau, [technicien])
    week = planning.worker_week(technicien, MONDAY)
    [day] = [found for found in week.days if found.day == WEDNESDAY]
    assert [card.meeting.title for card in day.items] == ["Séance de chantier"]


# Offres à rendre --------------------------------------------------------------------------------


def test_open_offers_join_the_deadlines_late_first_three_at_most(bureau):
    offer(bureau, date(2026, 12, 30), title="Plus tard")
    offer(bureau, MONDAY, title="En retard")
    handed = offer(bureau, WEDNESDAY, title="Rendue")
    meetings.set_handed(handed.pk, actor=bureau, handed=True, version=1)
    removed = offer(bureau, WEDNESDAY, title="Retirée")
    meetings.remove_meeting(removed.pk, actor=bureau)
    offer(bureau, date(2027, 1, 5), title="Encore plus tard")
    offer(bureau, date(2027, 1, 8), title="Quatrième")

    # Trois lignes, et deux de plus pour un écran assez haut (décision 30, look-c n° 11).
    lines = provider.deadlines(TUESDAY)
    assert [(line.title, line.late) for line in lines] == [
        ("En retard", True),
        ("Plus tard", False),
        ("Encore plus tard", False),
        ("Quatrième", False),
    ]
    assert all(line.offer and line.url.startswith("/planning/rendez-vous/") for line in lines)


def test_an_offer_is_never_on_a_technician_screen(login_client, bureau, technicien):
    found = offer(bureau, WEDNESDAY)
    client = login_client(technicien)
    assert client.get(reverse("planning:meeting", args=[found.pk])).status_code == 403
    assert "Offre fictive" not in client.get(reverse("home") + "?vue=a-venir").content.decode()


# Notifications ----------------------------------------------------------------------------------


def kinds(user):
    return list(
        Notification.objects.filter(recipient=user).order_by("pk").values_list("kind", flat=True)
    )


def test_people_are_told_like_an_assignment(bureau, technicien, technicien_b):
    meeting = note(bureau, [technicien])
    assert kinds(technicien) == [Kind.MEETING_ADDED]
    assert "mercredi 23.12" in Notification.objects.get(recipient=technicien).text.lower()

    values = {name: getattr(meeting, name) for name in meetings.FIELDS}
    values["start_time"], values["end_time"] = time(14), time(15)
    meetings.update_meeting(
        meeting.pk, actor=bureau, version=1, people=[technicien, technicien_b], **values
    )
    assert kinds(technicien) == [Kind.MEETING_ADDED, Kind.MEETING_MOVED]
    assert kinds(technicien_b) == [Kind.MEETING_ADDED]

    meetings.remove_meeting(meeting.pk, actor=bureau)
    assert kinds(technicien)[-1] == Kind.MEETING_REMOVED
    # Le rendez-vous retiré : la notification reste, sans lien vers lui.
    assert not Meeting.objects.filter(pk=meeting.pk, removed_at__isnull=True).exists()


def test_a_new_place_is_told_a_new_title_is_not(login_client, bureau, technicien, technicien_b):
    """D-600 (session principale, 22.12.2026) : un lieu changé se dit comme un jour ou une heure
    changés, « Rendez-vous déplacé », une fois par personne ; la cloche dit le nouveau lieu. Un
    titre seul changé ne notifie personne."""
    meeting = note(bureau, [technicien, technicien_b])
    values = {name: getattr(meeting, name) for name in meetings.FIELDS}
    values["place"] = "Route Fictive 12, Exempleville"
    people = [technicien, technicien_b]
    meetings.update_meeting(meeting.pk, actor=bureau, version=1, people=people, **values)
    for person in people:
        assert kinds(person) == [Kind.MEETING_ADDED, Kind.MEETING_MOVED]
    bell = login_client(technicien).get(reverse("notifications:list")).content.decode()
    assert "Route Fictive 12, Exempleville" in bell

    values["title"] = "Visite renommée"
    meetings.update_meeting(meeting.pk, actor=bureau, version=2, people=people, **values)
    for person in people:
        assert kinds(person) == [Kind.MEETING_ADDED, Kind.MEETING_MOVED]


def test_a_person_taken_off_a_meeting_keeps_what_they_knew_without_the_link(
    login_client, bureau, technicien, technicien_b
):
    """Relecture de f4 n° 11, constat R26-6 (D-625) : ôtée d'un rendez-vous qui continue, la
    personne reçoit « Rendez-vous retiré » avec son jour et son moment ; sa cloche garde le titre
    et le lieu qu'elle connaissait, sans le lien (TM-100 : elle ne peut plus l'ouvrir), et
    jamais ce qui change au même enregistrement ni après."""
    meeting = note(bureau, [technicien, technicien_b], title="Séance du toit")
    values = {name: getattr(meeting, name) for name in meetings.FIELDS}
    values.update(title="Séance renommée", place="Route Fictive 12")
    meetings.update_meeting(meeting.pk, actor=bureau, version=1, people=[technicien_b], **values)
    assert kinds(technicien) == [Kind.MEETING_ADDED, Kind.MEETING_REMOVED]
    assert kinds(technicien_b) == [Kind.MEETING_ADDED, Kind.MEETING_MOVED]
    page = login_client(technicien).get(reverse("notifications:list")).content.decode()
    assert "Séance du toit" in page and "Chemin Fictif 4" in page
    assert "Séance renommée" not in page and "Route Fictive 12" not in page
    assert reverse("planning:meeting", args=[meeting.pk]) not in page
    assert "Rendez-vous retiré" in page and "de 10:00 à 11:30" in page


def test_a_new_place_says_so_and_the_first_alert_keeps_the_old_one(bureau, technicien):
    """Constat R26-5 (D-625) : « déplacé » dit ce qui change, le jour et l'heure ou le lieu ;
    chaque alerte garde le lieu de son envoi, la première l'ancien, la dernière le nouveau."""
    meeting = note(bureau, [technicien])
    values = {name: getattr(meeting, name) for name in meetings.FIELDS}
    values["start_time"], values["end_time"] = time(14), time(15)
    meetings.update_meeting(meeting.pk, actor=bureau, version=1, people=[technicien], **values)
    values["place"] = "Route Fictive 12, Exempleville"
    meetings.update_meeting(meeting.pk, actor=bureau, version=2, people=[technicien], **values)
    notes = Notification.objects.filter(recipient=technicien).order_by("pk")
    rows = alerts.rows(technicien, notes)
    assert (
        "de 14:00 à 15:00" in rows[1].notification.text and "lieu" not in rows[1].notification.text
    )
    assert rows[2].notification.text == "Rendez-vous déplacé : nouveau lieu"
    assert [row.place for row in rows] == [
        "Chemin Fictif 4",
        "Chemin Fictif 4",
        "Route Fictive 12, Exempleville",
    ]


def test_a_visit_becoming_an_offer_tells_its_people_it_is_gone(bureau, technicien):
    """Relecture de f4 n° 11 : une offre n'a ni personne ni moment (D-525) ; ses personnes
    apprennent que le rendez-vous est retiré, et l'offre paraît dans « Échéances chantiers »."""
    meeting = note(bureau, [technicien])
    values = {name: getattr(meeting, name) for name in meetings.FIELDS}
    values.update(kind="offre", slot="", start_time=None, end_time=None)
    meetings.update_meeting(meeting.pk, actor=bureau, version=1, people=[], **values)
    meeting.refresh_from_db()
    assert meeting.is_offer and not meeting.people.exists()
    assert kinds(technicien) == [Kind.MEETING_ADDED, Kind.MEETING_REMOVED]
    assert [found.pk for found in meetings.open_offers()] == [meeting.pk]


def test_a_past_meeting_tells_nobody(bureau, technicien):
    note(bureau, [technicien], day=MONDAY, slot="matin")
    assert kinds(technicien) == []


def test_the_bell_links_to_the_meeting_only_while_it_can_be_seen(login_client, bureau, technicien):
    meeting = note(bureau, [technicien])
    client = login_client(technicien)
    opened = reverse("notifications:open", args=[Notification.objects.get(recipient=technicien).pk])
    url = reverse("planning:meeting", args=[meeting.pk])
    response = client.get(opened)
    assert response.status_code == 302 and response["Location"] == url
    meetings.remove_meeting(meeting.pk, actor=bureau)
    assert client.get(opened).status_code == 200  # la notification seule, sans lien
