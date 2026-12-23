"""Le bureau tient ses chantiers (US1) : création, fiche, étapes, liste, recherche, filtres ;
chaque adresse du bureau refuse le technicien (403)."""

import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.worksites import extras, files, services, sheets
from apps.worksites.models import Document, DocumentKind, ExtraWork, Step, Worksite
from tests import factories, pages
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db


def _detail(site, tab=""):
    url = reverse("worksites:detail", args=[site.number])
    return f"{url}?onglet={tab}" if tab else url


def test_office_creates_a_worksite(office, technicien):
    requester = factories.requester(name="Régie Création SA")
    building = factories.building(street="Rue de la Création", city="Testville")
    response = office.post(
        reverse("worksites:create"),
        {
            "name": "  Immeuble   des Tilleuls ",
            "requester_id": requester.pk,
            "building_id": building.pk,
            "quote_reference": "DEV-77",
            "quote_amount": "1200.50",
            "team": [technicien.pk],
        },
    )
    site = Worksite.objects.get()
    assert response.status_code == 302
    assert response["Location"] == _detail(site)
    assert re.fullmatch(r"CH-\d{4}-001", site.number)
    assert site.name == "Immeuble des Tilleuls"
    assert list(site.team.all()) == [technicien]
    page = office.get(_detail(site)).content.decode()
    assert "En préparation" in page and "Dates à fixer" in page and "0 %" in page
    assert "DEV-77" in page and "Régie Création SA" in page  # panneau du bureau
    assert AuditEntry.objects.filter(action="worksite.create", object_id=site.pk).exists()


def test_create_refuses_a_missing_client_and_a_negative_amount(office):
    response = office.post(
        reverse("worksites:create"),
        {
            "name": "Sans client",
            "quote_amount": "-5",
            "street": "Rue X",
            "number": "1",
            "postal_code": "1000",
            "city": "Testville",
        },
    )
    page = response.content.decode()
    assert response.status_code == 200
    assert "Indiquez le client." in page
    assert "Le montant du devis ne peut pas être négatif." in page
    assert not Worksite.objects.exists()


def test_edit_is_journaled_field_by_field(office, bureau):
    site = make.worksite(bureau)
    response = office.post(
        reverse("worksites:edit", args=[site.number]),
        {
            "name": "Villa Renommée",
            "requester_id": site.requester_id,
            "building_id": site.building_id,
            "quote_reference": make.QUOTE_REFERENCE,
            "quote_amount": str(make.QUOTE_AMOUNT),
        },
        follow=True,
    )
    assert "enregistré" in response.content.decode()
    entry = AuditEntry.objects.get(action="worksite.update", object_id=site.pk)
    assert (entry.field, entry.old_value, entry.new_value) == (
        "name",
        "Villa des Essais",
        "Villa Renommée",
    )
    history = office.get(_detail(site)).content.decode()
    assert "Villa Renommée" in history and "Historique" in history


def test_step_add_proposes_the_default_team(office, bureau, technicien, technicien_b):
    site = make.worksite(bureau, team=[technicien])
    form = office.get(reverse("worksites:step_add", args=[site.number])).content.decode()
    assert re.search(rf'value="{technicien.pk}"[^>]*checked', form)
    assert not re.search(rf'value="{technicien_b.pk}"[^>]*checked', form)
    today = make.today()
    response = office.post(
        reverse("worksites:step_add", args=[site.number]),
        {
            "label": "Colonnes",
            "start_date": today.isoformat(),
            "end_date": (today + timedelta(days=3)).isoformat(),
            "team": [technicien.pk, technicien_b.pk],
        },
    )
    assert response.status_code == 302
    step = Step.objects.get(worksite=site)
    assert set(step.team.all()) == {technicien, technicien_b}


def test_step_add_leaves_out_a_member_who_left(office, bureau, technicien, technicien_b):
    """Un membre de l'équipe par défaut désactivé n'est ni proposé ni coché : l'envoi de la
    page telle quelle crée l'étape avec les autres."""
    site = make.worksite(bureau, team=[technicien, technicien_b])
    technicien_b.is_active = False
    technicien_b.save(update_fields=["is_active"])
    form = office.get(reverse("worksites:step_add", args=[site.number])).content.decode()
    checked = [int(pk) for pk in re.findall(r'value="(\d+)"[^>]*checked', form)]
    assert checked == [technicien.pk]
    assert f'value="{technicien_b.pk}"' not in form
    today = make.today()
    response = office.post(
        reverse("worksites:step_add", args=[site.number]),
        {
            "label": "Colonnes",
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
            "team": checked,
        },
    )
    assert response.status_code == 302
    assert set(Step.objects.get(worksite=site).team.all()) == {technicien}


def test_step_dates_in_the_wrong_order_are_refused(office, bureau):
    site = make.worksite(bureau)
    today = make.today()
    response = office.post(
        reverse("worksites:step_add", args=[site.number]),
        {
            "label": "Colonnes",
            "start_date": today.isoformat(),
            "end_date": (today - timedelta(days=1)).isoformat(),
        },
    )
    assert "La fin de l&#x27;étape ne peut pas précéder son début." in response.content.decode()
    assert not Step.objects.exists()


def test_steps_are_numbered_by_their_dates(office, bureau):
    site = make.worksite(bureau)
    today = make.today()
    make.step(site, bureau, label="Finitions", start=today + timedelta(days=10))
    make.step(site, bureau, label="Dépose", start=today)
    page = office.get(_detail(site)).content.decode()
    first = page.index("Dépose")
    assert first < page.index("Finitions")
    assert re.search(
        r"Étape 1<span class=\"visually-hidden\"> sur 2</span></span> "
        r"<span class=\"ws-step-label\">Dépose",
        page,
    )


def test_step_remove_view(office, bureau):
    site = make.worksite(bureau)
    step = make.step(site, bureau)
    response = office.post(
        reverse("worksites:step_remove", args=[site.number, step.pk]), follow=True
    )
    assert "retirée" in response.content.decode()
    step.refresh_from_db()
    assert step.removed_at is not None


def test_list_search_and_filters(office, bureau):
    today = make.today()
    running = make.worksite(bureau, name="Villa Courante")
    make.step(running, bureau, start=today - timedelta(days=1), end=today + timedelta(days=2))
    make.worksite(bureau, name="Maison Future")
    url = reverse("worksites:list")
    page = office.get(url).content.decode()
    assert "Villa Courante" in page and "Maison Future" in page
    assert page.index("Villa Courante") < page.index("Maison Future")  # en cours d'abord
    page = office.get(url, {"etat": "en-cours"}).content.decode()
    assert "Villa Courante" in page and "Maison Future" not in page
    page = office.get(url, {"etat": "preparation"}).content.decode()
    assert "Villa Courante" not in page and "Maison Future" in page
    for query in ("courante", running.number, "Chantier Essai", make.STREET, make.CITY):
        page = office.get(url, {"etat": "tous", "q": query}).content.decode()
        assert "Villa Courante" in page, query
    page = office.get(url, {"q": "introuvable"}).content.decode()
    assert "Aucun chantier ne correspond" in page
    page = office.get(url, {"etat": "nimporte"}).content.decode()
    assert 'href="?etat=actifs" aria-current="page"' in page


OFFICE_ONLY = [
    ("worksites:create", "get", False),
    ("worksites:edit", "get", True),
    ("worksites:cancel", "post", True),
    ("worksites:restore", "post", True),
    ("worksites:invoice", "post", True),
    ("worksites:step_add", "get", True),
    ("worksites:document_add", "get", True),
]


@pytest.mark.parametrize(("name", "method", "with_number"), OFFICE_ONLY)
def test_technician_is_refused_every_office_address(
    login_client, bureau, technicien, name, method, with_number
):
    site = make.worksite(bureau, team=[technicien])
    url = reverse(name, args=[site.number]) if with_number else reverse(name)
    response = getattr(login_client(technicien), method)(url)
    assert response.status_code == 403


def test_technician_posts_to_office_forms_change_nothing(login_client, bureau, technicien, media):
    site = make.worksite(bureau, team=[technicien])
    step = make.step(site, bureau, team=[technicien])
    document = files.add_document(
        site,
        test_files.pdf("plan.pdf"),
        actor=bureau,
        kind=DocumentKind.PLAN,
        label="",
        has_prices=False,
        team_visible=True,
    )
    work = extras.add(site, actor=technicien, text="Travail fictif de l'équipe")
    requester = factories.requester(name="Régie Intruse SA")
    building = factories.building(street="Rue Intruse", city="Testville")
    number, today = site.number, make.today().isoformat()
    posts = [
        (
            reverse("worksites:create"),
            {"name": "Intrus", "requester_id": requester.pk, "building_id": building.pk},
        ),
        (
            reverse("worksites:edit", args=[number]),
            {"name": "Renommé", "requester_id": requester.pk, "building_id": building.pk},
        ),
        (reverse("worksites:cancel", args=[number]), {}),
        (reverse("worksites:restore", args=[number]), {}),
        (reverse("worksites:invoice", args=[number]), {"invoice_reference": "FA-1"}),
        (
            reverse("worksites:step_add", args=[number]),
            {"label": "Intruse", "start_date": today, "end_date": today, "team": [technicien.pk]},
        ),
        (
            reverse("worksites:step_edit", args=[number, step.pk]),
            {"label": "Renommée", "start_date": today, "end_date": today},
        ),
        (reverse("worksites:step_remove", args=[number, step.pk]), {}),
        (
            reverse("worksites:document_add", args=[number]),
            {"uploads": test_files.pdf("intrus.pdf"), "is_plan": "on", "visibility": "equipe"},
        ),
        (
            reverse("worksites:document_edit", args=[number, document.pk]),
            {"label": "Intrus", "has_prices": "on"},
        ),
        (reverse("worksites:document_remove", args=[number, document.pk]), {}),
        (reverse("worksites:extra_classify", args=[number, work.pk]), {"state": "billable"}),
    ]
    client = login_client(technicien)  # sa connexion est au journal, avant le compte
    stored = sorted(test_files.stored_files(media))
    journal = AuditEntry.objects.count()
    for url, data in posts:
        assert client.post(url, data).status_code == 403, url
    assert AuditEntry.objects.count() == journal
    assert sorted(test_files.stored_files(media)) == stored
    assert Worksite.objects.count() == 1 and Step.objects.count() == 1
    site.refresh_from_db()
    assert (site.name, site.cancelled_at, site.invoice_reference) == ("Villa des Essais", None, "")
    step.refresh_from_db()
    assert (step.label, step.removed_at) == ("Gros œuvre", None)
    assert Document.objects.count() == 1
    document.refresh_from_db()
    assert (document.removed_at, document.has_prices, document.label) == (None, False, "")
    work.refresh_from_db()
    assert (work.state, work.classified_at) == ("to_classify", None)


def test_office_rows_show_the_client(office, bureau):
    """Le client derrière son icône de personne et son mot pour les lecteurs d'écran (B-G16)."""
    make.worksite(bureau, name="Villa Client")
    page = office.get(reverse("worksites:list")).content.decode()
    assert (
        '<span class="ws-row-client i-user"><span class="visually-hidden">Client :</span> '
        f'<span class="ws-row-client-name">{make.CLIENT}</span></span>'
    ) in page


def test_the_list_counts_its_worksites_and_names_the_active_filter(office, bureau):
    """C-G5 et C-G6 : « Actifs » (décision 23) et le total au-dessus de la liste ; chaque
    filtre dit aussi son nombre (lot L2, décision 16)."""
    make.worksite(bureau, name="Villa Une")
    page = office.get(reverse("worksites:list")).content.decode()
    assert '<a href="?etat=actifs" aria-current="page">Actifs (1)</a>' in page
    assert '<p class="ws-count" id="ws-count">1 chantier</p>' in page
    make.worksite(bureau, name="Villa Deux")
    page = office.get(reverse("worksites:list")).content.decode()
    assert '<p class="ws-count" id="ws-count">2 chantiers</p>' in page


def test_each_row_names_the_step_to_follow(office, field, bureau, technicien, monkeypatch):
    """C-G6 : l'étape à suivre, son rang et sa fin (ou son début) ; pour tous, sans prix."""
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 15, 9, 0, tzinfo=UTC))
    running = make.worksite(bureau, name="Villa Suit", team=[technicien])
    first = make.step(
        running, bureau, label="Dépose", start=date(2026, 12, 7), end=date(2026, 12, 11)
    )
    make.finish(first, bureau)
    make.step(
        running,
        bureau,
        label="Colonnes",
        start=date(2026, 12, 14),
        end=date(2026, 12, 24),
        team=[technicien],
    )
    coming = make.worksite(bureau, name="Villa Prochaine")
    make.step(coming, bureau, label="Chape", start=date(2026, 12, 21), end=date(2026, 12, 23))
    page = office.get(reverse("worksites:list")).content.decode()
    assert '<span class="ws-row-focus">Étape 2 sur 2 : Colonnes, jusqu&#x27;au 24.12</span>' in page
    assert '<span class="ws-row-focus">Étape 1 sur 1 : Chape, dès le 21.12</span>' in page
    assert "ws-row-late" not in page
    mine = field.get(reverse("worksites:list")).content.decode()  # la sienne (R39-3, D-802)
    own = '<span class="ws-row-focus">Votre étape : Colonnes, du 14.12 au 24.12</span>'
    assert own in mine.replace("\u00a0", " ")
    pages.assert_absent(mine, ("CHF", "Devis", "facturer", "Facture"))


def test_a_late_worksite_says_so_on_the_list_and_the_sheet(office, bureau, monkeypatch):
    """Lot L5 (C-B1, C-G6) : la liste et la fiche nomment l'étape en retard, sa fin prévue et
    le retard en jours."""
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 15, 9, 0, tzinfo=UTC))
    site = make.worksite(bureau, name="Villa Retard")
    make.step(site, bureau, label="Colonnes", start=date(2026, 12, 7), end=date(2026, 12, 11))
    page = office.get(reverse("worksites:list")).content.decode()
    assert '<span class="status status--late ws-state">En retard</span>' in page
    assert '<span class="ws-row-focus">Étape 1 sur 1 : Colonnes</span>' in page
    late = "Fin prévue le 11.12, 4 jours de retard"
    assert f'<span class="ws-row-late i-alert">{late}</span>' in page
    sheet = office.get(_detail(site)).content.decode()
    assert '<span class="status status--late ws-state ws-state--running">En retard</span>' in sheet
    late = "En retard : Colonnes, fin prévue le 11.12.2026 (4 jours de retard)."
    assert f'<li class="ws-outlook-late i-alert">{late}</li>' in sheet


def test_the_office_reads_each_finish_and_reopening(office, bureau, technicien):
    site = make.worksite(bureau, team=[technicien])
    step = make.step(site, bureau, label="Colonnes", team=[technicien])
    make.finish(step, technicien)
    services.reopen_step(step, actor=bureau)
    page = office.get(_detail(site)).content.decode()
    history = page[page.index("Historique") :]
    assert "Étape terminée" in history and "Étape rouverte" in history
    assert "Tom Terrain" in history


def test_cancel_restore_and_step_removal_are_journaled(office, bureau):
    site = make.worksite(bureau)
    step = make.step(site, bureau)
    office.post(reverse("worksites:step_remove", args=[site.number, step.pk]))
    office.post(reverse("worksites:cancel", args=[site.number]))
    office.post(reverse("worksites:restore", args=[site.number]))
    entries = AuditEntry.objects.filter(
        action__in=["worksite.step_remove", "worksite.cancel", "worksite.restore"]
    ).order_by("pk")
    assert [(entry.action, entry.object_id) for entry in entries] == [
        ("worksite.step_remove", str(step.pk)),
        ("worksite.cancel", str(site.pk)),
        ("worksite.restore", str(site.pk)),
    ]


def test_technician_is_refused_step_management(login_client, bureau, technicien):
    site = make.worksite(bureau, team=[technicien])
    step = make.step(site, bureau, team=[technicien])
    client = login_client(technicien)
    for name in ("worksites:step_edit", "worksites:step_remove"):
        assert client.post(reverse(name, args=[site.number, step.pk])).status_code == 403
    step.refresh_from_db()
    assert step.removed_at is None


def test_cancelled_worksite_is_read_only_until_restored(office, bureau):
    site = make.worksite(bureau)
    office.post(reverse("worksites:cancel", args=[site.number]))
    page = office.get(_detail(site)).content.decode()
    assert "Chantier annulé" in page and "Réactiver le chantier" in page
    assert "Ajouter des photos" not in page and "Modifier la fiche" not in page
    response = office.get(reverse("worksites:photo_add", args=[site.number]), follow=True)
    assert "annulé" in response.content.decode()
    office.post(reverse("worksites:restore", args=[site.number]))
    assert "Ajouter des photos" in office.get(_detail(site)).content.decode()


# Travaux supplémentaires au bureau (lot F7, US2 ; T016, T017) ---------------------------------

EXTRA_TEXT = "Remplacement d'une vanne d'arrêt"


def _extras_block(page):
    return page[page.index('id="ws-extras-title"') :]


def test_the_office_reads_states_and_classifies(office, bureau, technicien):
    site = make.worksite(bureau, team=[technicien])
    work = extras.add(site, actor=technicien, text=EXTRA_TEXT)
    block = _extras_block(office.get(_detail(site)).content.decode())
    assert '<span class="status status--warn">À décider</span>' in block
    excerpt = escape(extras.excerpt(EXTRA_TEXT))
    # Un verbe : le bouton ne se lit pas comme un état (R35-3).
    for label in ("Classer à facturer", "Classer non facturable"):
        name = f'{label}<span class="visually-hidden"> : {excerpt}</span>'
        assert name in block, label
    assert "Compris dans la facture" not in block  # pas de facture
    extras.classify(work, "billable", actor=bureau)
    block = _extras_block(office.get(_detail(site)).content.decode())
    # « À facturer » en vert-jaune, comme la tuile de l'accueil (rang 21, décision 19 précisée).
    assert '<span class="status status--due">À facturer</span>' in block
    assert "Classer à facturer<span" not in block  # déjà son état
    assert "Classer non facturable<span" in block
    assert "Retirer<span" in block  # le bureau retire tant que ce n'est pas facturé


def test_an_invoiced_site_writes_the_refusal_only_for_a_settled_work(office, bureau, technicien):
    """Un travail noté après la facture se classe ou se retire encore ; la phrase ne paraît que
    si un travail est figé avec elle (R38-5, D-673)."""
    site = make.worksite(bureau, team=[technicien])
    step = make.step(site, bureau, team=[technicien])
    before = extras.add(site, actor=technicien, text="Vanne fictive")
    make.finish(step, bureau)
    services.set_invoice(site, "FA-ESSAI-3", actor=bureau)
    after = extras.add(site, actor=technicien, text=EXTRA_TEXT)
    block = _extras_block(office.get(_detail(site)).content.decode())
    assert escape(extras.INVOICED) not in block
    assert "Noté après la facture" in block and block.count("Retirer<span") == 2
    services.set_invoice(site, "", actor=bureau)
    extras.classify(before, "billable", actor=bureau)
    extras.classify(after, "not_billable", actor=bureau)
    services.set_invoice(site, "FA-ESSAI-4", actor=bureau)
    block = _extras_block(office.get(_detail(site)).content.decode())
    assert escape(extras.INVOICED) in block
    assert "fin-classify" not in block and "Retirer<span" not in block


def test_the_field_view_of_a_work_has_none_of_the_office_fields(
    login_client, office, bureau, technicien
):
    site = make.worksite(bureau, team=[technicien])
    extras.add(site, actor=technicien, text=EXTRA_TEXT)
    [mine] = office.get(_detail(site)).context["sheet"].extras
    assert type(mine) is sheets.OfficeExtraWorkView and mine.state == "to_classify"
    [theirs] = login_client(technicien).get(_detail(site)).context["sheet"].extras
    assert type(theirs) is sheets.ExtraWorkView
    for name in ("state", "state_label", "reference", "note", "choices", "classify_url"):
        assert not hasattr(theirs, name), name


def test_the_history_reads_each_gesture_on_a_work(office, bureau, technicien):
    site = make.worksite(bureau, team=[technicien])
    work = extras.add(site, actor=technicien, text=EXTRA_TEXT)
    extras.classify(work, "billable", actor=bureau)
    extras.classify(work, "not_billable", actor=bureau)
    extras.remove(work, actor=bureau)
    page = office.get(_detail(site)).content.decode()
    text = escape(EXTRA_TEXT)
    assert f"Travail supplémentaire noté : {text}" in page
    assert f"Travail supplémentaire « {text} » classé : À décider → À facturer" in page
    assert f"Travail supplémentaire « {text} » classé : À facturer → Non facturable" in page
    assert f"Travail supplémentaire retiré : {text}" in page
    assert ExtraWork.objects.get().removed_at is not None


def test_a_finished_worksite_reads_in_green_with_its_check(office, bureau, monkeypatch):
    """Décision 19 du plan du bureau (lot L5, C-G15) : « Terminé » en vert comme l'étape
    terminée ; l'icône suit l'état (classe ws-state--finished), jamais la couleur seule."""
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 15, 9, 0, tzinfo=UTC))
    site = make.worksite(bureau, name="Villa Finie")
    step = make.step(site, bureau, label="Tout", start=date(2026, 12, 7), end=date(2026, 12, 11))
    make.finish(step, bureau)
    sheet = office.get(_detail(site)).content.decode()
    assert '<span class="status status--ok ws-state ws-state--finished">Terminé</span>' in sheet
    rows = office.get(reverse("worksites:list"), {"etat": "termines"}).content.decode()
    assert '<span class="status status--ok ws-state">Terminé</span>' in rows


def _people_card(page: str) -> str:
    card = page[page.index('id="ws-people-title"') :]
    return card[: card.index("</section>")]


def test_the_client_name_leads_to_its_sheet(office, bureau):
    """Relecture iOS R-140 (D-539) : dans « Client et équipe », le nom du client mène à sa fiche,
    comme le demandeur d'une intervention."""
    site = make.worksite(bureau)
    card = _people_card(office.get(_detail(site)).content.decode())
    link = reverse("directory:requester", args=[site.requester_id])
    assert f'<dd><a href="{link}">{escape(site.requester.name)}</a>' in card


def test_a_deactivated_person_is_named_so_where_the_office_chooses(
    office, bureau, technicien, technicien_b
):
    """Lot des employés (« Encore à son nom ») : un responsable ou un membre de l'équipe par
    défaut dont le compte est désactivé est écrit « (compte désactivé) » dans « Modifier le
    chantier » et dans « Client et équipe », comme le conducteur d'un véhicule (D-539)."""
    site = make.worksite(bureau, team=[technicien, technicien_b], manager=technicien)
    type(technicien).objects.filter(pk=technicien.pk).update(is_active=False)
    name = escape(technicien.display_name)
    page = office.get(reverse("worksites:edit", args=[site.number])).content.decode()
    assert re.search(rf">{re.escape(name)} \(compte désactivé\)</option>", page)
    assert re.search(rf"{re.escape(name)} \(compte désactivé\)\s*</label>", page)
    assert f"{escape(technicien_b.display_name)} (compte désactivé)" not in page
    card = _people_card(office.get(_detail(site)).content.decode())
    assert f"<dd>{name} (compte désactivé)</dd>" in card
    assert f"{name} (compte désactivé), " in card or f", {name} (compte désactivé)" in card


def test_the_hours_budget_help_names_the_hours_card(office):
    """Relecture iPad R-124 (D-539) : la comparaison est dans la carte « Heures »."""
    page = office.get(reverse("worksites:create")).content.decode()
    assert "En heures entières. La carte « Heures » du chantier le compare aux heures faites." in (
        page
    )
    assert "« Suivi financier » le compare" not in page


def _sections(page: str) -> dict[str, str]:
    """Chaque section du formulaire d'un chantier, par sa légende, jusqu'à la section suivante
    (l'équipe est elle-même un groupe de cases dans un fieldset)."""
    found = {}
    for part in page.split('<fieldset class="section')[1:]:
        found[re.search(r"<legend>([^<]+)</legend>", part).group(1)] = part
    return found


@pytest.mark.parametrize("editing", [False, True], ids=["nouveau", "modifier"])
def test_the_hours_budget_sits_with_the_team_and_the_dates_come_from_the_steps(
    office, bureau, editing
):
    """C-G10 (décision 23), point 13 de f4 dans « décidé contre fait » : le budget d'heures sous
    « Équipe », « équipe » partout au lieu de « intervenants », et la fiche dit d'où viennent
    les dates."""
    url = reverse("worksites:create")
    if editing:
        url = reverse("worksites:edit", args=[make.worksite(bureau, name="Villa Budget").number])
    page = office.get(url).content.decode()
    sections = _sections(page)
    assert 'name="hours_budget"' in sections["Équipe"]
    assert 'name="hours_budget"' not in sections["Devis"]
    assert "Réservé au bureau : jamais montré à l&#x27;équipe." in sections["Devis"] or (
        "Réservé au bureau : jamais montré à l'équipe." in sections["Devis"]
    )
    assert "Les dates viennent des étapes." in sections["Chantier"]
    assert "intervenant" not in page.split('<form method="post" class="request-form ws-form"')[1]


def test_the_hourly_cost_is_the_same_for_the_whole_team(login_client, direction):
    """C-G10 : « équipe » au lieu de « intervenants » dans Paramètres aussi."""
    page = login_client(direction).get(reverse("hourly_cost:settings")).content.decode()
    assert "Un seul montant, le même pour toute l&#x27;équipe." in page or (
        "Un seul montant, le même pour toute l'équipe." in page
    )
    assert "intervenants" not in page


def test_the_team_is_listed_as_it_is_written_first_name_first(
    office, bureau, technicien, technicien_b, make_user
):
    """C-G9, point 14 de f4 dans « décidé contre fait » : les cases de l'équipe d'un chantier et
    d'une étape, et l'équipe écrite sur la fiche, rangées comme on les lit, prénom d'abord."""
    alain = make_user("alain.test", role="technicien", first_name="Alain", last_name="Zimmer")
    site = make.worksite(bureau, name="Villa Ordre", team=[technicien, technicien_b, alain])
    written = ["Alain Zimmer", "Lou Lavabo", "Tom Terrain"]  # par nom : Lavabo, Terrain, Zimmer

    def order(url: str) -> list[str]:
        page = office.get(url).content.decode()
        team = page[page.index('name="team"') :]  # les cases, après le responsable
        return sorted(written, key=team.index)

    assert order(reverse("worksites:edit", args=[site.number])) == written
    assert order(reverse("worksites:step_add", args=[site.number])) == written
    assert sheets.team_names([technicien, technicien_b, alain]) == ", ".join(written)


def test_the_worksite_number_stays_whole_in_the_edit_title(office, bureau):
    """« Modifier le chantier CH-2026-⏎010 » au téléphone : le numéro passe entier à la ligne,
    avec la classe « nobr » des fiches d'intervention (filtre « whole_numbers », D-408)."""
    site = make.worksite(bureau)
    page = office.get(reverse("worksites:edit", args=[site.number])).content.decode()
    title = f'Modifier le chantier <span class="nobr">{site.number}</span>'
    assert f'<h1 class="i-helmet"><span>{title}</span></h1>' in page
    css = (Path(__file__).resolve().parents[2] / "apps/core/static/core/site.css").read_text(
        encoding="utf-8"
    )
    assert "h1 .nobr { white-space: nowrap; }" in css
