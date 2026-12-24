"""Fin annoncée d'une étape par un sous-traitant (spec 018, T034 et T035 ; FR-025, R7, D-309).

Modèle : la dernière annonce tient en quatre colonnes de l'étape, tout ou rien (contrainte en
base). Service et page : sur une de ses étapes non terminées d'un chantier ouvert, une date de
aujourd'hui à 366 jours et une remarque facultative de 200 caractères ; une nouvelle annonce
remplace la précédente ; chaque annonce au journal ; « Fin annoncée le … par … (Entreprise) »
sur la fiche pour tous ceux qui la voient et sur la fiche du sous-traitant au bureau. Le
technicien et le bureau n'annoncent pas (403). Données fictives.
"""

from datetime import UTC, datetime, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.worksites import services as worksite_services
from apps.worksites.models import Step
from tests.worksites import make

pytestmark = pytest.mark.django_db

PAST = "La fin annoncée ne peut pas être passée : choisissez aujourd'hui ou plus tard."
DONE = "Cette étape est terminée : sa fin ne s'annonce plus."


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, name="Villa Une", team=[technicien])


@pytest.fixture
def his_step(site, bureau, subcontractor):
    return make.step(site, bureau, label="Carrelage", team=[subcontractor])


def announce_url(site, step) -> str:
    return reverse("worksites:step_announce", args=[site.number, step.pk])


def text(response) -> str:
    return response.content.decode().replace("&#x27;", "'")


def today():
    return timezone.localdate()


# --- Modèle (T034) ---------------------------------------------------------------------------


def test_a_step_starts_without_announce(his_step):
    step = Step.objects.get(pk=his_step.pk)
    assert (step.announced_end, step.announced_note) == (None, "")
    assert (step.announced_by, step.announced_at) == (None, None)


@pytest.mark.parametrize(
    "missing",
    [
        {"announced_end"},
        {"announced_by"},
        {"announced_at"},
        {"announced_end", "announced_by"},
        {"announced_end", "announced_at", "announced_by"},
    ],
)
def test_the_announce_is_all_or_nothing(his_step, subcontractor, missing):
    full = {
        "announced_end": today(),
        "announced_note": "Remarque fictive",
        "announced_by": subcontractor,
        "announced_at": timezone.now(),
    }
    partial = {name: value for name, value in full.items() if name not in missing}
    with pytest.raises(IntegrityError), transaction.atomic():
        Step.objects.filter(pk=his_step.pk).update(**partial)


def test_a_complete_announce_is_kept(his_step, subcontractor):
    Step.objects.filter(pk=his_step.pk).update(
        announced_end=today(), announced_by=subcontractor, announced_at=timezone.now()
    )
    assert Step.objects.get(pk=his_step.pk).announced_note == ""


# --- Service (T035) --------------------------------------------------------------------------


def test_he_announces_the_end_of_his_step(his_step, subcontractor):
    end = today() + timedelta(days=10)
    assert worksite_services.announce_end(his_step, actor=subcontractor, end=end, note="Joints")
    step = Step.objects.get(pk=his_step.pk)
    assert (step.announced_end, step.announced_note, step.announced_by) == (
        end,
        "Joints",
        subcontractor,
    )
    assert step.announced_at is not None
    entry = AuditEntry.objects.get(action="worksite.step_announce")
    assert (entry.object_type, entry.object_id) == ("worksite_step", str(his_step.pk))
    # Ancienne date, nouvelle date suivie de la remarque (200 caractères : trop pour « field »).
    assert (entry.field, entry.old_value) == ("announced_end", "")
    assert entry.new_value == f"{end.isoformat()} Joints"


def test_a_new_announce_replaces_the_previous_one(his_step, subcontractor):
    first, second = today() + timedelta(days=3), today() + timedelta(days=8)
    worksite_services.announce_end(his_step, actor=subcontractor, end=first, note="Joints")
    worksite_services.announce_end(his_step, actor=subcontractor, end=second)
    step = Step.objects.get(pk=his_step.pk)
    assert (step.announced_end, step.announced_note) == (second, "")
    last = AuditEntry.objects.filter(action="worksite.step_announce").latest("pk")
    assert (last.old_value, last.new_value) == (first.isoformat(), second.isoformat())


def test_the_office_history_reads_the_announce(login_client, bureau, site, his_step, subcontractor):
    first, second = today() + timedelta(days=3), today() + timedelta(days=8)
    worksite_services.announce_end(his_step, actor=subcontractor, end=first)
    worksite_services.announce_end(his_step, actor=subcontractor, end=second, note="Joints")
    page = text(login_client(bureau).get(reverse("worksites:detail", args=[site.number])))
    assert f"Fin annoncée : Carrelage, le {first:%d.%m.%Y}" in page
    assert (
        f"Fin annoncée : Carrelage, le {second:%d.%m.%Y} (avant : {first:%d.%m.%Y}) — Joints"
        in page
    )


def test_the_same_announce_twice_changes_nothing(his_step, subcontractor):
    end = today() + timedelta(days=3)
    assert worksite_services.announce_end(his_step, actor=subcontractor, end=end)
    assert not worksite_services.announce_end(his_step, actor=subcontractor, end=end)
    assert AuditEntry.objects.filter(action="worksite.step_announce").count() == 1


def test_a_past_date_or_a_finished_step_is_refused(his_step, subcontractor, bureau):
    with pytest.raises(ValidationError) as past:
        worksite_services.announce_end(
            his_step, actor=subcontractor, end=today() - timedelta(days=1)
        )
    assert past.value.messages == [PAST]
    make.finish(his_step, bureau)
    with pytest.raises(ValidationError) as done:
        worksite_services.announce_end(his_step, actor=subcontractor, end=today())
    assert done.value.messages == [DONE]
    assert not AuditEntry.objects.filter(action="worksite.step_announce").exists()


# --- Page (T035) -----------------------------------------------------------------------------


def test_the_page_records_the_announce_and_the_record_shows_it(
    subcontractor_client, login_client, bureau, technicien, site, his_step, firm
):
    page = text(subcontractor_client.get(announce_url(site, his_step)))
    assert "Carrelage" in page and 'name="fin"' in page and 'name="remarque"' in page
    record = reverse("worksites:detail", args=[site.number])
    assert f'<a class="button secondary" href="{record}">Annuler</a>' in page  # R-70
    end = today() + timedelta(days=5)
    response = subcontractor_client.post(
        announce_url(site, his_step), {"fin": end.isoformat(), "remarque": "Joints"}
    )
    assert (response.status_code, response["Location"]) == (
        302,
        reverse("worksites:detail", args=[site.number]),
    )
    shown = f"Fin annoncée le {end:%d.%m.%Y} par Sam Exemple ({firm.name})"
    for viewer in (subcontractor_client, login_client(technicien), login_client(bureau)):
        record = text(viewer.get(reverse("worksites:detail", args=[site.number])))
        assert shown in record
        assert "Joints" in record


def test_the_form_keeps_dates_from_today_to_366_days_and_200_characters(
    subcontractor_client, site, his_step
):
    for end, note in (
        (today() - timedelta(days=1), ""),
        (today() + timedelta(days=367), ""),
        (today() + timedelta(days=1), "a" * 201),
        ("", ""),
    ):
        response = subcontractor_client.post(
            announce_url(site, his_step), {"fin": str(end), "remarque": note}
        )
        assert response.status_code == 200, (end, len(note))
        assert "La fin n'est pas annoncée" in text(response), (end, len(note))
    assert Step.objects.get(pk=his_step.pk).announced_end is None
    ok = subcontractor_client.post(
        announce_url(site, his_step),
        {"fin": (today() + timedelta(days=366)).isoformat(), "remarque": "a" * 200},
    )
    assert ok.status_code == 302


def test_a_finished_step_shows_a_clear_refusal(subcontractor_client, bureau, site, his_step):
    make.finish(his_step, bureau)
    response = subcontractor_client.post(
        announce_url(site, his_step), {"fin": today().isoformat()}, follow=True
    )
    assert DONE in text(response)
    assert Step.objects.get(pk=his_step.pk).announced_end is None


def test_only_he_announces_on_his_steps(
    subcontractor_client, login_client, bureau, technicien, site, his_step
):
    other = make.step(site, bureau, label="Colonnes", team=[technicien])
    data = {"fin": today().isoformat()}
    assert subcontractor_client.get(announce_url(site, other)).status_code == 403
    assert subcontractor_client.post(announce_url(site, other), data).status_code == 403
    for viewer in (login_client(technicien), login_client(bureau)):
        assert viewer.get(announce_url(site, his_step)).status_code == 403
        assert viewer.post(announce_url(site, his_step), data).status_code == 403
    assert not Step.objects.filter(announced_end__isnull=False).exists()


def test_the_button_is_on_his_unfinished_steps_only(
    subcontractor_client, login_client, bureau, technicien, site, his_step
):
    done = make.step(site, bureau, label="Faïence", team=[technicien])
    make.finish(done, bureau)
    record = text(subcontractor_client.get(reverse("worksites:detail", args=[site.number])))
    assert announce_url(site, his_step) in record
    assert announce_url(site, done) not in record
    for viewer in (login_client(technicien), login_client(bureau)):
        page = text(viewer.get(reverse("worksites:detail", args=[site.number])))
        assert "Annoncer la fin" not in page


def test_the_office_record_of_the_subcontractor_shows_his_announces(
    login_client, bureau, site, his_step, subcontractor
):
    end = today() + timedelta(days=4)
    worksite_services.announce_end(his_step, actor=subcontractor, end=end)
    page = text(login_client(bureau).get(reverse("subcontractors:detail", args=[subcontractor.pk])))
    assert f"Fin annoncée le {end:%d.%m.%Y}" in page


def test_an_ended_access_saves_nothing(subcontractor_client, subcontractor, site, his_step):
    subcontractor.access_ends_on = today() - timedelta(days=1)
    subcontractor.save(update_fields=["access_ends_on"])
    response = subcontractor_client.post(announce_url(site, his_step), {"fin": today().isoformat()})
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("accounts:login"))
    assert Step.objects.get(pk=his_step.pk).announced_end is None


@pytest.fixture
def frozen(monkeypatch):
    # 9 h à Zurich, un lundi : dates et heures fixes, celles des objets créés comprises.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


def test_the_announce_ignores_moment_fields_added_by_hand(
    frozen, subcontractor_client, site, his_step
):
    """Spec 024, FR-003 : l'annonce de fin ne règle jamais le moment de l'étape."""
    end = today() + timedelta(days=5)
    forged = {
        "fin": end.isoformat(),
        "remarque": "",
        "slot": "heure",
        "start_time": "10:00",
        "end_time": "15:30",
    }
    response = subcontractor_client.post(announce_url(site, his_step), forged)
    assert response.status_code == 302
    his_step.refresh_from_db()
    assert his_step.announced_end == end
    assert (his_step.slot, his_step.start_time, his_step.end_time) == ("journee", None, None)


# --- Jamais avant le début de l'étape (recette R39-5, D-685) ---------------------------------


def test_an_end_before_the_step_starts_is_refused(
    subcontractor_client, site, bureau, subcontractor
):
    """Une étape du 19 au 26 acceptait « fin le 15 »."""
    start, end = today() + timedelta(days=10), today() + timedelta(days=17)
    step = make.step(site, bureau, label="Peinture", start=start, end=end, team=[subcontractor])
    address = announce_url(site, step)
    assert f"À partir du {start:%d.%m.%Y}" in text(subcontractor_client.get(address))
    early = subcontractor_client.post(address, {"fin": (start - timedelta(days=1)).isoformat()})
    assert early.status_code == 200
    assert (
        f"L'étape commence le {start:%d.%m.%Y} : choisissez ce jour ou un jour plus tard."
        in text(early)
    )
    step.refresh_from_db()
    assert step.announced_end is None
    with pytest.raises(ValidationError, match="L'étape commence le"):
        worksite_services.announce_end(step, actor=subcontractor, end=start - timedelta(days=1))
    assert subcontractor_client.post(address, {"fin": start.isoformat()}).status_code == 302
    step.refresh_from_db()
    assert step.announced_end == start
