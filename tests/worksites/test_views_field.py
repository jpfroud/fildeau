"""L'équipe suit son chantier au téléphone (US2, D-221) : ses chantiers seulement ; fin,
rappel sans photo et réouverture ; photos et observations ; jamais le devis, le client, la
facturation ni le journal."""

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.notifications.models import Notification
from apps.worksites import extras, files, services, sheets
from apps.worksites.models import (
    Document,
    DocumentKind,
    ExtraWork,
    Observation,
    Photo,
    Step,
)
from tests import files as test_files
from tests import pages
from tests.worksites import make

# Champs de la vue du bureau d'un travail supplémentaire, jamais dans celle du terrain (D-330).
OFFICE_ONLY_FIELDS = (
    "state",
    "state_label",
    "reference",
    "note",
    "choices",
    "classify_url",
    "tone",
)

pytestmark = pytest.mark.django_db
SITE_CSS = Path(__file__).resolve().parents[2] / "apps" / "core" / "static" / "core" / "site.css"


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, team=[technicien])


@pytest.fixture
def step(site, bureau, technicien):
    return make.step(site, bureau, label="Colonnes", team=[technicien])


def _detail(site, tab=""):
    url = reverse("worksites:detail", args=[site.number])
    return f"{url}?onglet={tab}" if tab else url


def test_list_shows_only_his_worksites(field, site, bureau):
    other = make.worksite(bureau, name="Chantier d'un autre")
    page = field.get(reverse("worksites:list")).content.decode()
    assert site.name in page and other.name not in page
    assert "Nouveau chantier" not in page and "Annulés" not in page
    assert field.get(_detail(other)).status_code == 404


def test_detail_has_no_office_data(field, site, step, bureau):
    page = field.get(_detail(site)).content.decode()
    assert site.name in page and step.label in page
    for marker in make.OFFICE_MARKERS:
        assert marker not in page, marker
    assert "Historique" not in page
    assert make.CLIENT not in page


def test_finish_without_photo_shows_the_reminder(field, site, step):
    url = reverse("worksites:step_done", args=[site.number, step.pk])
    response = field.post(url)
    page = response.content.decode()
    assert response.status_code == 200
    assert "Étape sans photo" in page and "Terminer quand même" in page
    step.refresh_from_db()
    assert step.done_at is None
    response = field.post(url, {"sans_photo": "1"}, follow=True)
    assert "Étape « Colonnes » terminée." in response.content.decode()
    step.refresh_from_db()
    assert step.done_at is not None


def test_finish_with_a_photo_and_reopen(field, site, step, technicien):
    make.photo(site, technicien, step_=step)
    field.post(reverse("worksites:step_done", args=[site.number, step.pk]))
    step.refresh_from_db()
    assert step.done_at is not None and step.done_by == technicien
    response = field.post(
        reverse("worksites:step_reopen", args=[site.number, step.pk]), follow=True
    )
    assert "rouverte" in response.content.decode()
    step.refresh_from_db()
    assert step.done_at is None


def test_another_team_may_not_finish_the_step(login_client, site, step, technicien_b):
    site.team.add(technicien_b)  # voit le chantier, pas dans l'équipe de l'étape
    client = login_client(technicien_b)
    assert client.get(_detail(site)).status_code == 200
    for name in ("worksites:step_done", "worksites:step_reopen"):
        response = client.post(reverse(name, args=[site.number, step.pk]), {"sans_photo": "1"})
        assert response.status_code == 403
    page = client.get(_detail(site)).content.decode()
    assert "Terminer<span" not in page


def _step_block(page, step_):
    start = page.index(f'id="etape-{step_.pk}"')
    return page[start : page.index("</li>", start)]


def test_only_the_working_step_has_its_own_button(field, office, site, bureau, technicien):
    """Comme la maquette s1-10 (D-803) : l'étape en cours a « Terminer » sur sa ligne ; une étape
    terminée ou à venir n'a que « ⋯ », avec « Rouvrir » ou « Terminer », au terrain comme au
    bureau."""
    done = make.step(site, bureau, label="Dépose", team=[technicien])
    make.finish(done, technicien)
    current = make.step(site, bureau, label="Colonnes", team=[technicien])
    later = make.step(site, bureau, label="Finitions", start=make.workday(7), team=[technicien])
    for client in (field, office):
        page = client.get(_detail(site)).content.decode()
        done_block, current_block, later_block = (
            _step_block(page, step_) for step_ in (done, current, later)
        )
        assert 'class="secondary i-refresh">Rouvrir<' in done_block
        assert 'class="secondary i-check">Terminer<' in later_block
        for quiet in (done_block, later_block):
            assert "ws-step-bar" not in quiet and "ws-done" not in quiet
        assert "ws-step-bar" in current_block
        assert 'class="ws-done i-check">Terminer<' in current_block
        assert f"?etape={current.pk}" in current_block


def test_invoiced_refusal_never_names_the_invoice(field, site, step, bureau, technicien):
    make.finish(step, technicien)
    services.set_invoice(site, "FA-31", actor=bureau)
    response = field.post(
        reverse("worksites:step_reopen", args=[site.number, step.pk]), follow=True
    )
    page = response.content.decode()
    assert "Ce chantier est terminé : ses étapes ne changent plus." in page
    pages.assert_absent(page, "factur", ignore_case=True)


def test_photos_are_added_to_a_step(field, site, step):
    response = field.post(
        reverse("worksites:photo_add", args=[site.number]),
        {
            "step": step.pk,
            "gallery": [
                test_files.image("a.png"),
                test_files.image("b.jpg", fmt="JPEG"),
            ],
        },
        follow=True,
    )
    assert "2 photos ajoutées à l&#x27;étape « Colonnes »." in response.content.decode()
    photos = Photo.objects.filter(step=step)
    assert photos.count() == 2
    assert all(photo.file.name.startswith("chantiers/photos/") for photo in photos)


def test_a_damaged_photo_is_refused(field, site):
    response = field.post(
        reverse("worksites:photo_add", args=[site.number]),
        {"gallery": [test_files.pdf("faux.png", declared="image/png")]},
    )
    assert response.status_code == 200
    assert not Photo.objects.exists()


def test_observation_without_notification(field, site, step):
    before = Notification.objects.count()
    response = field.post(
        reverse("worksites:observation_add", args=[site.number]),
        {
            "step": step.pk,
            "text": "  Mur humide derrière la colonne. ",
            "camera": test_files.image(),
        },
        follow=True,
    )
    assert "Observation enregistrée." in response.content.decode()
    observation = Observation.objects.get()
    assert observation.text == "Mur humide derrière la colonne."
    photo = Photo.objects.get()
    assert (photo.observation, photo.step) == (observation, step)
    assert Notification.objects.count() == before
    assert "Mur humide" in field.get(_detail(site)).content.decode()


def test_only_the_author_or_the_office_removes(
    login_client, field, office, site, technicien, technicien_b
):
    site.team.add(technicien_b)
    photo = make.photo(site, technicien)
    url = reverse("worksites:photo_remove", args=[site.number, photo.pk])
    assert login_client(technicien_b).post(url).status_code == 403
    assert field.post(url).status_code == 302
    photo.refresh_from_db()
    assert photo.removed_at is not None
    other = make.photo(site, technicien)
    assert (
        office.post(reverse("worksites:photo_remove", args=[site.number, other.pk])).status_code
        == 302
    )


def test_observation_removal_by_its_author_or_the_office(
    login_client, field, office, site, step, bureau, technicien, technicien_b
):
    site.team.add(technicien_b)  # voit le chantier, n'est ni l'auteur ni le bureau
    reduced = files.reduce_all([test_files.image()])
    observation = files.add_observation(
        site, actor=technicien, text="Fuite fictive.", step=step, reduced=reduced
    )
    url = reverse("worksites:observation_remove", args=[site.number, observation.pk])
    assert login_client(technicien_b).post(url).status_code == 403
    observation.refresh_from_db()
    assert observation.removed_at is None
    assert field.post(url).status_code == 302
    observation.refresh_from_db()
    assert observation.removed_at is not None and observation.removed_by == technicien
    assert Photo.objects.filter(observation=observation, removed_at__isnull=True).count() == 1
    assert AuditEntry.objects.filter(
        action="worksite.observation_remove", object_id=site.pk
    ).exists()
    assert "Fuite fictive." not in field.get(_detail(site)).content.decode()
    other = files.add_observation(site, actor=technicien, text="Autre observation.")
    other_url = reverse("worksites:observation_remove", args=[site.number, other.pk])
    assert office.post(other_url).status_code == 302
    other.refresh_from_db()
    assert other.removed_by == bureau


def test_an_invoiced_worksite_still_takes_photos_and_observations(
    field, site, step, bureau, technicien
):
    make.finish(step, technicien)
    services.set_invoice(site, "FA-31", actor=bureau)
    field.post(
        reverse("worksites:photo_add", args=[site.number]),
        {"step": step.pk, "gallery": [test_files.image("apres.png")]},
    )
    assert Photo.objects.filter(step=step).count() == 1
    field.post(
        reverse("worksites:observation_add", args=[site.number]),
        {"step": step.pk, "text": "Après la facture."},
    )
    assert Observation.objects.filter(text="Après la facture.", step=step).exists()


def test_photos_and_observations_are_journaled(field, site, step, technicien):
    photo = make.photo(site, technicien, step_=step)
    files.add_observation(site, actor=technicien, text="Observation fictive.", step=step)
    field.post(reverse("worksites:photo_remove", args=[site.number, photo.pk]))
    actions = set(
        AuditEntry.objects.filter(object_type="worksite", object_id=site.pk).values_list(
            "action", flat=True
        )
    )
    assert {"worksite.photo_add", "worksite.photo_remove", "worksite.observation_add"} <= actions


# Un technicien hors de toute équipe (FR-070, SC-003) : rien, nulle part --------------------

OFFICE_ROUTES = {
    "worksites:edit",
    "worksites:cancel",
    "worksites:restore",
    "worksites:invoice",
    "worksites:step_add",
    "worksites:step_edit",
    "worksites:step_remove",
    "worksites:document_add",
    "worksites:document_edit",
    "worksites:extra_classify",
}
# Ce qu'une personne de l'équipe ferait : pour l'intrus, « introuvable » (404).
FIELD_ATTEMPTS = {
    ("worksites:detail", "get"),
    ("worksites:step_done", "post"),
    ("worksites:step_reopen", "post"),
    ("worksites:photo_add", "get"),
    ("worksites:photo_add", "post"),
    ("worksites:photo_remove", "post"),
    ("worksites:photo", "get"),
    ("worksites:photo_thumb", "get"),
    ("worksites:observation_add", "get"),
    ("worksites:observation_add", "post"),
    ("worksites:observation_remove", "post"),
    ("worksites:document_file", "get"),
    ("worksites:document_remove", "get"),
    ("worksites:document_remove", "post"),
    ("worksites:extra_add", "get"),
    ("worksites:extra_add", "post"),
    ("worksites:extra_remove", "post"),
}


def _every_route(site, step, bureau, technicien):
    photo = make.photo(site, technicien, step_=step)
    observation = files.add_observation(site, actor=technicien, text="Fictive.", step=step)
    work = extras.add(site, actor=technicien, text="Travail fictif.", step=step)
    document = files.add_document(
        site,
        test_files.pdf("plan.pdf"),
        actor=bureau,
        kind=DocumentKind.PLAN,
        label="",
        has_prices=False,
        team_visible=True,
    )
    number = site.number
    return [
        ("worksites:detail", [number]),
        ("worksites:edit", [number]),
        ("worksites:cancel", [number]),
        ("worksites:restore", [number]),
        ("worksites:invoice", [number]),
        ("worksites:step_add", [number]),
        ("worksites:step_edit", [number, step.pk]),
        ("worksites:step_remove", [number, step.pk]),
        ("worksites:step_done", [number, step.pk]),
        ("worksites:step_reopen", [number, step.pk]),
        ("worksites:photo_add", [number]),
        ("worksites:photo_remove", [number, photo.pk]),
        ("worksites:photo", [number, photo.pk]),
        ("worksites:photo_thumb", [number, photo.pk]),
        ("worksites:observation_add", [number]),
        ("worksites:observation_remove", [number, observation.pk]),
        ("worksites:document_add", [number]),
        ("worksites:document_edit", [number, document.pk]),
        ("worksites:document_remove", [number, document.pk]),
        ("worksites:document_file", [number, document.pk]),
        ("worksites:extra_add", [number]),
        ("worksites:extra_classify", [number, work.pk]),
        ("worksites:extra_remove", [number, work.pk]),
    ]


def test_a_technician_outside_every_team_reaches_nothing(
    login_client, site, step, bureau, technicien, technicien_b, media
):
    routes = _every_route(site, step, bureau, technicien)
    outsider = login_client(technicien_b)  # sa connexion est au journal, avant le compte
    stored = sorted(test_files.stored_files(media))
    journal = AuditEntry.objects.count()
    for name, args in routes:
        url = reverse(name, args=args)
        for method in ("get", "post"):
            data = {}
            if method == "post":
                data = {
                    "sans_photo": "1",
                    "step": step.pk,
                    "text": "Intrus.",
                    "gallery": [test_files.image("intrus.png")],
                    "file": test_files.pdf("intrus.pdf"),
                    "kind": "plan",
                    "label": "Intrus",
                    "name": "Intrus",
                    "invoice_reference": "FA-0",
                    "state": "billable",
                }
            status = getattr(outsider, method)(url, data).status_code
            if (name, method) in FIELD_ATTEMPTS:
                assert status == 404, (name, method, status)
            elif name in OFFICE_ROUTES:
                assert status in (403, 404, 405), (name, method, status)
            else:
                assert status in (404, 405), (name, method, status)
    assert AuditEntry.objects.count() == journal
    assert sorted(test_files.stored_files(media)) == stored
    step.refresh_from_db()
    assert (step.done_at, step.removed_at, step.label) == (None, None, "Colonnes")
    site.refresh_from_db()
    assert (site.name, site.cancelled_at, site.invoice_reference) == ("Villa des Essais", None, "")
    assert Photo.objects.filter(removed_at__isnull=True).count() == 1
    assert Observation.objects.filter(removed_at__isnull=True).count() == 1
    assert Document.objects.filter(removed_at__isnull=True).count() == 1
    work = ExtraWork.objects.get()
    assert (work.removed_at, work.state) == (None, "to_classify")


def test_photo_files_follow_the_worksite_rights(
    login_client, field, site, technicien, technicien_b
):
    photo = make.photo(site, technicien)
    for name in ("worksites:photo", "worksites:photo_thumb"):
        url = reverse(name, args=[site.number, photo.pk])
        response = field.get(url)
        assert response.status_code == 200
        assert response["Cache-Control"] == "no-store"
        assert response["X-Content-Type-Options"] == "nosniff"
        assert login_client(technicien_b).get(url).status_code == 404


def _field_pages(site, step):
    number = site.number
    yield reverse("home")
    yield reverse("field:week")
    yield reverse("field:planning")
    yield reverse("worksites:list")
    for state in ("actifs", "en-cours", "preparation", "termines", "tous"):
        yield reverse("worksites:list") + f"?etat={state}"
    for tab in ("", "etapes", "photos", "plans", "documents"):
        yield _detail(site, tab)
    yield reverse("worksites:photo_add", args=[number])
    yield reverse("worksites:photo_add", args=[number]) + f"?etape={step.pk}"
    yield reverse("worksites:observation_add", args=[number])


def test_no_field_page_shows_the_quote_the_client_or_billing(field, site, step, technicien):
    make.photo(site, technicien, step_=step)
    for url in _field_pages(site, step):
        response = field.get(url)
        assert response.status_code == 200, url
        page = response.content.decode()
        hidden = (*make.QUOTE_AMOUNT_TEXTS, make.QUOTE_REFERENCE, make.CLIENT)
        pages.assert_absent(page, (*hidden, "À facturer", "Facturé", "Historique", "Devis"), url)
    reminder = field.post(reverse("worksites:step_done", args=[site.number, step.pk]))
    pages.assert_absent(reminder.content.decode(), make.QUOTE_REFERENCE, "rappel")


def test_field_week_shows_his_steps_as_green_cards(field, site, bureau, technicien):
    day = make.workday()
    step = make.step(site, bureau, label="Colonnes", start=day, team=[technicien])
    page = field.get(reverse("field:week"), {"semaine": day.isoformat()}).content.decode()
    assert 'class="job ws-job"' in page
    # Un samedi ou un dimanche, l'étape commence le lundi : son segment est encore en contour.
    segment = "current" if day == make.today() else "next"
    assert "Étape 1 sur 1" in page and f"ws-segment--{segment}" in page
    assert f"{site.name} – {step.label}" in page


def test_steps_beyond_today_are_coming(field, site, bureau, technicien):
    later = make.step(site, bureau, label="Finitions", start=make.workday(3), team=[technicien])
    page = field.get(reverse("field:planning")).content.decode()
    coming = page[page.index('id="a-venir"') :]
    assert f"{site.name} – {later.label}" in coming
    assert Step.objects.get() == later


def test_the_worksite_hours_are_for_the_office_only(field, office, site, step, technicien):
    """Lot F6 (US7, D-221, D-264) : « Heures jusqu'à maintenant » au panneau du bureau, jamais
    au terrain, ni dans ses pages ni dans ses réponses."""
    assert "Heures jusqu'à maintenant" in office.get(_detail(site)).content.decode()
    for url in _field_pages(site, step):
        page = field.get(url).content.decode()
        pages.assert_absent(page, ("Heures jusqu'à maintenant", "Heures jusqu&#x27;à"), url)


# Travaux supplémentaires (lot F7, US1 ; T010) -------------------------------------------------


def _tiles(page):
    return re.findall(r'class="ws-action ws-action--(\w+)', page)


def test_three_tiles_on_the_phone_of_the_team_four_at_the_office(field, office, site, bureau):
    assert _tiles(field.get(_detail(site)).content.decode()) == ["photo", "note", "extra"]
    page = office.get(_detail(site)).content.decode()
    # Au bureau, la même rangée à ses deux places, dont une seule se montre (D-610).
    assert _tiles(page) == ["photo", "doc", "note", "extra"] * 2
    url = reverse("worksites:extra_add", args=[site.number])
    assert f'href="{url}">Travaux supplémentaires</a>' in page
    services.cancel(site, actor=bureau)
    assert _tiles(office.get(_detail(site)).content.decode()) == []


def test_the_team_reads_the_works_newest_first_without_any_state(
    field, site, step, bureau, technicien
):
    first = extras.add(site, actor=technicien, text="Premier travail fictif", step=step)
    # Plus d'un an avant (et non « la même date en 2025 », qui n'existe pas un 29 février).
    ExtraWork.objects.filter(pk=first.pk).update(created_at=first.created_at - timedelta(days=400))
    extras.add(site, actor=bureau, text="Second travail fictif")
    gone = extras.add(site, actor=technicien, text="Travail retiré fictif")
    extras.remove(gone, actor=technicien)
    page = field.get(_detail(site)).content.decode()
    block = page[page.index('id="ws-extras-title"') :]
    assert "Travaux supplémentaires (2)" in block
    assert block.index("Second travail fictif") < block.index("Premier travail fictif")
    assert "Travail retiré fictif" not in page
    assert "Basile Bureau" in block and "Tom Terrain" in block
    assert "étape «&nbsp;Colonnes&nbsp;»" in block
    assert block.count("Retirer<span") == 1  # le sien seulement, encore à classer
    response = field.get(_detail(site))
    shown = response.context["sheet"].extras
    assert all(type(work) is sheets.ExtraWorkView for work in shown)
    assert not any(hasattr(work, name) for work in shown for name in OFFICE_ONLY_FIELDS)


# Moment de l'étape (spec 024, FR-003, FR-021) : réglé par la Direction et le Bureau seulement.


@pytest.fixture
def frozen(monkeypatch):
    # 9 h à Zurich, un lundi : dates et heures fixes, celles des objets créés comprises.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


def test_the_team_never_sets_the_moment_and_nothing_changes(frozen, field, site, step, technicien):
    data = {
        "label": "Colonnes",
        "start_date": step.start_date.isoformat(),
        "end_date": step.end_date.isoformat(),
        "slot": "heure",
        "start_time": "10:00",
        "end_time": "15:30",
        "team": [technicien.pk],
    }
    edit = reverse("worksites:step_edit", args=[site.number, step.pk])
    add = reverse("worksites:step_add", args=[site.number])
    assert field.get(edit).status_code == 403
    assert field.post(edit, data).status_code == 403
    assert field.post(add, data).status_code == 403
    step.refresh_from_db()
    assert (step.slot, step.start_time, step.end_time) == ("journee", None, None)
    assert Step.objects.filter(worksite=site).count() == 1
    assert not AuditEntry.objects.filter(action="worksite.step_update").exists()


def test_the_team_reads_the_moment_beside_the_dates(frozen, field, site, bureau, technicien):
    step = make.step(site, bureau, label="Dépose", team=[technicien])
    services.update_step(step, actor=bureau, slot="matin")
    # Le « · » comme on le lit, qu'il soit écrit à la main ou par « {% dot %} » (D-407).
    page = pages.as_read(field.get(_detail(site)).content.decode())
    assert '14.12.2026</span> · <span class="stp-when">Matin</span>' in page


@pytest.mark.parametrize(
    ("name", "dictated"),
    [
        ("worksites:photo_add", False),
        ("worksites:observation_add", True),
        ("worksites:extra_add", True),
    ],
)
def test_with_a_mouse_neither_camera_nor_keyboard_microphone(field, site, step, name, dictated):
    """C-F8, point 19 de f4 dans « décidé contre fait » : sur un ordinateur (pointeur fin qui
    survole), « Prendre une photo » et « Le micro du clavier permet de la dicter. » ne servent
    à rien ; la feuille de style les cache, le téléphone les garde."""
    page = field.get(reverse(name, args=[site.number])).content.decode()
    camera = re.search(
        r'<div class="field touch-only[^"]*">(.*?)</div>\s*<div class="field', page, re.S
    )
    assert camera and 'capture="environment"' in camera.group(1)
    if dictated:
        assert re.search(r'<div class="field dictate[^"]*">.*?Le micro du clavier', page, re.S)
    css = SITE_CSS.read_text(encoding="utf-8")
    # La règle de leur bloc « pointeur fin » (la feuille en a plusieurs, D-595).
    blocks = css.split("@media (hover: hover) and (pointer: fine) {")[1:]
    rule = next((b.split("}", 1)[0] for b in blocks if ".file-pair > .touch-only" in b), "")
    assert ".file-pair > .touch-only" in rule and ".dictate > .helptext" in rule
    assert "display: none" in rule


@pytest.mark.parametrize(
    ("name", "button"),
    [
        (
            "worksites:photo_add",
            '<button type="submit" class="cta i-send">Envoyer les photos</button>',
        ),
        (
            "worksites:observation_add",
            '<button type="submit" class="cta i-check">Enregistrer l&#x27;observation</button>',
        ),
        (
            "worksites:extra_add",
            '<button type="submit" class="cta i-check">Enregistrer le travail</button>',
        ),
    ],
)
def test_each_form_says_what_it_does_with_its_icon(field, site, step, name, button):
    """Points 20 et 21 de f4 : « Ajouter un travail supplémentaire » pour titre (C-F10) ; la
    coche pour enregistrer, l'avion pour envoyer (décision 5)."""
    page = field.get(reverse(name, args=[site.number])).content.decode()
    assert button in page.replace("Enregistrer l'observation", "Enregistrer l&#x27;observation")
    if name == "worksites:extra_add":
        assert '<h1 class="i-helmet">Ajouter un travail supplémentaire</h1>' in page
        assert "<title>Ajouter un travail supplémentaire" in page
