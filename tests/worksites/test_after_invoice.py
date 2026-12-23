"""Travaux supplémentaires d'un chantier facturé (recette du 22.12.2026, R38-4 et R38-5, D-673) :
un travail « À facturer » classé avant la facture se lit « Compris dans la facture … », sans jaune ;
ce qui n'était pas décidé à ce moment-là reste à traiter, en un geste, sans toucher à la facture ;
la même référence remise garde la date de la facture. Comptes, chantiers et références fictifs.
"""

import html
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.tables.sources import worksites as worksites_table
from apps.worksites import extras, services
from apps.worksites.models import ExtraWork, ExtraWorkState
from tests import pages
from tests.seen import opened
from tests.worksites import make

pytestmark = pytest.mark.django_db

INVOICE = "RE-ESSAI-1"
INCLUDED_LABEL = f"Compris dans la facture {INVOICE}"
FIRST, LATER, LAST = date(2026, 1, 26), date(2026, 1, 28), date(2026, 1, 30)
BILLABLE, NOT_BILLABLE = ExtraWorkState.BILLABLE.value, ExtraWorkState.NOT_BILLABLE.value


def _at(day, hour=15) -> datetime:
    return timezone.make_aware(datetime.combine(day, time(hour, 30)))


@pytest.fixture
def clock(monkeypatch):
    def set_now(day, hour=15):
        monkeypatch.setattr(timezone, "now", lambda: _at(day, hour))

    set_now(FIRST, 9)
    return set_now


@pytest.fixture
def site(clock, bureau, technicien):
    """Chantier terminé, pas encore facturé."""
    site = make.worksite(bureau, name="Villa Facturée", quote_amount=12000)
    step = make.step(site, bureau, start=FIRST - timedelta(days=9), end=FIRST, team=[technicien])
    make.finish(step, bureau)
    return site


def _work(site, actor, text, state=None, by=None) -> ExtraWork:
    work = extras.add(site, actor=actor, text=text)
    if state:
        extras.classify(work, state, actor=by)
        work.refresh_from_db()
    return work


def _invoice(site, actor, reference=INVOICE):
    assert services.set_invoice(site, reference, actor=actor)
    site.refresh_from_db()


def _page(client, name, site) -> str:
    return client.get(reverse(f"worksites:{name}", args=[site.number])).content.decode()


def _to_invoice(client) -> str:
    return client.get(reverse("billing:to_invoice")).content.decode()


def _block(page: str, start: str, end: str = "</section>") -> str:
    found = page[page.index(start) :]
    return found[: found.index(end)]


def _text(fragment: str) -> str:
    """Le texte lu : un mot dans une balise ``span`` reste dans sa phrase."""
    plain = re.sub(r"<[^>]+>", " ", re.sub(r"</?span\b[^>]*>", "", pages.as_read(fragment)))
    return " ".join(html.unescape(plain).split())


def _pills(fragment: str) -> list[tuple[str, str]]:
    """Pastilles d'état : (teinte, texte), dans l'ordre."""
    found = fragment.split('<span class="status status--')[1:]
    return [(pill[: pill.index('"')], _text("<" + pill.split("</p>")[0])) for pill in found]


def _extras_block(page):
    return _block(page, 'class="ws-extras"')


def _classify(client, site, work, choice, **extra):
    url = reverse("worksites:extra_classify", args=[site.number, work.pk])
    return client.post(url, {"state": choice, **extra}, follow=True)


# Ce qui est dans la facture (R38-4) ---------------------------------------------------------


def test_a_work_to_invoice_reads_included_once_invoiced(office, site, bureau, technicien):
    _work(site, technicien, "Vanne fictive", BILLABLE, bureau)
    _invoice(site, bureau)
    page = _page(office, "detail", site)
    works = _extras_block(page)
    assert _pills(works) == [("off", INCLUDED_LABEL)]
    assert "À facturer" not in works
    card = _text(_block(page, 'id="suivi-financier"'))
    assert f"1 travail supplémentaire compris dans la facture {INVOICE}." in card
    assert "En plus" not in card
    recap = _text(_page(office, "recap", site))
    assert f"{INCLUDED_LABEL} (1)" in recap and "Vanne fictive" in recap
    assert "à facturer (" not in recap and "En plus" not in recap


def test_a_work_decided_before_the_invoice_is_settled(office, site, bureau, technicien):
    works = [
        _work(site, technicien, "Vanne fictive", BILLABLE, bureau),
        _work(site, technicien, "Nettoyage fictif", NOT_BILLABLE, bureau),
    ]
    _invoice(site, bureau)
    block = _extras_block(_page(office, "detail", site))
    assert "fin-classify" not in block and "Retirer<span" not in block
    assert escape(extras.INVOICED) in block
    for work in works:
        for choice in (BILLABLE, NOT_BILLABLE, extras.INCLUDED):
            with pytest.raises(ValidationError) as refused:
                extras.classify(work, choice, actor=bureau)
            assert refused.value.messages == [extras.INVOICED]
        with pytest.raises(ValidationError):
            extras.remove(work, actor=bureau)


# Ce qui n'y est pas (R38-5) -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("choice", "label", "tone"),
    [
        (BILLABLE, "À facturer", "due"),
        (NOT_BILLABLE, "Non facturable", "off"),
        ("included", INCLUDED_LABEL, "off"),
    ],
)
def test_a_work_noted_after_the_invoice_is_decided_in_one_gesture(
    clock, office, site, bureau, technicien, choice, label, tone
):
    _invoice(site, bureau)
    clock(LATER)
    work = _work(site, technicien, "Fuite fictive")
    before = _extras_block(_page(office, "detail", site))
    assert _pills(before) == [("warn", "À décider"), ("late", "Noté après la facture")]
    for text in ("Classer à facturer", "Classer non facturable", "Compris dans la facture"):
        assert f'fin-classify">{text}<span' in before, text
    page = _classify(office, site, work, choice).content.decode()
    assert (tone, label) in _pills(_extras_block(page))
    site.refresh_from_db()
    assert (site.invoice_reference, timezone.localdate(site.invoiced_at)) == (INVOICE, FIRST)
    entry = AuditEntry.objects.filter(action="worksite.extra_classify").latest("id")
    assert (entry.old_value, entry.new_value) == ("À décider", label)
    # Une erreur se corrige aussi en un geste : la décision est venue après la facture.
    other = BILLABLE if choice == NOT_BILLABLE else NOT_BILLABLE
    _classify(office, site, work, other)
    work.refresh_from_db()
    assert work.state == other


def test_what_the_invoice_left_out_is_still_to_invoice(clock, office, site, bureau, technicien):
    """Noté avant la facture mais pas décidé, ou noté après : rien ne dit qu'il est facturé."""
    _work(site, technicien, "Vanne fictive", BILLABLE, bureau)
    undecided = _work(site, technicien, "Siphon fictif")
    clock(FIRST, 11)
    _invoice(site, bureau)
    clock(LATER)
    noted = _work(site, technicien, "Fuite fictive")
    assert "2 travaux supplémentaires à décider" in _to_invoice(office)
    for work in (undecided, noted):
        extras.classify(work, BILLABLE, actor=bureau)
    box = _block(_to_invoice(office), "Travaux pas compris dans la facture (1)")
    assert site.number in box and "2 travaux supplémentaires à facturer" in box
    page = _page(office, "detail", site)
    # La fuite est venue après la facture ; le siphon l'attendait déjà, sans décision.
    assert _pills(_extras_block(page)) == [
        ("due", "À facturer"),
        ("late", "Noté après la facture"),
        ("due", "À facturer"),
        ("off", INCLUDED_LABEL),
    ]
    card = _text(_block(page, 'id="suivi-financier"'))
    assert f"En plus de la facture {INVOICE} : 2 travaux supplémentaires à facturer" in card
    recap = _text(_page(office, "recap", site))
    assert f"{INCLUDED_LABEL} (1)" in recap
    assert "Travaux supplémentaires à facturer (2)" in recap
    for work in (undecided, noted):
        extras.classify(work, extras.INCLUDED, actor=bureau)
    assert "pas compris dans la facture" not in _to_invoice(office)


def test_the_table_counts_only_what_is_left_to_invoice(clock, site, bureau, technicien):
    # « Tous » : le tableau s'ouvre sur les chantiers actifs (recette R55-4, D-658), et ce
    # chantier est facturé.
    filters = {"responsable": "", "q": "", "etat": "tous", "retard": "", "reste": ""}

    def count() -> int:
        [line] = worksites_table.rows(bureau, filters, LATER)
        return line["works"]

    _work(site, technicien, "Vanne fictive", BILLABLE, bureau)
    assert count() == 1
    _invoice(site, bureau)
    assert count() == 0
    clock(LATER)
    _work(site, technicien, "Fuite fictive", BILLABLE, bureau)
    assert count() == 1


def test_included_needs_an_invoice(office, site, bureau, technicien):
    work = _work(site, technicien, "Vanne fictive")
    assert "Compris dans la facture" not in _extras_block(_page(office, "detail", site))
    page = _classify(office, site, work, extras.INCLUDED).content.decode()
    assert escape(extras.NO_INVOICE) in page
    work.refresh_from_db()
    assert work.state == ExtraWorkState.TO_CLASSIFY


def test_the_office_removes_what_the_invoice_left_out(clock, site, bureau, technicien):
    _invoice(site, bureau)
    clock(LATER)
    assert extras.remove(_work(site, technicien, "Fuite notée deux fois"), actor=bureau)


def test_a_page_opened_before_the_invoice_says_what_changed(office, site, bureau, technicien):
    """La fiche ouverte montrait « À facturer » ; la facture est notée entre-temps (D-671)."""
    work = _work(site, technicien, "Vanne fictive", BILLABLE, bureau)
    [shown] = office.get(reverse("worksites:detail", args=[site.number])).context["sheet"].extras
    _invoice(site, bureau)
    page = _classify(office, site, work, NOT_BILLABLE, seen=shown.seen).content.decode()
    assert f"classer ce travail « {INCLUDED_LABEL} »" in page
    work.refresh_from_db()
    assert work.state == BILLABLE


# La date de la facture (R38-5) --------------------------------------------------------------


def test_the_same_reference_keeps_the_date_of_the_invoice(clock, office, site, bureau, direction):
    _invoice(site, bureau)
    clock(LATER)
    assert services.set_invoice(site, "", actor=direction)
    clock(LAST)
    _invoice(site, direction, f" {INVOICE.lower()} ")
    assert timezone.localdate(site.invoiced_at) == FIRST and site.invoiced_by == bureau
    card = _text(_block(_page(office, "detail", site), 'id="suivi-financier"'))
    assert f"Facturé {INVOICE.lower()} · {FIRST:%d.%m.%Y}" in card
    # Une autre référence : une autre facture, du jour.
    services.set_invoice(site, "", actor=direction)
    _invoice(site, direction, "RE-ESSAI-2")
    assert timezone.localdate(site.invoiced_at) == LAST and site.invoiced_by == direction


def test_the_reference_put_back_does_not_swallow_what_came_meanwhile(
    clock, site, bureau, technicien
):
    """Référence effacée puis remise : un travail décidé entre-temps n'est pas dans la facture."""
    before = _work(site, technicien, "Vanne fictive", BILLABLE, bureau)
    _invoice(site, bureau)
    clock(LATER, 9)
    services.set_invoice(site, "", actor=bureau)
    clock(LATER)
    site.refresh_from_db()
    meanwhile = _work(site, technicien, "Fuite fictive", BILLABLE, bureau)
    clock(LAST)
    _invoice(site, bureau)
    for work, expected in ((before, extras.INCLUDED), (meanwhile, BILLABLE)):
        work.refresh_from_db()
        assert extras.reading(site, work) == expected, work.text


def test_a_new_invoice_takes_everything_to_invoice(clock, site, bureau, technicien):
    _invoice(site, bureau)
    clock(LATER)
    late = _work(site, technicien, "Fuite fictive", BILLABLE, bureau)
    assert extras.reading(site, late) == BILLABLE
    services.set_invoice(site, "", actor=bureau)
    clock(LAST)
    _invoice(site, bureau, "RE-ESSAI-2")
    late.refresh_from_db()
    assert extras.label(site, late) == "Compris dans la facture RE-ESSAI-2"


def test_a_corrected_reference_is_the_same_invoice(clock, site, bureau, direction, technicien):
    """Une faute de frappe corrigée : ni une nouvelle date, ni un travail de plus dans la facture.
    Effacée puis remise ensuite, elle retrouve encore sa première date."""
    _invoice(site, bureau)
    clock(LATER)
    late = _work(site, technicien, "Fuite fictive", BILLABLE, bureau)
    _invoice(site, direction, "RE-ESSAI-2")
    services.set_invoice(site, "", actor=direction)
    clock(LAST)
    _invoice(site, direction, "RE-ESSAI-2")
    late.refresh_from_db()
    assert extras.reading(site, late) == BILLABLE
    assert (timezone.localdate(site.invoiced_at), site.invoiced_by) == (FIRST, bureau)


def test_a_bexio_invoice_takes_only_what_its_draft_held(clock, site, bureau, technicien):
    sent = _work(site, technicien, "Vanne fictive", BILLABLE, bureau)
    clock(LATER)
    after = _work(site, technicien, "Fuite fictive", BILLABLE, bureau)
    clock(LAST)
    services.invoice_by_system(
        site, "RE-00031", prepared_by=bureau, prepared_at=_at(FIRST, 18), today=LAST
    )
    site.refresh_from_db()
    for work, expected in ((sent, extras.INCLUDED), (after, BILLABLE)):
        work.refresh_from_db()
        assert extras.reading(site, work) == expected, work.text


def test_the_field_never_reads_an_invoice(field, site, bureau, technicien):
    _work(site, technicien, "Vanne fictive", BILLABLE, bureau)
    _invoice(site, bureau)
    block = _extras_block(_page(field, "detail", site))
    assert "Vanne fictive" in block
    for word in ("facture", "Facture", INVOICE, "Compris"):
        assert word not in block, word


# Le devis et le budget d'heures (R38-2) -----------------------------------------------------


@pytest.fixture
def quoted(site, bureau):
    services.update_worksite(site, actor=bureau, quote_reference="DEV-ESSAI-1", hours_budget=80)
    site.refresh_from_db()
    return site


def _saved(site) -> tuple:
    site.refresh_from_db()
    return site.quote_reference, site.quote_amount, site.hours_budget


def _edit(site) -> str:
    return reverse("worksites:edit", args=[site.number])


@pytest.mark.parametrize(
    ("name", "value"),
    [("quote_reference", "DEV-ESSAI-2"), ("quote_amount", "15000"), ("hours_budget", "90")],
)
def test_the_quote_and_the_budget_no_longer_change_once_invoiced(
    office, quoted, bureau, name, value
):
    """Page ouverte avant la facture, envoyée après : refusée sous l'élément, rien n'est écrit ;
    le reste de la saisie est encore là, et le deuxième envoi l'enregistre."""
    data = opened(office, _edit(quoted))
    _invoice(quoted, bureau)
    before = _saved(quoted)
    response = office.post(_edit(quoted), data | {name: value, "name": "Villa Renommée"})
    assert response.status_code == 200
    assert response.context["form"].errors == {name: [services.SHEET_FROZEN]}
    page = response.content.decode()
    assert escape(services.SHEET_FROZEN) in page and "Villa Renommée" in page
    assert f'name="{name}"' not in page  # la valeur enregistrée, plus un champ
    assert _saved(quoted) == before and quoted.name == "Villa Facturée"
    again = {key: sent for key, sent in data.items() if f'name="{key}"' in page}
    again |= {"name": "Villa Renommée", "seen": response.context["form"]["seen"].value()}
    assert office.post(_edit(quoted), again).status_code == 302
    assert _saved(quoted) == before and quoted.name == "Villa Renommée"


def test_an_invoiced_sheet_shows_its_quote_and_keeps_the_rest_open(office, quoted, bureau):
    _invoice(quoted, bureau)
    before = _saved(quoted)
    page = office.get(_edit(quoted)).content.decode()
    text = _text(page)
    assert "DEV-ESSAI-1" in text and "CHF 12'000.00" in text and "80 h" in text
    assert services.SHEET_FROZEN in text
    for name in ("quote_reference", "quote_amount", "hours_budget"):
        assert f'name="{name}"' not in page, name
    data = {
        key: value
        for key, value in opened(office, _edit(quoted)).items()
        if f'name="{key}"' in page
    }
    data |= {"name": "Villa Renommée", "contact_name": "Concierge fictive"}
    assert office.post(_edit(quoted), data).status_code == 302
    assert _saved(quoted) == before
    assert (quoted.name, quoted.contact_name) == ("Villa Renommée", "Concierge fictive")


def test_the_quote_changes_again_once_the_reference_is_erased(quoted, bureau):
    _invoice(quoted, bureau)
    with pytest.raises(ValidationError) as refused:
        services.update_worksite(quoted, actor=bureau, quote_amount=Decimal("15000"))
    assert refused.value.message_dict == {"quote_amount": [services.SHEET_FROZEN]}
    # Une valeur renvoyée telle quelle n'est pas un changement.
    assert services.update_worksite(quoted, actor=bureau, quote_amount=Decimal("12000.00")) == []
    services.set_invoice(quoted, "", actor=bureau)
    assert services.update_worksite(quoted, actor=bureau, quote_amount=Decimal("15000"))
    assert _saved(quoted)[1] == Decimal("15000")
