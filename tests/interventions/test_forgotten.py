"""« Un oubli ? » : du matériel ou une photo ajoutés après la fin (recette R60-1, D-809).

L'intervenant affecté complète une intervention « Terminée » ; le rapport signé et son
récapitulatif enregistré ne changent jamais (D-191, D-193). Dès que le bureau l'a close, le
refus est neutre et l'écran reste le même : rien ne dit la facture (D-031). Son propre ajout se
retire le jour même ; un renvoi n'ajoute rien de plus ; les autres saisies restent fermées.
"""

import html
import re
import uuid
from datetime import timedelta

import pytest
from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions import billing, corrections, fieldwork, photos, visits
from apps.interventions.models import (
    Assignment,
    Attachment,
    Intervention,
    MaterialLine,
    Status,
    Visit,
    VisitProof,
    VisitSignature,
)
from tests import factories, field_ends, files, pages

pytestmark = pytest.mark.django_db

BILLED = ["facturee", "non_facturable"]
SIPHON = {"quantity": "2", "unit": "pce", "label": "Siphon"}
STROKES = "[[" + ",".join(f"[{x},200]" for x in range(100, 400, 20)) + "]]"
MONEY = ("factur", "Factur", "prix", "Prix", "CHF", "Régie Facture SA", "BT-4521")


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def today():
    return timezone.localdate()


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def signed(bureau, technicien, technicien_b, today):
    return _signed(bureau, technicien, technicien_b, today)


def _signed(bureau, technicien, technicien_b, today):
    """Une heure et un joint, puis le rapport signé par le client : « Terminée »."""
    request_ = factories.intervention(
        bureau,
        invoice_recipient=factories.requester(name="Régie Facture SA"),
        work_order_ref="BT-4521",
    )
    job = factories.planned(bureau, [technicien, technicien_b], today, intervention_=request_)
    fieldwork.record_hours(
        job,
        actor=technicien,
        token=uuid.uuid4(),
        day=today,
        workers=[technicien],
        duration_minutes=60,
    )
    _material(job, technicien, label="Joint")
    fieldwork.add_photos(job, [_photo("avant.jpg")], actor=technicien, token=uuid.uuid4())
    field_ends.finish(
        job,
        actor=technicien,
        token=uuid.uuid4(),
        proof=VisitProof.SIGNATURE,
        signer_name="Camille Exemple",
        strokes=STROKES,
    )
    job.refresh_from_db()
    return job


def _photo(name="photo.jpg"):
    return photos.reduce(files.image(name, "JPEG", (64, 48)))


def _material(job, actor, *, token=None, **values):
    data = {**SIPHON, **values}
    return fieldwork.add_material(job, actor=actor, token=token or uuid.uuid4(), **data).added[0]


def _add_photo(job, actor, name="oubli.jpg"):
    return fieldwork.add_photos(job, [_photo(name)], actor=actor, token=uuid.uuid4()).added[0]


def _url(name, job, *args):
    return reverse(f"field:{name}", args=[job.number, *args])


def _page(response) -> str:
    assert response.status_code == 200
    return html.unescape(response.content.decode())


def _same(page: str) -> str:
    """La page sans ce qui change à chaque chargement (jetons)."""
    return re.sub(r'(name="(?:csrfmiddlewaretoken|token)" value=)"[^"]*"', r"\1", page)


def _attested(job) -> tuple:
    """Tout ce que le client a signé : le passage, son récapitulatif, son image et ses lignes."""
    visit = Visit.objects.get(intervention=job)
    return (
        visit.summary,
        visits.sha256(visit.summary),
        visit.signer_name,
        visit.recorded_at,
        bytes(VisitSignature.objects.get(visit=visit).image),
        sorted(MaterialLine.objects.filter(visit=visit).values_list("pk", "label", "removed_at")),
        sorted(Attachment.objects.filter(visit=visit).values_list("pk", "removed_at")),
    )


# Le rapport signé ne change jamais ------------------------------------------------------------


def test_what_is_added_after_the_signature_never_changes_the_signed_report(signed, technicien):
    before = _attested(signed)
    line = _material(signed, technicien)
    photo = _add_photo(signed, technicien)
    assert (line.added_by, line.visit_id, photo.visit_id) == (technicien, None, None)
    assert _attested(signed) == before
    assert "Siphon" not in Visit.objects.get().summary
    fieldwork.remove_material(signed, line.pk, actor=technicien)
    fieldwork.remove_photo(signed, photo.pk, actor=technicien)
    assert _attested(signed) == before
    assert visits.corrections(signed) == {}  # rien de signé n'a été corrigé
    signed.refresh_from_db()
    assert signed.status == Status.TERMINEE
    journal = AuditEntry.objects.filter(object_type="intervention", object_id=signed.pk)
    assert journal.filter(action="material.add", field="Siphon", actor=technicien).count() == 1
    assert journal.filter(action="material.remove", field="Siphon", actor=technicien).count() == 1


def test_the_same_form_sent_twice_adds_one_line(field, signed, technicien):
    data = {**SIPHON, "token": str(uuid.uuid4())}
    first = _page(field.post(_url("material", signed), data, follow=True))
    assert "Matériel ajouté : le bureau le voit." in first
    again = _page(field.post(_url("material", signed), data, follow=True))
    assert "Déjà enregistré" in again
    assert MaterialLine.objects.filter(intervention=signed, label="Siphon").count() == 1


# Écrans de l'intervenant ----------------------------------------------------------------------


def test_the_finished_sheet_offers_the_two_additions(field, signed):
    page = _page(field.get(_url("detail", signed)))
    card = re.search(r'<section class="forgotten".*?</section>', page, re.S).group(0)
    assert "Un oubli ?" in card and "le rapport envoyé ne change pas" in card
    assert f'href="{_url("material", signed)}">Ajouter du matériel</a>' in card
    assert f'href="{_url("photos", signed)}">Ajouter une photo</a>' in card
    assert "vous ne pouvez plus la modifier" not in page  # la carte dit ce qui reste possible


@pytest.mark.parametrize(("report", "said"), [("", True), ("Joint remplacé.", False)])
def test_the_card_says_an_empty_report(field, signed, report, said):
    """R60-7 : dit au technicien, qui le dit au bureau ; rien n'est bloqué."""
    type(signed).objects.filter(pk=signed.pk).update(report=report)
    page = _page(field.get(_url("detail", signed)))
    assert ("Le compte rendu est vide : dites au bureau" in page) is said


@pytest.mark.parametrize("status", ["planifiee", "en_cours", "a_poursuivre"])
def test_the_card_is_only_on_a_finished_sheet(field, signed, status):
    factories.force_status(signed, status)
    assert "Un oubli ?" not in _page(field.get(_url("detail", signed)))


def test_he_adds_material_and_photos_then_takes_back_his_own(field, signed, technicien):
    page = _page(field.get(_url("material", signed)))
    assert "le rapport envoyé ne change pas" in page
    assert "Confirmer le retrait" not in page  # le joint est dans le rapport signé
    page = _page(
        field.post(_url("material", signed), {**SIPHON, "token": uuid.uuid4()}, follow=True)
    )
    assert "Matériel ajouté : le bureau le voit." in page
    assert f"ajouté après la signature par {technicien.display_name}, le " in page
    line = MaterialLine.objects.get(label="Siphon")
    page = _page(field.get(_url("material", signed)))
    assert page.count("Confirmer le retrait") == 1
    page = _page(field.post(_url("material_remove", signed, line.pk), follow=True))
    assert "Matériel retiré." in page and "ajouté après la signature" not in page

    page = _page(field.get(_url("photos", signed)))
    assert "Retirer la photo" not in page
    assert "Changer<span" not in page  # aucune étiquette ne change plus
    data = {"token": uuid.uuid4(), "gallery": [files.image("oubli.jpg", "JPEG", (64, 48))]}
    page = _page(field.post(_url("photos", signed), data, follow=True))
    assert "Photo ajoutée : le bureau la voit." in page
    photo = Attachment.objects.get(intervention=signed, original_name="oubli.jpg")
    page = _page(field.post(_url("photo_remove", signed, photo.pk), follow=True))
    assert "Photo retirée." in page
    photo.refresh_from_db()
    assert photo.is_removed


def test_an_addition_from_the_report_comes_back_to_the_sheet(field, signed):
    """Page ouverte depuis le rapport, envoyée une fois le travail fini par un collègue."""
    data = {**SIPHON, "token": uuid.uuid4(), "retour": "fin"}
    assert field.post(_url("material", signed), data).url == _url("detail", signed)
    page = _page(field.get(_url("material", signed) + "?retour=fin"))
    assert _url("visit", signed) not in page


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("start", "L'intervention {} est « Terminée » : dites au bureau ce qui doit"),
        # Ce qui était saisi n'est pas gardé : la phrase le dit d'abord (R11-1, D-817).
        ("hours", "gardées : l'intervention {} est déjà « Terminée », dites au bureau ce qui doit"),
        ("report", "gardé : l'intervention {} est déjà « Terminée », dites au bureau ce qui doit"),
        ("visit", "l'intervention {} est déjà « Terminée », dites au bureau ce qui doit"),
    ],
)
def test_everything_else_stays_closed(field, signed, technicien, today, name, said):
    before = (_attested(signed), signed.report, signed.version)
    data = {
        "token": uuid.uuid4(),
        "day": today.isoformat(),
        "duration": "1",
        "workers": [technicien.pk],
        "text": "Encore",
        "base": fieldwork.fingerprint(signed.report),
        "outcome": "terminee",
        "proof": "absent",
        "shown": field_ends.shown(signed),
    }
    page = _page(field.post(_url(name, signed), data, follow=True))
    assert said.format(signed.number) in page
    signed.refresh_from_db()
    assert (_attested(signed), signed.report, signed.version) == before
    assert signed.status == Status.TERMINEE and signed.time_entries.count() == 1


# Retrait : le sien, le jour même ----------------------------------------------------------------


def _covered(signed):
    visit = Visit.objects.get(intervention=signed)
    return MaterialLine.objects.get(visit=visit), Attachment.objects.get(visit=visit)


def test_what_the_client_signed_is_never_taken_back(signed, technicien):
    before = _attested(signed)
    line, photo = _covered(signed)
    with pytest.raises(fieldwork.CoveredLineError, match="passage signé"):
        fieldwork.remove_material(signed, line.pk, actor=technicien)
    with pytest.raises(fieldwork.CoveredLineError, match="passage signé"):
        fieldwork.remove_photo(signed, photo.pk, actor=technicien)
    assert _attested(signed) == before


def test_an_addition_of_another_day_asks_the_office(field, signed, technicien):
    line, photo = _material(signed, technicien), _add_photo(signed, technicien)
    yesterday = timezone.now() - timedelta(days=1)
    MaterialLine.objects.filter(pk=line.pk).update(created_at=yesterday)
    Attachment.objects.filter(pk=photo.pk).update(uploaded_at=yesterday)
    assert "Confirmer le retrait" not in _page(field.get(_url("material", signed)))
    assert "Retirer la photo" not in _page(field.get(_url("photos", signed)))
    for name, pk in (("material_remove", line.pk), ("photo_remove", photo.pk)):
        assert fieldwork.NOT_TODAY in _page(field.post(_url(name, signed, pk), follow=True))
    line.refresh_from_db()
    photo.refresh_from_db()
    assert not line.is_removed and not photo.is_removed


def test_a_colleague_of_the_job_adds_his_own_but_never_takes_mine_back(
    signed, technicien, technicien_b
):
    line, photo = _material(signed, technicien), _add_photo(signed, technicien)
    assert _material(signed, technicien_b, label="Vis").added_by == technicien_b
    with pytest.raises(Http404):
        fieldwork.remove_material(signed, line.pk, actor=technicien_b)
    with pytest.raises(Http404):
        fieldwork.remove_photo(signed, photo.pk, actor=technicien_b)


# Droits (essais négatifs) -------------------------------------------------------------------------


def _writes(job, actor, line, photo):
    yield lambda: _material(job, actor)
    yield lambda: _add_photo(job, actor)
    yield lambda: fieldwork.remove_material(job, line.pk, actor=actor)
    yield lambda: fieldwork.remove_photo(job, photo.pk, actor=actor)


def _state(job) -> tuple:
    return (
        Intervention.objects.values_list("status", "version").get(pk=job.pk),
        sorted(MaterialLine.objects.values_list("pk", "removed_at")),
        sorted(Attachment.objects.values_list("pk", "removed_at")),
        AuditEntry.objects.filter(object_type="intervention").count(),
    )


@pytest.mark.parametrize("status", BILLED)
def test_once_closed_by_the_office_every_addition_is_refused_without_a_word_on_the_invoice(
    field, signed, technicien, status
):
    line, photo = _material(signed, technicien), _add_photo(signed, technicien)
    factories.force_status(signed, status)
    before = _state(signed)
    for write in _writes(signed, technicien, line, photo):
        with pytest.raises(fieldwork.FieldLockedError) as refused:
            write()
        assert refused.value.message == "Cette intervention est close : dites-le au bureau."
    for name, args in (
        ("material", []),
        ("photos", []),
        ("material_remove", [line.pk]),
        ("photo_remove", [photo.pk]),
    ):
        data = {**SIPHON, "token": uuid.uuid4(), "camera": files.image("x.jpg", "JPEG", (64, 48))}
        response = field.post(_url(name, signed, *args), data)
        assert response.url == _url("detail", signed)
        page = _page(field.get(response.url))
        assert "Cette intervention est close : dites-le au bureau." in page
        pages.assert_absent(page, MONEY, (name, status))
    assert _state(signed) == before


@pytest.mark.parametrize("status", BILLED)
def test_the_finished_sheet_is_the_same_before_and_after_the_office_closes_it(
    field, signed, technicien, status
):
    """Rien ne trahit la facture : la carte reste, le refus vient au toucher (D-031, D-809)."""
    _material(signed, technicien)
    urls = [_url("detail", signed), reverse("field:planning"), reverse("field:week")]
    before = [_same(_page(field.get(url))) for url in urls]
    assert "Un oubli ?" in before[0]
    factories.force_status(signed, status)
    assert [_same(_page(field.get(url))) for url in urls] == before
    for page in before:
        pages.assert_absent(page, MONEY, status)
    for name in ("material", "photos"):  # la page ne s'ouvre pas : rien n'est saisi pour rien
        response = field.get(_url(name, signed))
        assert response.url == _url("detail", signed)
        assert "Cette intervention est close : dites-le au bureau." in _page(
            field.get(response.url)
        )


def test_a_cancelled_job_does_not_exist_any_more(field, signed, technicien):
    line, photo = _material(signed, technicien), _add_photo(signed, technicien)
    factories.force_status(signed, "annulee")
    before = _state(signed)
    for write in _writes(signed, technicien, line, photo):
        with pytest.raises(Http404):
            write()
    assert field.get(_url("material", signed)).status_code == 404
    assert field.post(_url("photos", signed), {}).status_code == 404
    assert _state(signed) == before


def test_a_job_to_continue_waits_for_its_new_date(field, signed, technicien):
    line, photo = _covered(signed)
    factories.force_status(signed, "a_poursuivre")
    before = _state(signed)
    for write in _writes(signed, technicien, line, photo):
        with pytest.raises(fieldwork.FieldLockedError, match="vous ne pouvez plus la modifier"):
            write()
    assert _state(signed) == before


def test_a_worker_who_is_not_on_the_job_gets_404(login_client, signed, technicien, technicien_b):
    line, photo = _material(signed, technicien), _add_photo(signed, technicien)
    Assignment.objects.filter(intervention=signed, worker=technicien_b).delete()
    before = _state(signed)
    for write in _writes(signed, technicien_b, line, photo):
        with pytest.raises(Http404):
            write()
    client = login_client(technicien_b)
    for name, args in (
        ("material", []),
        ("photos", []),
        ("material_remove", [line.pk]),
        ("photo_remove", [photo.pk]),
    ):
        data = {**SIPHON, "token": uuid.uuid4()}
        assert client.post(_url(name, signed, *args), data).status_code == 404, name
        if not args:
            assert client.get(_url(name, signed)).status_code == 404, name
    assert _state(signed) == before


@pytest.mark.parametrize("role", ["sous_traitant", "bureau"])
def test_a_subcontractor_or_an_office_account_never_adds_from_the_field(
    login_client, make_user, bureau, signed, technicien, role
):
    """Même affecté, un compte qui ne va pas sur le terrain n'a ni ces pages ni ces écritures."""
    line, photo = _material(signed, technicien), _add_photo(signed, technicien)
    if role == "sous_traitant":
        other = factories.subcontractor(factories.company(bureau))
    else:
        other = make_user("autre.test", role=role, first_name="Alix", last_name="Autre")
    Assignment.objects.create(intervention=signed, worker=other, assigned_by=bureau)
    before = _state(signed)
    for write in _writes(signed, other, line, photo):
        with pytest.raises(Http404):
            write()
    client = login_client(other)
    for name in ("detail", "material", "photos"):
        assert client.get(_url(name, signed)).status_code == 403, name
    for name in ("material", "photos"):
        data = {**SIPHON, "token": uuid.uuid4()}
        assert client.post(_url(name, signed), data).status_code == 403, name
    assert _state(signed) == before


# Bureau : la marque avant de facturer ------------------------------------------------------------


def _read_by_the_office(office, job) -> tuple[str, str, str]:
    """La fiche, « À facturer » et « État et facturation »."""
    args = [job.number]
    return (
        _page(office.get(reverse("interventions:detail", args=args))),
        _page(office.get(reverse("billing:to_invoice"))),
        _page(office.get(reverse("interventions:status", args=args))),
    )


def test_the_office_reads_what_was_added_before_it_invoices(office, signed, technicien):
    assert not [page for page in _read_by_the_office(office, signed) if "après la sig" in page]
    line = _material(signed, technicien)
    _add_photo(signed, technicien)
    sheet, to_invoice, status = _read_by_the_office(office, signed)
    at = f"{timezone.localtime(line.created_at):%d.%m.%Y à %H:%M}"
    by = f"noté par {technicien.display_name}, le {at}"
    assert re.search(rf"Siphon[^§]*?{re.escape(by)}[^§]*?Ajouté après la signature", sheet)
    assert sheet.count("Ajouté après la signature") == 1  # le siphon, jamais le joint signé
    assert sheet.count("Ajoutée après la signature") == 1  # une photo sur les deux
    assert "Ajouté après la signature" in to_invoice
    assert "Ajouté après la signature : Siphon × 2, 1 photo." in status


def test_an_addition_taken_back_leaves_no_mark(office, signed, technicien):
    line, photo = _material(signed, technicien), _add_photo(signed, technicien)
    fieldwork.remove_material(signed, line.pk, actor=technicien)
    fieldwork.remove_photo(signed, photo.pk, actor=technicien)
    assert not [page for page in _read_by_the_office(office, signed) if "après la sig" in page]


def test_a_photo_the_office_shows_later_is_not_an_addition(office, bureau, technicien, today):
    """Cachée au moment du passage, elle n'est pas couverte ; elle existait pourtant déjà."""
    job = factories.planned(bureau, [technicien], today)
    photo = _add_photo(job, technicien)
    Attachment.objects.filter(pk=photo.pk).update(visible_to_field=False)
    field_ends.finish(job, actor=technicien, token=uuid.uuid4())
    Attachment.objects.filter(pk=photo.pk).update(visible_to_field=True)
    assert Attachment.objects.get(pk=photo.pk).visit_id is None
    assert visits.added_since([job]) == {}


def test_the_marks_of_a_page_cost_the_same_for_one_or_three_jobs(
    signed, bureau, technicien, technicien_b, today, django_assert_num_queries
):
    jobs = [signed, *(_signed(bureau, technicien, technicien_b, today) for _ in range(2))]
    for job in jobs:
        _material(job, technicien)
        _add_photo(job, technicien)
    for page in (jobs[:1], jobs):
        with django_assert_num_queries(3):
            found = visits.added_since(page)
        assert [found[job.pk].what for job in page] == ["Siphon × 2, 1 photo"] * len(page)


def test_a_refused_invoice_says_what_was_added(office, signed, technicien):
    """« Facturer » ouvert avant l'ajout : refusé une fois, la phrase nomme le siphon ; la référence
    tapée reste."""
    url = reverse("interventions:status", args=[signed.number])
    data = {"action": billing.INVOICE, "invoice-reference": "FA-2026-1"}
    seen = {"invoice-version": signed.version}
    _material(signed, technicien)
    page = _page(office.post(url, data | seen))
    assert (
        "rien n'est enregistré. Ajouté après la signature : Siphon × 2. Votre saisie est gardée"
        in page
    )
    assert page.count("Ajouté après la signature") == 1  # la phrase du refus, sans la redire
    assert 'value="FA-2026-1"' in page
    signed.refresh_from_db()
    assert office.post(url, data | {"invoice-version": signed.version}).status_code == 302
    signed.refresh_from_db()
    assert signed.status == Status.FACTUREE


def test_an_invoice_form_opened_before_the_addition_is_refused_once(signed, bureau, technicien):
    """D-048 : la référence n'est pas enregistrée sans que le bureau ait vu les siphons."""
    seen = signed.version
    _material(signed, technicien)
    with pytest.raises(billing.StaleVersionError):
        billing.apply(signed, billing.INVOICE, actor=bureau, version=seen, reference="FA-1")
    signed.refresh_from_db()
    assert (signed.status, signed.invoice_ref) == (Status.TERMINEE, "")
    billing.apply(signed, billing.INVOICE, actor=bureau, version=signed.version, reference="FA-1")
    signed.refresh_from_db()
    assert signed.status == Status.FACTUREE


def test_before_the_end_a_line_still_changes_no_version(bureau, technicien, today):
    job = factories.planned(bureau, [technicien], today)
    line = _material(job, technicien)
    fieldwork.remove_material(job, line.pk, actor=technicien)
    before = job.version
    job.refresh_from_db()
    assert job.version == before


def test_a_correction_of_the_office_still_takes_the_addition_back(signed, bureau, technicien):
    line = _material(signed, technicien)
    signed.refresh_from_db()
    corrections.remove_material(signed, line.pk, actor=bureau, version=signed.version)
    line.refresh_from_db()
    assert line.is_removed and line.removed_by == bureau
