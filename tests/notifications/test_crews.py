"""Messages des équipes des étapes de chantier (spec 024, US5, FR-015 à FR-020, D-095, D-495 ;
research.md R10 et R11 ; revue technique RV6 ; SC-005, TM-104)."""

from datetime import UTC, date, datetime, timedelta

import pytest
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.notifications import push, services
from apps.notifications.crews import bell_facts
from apps.notifications.models import CREW_KINDS, KINDS, MAX_TEXT, Kind, Notification
from apps.notifications.push import push_text
from apps.worksites import notify
from apps.worksites import services as worksite_services
from apps.worksites.models import Step
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
NAME = "Villa Discrète des Essais"
CONTACT, PHONE = "Sacha Exemple", "022 000 00 00"


@pytest.fixture(autouse=True)
def frozen(monkeypatch):
    # 9 h à Zurich, un lundi : dates et heures fixes, celles des objets créés comprises.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    return lambda: django_capture_on_commit_callbacks(execute=True)


@pytest.fixture
def site(bureau):
    return make.worksite(bureau, name=NAME, contact_name=CONTACT, contact_phone=PHONE)


def _step(site, bureau, team, *, label="Gros œuvre", days=0, length=0):
    start = MONDAY + timedelta(days=days)
    return worksite_services.add_step(
        site,
        actor=bureau,
        label=label,
        start_date=start,
        end_date=start + timedelta(days=length),
        team=team,
    )


def _notes(user) -> list[Notification]:
    return list(Notification.objects.filter(recipient=user).order_by("pk"))


def _crew(user) -> list[str]:
    return [note.kind for note in _notes(user) if note.kind in CREW_KINDS]


def test_device_and_bell_texts(commit, site, bureau, technicien):
    """FR-018, D-095 : vers l'appareil, le type et le numéro ; à la cloche, l'étape."""
    with commit():
        _step(site, bureau, [technicien])
    (note,) = _notes(technicien)
    assert note.kind == Kind.CREW_ADDED
    assert (
        note.text
        == f"Ajout à une étape, chantier n° {site.number} : étape 1 « Gros œuvre », le 14.12.2026"
    )
    assert push_text(note.kind, site.number) == f"Ajout à une étape, chantier n° {site.number}"


def test_no_name_street_agency_nor_amount_on_any_kind(commit, site, bureau, technicien):
    """SC-005, TM-104 : le libellé de l'étape va à la cloche seulement, jamais vers
    l'appareil ; jamais le nom, la rue, le client ni un montant."""
    with commit():
        step = _step(site, bureau, [technicien], label="Pose distinctive", days=1)
    with commit():
        worksite_services.update_step(step, actor=bureau, end_date=MONDAY + timedelta(days=3))
    with commit():
        worksite_services.cancel(site, actor=bureau)
    with commit():
        worksite_services.restore(site, actor=bureau)
    with commit():
        worksite_services.remove_step(step, actor=bureau)
    notes = _notes(technicien)
    assert {note.kind for note in notes} == {
        Kind.CREW_ADDED,
        Kind.CREW_MOVED,
        Kind.SITE_CANCELLED,
        Kind.SITE_RESTORED,
        Kind.CREW_REMOVED,
    }
    building = site.building
    hidden = (NAME, building.street_line, building.city, make.CLIENT, make.QUOTE_REFERENCE)
    # Ni le contact du chantier, ni l'auteur (Basile Bureau), ni le destinataire (Tom Terrain),
    # ni la facturation (revue de sécurité, M7).
    hidden += (CONTACT, PHONE, "Basile", "Bureau", "Tom", "Terrain", "facturer")
    for note in notes:
        device = push_text(note.kind, site.number)
        assert "Pose distinctive" not in device
        for text in (note.text, device):
            for word in (*hidden, *make.QUOTE_AMOUNT_TEXTS, "CHF"):
                assert word not in text, (note.kind, word)


def test_the_bell_room_is_counted_before_the_call():
    """RV6 : 199 et 200 caractères, les étapes ; 201, leur nombre."""
    number = "CH-2026-001"
    room = MAX_TEXT - len(KINDS[Kind.CREW_ADDED].bell.format(number=number, facts=""))
    for size, kept in ((room - 1, True), (room, True), (room + 1, False)):
        facts = "x" * size
        expected = facts if kept else "2 étapes"
        assert bell_facts(Kind.CREW_ADDED, number, facts, "2 étapes") == expected


def test_too_many_steps_for_the_bell_give_their_number(commit, site, bureau, technicien):
    with commit(), notify.record(bureau):
        for rank in range(3):
            _step(site, bureau, [technicien], label=f"Étape longue numéro {rank} " * 2, days=rank)
    (note,) = _notes(technicien)
    assert note.text == f"Ajout à une étape, chantier n° {site.number} : 3 étapes"


def test_crew_messages_are_purged_after_ninety_days(commit, site, bureau, technicien):
    """FR-020 : la purge existante vaut pour les sortes nouvelles."""
    with commit():
        _step(site, bureau, [technicien])
    Notification.objects.update(created_at=timezone.now() - timedelta(days=91))
    services.purge()
    assert not Notification.objects.exists()


def test_subcontractors_get_these_kinds_only_while_they_can_sign_in(
    commit, site, bureau, direction
):
    """FR-015 : un sous-traitant de l'équipe est prévenu ; ni un compte désactivé, ni un
    accès fermé ; aucune autre sorte que celles des groupes et des équipes."""
    firm = factories.company(bureau)
    open_ = factories.subcontractor(firm)
    disabled = factories.subcontractor(firm, is_active=False)
    closed = factories.subcontractor(firm, ends_on=MONDAY - timedelta(days=1))
    with commit():
        _step(site, bureau, [open_, disabled, closed])
    # Ajouté à l'équipe, il entre aussi dans le groupe du chantier (lot F11) : seule la sorte
    # des équipes compte ici.
    assert _crew(open_) == [Kind.CREW_ADDED]
    assert _crew(disabled) == _crew(closed) == []
    assert services.notify([open_], Kind.WORKSITE_LATE, actor=direction, worksite=site) == []


def test_the_sheet_opens_only_while_it_is_visible(commit, site, bureau, technicien):
    """FR-019 : le lien vers la fiche, tant que la personne la voit. Constats R32-2 et R32-3
    (D-625, qui remplace D-495 dans la cloche) : le nom du chantier en titre et sa rue, gardés à
    l'envoi, restent quand la fiche ne s'ouvre plus."""
    with commit():
        step = _step(site, bureau, [technicien], days=1)
    street = site.building.street_line
    (row,) = services.rows(technicien, _notes(technicien))
    assert row.url == reverse("worksites:detail", args=[site.number])
    assert (row.title, row.place) == (NAME, street)
    with commit():
        worksite_services.remove_step(step, actor=bureau)
    rows = services.rows(technicien, _notes(technicien))
    assert [(row.url, row.title, row.place) for row in rows] == [("", NAME, street)] * 2


def test_a_cancelled_worksite_is_named_where_the_alert_opens(
    commit, login_client, site, bureau, technicien
):
    """Constat R32-2 : l'alerte touchée dit quel chantier ne se fait plus, son nom et sa rue,
    avec ses étapes et ses jours ; l'appareil ne dit toujours que la sorte et le numéro."""
    with commit():
        _step(site, bureau, [technicien], label="Dépose", days=1)
    with commit():
        worksite_services.cancel(site, actor=bureau)
    cancelled = Notification.objects.get(recipient=technicien, kind=Kind.SITE_CANCELLED)
    page = login_client(technicien).get(reverse("notifications:open", args=[cancelled.pk]))
    shown = page.content.decode()
    assert page.status_code == 200
    assert NAME in shown and site.building.street_line in shown
    assert f"Chantier annulé n° {site.number}" in shown
    assert NAME not in push_text(cancelled.kind, site.number)


def test_a_member_taken_off_the_field_is_told_nothing_more(commit, site, bureau, technicien):
    """Revue de sécurité, M1 (FR-015) : la Direction retire le terrain à un employé resté dans
    l'équipe ; il ne voit plus le chantier et n'en reçoit plus aucun message."""
    with commit():
        step = _step(site, bureau, [technicien], days=1)
    technicien.is_field_worker = False
    technicien.save(update_fields=["is_field_worker"])
    with commit():
        worksite_services.update_step(step, actor=bureau, end_date=MONDAY + timedelta(days=3))
    assert _crew(technicien) == [Kind.CREW_ADDED]


def test_a_step_back_to_the_whole_day_says_so(commit, site, bureau, technicien):
    """Revue GStack (cas limites) : prévenue « le matin », l'équipe lit ce qui a changé quand
    l'étape revient à toute la journée."""
    with commit():
        step = _step(site, bureau, [technicien], days=1)
    with commit():
        worksite_services.update_step(step, actor=bureau, slot="matin")
    with commit():
        worksite_services.update_step(step, actor=bureau, slot="journee")
    *_, last = [note for note in _notes(technicien) if note.kind in CREW_KINDS]
    assert last.kind == Kind.CREW_MOVED
    assert last.text.endswith("étape 1 « Gros œuvre », le 15.12.2026, toute la journée")


def test_a_whole_day_step_moved_says_its_dates_only(commit, site, bureau, technicien):
    """Revue GStack (passe 2), contracts/crew-notify.md : « toute la journée » n'est écrit que
    pour une étape qui y revient ; une étape de toute la journée déplacée dit ses dates."""
    with commit():
        step = _step(site, bureau, [technicien], days=1)
    with commit():
        worksite_services.update_step(step, actor=bureau, end_date=MONDAY + timedelta(days=2))
    *_, last = [note for note in _notes(technicien) if note.kind in CREW_KINDS]
    assert last.kind == Kind.CREW_MOVED
    assert last.text.endswith("étape 1 « Gros œuvre », du 15.12 au 16.12.2026")


def test_a_message_that_cannot_be_written_never_undoes_the_step(
    commit, site, bureau, technicien, monkeypatch, caplog
):
    """Revue de sécurité, M3 : l'étape est enregistrée et validée ; un message qui échoue est
    journalisé (son type seulement), sans erreur pour la personne qui l'enregistre."""

    def broken(*_args, **_kwargs):
        raise RuntimeError(f"{NAME} – Gros œuvre")

    monkeypatch.setattr(notify, "_facts", broken)
    with commit():
        step = _step(site, bureau, [technicien])
    assert Step.objects.filter(pk=step.pk).exists()
    assert _crew(technicien) == []
    # Son type seulement : ni le nom du chantier ni le libellé de l'erreur (revue GStack, passe 3).
    assert "messages d'équipe non composés (RuntimeError)" in caplog.messages
    assert NAME not in caplog.text and "Gros œuvre" not in caplog.text


def test_one_failing_message_leaves_the_others(
    commit, site, bureau, technicien, technicien_b, monkeypatch, caplog
):
    """Revue de sécurité, M3 : une erreur pour une personne ne prive pas les suivantes ; elle est
    journalisée, son type seulement (revue GStack, passe 3)."""
    real, failed = services.notify, []

    def flaky(ids, kind, *args, **kwargs):
        if kind in CREW_KINDS and not failed:
            failed.append(ids)
            raise RuntimeError(f"{NAME} – Gros œuvre")
        return real(ids, kind, *args, **kwargs)

    monkeypatch.setattr(services, "notify", flaky)
    with commit():
        _step(site, bureau, [technicien, technicien_b])
    assert len(failed) == 1
    assert len(_crew(technicien)) + len(_crew(technicien_b)) == 1
    assert "message d'équipe non créé (RuntimeError)" in caplog.messages
    assert NAME not in caplog.text and "Gros œuvre" not in caplog.text


def test_a_lost_record_leaves_the_step_and_the_next_messages(
    commit, site, bureau, technicien, technicien_b, monkeypatch, caplog
):
    """Revue de sécurité, M3 (revue GStack, passe 2) : un relevé qui échoue après la validation
    est journalisé, son type seulement ; l'étape reste enregistrée, sans erreur pour la personne
    qui l'enregistre, et le relevé suivant comme l'envoi groupé passent quand même."""
    with commit():
        first = _step(site, bureau, [technicien], label="Dépose", days=1)
        second = _step(site, bureau, [technicien_b], label="Pose", days=2)
    real = notify._Record.note

    def flaky(rec, worksite, before, after):
        if after is not None and after.pk == first.pk:
            raise RuntimeError("panne")
        return real(rec, worksite, before, after)

    monkeypatch.setattr(notify._Record, "note", flaky)
    with commit(), notify.record(bureau):
        worksite_services.update_step(first, actor=bureau, slot="matin")
        worksite_services.update_step(second, actor=bureau, slot="matin")
    first.refresh_from_db()
    assert first.slot == "matin"
    assert _crew(technicien) == [Kind.CREW_ADDED]
    assert _crew(technicien_b) == [Kind.CREW_ADDED, Kind.CREW_MOVED]
    assert "relevé d'étape perdu (RuntimeError)" in caplog.messages
    assert "panne" not in caplog.text


def test_a_lost_cancel_record_leaves_the_worksite_cancelled(
    commit, site, bureau, technicien, monkeypatch, caplog
):
    """Revue de sécurité, M3 (revue GStack, passe 2) : le relevé d'une annulation qui échoue est
    journalisé, son type seulement ; le chantier reste annulé, sans erreur pour la personne."""
    with commit():
        _step(site, bureau, [technicien], days=1)

    def broken(*_args, **_kwargs):
        raise RuntimeError("panne")

    monkeypatch.setattr(notify._Record, "event", broken)
    with commit():
        assert worksite_services.cancel(site, actor=bureau)
    site.refresh_from_db()
    assert site.is_cancelled
    assert _crew(technicien) == [Kind.CREW_ADDED]
    assert "relevé d'étape perdu (RuntimeError)" in caplog.messages
    assert "panne" not in caplog.text


@pytest.mark.django_db(transaction=True)
def test_the_devices_are_reached_in_one_go(site, bureau, technicien, technicien_b, monkeypatch):
    """Revue de sécurité, M4 : un seul envoi vers les appareils pour les messages d'un même
    enregistrement, pas un fil par personne (vraie validation, sans transaction d'essai)."""
    spawned = []
    monkeypatch.setattr(push, "keys", lambda: object())
    monkeypatch.setattr(push, "_spawn", lambda _target, ids: spawned.append(sorted(ids)))
    with transaction.atomic():  # comme une requête (ATOMIC_REQUESTS), validée à la sortie
        _step(site, bureau, [technicien, technicien_b])
    crew = Notification.objects.filter(kind__in=CREW_KINDS).values_list("pk", flat=True)
    assert len(crew) == 2
    assert sorted(crew) in spawned


def _cancel_reads(site, bureau) -> int:
    with CaptureQueriesContext(connection) as captured, notify.record(bureau):
        notify.worksite_cancelled(site)
    return len(captured)


def test_cancelling_reads_all_the_teams_at_once(site, bureau, technicien):
    """Revue de sécurité, M4 : les équipes des étapes lues en une fois, quel qu'en soit le
    nombre."""
    _step(site, bureau, [technicien])
    alone = _cancel_reads(site, bureau)
    for days in range(1, 5):
        _step(site, bureau, [technicien], days=days)
    assert _cancel_reads(site, bureau) == alone
