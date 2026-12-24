"""Gestes du bureau sur la fiche et les étapes (FR-002, FR-005, FR-012, FR-013, FR-061, FR-062,
D-224) : pages pré-remplies, « Aucun changement », refus annoncés par leur raison sans rien
changer. Comptes et données fictifs."""

import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from html import escape, unescape

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.worksites import files, services
from apps.worksites.models import Photo, Step, Worksite
from tests import files as test_files
from tests import pages
from tests.worksites import make

pytestmark = pytest.mark.django_db


def _detail(site) -> str:
    return reverse("worksites:detail", args=[site.number])


def _said(response, text: str) -> bool:
    """Le message de la page suivante, échappé comme Django l'écrit."""
    return escape(text) in response.content.decode()


def _team_checked(page: str) -> list[int]:
    return sorted(int(pk) for pk in re.findall(r'name="team" value="(\d+)"[^>]*checked', page))


def _invoiced(bureau, *, team=()):
    site = make.worksite(bureau, team=team)
    step = make.step(site, bureau, team=team)
    make.finish(step, bureau)
    services.set_invoice(site, "FA-9", actor=bureau)
    return site, step


# Étapes ---------------------------------------------------------------------------------------


def test_step_edit_page_is_prefilled_then_saves_each_change(
    office, bureau, technicien, technicien_b
):
    site = make.worksite(bureau)
    start = make.workday(1)
    step = make.step(site, bureau, label="Gros œuvre", start=start, team=[technicien])
    url = reverse("worksites:step_edit", args=[site.number, step.pk])
    page = office.get(url).content.decode()
    assert 'value="Gros œuvre"' in page
    assert _team_checked(page) == [technicien.pk]

    end = start + timedelta(days=2)
    data = {
        "label": "Colonnes",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "team": [technicien_b.pk],
    }
    response = office.post(url, data, follow=True)
    assert response.redirect_chain[-1][0] == _detail(site)
    assert _said(response, "Étape « Colonnes » enregistrée.")
    step.refresh_from_db()
    assert (step.label, step.start_date, step.end_date) == ("Colonnes", start, end)
    assert list(step.team.all()) == [technicien_b]
    journal = AuditEntry.objects.filter(action="worksite.step_update", object_id=step.pk)
    assert set(journal.values_list("field", flat=True)) == {"label", "end_date", "team"}

    response = office.post(url, data, follow=True)
    assert _said(response, "Aucune modification.")
    assert journal.count() == 3


def test_step_edit_keeps_a_member_who_left(office, bureau, technicien, technicien_b):
    """Un membre désactivé reste dans l'équipe d'une étape tant que le bureau ne l'en retire
    pas, comme sur la fiche du chantier : la page envoyée telle quelle est acceptée."""
    site = make.worksite(bureau)
    step = make.step(site, bureau, team=[technicien, technicien_b])
    technicien_b.is_active = False
    technicien_b.save(update_fields=["is_active"])
    url = reverse("worksites:step_edit", args=[site.number, step.pk])
    checked = _team_checked(office.get(url).content.decode())
    assert checked == sorted([technicien.pk, technicien_b.pk])
    day = step.start_date.isoformat()
    data = {"label": step.label, "start_date": day, "end_date": day, "team": checked}
    response = office.post(url, data, follow=True)
    assert _said(response, "Aucune modification.")
    assert set(step.team.all()) == {technicien, technicien_b}


def test_step_gestures_on_an_invoiced_worksite_are_refused_with_the_reason(
    office, bureau, technicien
):
    site, step = _invoiced(bureau, team=[technicien])
    day = make.today().isoformat()
    gestures = [
        (
            reverse("worksites:step_add", args=[site.number]),
            {"label": "Ajout", "start_date": day, "end_date": day},
        ),
        (
            reverse("worksites:step_edit", args=[site.number, step.pk]),
            {"label": "Renommée", "start_date": day, "end_date": day},
        ),
        (reverse("worksites:step_reopen", args=[site.number, step.pk]), {}),
    ]
    for url, data in gestures:
        response = office.post(url, data, follow=True)
        assert response.redirect_chain[-1][0] == _detail(site), url
        assert _said(response, services.INVOICED), url
    step.refresh_from_db()
    assert step.label == "Gros œuvre" and step.done_at is not None
    assert Step.objects.filter(worksite=site).count() == 1


def test_a_cancelled_worksite_refuses_its_sheet_and_its_steps(office, bureau):
    site = make.worksite(bureau)
    step = make.step(site, bureau)
    services.cancel(site, actor=bureau)
    response = office.get(reverse("worksites:edit", args=[site.number]), follow=True)
    assert response.redirect_chain[-1][0] == _detail(site)
    assert _said(response, services.CANCELLED)
    done = reverse("worksites:step_done", args=[site.number, step.pk])
    response = office.post(done, {"sans_photo": "1"}, follow=True)
    assert _said(response, services.CANCELLED)
    step.refresh_from_db()
    assert step.done_at is None


def test_a_step_with_a_photo_is_not_removed(office, bureau):
    site = make.worksite(bureau)
    step = make.step(site, bureau)
    make.photo(site, bureau, step_=step)
    remove = reverse("worksites:step_remove", args=[site.number, step.pk])
    response = office.post(remove, follow=True)
    assert _said(response, services.STEP_USED)
    step.refresh_from_db()
    assert step.removed_at is None


def test_finishing_twice_or_reopening_an_open_step_only_says_so(office, bureau):
    site = make.worksite(bureau)
    step = make.step(site, bureau)
    done = reverse("worksites:step_done", args=[site.number, step.pk])
    reopen = reverse("worksites:step_reopen", args=[site.number, step.pk])
    response = office.post(reopen, follow=True)
    assert _said(response, "L'étape « Gros œuvre » n'était pas terminée.")
    office.post(done, {"sans_photo": "1"})
    response = office.post(done, {"sans_photo": "1"}, follow=True)
    assert _said(response, "L'étape « Gros œuvre » était déjà terminée.")
    assert AuditEntry.objects.filter(action="worksite.step_done", object_id=step.pk).count() == 1
    assert not AuditEntry.objects.filter(action="worksite.step_reopen").exists()


# Fiche du chantier ----------------------------------------------------------------------------


def test_sheet_edit_page_is_prefilled_and_says_when_nothing_changed(office, bureau, technicien):
    site = make.worksite(bureau, team=[technicien])
    url = reverse("worksites:edit", args=[site.number])
    page = office.get(url).content.decode()
    assert 'value="Villa des Essais"' in page and make.QUOTE_REFERENCE in page
    assert _team_checked(page) == [technicien.pk]
    data = {
        "name": "Villa des Essais",
        "requester_id": site.requester_id,
        "building_id": site.building_id,
        "quote_reference": make.QUOTE_REFERENCE,
        "quote_amount": str(make.QUOTE_AMOUNT),
        "team": [technicien.pk],
    }
    response = office.post(url, data, follow=True)
    assert _said(response, "Aucune modification.")
    response = office.post(url, {**data, "name": "   "})
    assert response.status_code == 200
    assert Worksite.objects.get(pk=site.pk).name == "Villa des Essais"
    assert not AuditEntry.objects.filter(action="worksite.update").exists()


def _sheet_data(site, **changes) -> dict:
    return {
        "name": site.name,
        "requester_id": site.requester_id,
        "building_id": site.building_id,
        "quote_reference": make.QUOTE_REFERENCE,
        **changes,
    }


@pytest.mark.parametrize(
    ("text", "stored"),
    [
        ("", None),
        ("0", Decimal("0.00")),
        ("48763.20", Decimal("48763.20")),
        ("48763", Decimal("48763.00")),
        ("12'500.50", Decimal("12500.50")),
        ("12 500,50", Decimal("12500.50")),
    ],
)
def test_the_quote_amount_reads_as_before_and_the_swiss_way(office, bureau, text, stored):
    """Lot F7 (research.md R2 et R4, tâche T3 de la revue) : contrat de non-régression du
    montant du devis passé en saisie suisse."""
    site = make.worksite(bureau, quote_amount=None)
    url = reverse("worksites:edit", args=[site.number])
    response = office.post(url, _sheet_data(site, quote_amount=text))
    assert response.status_code == 302, text
    assert Worksite.objects.get(pk=site.pk).quote_amount == stored


def test_a_negative_quote_is_refused_and_the_redisplayed_amount_reads_back(office, bureau):
    site = make.worksite(bureau)
    url = reverse("worksites:edit", args=[site.number])
    page = office.post(url, _sheet_data(site, quote_amount="-1")).content.decode()
    assert escape("Le montant du devis ne peut pas être négatif.") in page
    assert Worksite.objects.get(pk=site.pk).quote_amount == make.QUOTE_AMOUNT
    page = office.get(url).content.decode()
    assert 'value="48&#x27;763.20"' in page and 'inputmode="decimal"' in page
    response = office.post(url, _sheet_data(site, quote_amount="48763.20"), follow=True)
    assert _said(response, "Aucune modification.")  # réaffiché, il se relit tel quel
    office.post(url, _sheet_data(site, quote_amount="50'000"))
    entry = AuditEntry.objects.get(action="worksite.update", field="quote_amount")
    assert (entry.old_value, entry.new_value) == ("48763.20", "50000")  # journal inchangé


def test_the_hours_budget_is_saved_changed_and_cleared(office, bureau):
    """Lot F7 (FR-015, D-333, tâche T025) : bornes, nombre entier, effacement, journal."""
    site = make.worksite(bureau)
    url = reverse("worksites:edit", args=[site.number])
    data = _sheet_data(site, quote_amount="48763.20")
    for sent, expected in (("80", 80), ("99999", 99999), ("", None)):
        response = office.post(url, {**data, "hours_budget": sent})
        assert response.status_code == 302, sent
        assert Worksite.objects.get(pk=site.pk).hours_budget == expected
    for sent, message in (
        ("0", "Le budget d'heures est d'au moins 1 heure."),
        ("100000", "Le budget d'heures ne dépasse pas 99 999 heures."),
        ("12.5", "Écrivez un nombre d'heures entier, par exemple 80."),
    ):
        page = office.post(url, {**data, "hours_budget": sent}).content.decode()
        assert escape(message) in page, sent
    assert Worksite.objects.get(pk=site.pk).hours_budget is None
    entries = AuditEntry.objects.filter(action="worksite.update", field="hours_budget")
    assert sorted((e.old_value, e.new_value) for e in entries) == [
        ("", "80"),
        ("80", "99999"),
        ("99999", ""),
    ]
    # Des mots (D-615) : une première valeur seule, une valeur effacée « vide », jamais « — ».
    page = unescape(office.get(_detail(site)).content.decode())
    assert "budget d'heures : 80</span>" in page and "budget d'heures : 99999 → vide</span>" in page
    assert "— →" not in page and "→ —" not in page


def test_a_photo_removed_meanwhile_is_not_chosen_as_the_cover(bureau):
    """La photo choisie est relue sous le verrou du chantier : retirée pendant que la fiche
    était ouverte (l'objet en main la croit encore là), elle n'en devient pas la photo."""
    site = make.worksite(bureau)
    photo = make.photo(site, bureau)
    files.remove_photo(Photo.objects.get(pk=photo.pk), actor=bureau)
    assert photo.removed_at is None  # lue avant le retrait, comme par le formulaire
    with pytest.raises(ValidationError, match=services.COVER_GONE):
        services.update_worksite(site, actor=bureau, cover=photo)
    with pytest.raises(ValidationError, match=services.COVER_GONE):
        services.set_cover(site, photo, actor=bureau)
    assert Worksite.objects.get(pk=site.pk).cover_id is None
    assert not AuditEntry.objects.filter(action="worksite.update").exists()


def test_create_with_a_new_client_a_new_place_and_a_photo(office):
    response = office.post(
        reverse("worksites:create"),
        {
            "name": "Villa Nouvelle",
            "requester_name": "Famille Nouvelle",
            "requester_kind": "particulier",
            "street": "Rue Neuve",
            "number": "3",
            "postal_code": "1000",
            "city": "Testville",
            "cover_upload": test_files.image(name="facade.png", size=(32, 24)),
        },
    )
    site = Worksite.objects.get()
    assert response.status_code == 302
    assert (site.requester.name, site.requester.kind) == ("Famille Nouvelle", "particulier")
    assert (site.building.street, site.building.number) == ("Rue Neuve", "3")
    photo = Photo.objects.get(worksite=site)
    assert site.cover_id == photo.pk


def test_an_invoiced_worksite_is_not_cancelled(office, bureau):
    site, _ = _invoiced(bureau)
    response = office.post(reverse("worksites:cancel", args=[site.number]), follow=True)
    assert _said(response, services.NO_CANCEL_INVOICED)
    assert not Worksite.objects.get(pk=site.pk).is_cancelled


def test_restoring_an_active_worksite_changes_nothing(office, bureau):
    site = make.worksite(bureau)
    response = office.post(reverse("worksites:restore", args=[site.number]), follow=True)
    assert "réactivé" not in response.content.decode()
    assert not AuditEntry.objects.filter(action="worksite.restore").exists()


def test_invoice_reference_refused_before_the_end_or_when_too_long(office, bureau):
    site = make.worksite(bureau)
    step = make.step(site, bureau)
    url = reverse("worksites:invoice", args=[site.number])
    response = office.post(url, {"invoice_reference": "FA-1"}, follow=True)
    assert _said(response, services.NOT_FINISHED)
    make.finish(step, bureau)
    response = office.post(url, {"invoice_reference": "F" * 80}, follow=True)
    assert "au plus 50 caractères" in response.content.decode()
    assert Worksite.objects.get(pk=site.pk).invoice_reference == ""


def test_an_unknown_tab_shows_the_steps(office, bureau):
    site = make.worksite(bureau)
    page = office.get(_detail(site), {"onglet": "inconnu"}).content.decode()
    assert 'href="?onglet=etapes" aria-current="page"' in page


# Moment de l'étape (spec 024, FR-001 à FR-007) ----------------------------------------------

MONDAY = date(2026, 12, 14)
FRIDAY = date(2026, 12, 18)
STARTED = "Ce changement vaut aussi pour les jours déjà passés."


@pytest.fixture
def frozen(monkeypatch):
    # 9 h à Zurich, un lundi : dates et heures fixes, celles des objets créés comprises.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


def _step_data(start=MONDAY, end=FRIDAY, **moment) -> dict:
    data = {"label": "Gros œuvre", "start_date": start.isoformat(), "end_date": end.isoformat()}
    return {**data, **moment}


def _checked_slot(page: str) -> list[str]:
    return re.findall(r'name="slot" value="(\w+)"[^>]*checked', page)


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_the_office_and_the_direction_add_a_step_with_its_moment(
    frozen, request, login_client, bureau, role
):
    client = login_client(request.getfixturevalue(role))
    site = make.worksite(bureau)
    url = reverse("worksites:step_add", args=[site.number])
    page = unescape(client.get(url).content.decode())
    assert _checked_slot(page) == ["journee"]
    assert "Il vaut pour chaque jour de l'étape." in page
    assert "Seulement avec «\u00a0Heures précises\u00a0»." in page
    # Heures cachées tant que « Heures précises » n'est pas coché, comme un rendez-vous (revue).
    assert '<div class="field-row slot-times">' in page
    # Une phrase avec son sujet, « nom » d'une personne (revue GStack, passe 3, design).
    assert "L'équipe lit le nom de l'étape" in page
    assert "ni nom de personne ni adresse" in page
    assert STARTED not in page

    data = _step_data(slot="heure", start_time="10:00", end_time="15:30")
    response = client.post(url, data, follow=True)
    assert response.redirect_chain[-1][0] == _detail(site)
    assert _said(response, "Étape « Gros œuvre » ajoutée.")
    step = Step.objects.get(worksite=site)
    assert (step.slot, f"{step.start_time:%H:%M}", f"{step.end_time:%H:%M}") == (
        "heure",
        "10:00",
        "15:30",
    )
    # La frise de la fiche écrit le moment à côté des dates (FR-013) ; la période courte se lit à
    # l'écran, la phrase entière par les lecteurs d'écran (détail de s1-10).
    page = pages.as_read(response.content.decode())
    assert '<span class="stp-period" aria-hidden="true">14.12\u00a0–\u00a018.12.2026</span>' in page
    assert 'Du 14.12.2026 au 18.12.2026</span> · <span class="stp-when">10:00–15:30</span>' in page


@pytest.mark.parametrize(
    ("moment", "field", "message"),
    [
        ({"slot": "heure", "start_time": "10:00"}, "start_time", "Indiquez l'heure de début"),
        (
            {"slot": "heure", "start_time": "10:00", "end_time": "09:00"},
            "end_time",
            "L'heure de fin doit suivre l'heure de début.",
        ),
        (
            {"slot": "matin", "start_time": "08:00"},
            "start_time",
            "effacez-les ou choisissez ce moment",
        ),
        ({"slot": "soir"}, "slot", "Choisissez un moment."),
        ({"slot": "heure", "start_time": "25:00", "end_time": "26:00"}, "start_time", "invalide"),
    ],
)
def test_a_wrong_moment_is_said_under_its_field_and_the_entry_is_kept(
    frozen, office, bureau, moment, field, message
):
    site = make.worksite(bureau)
    url = reverse("worksites:step_add", args=[site.number])
    response = office.post(url, _step_data(**moment))
    page = unescape(response.content.decode())
    assert response.status_code == 200
    assert message in page
    tag = re.search(rf'<input[^>]*name="{field}"[^>]*>', page)
    assert tag and 'aria-invalid="true"' in tag.group(0)
    assert 'value="Gros œuvre"' in page
    assert not Step.objects.filter(worksite=site).exists()


def test_a_started_step_says_the_change_also_counts_for_past_days(frozen, office, bureau):
    site = make.worksite(bureau)
    coming = make.step(site, bureau, label="Finitions", start=date(2026, 12, 15), end=FRIDAY)
    started = make.step(site, bureau, label="Gros œuvre", start=MONDAY, end=FRIDAY)
    coming_page = office.get(reverse("worksites:step_edit", args=[site.number, coming.pk]))
    started_page = office.get(reverse("worksites:step_edit", args=[site.number, started.pk]))
    assert STARTED not in unescape(coming_page.content.decode())
    assert STARTED in unescape(started_page.content.decode())
    assert "terminez l'étape hier" in unescape(started_page.content.decode())


def test_the_moment_is_changed_journaled_and_read_in_the_history(frozen, office, bureau):
    site = make.worksite(bureau)
    step = make.step(site, bureau, label="Gros œuvre", start=MONDAY, end=FRIDAY)
    url = reverse("worksites:step_edit", args=[site.number, step.pk])
    assert _checked_slot(office.get(url).content.decode()) == ["journee"]

    response = office.post(url, _step_data(slot="matin"), follow=True)
    assert _said(response, "Étape « Gros œuvre » enregistrée.")
    step.refresh_from_db()
    assert step.slot == "matin"
    assert _checked_slot(office.get(url).content.decode()) == ["matin"]
    history = office.get(_detail(site)).content.decode()
    assert escape("Moment de l'étape « Gros œuvre » modifié : toute la journée → le matin") in (
        history
    )
    assert _said(office.post(url, _step_data(slot="matin"), follow=True), "Aucune modification.")


def test_a_page_opened_before_the_moment_existed_keeps_it(frozen, office, bureau):
    """Envoi sans les champs du moment (page ouverte avant la mise en ligne, D-071)."""
    site = make.worksite(bureau)
    step = make.step(site, bureau, label="Gros œuvre", start=MONDAY, end=FRIDAY)
    services.update_step(step, actor=bureau, slot="apres_midi")
    url = reverse("worksites:step_edit", args=[site.number, step.pk])
    response = office.post(url, _step_data(end=MONDAY + timedelta(days=3)), follow=True)
    assert _said(response, "Étape « Gros œuvre » enregistrée.")
    step.refresh_from_db()
    assert (step.slot, step.end_date) == ("apres_midi", date(2026, 12, 17))
