"""Les chantiers du sous-traitant (spec 018, T027 ; FR-013, FR-014, FR-015 ; revue R2 et T12).

Ses chantiers : l'équipe d'une étape non retirée d'un chantier non annulé, étape terminée
comprise ; jamais par le responsable ni par l'équipe par défaut (le bureau ne peut pas les lui
donner : posés ici en base). Liste et fiche du terrain, sans « Annulés », client, montant,
panneau du bureau ni documents de l'immeuble ; pas plus de lectures que chez le technicien.
Données fictives.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.worksites import extras as extra_works
from apps.worksites import services as worksite_services
from apps.worksites.access import worksites_visible_to
from tests import factories, pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

LIST = "/chantiers/"
EMPTY = "Aucun chantier pour l'instant : le bureau vous ajoutera à une étape."
HIDDEN = (
    *make.QUOTE_AMOUNT_TEXTS,
    make.QUOTE_REFERENCE,
    make.CLIENT,
    "À facturer",
    "Facturé",
    "Historique",
    "Devis",
)


def detail(site, tab: str = "") -> str:
    url = reverse("worksites:detail", args=[site.number])
    return f"{url}?onglet={tab}" if tab else url


def test_his_worksites_are_those_of_his_steps(bureau, subcontractor):
    mine = make.worksite(bureau, name="Villa Une")
    done = make.worksite(bureau, name="Villa Deux")
    other = make.worksite(bureau, name="Villa Trois")
    make.step(mine, bureau, team=[subcontractor])
    make.finish(make.step(done, bureau, team=[subcontractor]), bureau)
    make.step(other, bureau)
    assert set(worksites_visible_to(subcontractor)) == {mine, done}


def test_manager_or_default_team_alone_gives_nothing(bureau, subcontractor):
    site = make.worksite(bureau, name="Villa Une")
    site.manager = subcontractor
    site.save(update_fields=["manager"])
    site.team.add(subcontractor)
    assert not worksites_visible_to(subcontractor).exists()


def test_a_removed_step_or_a_cancelled_worksite_is_lost(bureau, subcontractor):
    removed = make.worksite(bureau, name="Villa Une")
    cancelled = make.worksite(bureau, name="Villa Deux")
    worksite_services.remove_step(make.step(removed, bureau, team=[subcontractor]), actor=bureau)
    make.step(cancelled, bureau, team=[subcontractor])
    worksite_services.cancel(cancelled, actor=bureau)
    assert not worksites_visible_to(subcontractor).exists()


def test_an_ended_access_opens_no_worksite(bureau, firm):
    ended = factories.subcontractor(firm, ends_on=timezone.localdate() - timedelta(days=1))
    make.step(make.worksite(bureau), bureau, team=[ended])
    assert not worksites_visible_to(ended).exists()


def test_the_list_is_the_field_list(subcontractor_client, bureau, subcontractor):
    site = make.worksite(bureau, name="Villa Une")
    make.step(site, bureau, label="Carrelage", team=[subcontractor])
    make.worksite(bureau, name="Villa Trois")
    page = subcontractor_client.get(LIST).content.decode()
    assert "Villa Une" in page and "Villa Trois" not in page
    assert "Nouveau chantier" not in page and "Annulés" not in page
    assert "section-tabs" not in page
    pages.assert_absent(page, HIDDEN, LIST)


def test_without_a_step_the_list_says_what_to_expect(subcontractor_client):
    page = subcontractor_client.get(LIST).content.decode().replace("&#x27;", "'")
    assert EMPTY in page


def test_the_record_is_the_field_record(subcontractor_client, bureau, subcontractor, technicien):
    site = make.worksite(bureau, name="Villa Une", team=[technicien])
    make.step(site, bureau, label="Carrelage", team=[subcontractor])
    factories.document(bureau, building=site.building, label="Notice", team_visible=True)
    for tab in ("", "etapes", "photos", "plans", "documents"):
        response = subcontractor_client.get(detail(site, tab))
        assert response.status_code == 200, tab
        page = response.content.decode()
        assert tab not in ("", "etapes") or "Carrelage" in page, tab
        for marker in make.OFFICE_MARKERS:
            assert marker not in page, (tab, marker)
        # Un document de l'immeuble, même montré à l'équipe : ni compté ni listé pour lui (R52-4).
        assert "Documents (0)" in page and "Notice" not in page and "Immeuble" not in page, tab
        pages.assert_absent(page, HIDDEN, tab)


def test_no_extra_work_reaches_him(subcontractor_client, bureau, subcontractor, technicien):
    """Travaux supplémentaires (lot F7) : de la facturation ; ni leur texte ni « Travaux
    supplémentaires » sur sa fiche, et leur ajout est refusé (lot F11, FR-009)."""
    site = make.worksite(bureau, name="Villa Une", team=[technicien])
    make.step(site, bureau, label="Carrelage", team=[subcontractor])
    extra_works.add(site, actor=technicien, text="Vanne en plus 4821")
    add_url = reverse("worksites:extra_add", args=[site.number])
    for tab in ("", "etapes"):
        page = subcontractor_client.get(detail(site, tab)).content.decode()
        assert "Vanne en plus 4821" not in page, tab
        assert add_url not in page, tab
    assert subcontractor_client.get(add_url).status_code == 403


def _reads(client, url) -> int:
    client.get(url)  # première visite : la session s'écrit une fois
    with CaptureQueriesContext(connection) as queries:
        assert client.get(url).status_code == 200, url
    return len(queries)


def test_no_more_reads_than_the_technician(login_client, bureau, technicien, subcontractor):
    site = make.worksite(bureau, name="Villa Une")
    make.step(site, bureau, label="Colonnes", team=[technicien, subcontractor])
    make.step(site, bureau, label="Carrelage", team=[subcontractor])
    field, sub = login_client(technicien), login_client(subcontractor)
    for url in (LIST, detail(site), detail(site, "photos"), detail(site, "plans")):
        assert _reads(sub, url) <= _reads(field, url), url


def test_his_list_names_the_step_to_follow_and_never_an_amount(
    subcontractor_client, bureau, subcontractor, monkeypatch
):
    """Lot L5 (C-G6, C-G17) : l'étape à suivre sur sa liste, sans prix ni facturation ; le
    formulaire d'acompte (devis, déjà versé, reste) lui reste refusé."""
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 15, 9, 0, tzinfo=UTC))
    site = make.worksite(bureau, name="Villa Une")
    make.step(
        site,
        bureau,
        label="Carrelage",
        team=[subcontractor],
        start=date(2026, 12, 14),
        end=date(2026, 12, 18),
    )
    page = subcontractor_client.get(LIST).content.decode()
    own = '<span class="ws-row-focus">Votre étape : Carrelage, du 14.12 au 18.12</span>'
    assert own in page.replace("\u00a0", " ")
    pages.assert_absent(page, (*HIDDEN, "CHF", "déjà versé"), LIST)
    form = subcontractor_client.get(reverse("worksites:deposit_add", args=[site.number]))
    assert form.status_code == 403
    pages.assert_absent(form.content.decode(), (*HIDDEN, "CHF", "déjà versé"), "acompte")
