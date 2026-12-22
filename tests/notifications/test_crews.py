"""Messages des équipes des étapes de chantier (spec 024, US5, FR-015 à FR-020, D-095, D-495 ;
research.md R10 et R11 ; revue technique RV6 ; SC-005, TM-104)."""

from datetime import UTC, date, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.notifications import services
from apps.notifications.crews import bell_facts
from apps.notifications.models import CREW_KINDS, KINDS, MAX_TEXT, Kind, Notification
from apps.notifications.push import push_text
from apps.worksites import notify
from apps.worksites import services as worksite_services
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
NAME = "Villa Discrète des Essais"


@pytest.fixture(autouse=True)
def frozen(monkeypatch):
    # 9 h à Zurich, un lundi : dates et heures fixes, celles des objets créés comprises.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    return lambda: django_capture_on_commit_callbacks(execute=True)


@pytest.fixture
def site(bureau):
    return make.worksite(bureau, name=NAME)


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
    hidden = (NAME, site.building.street_line, make.CLIENT, make.QUOTE_REFERENCE)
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
    """FR-019 : le lien vers la fiche, tant que la personne la voit ; jamais le nom ni la rue
    sur la ligne (D-495)."""
    with commit():
        step = _step(site, bureau, [technicien], days=1)
    (row,) = services.rows(technicien, _notes(technicien))
    assert row.url == reverse("worksites:detail", args=[site.number])
    assert (row.title, row.place) == ("", "")
    with commit():
        worksite_services.remove_step(step, actor=bureau)
    assert [row.url for row in services.rows(technicien, _notes(technicien))] == ["", ""]
