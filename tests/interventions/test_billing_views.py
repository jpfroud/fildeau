"""Écrans du bureau de L4 : fiche, « État et facturation », corrections et journal (T149).

US5-2 à US5-6, US5-9 ; FR-044, FR-047 ; CA-6 ; D-044 à D-048, D-051.
"""

import html
import re
import uuid
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse

from apps.core.audit import record
from apps.interventions import billing, corrections, fieldwork, views_billing
from apps.interventions.models import Intervention, MaterialLine, Status, TimeEntry
from tests import factories

pytestmark = pytest.mark.django_db

ZURICH = ZoneInfo("Europe/Zurich")
MONDAY = date(2026, 12, 14)
TODAY = date(2026, 12, 16)


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(fieldwork, "today", lambda: TODAY)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def other_office(login_client, direction):
    return login_client(direction)


def _received_before_monday(intervention):
    """Demande reçue avant le lundi des heures, quel que soit le jour où le test tourne."""
    Intervention.objects.filter(pk=intervention.pk).update(
        created_at=datetime(2026, 12, 10, 9, tzinfo=ZURICH)
    )
    intervention.refresh_from_db()
    return intervention


@pytest.fixture
def planned(bureau, technicien, technicien_b):
    return _received_before_monday(factories.planned(bureau, [technicien, technicien_b], MONDAY))


def _at(intervention, status, **extra):
    factories.force_status(intervention, status, **extra)
    intervention.refresh_from_db()
    return intervention


def _url(name, intervention, *args):
    return reverse(f"interventions:{name}", args=[intervention.number, *args])


def _page(response) -> str:
    """Texte de la page, apostrophes et guillemets rendus lisibles."""
    return html.unescape(response.content.decode())


def _status_post(client, intervention, action, version=None, **fields):
    intervention.refresh_from_db()
    data = {"action": action, f"{action}-version": version or intervention.version}
    data |= {f"{action}-{name}": value for name, value in fields.items()}
    return client.post(_url("status", intervention), data)


def _hidden_version(page, prefix="") -> int:
    name = f"{prefix}-version" if prefix else "version"
    match = re.search(rf'name="{name}" value="(\d+)"', page)
    assert match, name
    return int(match.group(1))


# Fiche ---------------------------------------------------------------------------------------


def test_detail_shows_reference_and_links(office, planned):
    _at(planned, "facturee")
    page = _page(office.get(_url("detail", planned)))
    assert "Facturée" in page
    assert "Référence de facture" in page and factories.INVOICE_REF in page
    for name in ("status", "journal", "hours", "material", "report"):
        assert _url(name, planned) in page, name


@pytest.mark.parametrize("status", ["non_facturable", "annulee"])
def test_detail_shows_the_closing_reason(office, planned, status):
    _at(planned, status)
    page = _page(office.get(_url("detail", planned)))
    assert factories.CLOSING_REASON in page


def test_detail_offers_rescheduling_for_to_continue(office, planned):
    _at(planned, "a_poursuivre")
    page = _page(office.get(_url("detail", planned)))
    assert f'href="{_url("plan", planned)}">Reprogrammer</a>' in page
    assert "Motif de « À poursuivre »" in page


# « État et facturation » -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "offered", "absent"),
    [
        (
            "terminee",
            ["Marquer « Facturée »", "Marquer « Non facturable »", "Rouvrir"],
            ["Annuler l'intervention"],
        ),
        ("facturee", ["Corriger la référence", "Remettre à facturer"], ["Rouvrir"]),
        ("planifiee", ["Marquer « Terminée »", "Annuler l'intervention"], ["Réactiver"]),
        ("annulee", ["Réactiver"], ["Annuler l'intervention"]),
        ("a_planifier", ["Annuler l'intervention"], ["Marquer « Terminée »"]),
    ],
)
def test_status_page_offers_the_actions_of_the_status(office, planned, status, offered, absent):
    _at(planned, status)
    page = _page(office.get(_url("status", planned)))
    for label in offered:
        assert label in page, label
    for label in absent:
        assert label not in page, label


@pytest.mark.parametrize(
    ("status", "later", "titles"),
    [
        ("planifiee", True, {"complete": "Fin du travail", "cancel": "Plus à faire"}),
        ("a_planifier", True, {"cancel": "Plus à faire"}),
        ("terminee", False, {"invoice": "Facture faite", "not_billable": "Rien à facturer"}),
        ("facturee", False, {"back_to_completed": "De nouveau à facturer"}),
        ("annulee", False, {"reactivate": "De nouveau à faire"}),
    ],
)
def test_status_page_titles_do_not_repeat_the_buttons(office, planned, status, later, titles):
    """N-G15, A-F20 (liste t1 n° 14) : le titre d'une partie ne redit pas son bouton ; tant que
    l'intervention n'est pas terminée, la page dit pourquoi la facturation attend."""
    _at(planned, status)
    page = _page(office.get(_url("status", planned)))
    for action, title in titles.items():
        assert f'<h2 id="action-{action}">{title}</h2>' in page, action
    waiting = "La facturation sera possible quand l'intervention sera terminée."
    assert (waiting in page) is later
    if "cancel" in titles:
        assert "Si l'intervention n'est plus à faire, indiquez pourquoi." in page


def test_status_page_says_the_state_once(office, planned):
    """Relecture du Safari d'iPhone (R-23) : l'état sous le titre, puis seul dans une carte
    « État » ; la carte reste pour la référence de facture ou le motif."""
    _at(planned, "terminee")
    page = _page(office.get(_url("status", planned)))
    assert "<dt>État</dt>" not in page and '<dl class="details">' not in page
    assert page.count(">À facturer<") == 1 and ">Terminée<" not in page  # R22-6, D-798
    _status_post(office, planned, billing.INVOICE, reference="FA-12")
    page = _page(office.get(_url("status", planned)))
    assert "<dt>Référence de facture</dt>" in page and "<dt>État</dt>" not in page


def test_invoicing_from_the_status_page(office, planned):
    _at(planned, "terminee")
    response = _status_post(office, planned, billing.INVOICE, reference=" FA-12 ")
    assert response.status_code == 302
    assert response.url == _url("detail", planned)
    planned.refresh_from_db()
    assert (planned.status, planned.invoice_ref) == (Status.FACTUREE, "FA-12")
    page = _page(office.get(response.url))
    assert "« Facturée »" in page and "FA-12" in page


def test_invalid_reference_is_explained_near_the_field(office, planned):
    _at(planned, "terminee")
    response = _status_post(office, planned, billing.INVOICE, reference="=1+1")
    page = _page(response)
    assert response.status_code == 200
    assert "commençant par une lettre ou un chiffre" in page
    assert 'value="=1+1"' in page
    planned.refresh_from_db()
    assert (planned.status, planned.invoice_ref) == (Status.TERMINEE, "")


def test_missing_reason_is_explained(office, planned):
    _at(planned, "planifiee")
    response = _status_post(office, planned, billing.CANCEL, reason="  ")
    assert response.status_code == 200
    assert "Indiquez le motif" in _page(response)
    planned.refresh_from_db()
    assert planned.status == Status.PLANIFIEE


def test_duplicate_reference_is_signalled(office, bureau, technicien):
    first = _at(factories.planned(bureau, [technicien], MONDAY), "terminee")
    second = _at(factories.planned(bureau, [technicien], MONDAY, "apres_midi"), "terminee")
    _status_post(office, first, billing.INVOICE, reference="FA-9")
    response = _status_post(office, second, billing.INVOICE, reference="fa-9")
    page = _page(office.get(response.url))
    assert f"aussi sur {first.number}" in page


def test_conflict_keeps_the_input_and_accepts_a_second_sending(
    office, other_office, planned, direction
):
    _at(planned, "facturee")
    seen = planned.version
    billing.apply(
        planned, billing.CORRECT_REFERENCE, actor=direction, version=seen, reference="FA-2"
    )
    response = _status_post(
        office, planned, billing.CORRECT_REFERENCE, version=seen, reference="FA-3"
    )
    page = _page(response)
    assert response.status_code == 200
    assert "rien n'est enregistré" in page
    assert "FA-2" in page and 'value="FA-3"' in page
    planned.refresh_from_db()
    assert planned.invoice_ref == "FA-2"
    version = _hidden_version(page, billing.CORRECT_REFERENCE)
    assert version == planned.version
    response = _status_post(
        office, planned, billing.CORRECT_REFERENCE, version=version, reference="FA-3"
    )
    assert response.status_code == 302
    planned.refresh_from_db()
    assert planned.invoice_ref == "FA-3"


def test_conflict_when_the_action_is_no_longer_possible(office, planned, direction):
    _at(planned, "terminee")
    seen = planned.version
    billing.apply(planned, billing.INVOICE, actor=direction, version=seen, reference="FA-4")
    response = _status_post(
        office, planned, billing.NOT_BILLABLE, version=seen, reason="Garantie du boiler"
    )
    page = _page(response)
    assert response.status_code == 200
    assert "rien n'est enregistré" in page
    assert "Garantie du boiler" in page
    assert "Remettre à facturer" in page
    planned.refresh_from_db()
    assert (planned.status, planned.closing_reason) == (Status.FACTUREE, "")


def test_unknown_action_changes_nothing(office, planned):
    _at(planned, "terminee")
    version = planned.version
    response = office.post(_url("status", planned), {"action": "supprimer", "version": version})
    assert response.status_code in (200, 302)
    planned.refresh_from_db()
    assert (planned.status, planned.version) == (Status.TERMINEE, version)


# Corrections ----------------------------------------------------------------------------------


@pytest.fixture
def entry(planned, technicien):
    fieldwork.record_hours(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        day=MONDAY,
        workers=[technicien],
        start_time=time(8),
        end_time=time(10),
    )
    planned.refresh_from_db()
    return TimeEntry.objects.get(intervention=planned)


def test_office_hours_page(office, planned, entry, technicien_b):
    page = _page(office.get(_url("hours", planned)))
    # « Heures saisies » une seule fois, en titre ; le total s'appelle « Total saisi » (A-F20).
    assert page.count("Heures saisies<") == 1 and "<dt>Total saisi</dt>" in page
    assert "Tom Terrain" in page and "08:00–10:00" in page
    assert _url("hours_correct", planned, entry.pk) in page
    response = office.post(
        _url("hours", planned),
        {
            "version": _hidden_version(page),
            "worker": technicien_b.pk,
            "day": "2026-12-15",
            "duration": "0:45",
        },
    )
    assert response.status_code == 302
    added = TimeEntry.objects.get(worker=technicien_b)
    assert added.minutes == 45 and added.entered_by.username == "bureau.test"


def test_the_only_possible_worker_is_checked_and_the_day_says_its_help(office, bureau, technicien):
    """Relecture du Safari d'iPhone (R-24) : le seul intervenant possible n'était pas coché, et
    l'aide du « Jour » était sous « En dehors des heures de travail »."""
    alone = _received_before_monday(factories.planned(bureau, [technicien], MONDAY))
    page = _page(office.get(_url("hours", alone)))
    assert re.search(rf'name="worker" value="{technicien.pk}"[^>]*checked', page)
    day = page.index('id="id_day_helptext"')
    assert page.index("choisissez le jour où le travail a commencé", day) < page.index(
        'name="outside_hours"'
    )


def test_office_hours_correction_page(office, planned, entry):
    page = _page(office.get(_url("hours_correct", planned, entry.pk)))
    assert 'value="2026-12-14"' in page and 'value="08:00"' in page
    assert f'<a class="button secondary" href="{_url("hours", planned)}">Annuler</a>' in page
    response = office.post(
        _url("hours_correct", planned, entry.pk),
        {
            "version": _hidden_version(page),
            "day": "2026-12-14",
            "start_time": "10:00",
            "end_time": "09:00",
        },
    )
    assert response.status_code == 200
    assert "La fin doit suivre le début" in _page(response)
    assert TimeEntry.objects.get().removed_at is None
    response = office.post(
        _url("hours_correct", planned, entry.pk),
        {
            "version": _hidden_version(page),
            "day": "2026-12-14",
            "start_time": "08:00",
            "end_time": "11:00",
        },
    )
    assert response.status_code == 302
    assert TimeEntry.objects.get(removed_at__isnull=True).end_time == time(11)


def test_office_hours_removal(office, planned, entry):
    planned.refresh_from_db()
    response = office.post(_url("hours_remove", planned, entry.pk), {"version": planned.version})
    assert response.status_code == 302
    entry.refresh_from_db()
    assert entry.is_removed


def test_line_already_corrected_goes_back_to_the_list(office, planned, entry, direction):
    planned.refresh_from_db()
    seen = planned.version
    corrections.remove_hours(planned, entry.pk, actor=direction, version=seen)
    response = office.post(_url("hours_remove", planned, entry.pk), {"version": seen + 1})
    assert response.status_code == 302 and response.url == _url("hours", planned)
    assert "entre-temps" in _page(office.get(response.url))


def test_office_material_pages(office, planned, technicien):
    fieldwork.add_material(
        planned, actor=technicien, token=uuid.uuid4(), quantity=2, unit="pce", label="Joint"
    )
    line = MaterialLine.objects.get()
    page = _page(office.get(_url("material", planned)))
    assert "2 pce · Joint" in page
    response = office.post(
        _url("material_correct", planned, line.pk),
        {"version": _hidden_version(page), "quantity": "2,5", "unit": "m", "label": "Joint"},
    )
    assert response.status_code == 302
    assert str(MaterialLine.objects.get(removed_at__isnull=True)) == "2,5 m · Joint"
    planned.refresh_from_db()
    response = office.post(
        _url("material", planned),
        {"version": planned.version, "quantity": "1", "unit": "pce", "label": "Vanne"},
    )
    assert response.status_code == 302
    assert MaterialLine.objects.filter(removed_at__isnull=True).count() == 2


def test_office_report_page_and_conflict(office, planned, technicien):
    page = _page(office.get(_url("report", planned)))
    seen = _hidden_version(page)
    fieldwork.save_report(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        text="Écrit sur place.",
        base=fieldwork.fingerprint(""),
    )
    response = office.post(_url("report", planned), {"version": seen, "text": "Écrit au bureau."})
    page = _page(response)
    assert response.status_code == 200
    assert "Écrit sur place." in page and "Écrit au bureau." in page
    planned.refresh_from_db()
    assert planned.report == "Écrit sur place."
    response = office.post(
        _url("report", planned),
        {"version": _hidden_version(page), "text": "Écrit au bureau."},
    )
    assert response.status_code == 302
    planned.refresh_from_db()
    assert planned.report == "Écrit au bureau."


# Envois refusés, sans effet ou arrivés trop tard (US5-9, D-047, D-048) -------------------------


def test_action_impossible_on_the_current_status_is_explained(office, planned):
    response = _status_post(office, planned, billing.INVOICE, reference="FA-9")
    page = _page(response)
    assert response.status_code == 200
    assert "n'est pas possible" in page and "« FA-9 »" in page
    planned.refresh_from_db()
    assert (planned.status, planned.invoice_ref) == (Status.PLANIFIEE, "")


def test_same_reference_again_changes_nothing(office, planned, bureau):
    _at(planned, "terminee")
    billing.apply(planned, billing.INVOICE, actor=bureau, version=planned.version, reference="FA-1")
    planned.refresh_from_db()
    version = planned.version
    response = _status_post(office, planned, billing.CORRECT_REFERENCE, reference="FA-1")
    assert response.status_code == 302
    assert "Aucune modification." in _page(office.get(response.url))
    planned.refresh_from_db()
    assert planned.version == version


def test_hours_added_on_a_stale_page_keep_the_input(
    office, planned, entry, direction, technicien_b
):
    seen = planned.version
    corrections.add_material(
        planned, actor=direction, version=seen, quantity=1, unit="pce", label="Vanne"
    )
    data = {"version": seen, "worker": technicien_b.pk, "day": "2026-12-15", "duration": "0:45"}
    response = office.post(_url("hours", planned), data)
    page = _page(response)
    assert response.status_code == 200
    assert "rien n'est enregistré" in page and 'value="0:45"' in page
    planned.refresh_from_db()
    assert _hidden_version(page) == planned.version
    assert not TimeEntry.objects.filter(worker=technicien_b).exists()
    response = office.post(_url("hours", planned), data | {"version": planned.version})
    assert response.status_code == 302
    assert TimeEntry.objects.filter(worker=technicien_b).count() == 1


def test_hours_refused_by_the_field_rules_are_explained(office, planned, entry, technicien):
    data = {"version": planned.version, "worker": technicien.pk, "day": "2026-12-14"}
    response = office.post(
        _url("hours", planned), data | {"start_time": "09:00", "end_time": "11:00"}
    )
    assert response.status_code == 200
    assert "a déjà des heures de 08:00 à 10:00" in _page(response)
    assert TimeEntry.objects.count() == 1


def test_hours_correction_on_a_stale_page_keeps_the_input(office, planned, entry, direction):
    seen = planned.version
    corrections.save_report(planned, actor=direction, version=seen, text="Vu au bureau.")
    data = {"version": seen, "day": "2026-12-14", "start_time": "08:00", "end_time": "11:00"}
    response = office.post(_url("hours_correct", planned, entry.pk), data)
    page = _page(response)
    assert response.status_code == 200
    assert "rien n'est enregistré" in page and 'value="11:00"' in page
    entry.refresh_from_db()
    assert not entry.is_removed
    planned.refresh_from_db()
    response = office.post(
        _url("hours_correct", planned, entry.pk), data | {"version": planned.version}
    )
    assert response.status_code == 302
    assert TimeEntry.objects.get(removed_at__isnull=True).end_time == time(11)


def test_hours_correction_refused_by_the_field_rules(office, bureau, planned, entry, technicien):
    other = _received_before_monday(factories.planned(bureau, [technicien], MONDAY))
    fieldwork.record_hours(
        other,
        actor=technicien,
        token=uuid.uuid4(),
        day=MONDAY,
        workers=[technicien],
        start_time=time(10),
        end_time=time(12),
    )
    planned.refresh_from_db()
    response = office.post(
        _url("hours_correct", planned, entry.pk),
        {
            "version": planned.version,
            "day": "2026-12-14",
            "start_time": "09:00",
            "end_time": "11:00",
        },
    )
    assert response.status_code == 200
    assert "a déjà des heures de 10:00 à 12:00" in _page(response)
    entry.refresh_from_db()
    assert not entry.is_removed


def test_unchanged_hours_correction_says_so(office, planned, entry):
    version = planned.version
    response = office.post(
        _url("hours_correct", planned, entry.pk),
        {"version": version, "day": "2026-12-14", "start_time": "08:00", "end_time": "10:00"},
    )
    assert response.status_code == 302 and response.url == _url("hours", planned)
    assert "Aucune modification." in _page(office.get(response.url))
    planned.refresh_from_db()
    entry.refresh_from_db()
    assert planned.version == version and not entry.is_removed


def test_opening_a_removed_line_goes_back_to_the_list(office, planned, entry, direction):
    corrections.remove_hours(planned, entry.pk, actor=direction, version=planned.version)
    response = office.get(_url("hours_correct", planned, entry.pk))
    assert response.status_code == 302 and response.url == _url("hours", planned)
    assert corrections.HOURS_GONE in _page(office.get(response.url))


def test_line_removed_while_correcting_changes_nothing(office, planned, entry, monkeypatch):
    def gone(*args, **kwargs):
        raise corrections.LineGoneError(corrections.HOURS_GONE)

    monkeypatch.setattr(corrections, "correct_hours", gone)
    response = office.post(
        _url("hours_correct", planned, entry.pk),
        {"version": planned.version, "day": "2026-12-14", "duration": "1:00"},
    )
    assert response.status_code == 302 and response.url == _url("hours", planned)
    assert corrections.HOURS_GONE in _page(office.get(response.url))


def test_removal_without_version_removes_nothing(office, planned, entry):
    response = office.post(_url("hours_remove", planned, entry.pk), {})
    assert response.status_code == 302
    assert "incomplet" in _page(office.get(response.url))
    entry.refresh_from_db()
    assert not entry.is_removed


@pytest.fixture
def line(planned, technicien):
    fieldwork.add_material(
        planned, actor=technicien, token=uuid.uuid4(), quantity=2, unit="pce", label="Joint"
    )
    planned.refresh_from_db()
    return MaterialLine.objects.get(intervention=planned)


def test_material_on_a_stale_page_keeps_the_input(office, planned, line, direction):
    seen = planned.version
    corrections.save_report(planned, actor=direction, version=seen, text="Vu au bureau.")
    data = {"version": seen, "quantity": "3", "unit": "pce", "label": "Joint"}
    for url in (_url("material", planned), _url("material_correct", planned, line.pk)):
        response = office.post(url, data)
        page = _page(response)
        assert response.status_code == 200
        assert "rien n'est enregistré" in page and 'value="3"' in page
    assert MaterialLine.objects.get().pk == line.pk


def test_unchanged_material_correction_says_so(office, planned, line):
    response = office.post(
        _url("material_correct", planned, line.pk),
        {"version": planned.version, "quantity": "2", "unit": "pce", "label": "Joint"},
    )
    assert response.status_code == 302
    assert "Aucune modification." in _page(office.get(response.url))
    line.refresh_from_db()
    assert not line.is_removed


def test_material_removal_and_removed_line(office, planned, line):
    response = office.post(_url("material_remove", planned, line.pk), {"version": planned.version})
    assert response.status_code == 302 and response.url == _url("material", planned)
    page = _page(office.get(response.url))
    assert "Matériel retiré." in page and "Matériel retiré ou corrigé" in page
    line.refresh_from_db()
    assert line.is_removed
    response = office.get(_url("material_correct", planned, line.pk))
    assert response.status_code == 302 and response.url == _url("material", planned)
    assert corrections.MATERIAL_GONE in _page(office.get(response.url))


def test_material_removed_while_correcting_changes_nothing(office, planned, line, monkeypatch):
    def gone(*args, **kwargs):
        raise corrections.LineGoneError(corrections.MATERIAL_GONE)

    monkeypatch.setattr(corrections, "correct_material", gone)
    response = office.post(
        _url("material_correct", planned, line.pk),
        {"version": planned.version, "quantity": "3", "unit": "pce", "label": "Joint"},
    )
    assert response.status_code == 302 and response.url == _url("material", planned)


def test_unchanged_report_says_so(office, planned):
    response = office.post(_url("report", planned), {"version": planned.version, "text": ""})
    assert response.status_code == 302
    assert "Aucune modification." in _page(office.get(response.url))


# Journal --------------------------------------------------------------------------------------


def test_journal_lists_who_when_what_before_after(office, planned, bureau):
    _at(planned, "terminee")
    billing.apply(planned, billing.INVOICE, actor=bureau, version=planned.version, reference="FA-1")
    planned.refresh_from_db()
    billing.apply(
        planned,
        billing.CORRECT_REFERENCE,
        actor=bureau,
        version=planned.version,
        reference="FA-10",
    )
    record(
        "intervention.update",
        actor=None,
        object_type="intervention",
        object_id=planned.pk,
        field="report",
        old_value="",
        new_value="Texte d'une commande",
    )
    response = office.get(_url("journal", planned))
    page = _page(response)
    assert response.status_code == 200
    # Rôles ARIA explicites : le tableau le reste au téléphone, où il passe en blocs (I-1).
    headers = re.findall(r'<th scope="col" role="columnheader">([^<]+)</th>', page)
    assert headers == ["Date", "Qui", "Action", "Élément", "Avant", "Après"]
    assert page.index("Système") < page.index("FA-10") < page.index("Terminée")
    assert "Référence de facture" in page and "Basile Bureau" in page
    assert "Demande créée" in page


def test_journal_has_pages(office, planned, monkeypatch):
    monkeypatch.setattr(views_billing, "JOURNAL_PAGE_SIZE", 2)
    page = _page(office.get(_url("journal", planned)))
    assert "Page 1 sur" in page
    assert len(re.findall(r'<tr role="row">', page)) == 3  # en-tête et deux lignes
