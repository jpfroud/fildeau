"""Rendez-vous simples (spécification 025) : modèle, services, droits et pages.

FR-001 à FR-005, FR-011, FR-013 à FR-019, R9, R10, D-524, D-525, D-528. Données fictives.
"""

from datetime import UTC, date, datetime, time

import pytest
from django.contrib.messages import get_messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions import closures, meetings, planning
from apps.interventions.models import Absence, Meeting
from apps.staff.models import LeaveRequest, LeaveStatus
from tests import factories

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 21)  # lundi
DAY = date(2026, 12, 23)  # mercredi


@pytest.fixture(autouse=True)
def frozen(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 21, 8, 0, tzinfo=UTC))
    monkeypatch.setattr(planning, "today", lambda: TODAY)


def visit(actor, people, **extra):
    values = {
        "title": "Visite avant offre",
        "kind": "visite",
        "start_date": DAY,
        "end_date": None,
        "slot": "heure",
        "start_time": time(10, 0),
        "end_time": time(11, 30),
        "place": "Chemin Fictif 4, Exempleville",
        "note": "Prendre les mesures.",
    }
    values.update(extra)
    return meetings.create_meeting(actor=actor, people=people, **values)


def offer(actor, day=DAY, **extra):
    values = {
        "title": "Offre fictive",
        "kind": "offre",
        "start_date": day,
        "end_date": None,
        "slot": "",
        "start_time": None,
        "end_time": None,
        "place": "",
        "note": "",
    }
    values.update(extra)
    return meetings.create_meeting(actor=actor, people=[], **values).meeting


def edit(meeting, actor, people, version=None, **changes):
    values = {name: getattr(meeting, name) for name in meetings.FIELDS}
    values.update(changes)
    return meetings.update_meeting(
        meeting.pk,
        actor=actor,
        version=meeting.version if version is None else version,
        people=people,
        **values,
    )


def journal(action):
    return list(
        AuditEntry.objects.filter(action=action).values_list("field", "old_value", "new_value")
    )


# Modèle -----------------------------------------------------------------------------------------


def test_database_refuses_an_offer_with_a_moment(bureau):
    with transaction.atomic(), pytest.raises(IntegrityError):
        Meeting.objects.create(
            title="Offre",
            kind="offre",
            start_date=DAY,
            end_date=DAY,
            slot="matin",
            created_by=bureau,
        )


def test_database_refuses_hours_without_times(bureau):
    with transaction.atomic(), pytest.raises(IntegrityError):
        Meeting.objects.create(
            title="Séance",
            kind="seance",
            start_date=DAY,
            end_date=DAY,
            slot="heure",
            created_by=bureau,
        )


def test_database_refuses_a_handed_visit(bureau):
    with transaction.atomic(), pytest.raises(IntegrityError):
        Meeting.objects.create(
            title="Visite",
            kind="visite",
            start_date=DAY,
            end_date=DAY,
            slot="journee",
            handed_at=timezone.now(),
            handed_by=bureau,
            created_by=bureau,
        )


# Services -------------------------------------------------------------------------------------


def test_create_keeps_people_and_journals_them_by_id(bureau, technicien, direction):
    saved = visit(bureau, [technicien, direction])

    meeting = saved.meeting
    assert meeting.end_date == DAY
    assert set(meeting.people.all()) == {technicien, direction}
    [(field, old, new)] = journal("meeting.create")
    assert f"people={min(technicien.pk, direction.pk)}," in new
    # Le journal nomme les personnes par leurs identifiants, jamais par leur nom.
    assert "Terrain" not in new and "Direction" not in new


def test_office_and_direction_can_be_added_but_never_a_subcontractor(bureau, direction):
    company = factories.company(bureau)
    outside = factories.subcontractor(company)
    proposed = set(meetings.proposed_people())
    assert direction in proposed and bureau in proposed
    assert outside not in proposed

    with pytest.raises(ValidationError) as refused:
        visit(bureau, [outside])
    assert meetings.NOT_PROPOSED in str(refused.value)
    assert not Meeting.objects.exists()


def test_field_people_come_first(bureau, direction, technicien):
    ordered = list(meetings.proposed_people())
    assert ordered.index(technicien) < ordered.index(bureau)
    assert ordered.index(technicien) < ordered.index(direction)


def test_a_meeting_needs_a_person_but_an_offer_has_none(bureau, technicien):
    with pytest.raises(ValidationError) as refused:
        visit(bureau, [])
    assert meetings.NO_PEOPLE in str(refused.value)

    saved = meetings.create_meeting(
        actor=bureau,
        people=[technicien],
        title="Offre fictive",
        kind="offre",
        start_date=DAY,
        end_date=date(2026, 12, 30),
        slot="matin",
        start_time=time(9),
        end_time=time(10),
        place="",
        note="",
    )
    meeting = saved.meeting
    # Ce qui était saisi pour une offre n'est pas gardé (D-525).
    assert (meeting.end_date, meeting.slot, meeting.start_time, meeting.end_time) == (
        DAY,
        "",
        None,
        None,
    )
    assert not meeting.people.exists()


def test_a_half_day_forgets_typed_times(bureau, technicien):
    meeting = visit(bureau, [technicien], slot="matin").meeting
    assert (meeting.start_time, meeting.end_time) == (None, None)


def test_hours_follow_the_rules_of_planifier(bureau, technicien):
    with pytest.raises(ValidationError):
        visit(bureau, [technicien], start_time=time(11), end_time=time(10))
    with pytest.raises(ValidationError):
        visit(bureau, [technicien], end_date=date(2026, 12, 22))


def test_only_the_office_writes(bureau, technicien):
    company = factories.company(bureau)
    for actor in (technicien, factories.subcontractor(company)):
        with pytest.raises(PermissionDenied):
            visit(actor, [technicien])
    assert not Meeting.objects.exists()
    # Relecture de f4 n° 11 : modifier, retirer et « Rendue » refusent aussi le terrain.
    meeting = visit(bureau, [technicien]).meeting
    found = offer(bureau)
    with pytest.raises(PermissionDenied):
        edit(meeting, technicien, [technicien], title="Autre titre")
    with pytest.raises(PermissionDenied):
        meetings.remove_meeting(meeting.pk, actor=technicien, version=1)
    with pytest.raises(PermissionDenied):
        meetings.set_handed(found.pk, actor=technicien, handed=True, version=1)
    meeting.refresh_from_db()
    found.refresh_from_db()
    assert meeting.title == "Visite avant offre" and meeting.removed_at is None
    assert not found.is_handed


def test_a_stale_version_is_refused_and_nothing_is_written(bureau, technicien, technicien_b):
    meeting = visit(bureau, [technicien]).meeting
    first = Meeting.objects.get(pk=meeting.pk)
    edit(first, bureau, [technicien], title="Visite déplacée")

    with pytest.raises(ValidationError) as refused:
        edit(first, bureau, [technicien_b], version=1, note="Autre onglet")
    assert meetings.STALE[:20] in str(refused.value)
    meeting.refresh_from_db()
    assert meeting.title == "Visite déplacée"
    assert meeting.note == "Prendre les mesures."
    assert list(meeting.people.all()) == [technicien]


def test_saving_without_change_writes_nothing(bureau, technicien):
    meeting = visit(bureau, [technicien]).meeting
    edit(meeting, bureau, [technicien])
    meeting.refresh_from_db()
    assert meeting.version == 1
    assert journal("meeting.update") == []


def test_each_change_is_journaled(bureau, technicien, technicien_b):
    meeting = visit(bureau, [technicien]).meeting
    edit(meeting, bureau, [technicien, technicien_b], title="Visite de la cuisine")

    entries = {field: (old, new) for field, old, new in journal("meeting.update")}
    assert entries["title"] == ("Visite avant offre", "Visite de la cuisine")
    ids = ",".join(str(pk) for pk in sorted((technicien.pk, technicien_b.pk)))
    assert entries["people"] == (str(technicien.pk), ids)
    meeting.refresh_from_db()
    assert meeting.version == 2


def test_a_deactivated_person_stays_on_the_meeting(bureau, technicien, technicien_b):
    meeting = visit(bureau, [technicien]).meeting
    technicien.is_active = False
    technicien.save()

    edit(meeting, bureau, [technicien, technicien_b], note="Toujours là")
    assert set(meeting.people.all()) == {technicien, technicien_b}
    with pytest.raises(ValidationError):
        visit(bureau, [technicien])


def test_remove_keeps_the_journal(bureau, technicien):
    meeting = visit(bureau, [technicien]).meeting
    meetings.remove_meeting(meeting.pk, actor=bureau)

    meeting.refresh_from_db()
    assert meeting.removed_at is not None and meeting.removed_by == bureau
    assert len(journal("meeting.remove")) == 1
    with pytest.raises(Meeting.DoesNotExist):
        meetings.remove_meeting(meeting.pk, actor=bureau)


def test_remove_refuses_a_meeting_changed_since_its_page(bureau, technicien, technicien_b):
    """FR-015 et R9 (relecture de f4) : la confirmation garde la version qu'elle a montrée."""
    meeting = visit(bureau, [technicien]).meeting
    edit(meeting, bureau, [technicien_b], title="Déplacée ailleurs")
    with pytest.raises(ValidationError):
        meetings.remove_meeting(meeting.pk, actor=bureau, version=1)
    meeting.refresh_from_db()
    assert meeting.removed_at is None
    meetings.remove_meeting(meeting.pk, actor=bureau, version=2)
    meeting.refresh_from_db()
    assert meeting.removed_at is not None


def test_an_offer_is_handed_and_unhanded(bureau, technicien):
    found = offer(bureau)
    meetings.set_handed(found.pk, actor=bureau, handed=True, version=1)
    found.refresh_from_db()
    assert found.is_handed and found.handed_by == bureau
    # Second appui sur « Rendue » (relecture de f4) : déjà fait, aucun « modifié entre-temps ».
    meetings.set_handed(found.pk, actor=bureau, handed=True, version=1)
    with pytest.raises(ValidationError):
        meetings.set_handed(found.pk, actor=bureau, handed=False, version=1)
    meetings.set_handed(found.pk, actor=bureau, handed=False, version=2)
    found.refresh_from_db()
    assert not found.is_handed
    entries = AuditEntry.objects.filter(object_type="meeting").order_by("pk")
    assert [entry.action for entry in entries] == [
        "meeting.create",
        "meeting.hand",
        "meeting.unhand",
    ]
    other = visit(bureau, [technicien]).meeting
    with pytest.raises(Meeting.DoesNotExist):
        meetings.set_handed(other.pk, actor=bureau, handed=True, version=1)
    # « Pas encore rendue » sur une visite (relecture de f4 n° 11) : pas une offre, 404 aussi.
    with pytest.raises(Meeting.DoesNotExist):
        meetings.set_handed(other.pk, actor=bureau, handed=False, version=1)


def test_an_offer_becoming_a_visit_loses_rendue(bureau, technicien):
    found = offer(bureau)
    meetings.set_handed(found.pk, actor=bureau, handed=True, version=1)
    found.refresh_from_db()
    edit(found, bureau, [technicien], kind="visite", slot="journee")

    found.refresh_from_db()
    assert not found.is_handed and found.slot == "journee"
    assert AuditEntry.objects.filter(action="meeting.unhand").count() == 1


def test_alerts_name_what_already_takes_the_person(bureau, technicien):
    Absence.objects.create(
        worker=technicien,
        start_date=DAY,
        end_date=DAY,
        period="matin",
        reason="formation",
        created_by=bureau,
    )
    job = factories.planned(
        bureau, [technicien], DAY, "heure", start_time=time(10), end_time=time(11)
    )
    visit(bureau, [technicien], title="Première visite")

    alerts = visit(bureau, [technicien], title="Deuxième visite").alerts
    # Sans le motif (constat R05-3, D-771).
    absent = [alert for alert in alerts if "absence" in alert]
    assert absent and not any("formation" in alert for alert in absent)
    assert any(job.number in alert for alert in alerts)
    assert any("« Première visite »" in alert for alert in alerts)


def test_alerts_name_a_closed_day_and_an_office_leave(bureau, direction):
    """Spécification 025 (cas limites) et relecture de f4 n° 6 et 7 : un jour fermé se signale
    comme après « Planifier » ; le congé accepté d'une personne du bureau ou de la Direction aussi
    (le planning n'a pas son absence). Rien ne bloque."""
    LeaveRequest.objects.create(
        employee=direction,
        kind="vacances",
        start_date=DAY,
        end_date=DAY,
        period="journee",
        status=LeaveStatus.ACCEPTED,
        created_by=direction,
        decided_by=direction,
        decided_at=timezone.now(),
    )
    closed = closures.ClosedDays({DAY: "Fermeture d'hiver"})
    with closures.use(lambda start, end: closed):
        saved = visit(bureau, [direction])
    assert saved.meeting.pk
    assert "est fermé (Fermeture d'hiver)." in saved.alerts[0]
    # Sans motif (constat R05-3, D-771).
    absent = [alert for alert in saved.alerts[1:] if "absence" in alert]
    assert absent and not any("congé" in alert for alert in absent)


# Pages et droits ---------------------------------------------------------------------------------


def form(people, **data):
    payload = {
        "title": "Visite avant offre",
        "kind": "visite",
        "start_date": "2026-12-23",
        "end_date": "",
        "slot": "heure",
        "start_time": "10:00",
        "end_time": "11:30",
        "people": [person.pk for person in people],
        "place": "Chemin Fictif 4",
        "note": "",
    }
    payload.update(data)
    return payload


def test_the_office_notes_a_meeting(login_client, bureau, technicien):
    client = login_client(bureau)
    page = client.get(
        reverse("planning:meeting_new") + f"?jour=2026-12-23&personne={technicien.pk}"
    )
    assert page.status_code == 200
    assert page.context["form"].initial["people"] == [technicien.pk]

    # « Annuler » ramène à la semaine du jour choisi (C-F9, D-409 ; relecture de f4).
    assert page.context["cancel_url"] == reverse("planning:week") + "?semaine=2026-12-21"
    assert f'href="{page.context["cancel_url"]}">Annuler</a>' in page.content.decode()

    response = client.post(reverse("planning:meeting_new"), form([technicien]))
    meeting = Meeting.objects.get()
    assert response.status_code == 302
    # De nouveau au planning, avec un lien vers la fiche (recette R25-4, D-830).
    assert response["Location"] == page.context["cancel_url"]
    sheet = reverse("planning:meeting", args=[meeting.pk])
    assert [str(m) for m in get_messages(response.wsgi_request)] == [
        f'Rendez-vous enregistré. <a href="{sheet}">Voir la fiche</a>'
    ]


def test_a_double_send_notes_one_meeting(login_client, bureau, technicien):
    """D-040, D-562 (relecture de f4) : renvoyé ou parti deux fois, le formulaire ne note qu'un
    rendez-vous, donc une seule notification par personne."""
    client = login_client(bureau)
    token = client.get(reverse("planning:meeting_new")).context["form"].initial["token"]
    data = form([technicien], token=str(token))
    client.post(reverse("planning:meeting_new"), data)
    again = client.post(reverse("planning:meeting_new"), data)
    assert Meeting.objects.count() == 1
    assert again["Location"] == reverse("planning:week") + "?semaine=2026-12-21"
    assert any("Déjà enregistré" in str(m) for m in get_messages(again.wsgi_request))


def test_a_mistake_stays_next_to_its_field(login_client, bureau, technicien):
    client = login_client(bureau)
    response = client.post(reverse("planning:meeting_new"), form([technicien], title=""))
    assert response.status_code == 200
    assert "Donnez un titre au rendez-vous." in response.content.decode()
    response = client.post(reverse("planning:meeting_new"), form([]))
    assert meetings.NO_PEOPLE in response.content.decode()
    assert not Meeting.objects.exists()


def test_an_invalid_prefill_is_ignored(login_client, bureau):
    client = login_client(bureau)
    page = client.get(reverse("planning:meeting_new") + "?jour=nimporte&personne=²&sorte=autre")
    assert page.status_code == 200
    assert "people" not in page.context["form"].initial


def test_two_tabs_the_second_save_is_refused(login_client, bureau, technicien):
    meeting = visit(bureau, [technicien]).meeting
    client = login_client(bureau)
    edit(meeting, bureau, [technicien], title="Changée ailleurs")

    data = form([technicien], title="Changée ici", version=1)
    response = client.post(reverse("planning:meeting_edit", args=[meeting.pk]), data)
    assert response.status_code == 200
    assert meetings.STALE[:20] in response.content.decode()
    meeting.refresh_from_db()
    assert meeting.title == "Changée ailleurs"


def test_remove_asks_then_goes_to_the_week(login_client, bureau, technicien):
    meeting = visit(bureau, [technicien]).meeting
    client = login_client(bureau)
    page = client.get(reverse("planning:meeting_remove", args=[meeting.pk]))
    assert "Retirer le rendez-vous" in page.content.decode()
    assert f'name="version" value="{meeting.version}"' in page.content.decode()
    response = client.post(reverse("planning:meeting_remove", args=[meeting.pk]), {"version": "1"})
    assert response["Location"] == reverse("planning:week") + "?semaine=2026-12-21"

    gone = client.get(reverse("planning:meeting", args=[meeting.pk]))
    assert gone.status_code == 404
    assert "n'existe plus" in gone.content.decode()


def test_handed_is_a_post(login_client, bureau):
    found = offer(bureau)
    client = login_client(bureau)
    url = reverse("planning:meeting_handed", args=[found.pk])
    assert client.get(url).status_code == 405
    # Une version de 5 000 chiffres ne se convertit pas : la fiche, jamais 500 (relecture de f4).
    assert client.post(url, {"rendue": "1", "version": "9" * 5000}).status_code == 302
    found.refresh_from_db()
    assert not found.is_handed
    client.post(url, {"rendue": "1", "version": "1"})
    found.refresh_from_db()
    assert found.is_handed


def test_rights_of_each_role(login_client, make_user, bureau, direction, technicien, technicien_b):
    meeting = visit(bureau, [technicien]).meeting
    found = offer(bureau)
    company = factories.company(bureau)
    outside = factories.subcontractor(company)
    detail = reverse("planning:meeting", args=[meeting.pk])
    writes = [
        reverse("planning:meeting_new"),
        reverse("planning:meeting_edit", args=[meeting.pk]),
        reverse("planning:meeting_remove", args=[meeting.pk]),
    ]

    for user in (bureau, direction):
        client = login_client(user)
        assert client.get(detail).status_code == 200
        assert all(client.get(url).status_code == 200 for url in writes)

    # Le technicien voit le sien, jamais une offre ni celui d'un autre, et n'écrit rien (D-524).
    mine = login_client(technicien)
    assert mine.get(detail).status_code == 200
    assert mine.get(reverse("planning:meeting", args=[found.pk])).status_code == 403
    assert mine.get(reverse("planning:meeting", args=[999999])).status_code == 403
    assert all(mine.get(url).status_code == 403 for url in writes)
    # En POST aussi (T007 ; relecture de f4 n° 11) : rien n'est écrit.
    assert all(mine.post(url, form([technicien])).status_code == 403 for url in writes)
    assert Meeting.objects.filter(removed_at__isnull=True).count() == 2
    handed = reverse("planning:meeting_handed", args=[found.pk])
    assert mine.post(handed, {"rendue": "1", "version": "1"}).status_code == 403
    assert login_client(technicien_b).get(detail).status_code == 403

    # Le sous-traitant n'a aucune de ces adresses (liste fermée du lot F11).
    other = login_client(outside)
    assert all(other.get(url).status_code == 403 for url in [detail, *writes])

    anonymous = login_client(bureau)
    anonymous.logout()
    assert anonymous.get(detail).status_code == 302


def test_a_removed_meeting_tells_its_people_it_is_gone(
    login_client, bureau, technicien, technicien_b
):
    meeting = visit(bureau, [technicien]).meeting
    meetings.remove_meeting(meeting.pk, actor=bureau)
    url = reverse("planning:meeting", args=[meeting.pk])
    assert login_client(technicien).get(url).status_code == 404
    assert login_client(technicien_b).get(url).status_code == 403


PRICE_WORDS = ("CHF", "prix", "Prix", "factur", "Factur", "Régie", "régie")


def test_the_technician_never_sees_a_price_or_a_billing_word(login_client, bureau, technicien):
    meeting = visit(bureau, [technicien], note="Rien à facturer ici").meeting
    client = login_client(technicien)
    page = client.get(reverse("planning:meeting", args=[meeting.pk])).content.decode()
    assert "Visite avant offre" in page
    # La note dit ce que le bureau y a écrit ; aucun autre mot de prix ni de facturation.
    shown = page.replace("Rien à facturer ici", "")
    assert not [word for word in PRICE_WORDS if word in shown]
    assert "Modifier" not in shown and "Retirer le rendez-vous" not in shown
