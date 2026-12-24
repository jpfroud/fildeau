"""Travaux supplémentaires (spec 020, US1 et US2 ; D-330, D-331 ; tâches T009, T012, T014,
T015). Comptes, chantiers et descriptions fictifs."""

import re
import threading

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.urls import reverse
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.notifications.models import Notification
from apps.worksites import extras, files, services
from apps.worksites.models import ExtraWork, ExtraWorkState, Photo
from tests import files as test_files
from tests.pages import as_read
from tests.worksites import make

pytestmark = pytest.mark.django_db

TEXT = "Remplacement d'une vanne d'arrêt"
TO_CLASSIFY, BILLABLE, NOT_BILLABLE = ExtraWorkState.values


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, team=[technicien])


@pytest.fixture
def step(site, bureau, technicien):
    return make.step(site, bureau, label="Colonnes", team=[technicien])


def _photos(count=2):
    return files.reduce_all([test_files.image(name=f"vanne-{n}.png") for n in range(count)])


def _invoiced(site, step, bureau):
    make.finish(step, bureau)
    services.set_invoice(site, "FA-ESSAI-1", actor=bureau)
    site.refresh_from_db()
    return site


def _journal(action):
    return list(AuditEntry.objects.filter(action=action).order_by("id"))


def _detail(site):
    return reverse("worksites:detail", args=[site.number])


def _words(page: str) -> str:
    """Ce qui se lit, sans les balises."""
    return re.sub(r"<[^>]*>", " ", page)


# Noter (T009) -------------------------------------------------------------------------------


def test_add_notes_a_work_to_classify_with_its_photos_on_its_step(site, step, technicien):
    before = Notification.objects.count()
    work = extras.add(site, actor=technicien, text=TEXT, step=step, reduced=_photos())
    work.refresh_from_db()
    assert (work.state, work.after_invoice, work.author, work.step) == (
        TO_CLASSIFY,
        False,
        technicien,
        step,
    )
    assert (work.classified_at, work.classified_by, work.removed_at) == (None, None, None)
    photos = list(Photo.objects.filter(extra_work=work))
    assert len(photos) == 2 and {photo.step for photo in photos} == {step}
    assert services.step_has_photo(step)
    [entry] = _journal("worksite.extra_add")
    assert (entry.object_type, entry.object_id, entry.field, entry.new_value) == (
        "worksite",
        str(site.pk),
        f"extra:{work.pk}",
        TEXT,
    )
    assert Notification.objects.count() == before


def test_a_work_noted_on_an_invoiced_site_is_noted_after_the_invoice(
    site, step, bureau, technicien
):
    _invoiced(site, step, bureau)
    work = extras.add(site, actor=technicien, text=TEXT)
    assert work.after_invoice and work.state == TO_CLASSIFY


def test_add_is_refused_on_a_cancelled_site(site, bureau, technicien):
    services.cancel(site, actor=bureau)
    with pytest.raises(ValidationError) as refused:
        extras.add(site, actor=technicien, text=TEXT, reduced=_photos(1))
    assert refused.value.messages == [files.CANCELLED]
    assert not ExtraWork.objects.exists() and not Photo.objects.exists()


def test_add_refuses_a_removed_step_or_a_step_of_another_site(site, step, bureau, technicien):
    other = make.step(make.worksite(bureau, name="Autre chantier"), bureau, label="Ailleurs")
    with pytest.raises(ValidationError) as refused:
        extras.add(site, actor=technicien, text=TEXT, step=other)
    assert refused.value.messages == [files.STEP_ELSEWHERE]
    gone = make.step(site, bureau, label="Retirée")
    services.remove_step(gone, actor=bureau)
    with pytest.raises(ValidationError) as refused:
        extras.add(site, actor=technicien, text=TEXT, step=gone)
    assert refused.value.messages == [files.STEP_GONE]
    assert not ExtraWork.objects.exists()


def test_excerpt_is_one_short_line():
    assert extras.excerpt("  Vanne\n\nd'arrêt  ") == "Vanne d'arrêt"
    long = "mot " * 40
    assert len(extras.excerpt(long)) == extras.EXCERPT and extras.excerpt(long).endswith("…")


def test_the_team_and_the_office_note_a_work_without_notification(
    field, office, site, step, technicien
):
    before = Notification.objects.count()
    url = reverse("worksites:extra_add", args=[site.number])
    response = field.post(
        url,
        {"step": step.pk, "text": f"  {TEXT}. ", "camera": test_files.image()},
        follow=True,
    )
    page = response.content.decode()
    assert "Travail supplémentaire enregistré." in page and escape(TEXT) in page
    work = ExtraWork.objects.get()
    assert (work.text, work.step, work.author) == (f"{TEXT}.", step, technicien)
    assert Photo.objects.get().extra_work == work
    assert office.post(url, {"text": "Raccord fictif du bureau"}).status_code == 302
    assert ExtraWork.objects.count() == 2
    assert Notification.objects.count() == before


def test_the_form_preselects_only_an_active_step_of_this_site(field, site, step, bureau):
    url = reverse("worksites:extra_add", args=[site.number])
    chosen = f'<option value="{step.pk}" selected>'
    assert chosen in field.get(url, {"etape": step.pk}).content.decode()
    other = make.step(make.worksite(bureau, name="Autre"), bureau, label="Ailleurs")
    gone = make.step(site, bureau, label="Retirée")
    services.remove_step(gone, actor=bureau)
    for value in (other.pk, gone.pk, "abc", ""):
        # Jamais une autre : à sa place, celle où la personne travaille (D-681).
        page = field.get(url, {"etape": value}).content.decode()
        assert re.findall(r'<option value="(\d+)" selected>', page) == [str(step.pk)]
        assert f'<option value="{other.pk}"' not in page
        assert f'<option value="{gone.pk}"' not in page
        assert f'value="{other.pk}"' not in page and f'value="{gone.pk}"' not in page


def test_the_form_refuses_an_empty_description_and_a_foreign_step(field, site, bureau):
    url = reverse("worksites:extra_add", args=[site.number])
    response = field.post(url, {"text": "   "})
    assert response.status_code == 200 and "Décrivez le travail." in response.content.decode()
    other = make.step(make.worksite(bureau, name="Autre"), bureau, label="Ailleurs")
    response = field.post(url, {"text": TEXT, "step": other.pk})
    assert response.status_code == 200
    assert not ExtraWork.objects.exists()


def test_photos_follow_the_rules_of_the_lot_f5(field, site):
    url = reverse("worksites:extra_add", args=[site.number])
    response = field.post(
        url, {"text": TEXT, "gallery": [test_files.pdf("faux.png", declared="image/png")]}
    )
    assert response.status_code == 200
    assert not ExtraWork.objects.exists() and not Photo.objects.exists()


def test_a_technician_outside_the_team_gets_404(login_client, site, technicien_b):
    other = login_client(technicien_b)
    url = reverse("worksites:extra_add", args=[site.number])
    assert other.get(url).status_code == 404
    assert other.post(url, {"text": TEXT}).status_code == 404
    assert not ExtraWork.objects.exists()


def test_a_cancelled_site_sends_back_to_its_sheet(field, office, site, bureau):
    """Le bureau revient à la fiche avec le message ; le terrain ne voit plus le chantier."""
    services.cancel(site, actor=bureau)
    url = reverse("worksites:extra_add", args=[site.number])
    assert office.get(url).status_code == 302
    response = office.post(url, {"text": TEXT}, follow=True)
    assert escape(files.CANCELLED) in response.content.decode()
    assert field.post(url, {"text": TEXT}).status_code == 404
    assert not ExtraWork.objects.exists()


# Retirer (T012, T015) -----------------------------------------------------------------------


def test_the_author_removes_a_work_to_classify_its_photos_stay(site, step, technicien, media):
    work = extras.add(site, actor=technicien, text=TEXT, step=step, reduced=_photos())
    names = [photo.file.name for photo in Photo.objects.filter(extra_work=work)]
    assert extras.remove(work, actor=technicien)
    work.refresh_from_db()
    assert work.removed_at is not None and work.removed_by == technicien
    assert Photo.objects.filter(extra_work=work, removed_at__isnull=True).count() == 2
    assert all((media / name).exists() for name in names)
    assert not extras.remove(work, actor=technicien)  # déjà retiré : rien ne change
    [entry] = _journal("worksite.extra_remove")
    assert (entry.field, entry.old_value) == (f"extra:{work.pk}", TEXT)


def test_once_classified_the_author_no_longer_removes_it(site, bureau, technicien):
    work = extras.add(site, actor=technicien, text=TEXT)
    extras.classify(work, BILLABLE, actor=bureau)
    with pytest.raises(ValidationError) as refused:
        extras.remove(work, actor=technicien)
    assert refused.value.messages == [extras.NO_LONGER_REMOVABLE]
    for word in ("factur", "classé", "À décider", "facturer ou non"):
        assert word not in extras.NO_LONGER_REMOVABLE
    work.refresh_from_db()
    assert work.removed_at is None


def test_another_team_member_may_not_remove_it(site, technicien, technicien_b):
    site.team.add(technicien_b)
    work = extras.add(site, actor=technicien, text=TEXT)
    with pytest.raises(PermissionDenied):
        extras.remove(work, actor=technicien_b)


def test_the_author_still_removes_a_work_noted_after_the_invoice(site, step, bureau, technicien):
    _invoiced(site, step, bureau)
    work = extras.add(site, actor=technicien, text=TEXT)
    assert extras.remove(work, actor=technicien)


def test_the_office_removes_until_the_invoice_settles_the_work(
    site, step, bureau, direction, technicien
):
    """Classé avant la facture, un travail est figé avec elle ; pas encore classé, il se retire
    encore (D-673, qui précise D-331)."""
    first = extras.add(site, actor=technicien, text=TEXT)
    extras.classify(first, NOT_BILLABLE, actor=bureau)
    assert extras.remove(first, actor=direction)
    second = extras.add(site, actor=technicien, text="Deuxième travail fictif")
    extras.classify(second, NOT_BILLABLE, actor=bureau)
    third = extras.add(site, actor=technicien, text="Troisième travail fictif")
    _invoiced(site, step, bureau)
    with pytest.raises(ValidationError) as refused:
        extras.remove(second, actor=bureau)
    assert refused.value.messages == [extras.INVOICED]
    assert extras.remove(third, actor=bureau)


def test_nothing_is_removed_on_a_cancelled_site(site, bureau, technicien):
    work = extras.add(site, actor=technicien, text=TEXT)
    services.cancel(site, actor=bureau)
    for actor in (technicien, bureau):
        with pytest.raises(ValidationError) as refused:
            extras.remove(work, actor=actor)
        assert refused.value.messages == [extras.CANCELLED]


def test_remove_view_rights_and_messages(
    login_client, field, office, site, technicien, technicien_b
):
    site.team.add(technicien_b)
    work = extras.add(site, actor=technicien, text=TEXT)
    url = reverse("worksites:extra_remove", args=[site.number, work.pk])
    assert login_client(technicien_b).post(url).status_code == 403
    response = field.post(url, follow=True)
    assert "Travail supplémentaire retiré." in response.content.decode()
    again = field.post(url, follow=True).content.decode()
    assert extras.GONE in again
    assert escape(TEXT) not in field.get(_detail(site)).content.decode()
    other_site = make.worksite(site.created_by, name="Autre chantier", team=[technicien])
    other = extras.add(other_site, actor=technicien, text="Ailleurs")
    wrong = reverse("worksites:extra_remove", args=[site.number, other.pk])
    assert field.post(wrong).status_code == 404


def test_the_author_is_refused_without_a_state_word(field, office, site, bureau, technicien):
    work = extras.add(site, actor=technicien, text=TEXT)
    extras.classify(work, BILLABLE, actor=bureau)
    url = reverse("worksites:extra_remove", args=[site.number, work.pk])
    page = field.post(url, follow=True).content.decode()
    assert escape(extras.NO_LONGER_REMOVABLE) in page
    work.refresh_from_db()
    assert work.removed_at is None


def test_once_classified_the_sheet_says_to_ask_the_office(
    field, office, login_client, site, bureau, technicien, technicien_b
):
    """R35-2 : « Retirer » ne disparaît plus sans un mot ; l'état, lui, ne se dit jamais, et le
    travail d'un collègue ne demande rien."""
    site.team.add(technicien_b)
    work = extras.add(site, actor=technicien, text="Percer un mur")
    extras.add(site, actor=technicien, text="Reboucher la saignée")
    ask = "Demandez au bureau pour le retirer."
    assert ask not in field.get(_detail(site)).content.decode()
    for choice in (BILLABLE, NOT_BILLABLE):
        extras.classify(work, choice, actor=bureau)
        page = as_read(field.get(_detail(site)).content.decode())
        assert page.count(ask) == 1
        line = page[page.index(f'id="travail-{work.pk}"') :]
        line = line[: line.index("</li>")]
        assert ask in line and "Retirer<" not in line
        assert not re.search("factur|class|décider", _words(line), re.IGNORECASE)
    for client in (login_client(technicien_b), office):
        assert ask not in client.get(_detail(site)).content.decode()


# Classer (T014) -----------------------------------------------------------------------------


def test_classify_and_reclassify_until_the_invoice(site, bureau, direction, technicien):
    work = extras.add(site, actor=technicien, text=TEXT)
    assert extras.classify(work, BILLABLE, actor=bureau)
    work.refresh_from_db()
    assert (work.state, work.classified_by) == (BILLABLE, bureau)
    assert work.classified_at is not None
    assert not extras.classify(work, BILLABLE, actor=direction)  # même état : rien n'est écrit
    assert extras.classify(work, NOT_BILLABLE, actor=direction)
    work.refresh_from_db()
    assert (work.state, work.classified_by) == (NOT_BILLABLE, direction)
    entries = _journal("worksite.extra_classify")
    assert [(e.old_value, e.new_value) for e in entries] == [
        ("À décider", "À facturer"),
        ("À facturer", "Non facturable"),
    ]
    assert {entry.field for entry in entries} == {f"extra:{work.pk}"}


def test_classify_refuses_an_unknown_state(site, bureau, technicien):
    work = extras.add(site, actor=technicien, text=TEXT)
    for state in (TO_CLASSIFY, "", "paid"):
        with pytest.raises(ValueError):
            extras.classify(work, state, actor=bureau)


def test_classify_is_refused_on_a_cancelled_site_or_once_settled(site, step, bureau, technicien):
    work = extras.add(site, actor=technicien, text=TEXT)
    services.cancel(site, actor=bureau)
    with pytest.raises(ValidationError) as refused:
        extras.classify(work, BILLABLE, actor=bureau)
    assert refused.value.messages == [extras.CANCELLED]
    services.restore(site, actor=bureau)
    extras.classify(work, BILLABLE, actor=bureau)
    _invoiced(site, step, bureau)
    with pytest.raises(ValidationError) as refused:
        extras.classify(work, NOT_BILLABLE, actor=bureau)
    assert refused.value.messages == [extras.INVOICED]
    assert "Effacez d'abord la référence de facture" in extras.INVOICED
    work.refresh_from_db()
    assert work.state == BILLABLE


def test_a_removed_work_is_not_classified(site, bureau, technicien):
    work = extras.add(site, actor=technicien, text=TEXT)
    extras.remove(work, actor=technicien)
    with pytest.raises(ValidationError) as refused:
        extras.classify(work, BILLABLE, actor=bureau)
    assert refused.value.messages == [extras.GONE]


def test_classify_view_rights(field, office, site, technicien):
    work = extras.add(site, actor=technicien, text=TEXT)
    url = reverse("worksites:extra_classify", args=[site.number, work.pk])
    assert field.post(url, {"state": BILLABLE}).status_code == 403
    response = office.post(url, {"state": BILLABLE}, follow=True)
    assert "classé « À facturer »" in response.content.decode()
    work.refresh_from_db()
    assert work.state == BILLABLE
    assert office.post(url, {"state": "paid"}).status_code == 302
    work.refresh_from_db()
    assert work.state == BILLABLE
    other_site = make.worksite(site.created_by, name="Autre chantier")
    other = extras.add(other_site, actor=site.created_by, text="Ailleurs")
    wrong = reverse("worksites:extra_classify", args=[site.number, other.pk])
    assert office.post(wrong, {"state": BILLABLE}).status_code == 404
    # La politique passe avant l'objet : 403 au technicien, même pour un travail inconnu.
    missing = reverse("worksites:extra_classify", args=[site.number, 999999])
    assert field.post(missing, {"state": BILLABLE}).status_code == 403


def test_a_removed_work_sends_back_to_the_sheet_with_a_message(office, site, technicien):
    work = extras.add(site, actor=technicien, text=TEXT)
    extras.remove(work, actor=technicien)
    url = reverse("worksites:extra_classify", args=[site.number, work.pk])
    page = office.post(url, {"state": BILLABLE}, follow=True).content.decode()
    assert extras.GONE in page
    work.refresh_from_db()
    assert work.state == TO_CLASSIFY


# Concurrence (R8) ---------------------------------------------------------------------------
# Comme ``test_steps`` : données posées dans une transaction, puis chaque geste dans sa propre
# connexion et sa propre transaction, lancés ensemble.


def _together(*gestures):
    """Gestes lancés ensemble ; le résultat ou l'erreur de chacun, dans l'ordre donné."""
    barrier = threading.Barrier(len(gestures))
    results = [None] * len(gestures)

    def run(index, gesture):
        try:
            barrier.wait()
            with transaction.atomic():
                results[index] = gesture()
        except Exception as error:  # noqa: BLE001 — vérifiée après
            results[index] = error
        finally:
            connection.close()

    threads = [
        threading.Thread(target=run, args=(index, gesture))
        for index, gesture in enumerate(gestures)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def _posed(bureau, technicien, *, finished=False):
    with transaction.atomic():
        site = make.worksite(bureau, team=[technicien])
        step = make.step(site, bureau, label="Colonnes", team=[technicien])
        work = extras.add(site, actor=technicien, text=TEXT)
        if finished:
            make.finish(step, bureau)
    return site, work


@pytest.mark.django_db(transaction=True)
def test_two_classifications_at_once_both_in_the_journal(bureau, direction, technicien):
    _site, work = _posed(bureau, technicien)
    results = _together(
        lambda: extras.classify(work, BILLABLE, actor=bureau),
        lambda: extras.classify(work, NOT_BILLABLE, actor=direction),
    )
    assert results == [True, True]
    work.refresh_from_db()
    entries = _journal("worksite.extra_classify")
    assert len(entries) == 2  # l'un après l'autre : le dernier compte
    assert work.get_state_display() == entries[-1].new_value


@pytest.mark.django_db(transaction=True)
def test_classify_while_the_invoice_reference_is_saved(bureau, direction, technicien):
    """Les deux gestes passent, l'un après l'autre ; le travail est compris dans la facture
    seulement s'il a été classé avant elle (D-673)."""
    site, work = _posed(bureau, technicien, finished=True)
    results = _together(
        lambda: services.set_invoice(site, "FA-ESSAI-2", actor=bureau),
        lambda: extras.classify(work, BILLABLE, actor=direction),
    )
    assert results == [True, True]
    work.refresh_from_db()
    site.refresh_from_db()
    [invoiced], [classified] = _journal("worksite.invoice"), _journal("worksite.extra_classify")
    first = classified.pk < invoiced.pk
    assert extras.reading(site, work) == (extras.INCLUDED if first else BILLABLE)


@pytest.mark.django_db(transaction=True)
def test_the_author_removes_while_the_office_classifies(bureau, technicien):
    _site, work = _posed(bureau, technicien)
    results = _together(
        lambda: extras.remove(work, actor=technicien),
        lambda: extras.classify(work, BILLABLE, actor=bureau),
    )
    work.refresh_from_db()
    passed = [result is True for result in results]
    assert passed.count(True) == 1  # le premier geste passe, le second est refusé
    if passed[0]:
        assert work.removed_at is not None and work.state == TO_CLASSIFY
        assert results[1].messages == [extras.GONE]
    else:
        assert work.removed_at is None and work.state == BILLABLE
        assert results[0].messages == [extras.NO_LONGER_REMOVABLE]
