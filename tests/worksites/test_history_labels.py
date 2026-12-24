"""Historique d'un chantier (FR-013) : chaque action de son journal se lit en français.

Défaut vu sur la planche f7-6 : la Direction lisait la clé brute « worksite.deposit_add ». Le
premier essai relit toutes les actions « worksite.… » écrites dans le code : une action nouvelle
sans libellé à elle le fait échouer. Une action inconnue ne montre jamais sa clé.
"""

import re
from decimal import Decimal
from pathlib import Path

import pytest
from django.urls import reverse
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.worksites import files, finance, services, sheets
from apps.worksites.models import DocumentKind
from tests import files as test_files
from tests import pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

APPS = Path(__file__).resolve().parents[2] / "apps"
ACTION = re.compile(r"[\"'](worksite\.[a-z_]+)[\"']")


def _recorded_actions() -> list[str]:
    """Les actions du journal d'un chantier et de ses étapes, telles que le code les écrit."""
    found: set[str] = set()
    for path in APPS.rglob("*.py"):
        found.update(ACTION.findall(path.read_text(encoding="utf-8")))
    return sorted(found)


def _entry(action: str) -> AuditEntry:
    return AuditEntry(
        action=action,
        object_type="worksite",
        object_id="1",
        field="",
        old_value="avant",
        new_value="après",
    )


def test_the_scan_reads_the_actions_of_every_part_of_a_worksite():
    actions = _recorded_actions()
    for known in (
        "worksite.create",
        "worksite.step_done",
        "worksite.document_update",
        "worksite.extra_classify",
        "worksite.deposit_add",
        "worksite.deposit_remove",
    ):
        assert known in actions


@pytest.mark.parametrize("action", _recorded_actions())
def test_each_action_of_a_worksite_history_has_its_french_label(action):
    text = sheets.history_text(_entry(action), steps={})
    assert "worksite" not in text
    assert text != sheets.UNKNOWN_ACTION  # un libellé à elle, pas la phrase de secours


def test_an_unknown_action_never_shows_its_key():
    text = sheets.history_text(_entry("worksite.action_future"), steps={})
    assert text == sheets.UNKNOWN_ACTION
    assert "worksite" not in text


@pytest.mark.parametrize("reader", ["bureau", "direction"])
def test_the_history_reads_a_deposit_added_then_removed(request, login_client, bureau, reader):
    site = make.worksite(bureau, name="Villa des Acomptes")
    day = make.today()
    deposit = finance.add_deposit(
        site, actor=bureau, amount=Decimal("3000.00"), day=day, reference="AC-1"
    )
    finance.remove_deposit(deposit, actor=bureau)
    page = login_client(request.getfixturevalue(reader)).get(
        reverse("worksites:detail", args=[site.number])
    )
    history = page.content.decode().split('id="ws-history-title"', 1)[1]
    text = escape(finance.deposit_text(Decimal("3000.00"), day, "AC-1"))
    assert f"Acompte ajouté : {text}" in history
    assert f"Acompte retiré : {text}" in history
    pages.assert_absent(history, ("worksite.", "deposit"), "historique")


def test_a_removed_photo_is_told_without_the_name_of_its_file():
    """Constat 21 des captures iPhone (D-615) : le nom d'un fichier n'apprend rien à la personne
    qui lit l'historique ; la date et l'auteur, sur leur ligne, suffisent."""
    entry = _entry("worksite.photo_remove")
    entry.old_value, entry.new_value = "IMG_0001.jpg", ""
    assert sheets.history_text(entry, steps={}) == "Photo retirée"


@pytest.mark.parametrize(
    ("before", "after", "read"),
    [
        ("", "120", "budget d'heures : 120"),
        ("80", "120", "budget d'heures : 80 → 120"),
        ("80", "", "budget d'heures : 80 → vide"),
    ],
)
def test_a_changed_value_is_told_in_words(before, after, read):
    """Constat 21 des captures iPhone (D-615) : jamais « — → 120 »."""
    entry = _entry("worksite.update")
    entry.field, entry.old_value, entry.new_value = "hours_budget", before, after
    assert sheets.history_text(entry, steps={}).endswith(read)


def test_the_amount_of_the_quote_is_told_as_on_the_page(office, bureau):
    """R31-10 : « 12000.00 → 12500 » au lieu de la seule écriture d'un montant (D-391). Le journal
    garde ses valeurs, l'historique les écrit : une ancienne ligne se lit bien elle aussi."""
    site = make.worksite(bureau, name="Villa du Devis", quote_amount=Decimal("12000.00"))
    services.update_worksite(site, actor=bureau, quote_amount=Decimal("12500"))
    page = office.get(reverse("worksites:detail", args=[site.number])).content.decode()
    history = page.split('id="ws-history-title"', 1)[1]
    assert escape("montant du devis : CHF 12'000.00 → CHF 12'500.00") in history
    entry = _entry("worksite.update")
    entry.field, entry.old_value, entry.new_value = "quote_amount", "autre forme", ""
    assert sheets.history_text(entry, steps={}).endswith("montant du devis : autre forme → vide")


@pytest.mark.parametrize(
    ("field", "before", "after", "read"),
    [
        (
            "team_visible",
            "bon.jpg : oui",
            "bon.jpg : non",
            "bon.jpg : n'est plus montré à l'équipe",
        ),
        ("team_visible", "bon.jpg : non", "bon.jpg : oui", "bon.jpg : montré à l'équipe"),
        ("has_prices", "bon.jpg : non", "bon.jpg : oui", "bon.jpg : contient des prix"),
        ("has_prices", "bon.jpg : oui", "bon.jpg : non", "bon.jpg : ne contient plus de prix"),
        (
            "kind",
            "Rez : bas : Document",
            "Rez : bas : Plan",
            "Document « Rez : bas », classement : Document → Plan",
        ),
        ("label", "Rez : Bas", "Rez : Rez", "Document « Bas » renommé « Rez »"),
        ("label", "A : B : C : D", "A : B : A : B", "Document « C : D » renommé « A : B »"),
        ("label", "Rez : ", "Rez : Rez", "Document renommé « Rez »"),
        ("label", "bon.jpg : Rez", "bon.jpg : ", "Document « Rez » renommé « bon.jpg »"),
        ("label", "une autre", "forme", "Document modifié, libellé : une autre → forme"),
    ],
)
def test_a_changed_document_is_named_once(field, before, after, read):
    """R34-4 : « montré à l'équipe : bon.jpg : oui → bon.jpg : non » disait deux fois le nom, et
    d'abord le contraire de ce qui s'était passé."""
    entry = _entry("worksite.document_update")
    entry.field, entry.old_value, entry.new_value = field, before, after
    assert sheets.history_text(entry, steps={}) == read


def test_a_document_shown_to_the_team_says_so_in_the_history(office, bureau):
    """C-G2, point 23 de f4 dans « décidé contre fait » : « Montré à l'équipe » partout, aussi
    dans l'historique (il disait « visible par l'équipe »)."""
    site = make.worksite(bureau, name="Villa Montrée")
    document = files.add_document(
        site,
        test_files.pdf("consigne.pdf"),
        actor=bureau,
        kind=DocumentKind.DOCUMENT,
        label="",
        has_prices=False,
        team_visible=False,
    )
    files.update_document(document, actor=bureau, team_visible=True)
    files.update_document(document, actor=bureau, team_visible=False)
    files.update_document(document, actor=bureau, label="Consigne du portail")
    page = office.get(reverse("worksites:detail", args=[site.number])).content.decode()
    history = page.split('id="ws-history-title"', 1)[1]
    assert escape("consigne.pdf : montré à l'équipe") in history
    assert escape("consigne.pdf : n'est plus montré à l'équipe") in history
    assert "Document renommé « Consigne du portail »" in history
    assert "visible par" not in history and "→" not in history
