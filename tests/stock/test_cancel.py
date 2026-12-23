"""Annulation d'une prise (spec 017, US5, T033 ; FR-015 à FR-017, D-292, research.md R4).

« Annuler » le jour même remet le matériel au dépôt (« Prise annulée ») et, pour une
intervention, retire la ligne par les règles de la V1 ; le retrait d'une ligne venue du dépôt
depuis l'écran « Matériel » annule la prise de la même façon, le jour même aussi, et le dit
(D-689). Les corrections du bureau ne changent jamais le stock. Chaque refus a son message et
rien ne change. Données fictives, aucun prix.
"""

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from apps.interventions import corrections, fieldwork
from apps.interventions.forms_field import TOO_LARGE
from apps.interventions.models import MaterialLine, Visit, VisitOutcome, VisitProof
from apps.stock import queries, services
from apps.stock.models import LIMIT, Article, Kind, Movement
from apps.worksites import services as worksite_services
from tests import factories
from tests.locks import race

pytestmark = pytest.mark.django_db


def take(actor, article, quantity="2", **target):
    return services.take(
        actor=actor,
        article=article,
        quantity=quantity,
        unit=article.unit,
        token=uuid.uuid4(),
        **target,
    ).movement


def stock(article) -> Decimal:
    return Article.objects.get(pk=article.pk).quantity


def cancels(movement) -> list[Movement]:
    return list(Movement.objects.filter(cancels=movement))


def refused(message, movement, actor):
    with pytest.raises(ValidationError) as caught:
        services.cancel_take(movement.pk, actor=actor)
    assert caught.value.messages == [message]


def line_of(movement) -> MaterialLine:
    return MaterialLine.objects.get(pk=movement.material_line_id)


def yesterday(movement) -> None:
    Movement.objects.filter(pk=movement.pk).update(
        created_at=movement.created_at - timedelta(days=1)
    )


# Annuler --------------------------------------------------------------------------------------


def test_cancelling_an_intervention_take_brings_the_material_back(technicien, item, job):
    movement = take(technicien, item, intervention=job)
    cancel = services.cancel_take(movement.pk, actor=technicien)
    assert stock(item) == Decimal("10")
    assert (cancel.kind, cancel.quantity, cancel.balance, cancel.cancels_id) == (
        Kind.CANCEL,
        Decimal("2"),
        Decimal("10"),
        movement.pk,
    )
    line = line_of(movement)
    assert line.removed_at is not None and line.removed_by == technicien
    assert queries.todays_takes(technicien) == []


@pytest.mark.parametrize("target", ["worksite", "nothing"])
def test_cancelling_a_worksite_take_or_one_for_nothing(technicien, item, site, target):
    movement = take(technicien, item, **({"worksite": site} if target == "worksite" else {}))
    services.cancel_take(movement.pk, actor=technicien)
    assert stock(item) == Decimal("10")
    assert len(cancels(movement)) == 1


def test_a_worksite_take_is_cancelled_after_the_worksite_closed(technicien, bureau, item, site):
    movement = take(technicien, item, worksite=site)
    worksite_services.cancel(site, actor=bureau)
    services.cancel_take(movement.pk, actor=technicien)
    assert stock(item) == Decimal("10")


def test_a_worksite_take_is_cancelled_after_leaving_the_team(technicien, item, site):
    movement = take(technicien, item, worksite=site)
    site.team.remove(technicien)
    services.cancel_take(movement.pk, actor=technicien)
    assert stock(item) == Decimal("10")


def test_a_take_is_cancelled_only_once(technicien, item, site):
    movement = take(technicien, item, worksite=site)
    services.cancel_take(movement.pk, actor=technicien)
    refused(services.ALREADY_CANCELLED, movement, technicien)
    assert stock(item) == Decimal("10") and len(cancels(movement)) == 1


def test_a_take_of_another_day_is_refused(technicien, item, job):
    movement = take(technicien, item, intervention=job)
    yesterday(movement)
    refused(services.NOT_TODAY, movement, technicien)
    assert stock(item) == Decimal("8") and line_of(movement).removed_at is None


def test_a_take_of_someone_else_is_not_found(technicien, office_field, item):
    movement = take(technicien, item)
    with pytest.raises(Http404):
        services.cancel_take(movement.pk, actor=office_field)
    assert stock(item) == Decimal("8")


# Refus de la V1 -------------------------------------------------------------------------------


def test_a_line_of_a_signed_visit_is_refused_with_the_v1_reason(technicien, item, job):
    movement = take(technicien, item, intervention=job)
    visit = Visit.objects.create(
        intervention=job,
        recorded_by=technicien,
        outcome=VisitOutcome.TERMINEE,
        proof=VisitProof.ABSENT,
        summary='{"version":1}',
    )
    MaterialLine.objects.filter(pk=movement.material_line_id).update(visit=visit)
    refused(fieldwork.COVERED_MATERIAL, movement, technicien)
    assert stock(item) == Decimal("8") and line_of(movement).removed_at is None


@pytest.mark.parametrize("status", ["a_poursuivre", "facturee"])
def test_a_closed_intervention_gives_the_v1_message(technicien, item, job, status):
    movement = take(technicien, item, intervention=job)
    factories.force_status(job, status)
    job.refresh_from_db()
    message = fieldwork.CLOSED_BY_OFFICE  # sans un mot de la facture (D-809)
    if status == "a_poursuivre":
        message = fieldwork.locked_message(job)
    refused(message, movement, technicien)
    assert stock(item) == Decimal("8") and line_of(movement).removed_at is None


def test_an_intervention_no_longer_his_changes_nothing(technicien, item, job):
    movement = take(technicien, item, intervention=job)
    factories.force_status(job, "annulee")
    refused(services.GONE_TO_CANCEL, movement, technicien)
    assert stock(item) == Decimal("8") and line_of(movement).removed_at is None


# Écran « Matériel » ---------------------------------------------------------------------------


def test_removing_the_line_from_the_material_screen_cancels_the_take(field, technicien, item, job):
    """R50-5 : la question et le message disent que le matériel revient au dépôt."""
    movement = take(technicien, item, intervention=job)
    fieldwork.add_material(
        job, actor=technicien, token=uuid.uuid4(), quantity="1", unit="pce", label="Filasse"
    )
    page = field.get(reverse("field:material", args=[job.number])).content.decode()
    assert page.count("Le matériel revient au dépôt.") == 1  # pas pour la ligne écrite à la main
    url = reverse("field:material_remove", args=[job.number, movement.material_line_id])
    said = field.post(url, follow=True).content.decode()
    assert "Matériel retiré : 2 pce Joint d&#x27;essai 40 mm, de retour au dépôt." in said
    assert stock(item) == Decimal("10")
    assert [cancel.actor for cancel in cancels(movement)] == [technicien]


def test_a_take_of_another_day_is_no_longer_removed_from_the_material_screen(
    field, technicien, item, job
):
    """R50-5, D-689 : le lendemain, « Demandez au bureau » à la place de « Retirer » ; une page
    ouverte la veille est refusée, sans rien changer."""
    movement = take(technicien, item, intervention=job)
    yesterday(movement)
    movement.refresh_from_db()
    url = reverse("field:material_remove", args=[job.number, movement.material_line_id])
    page = field.get(reverse("field:material", args=[job.number])).content.decode()
    day = timezone.localtime(movement.created_at)
    assert f"Pris au dépôt le {day:%d.%m.%Y} : demandez au bureau." in page and url not in page
    said = field.post(url, follow=True).content.decode()
    assert "Cette prise n&#x27;est pas d&#x27;aujourd&#x27;hui : demandez au bureau." in said
    assert stock(item) == Decimal("8") and cancels(movement) == []
    assert line_of(movement).removed_at is None


def test_a_line_typed_by_hand_changes_no_stock(technicien, item, job):
    outcome = fieldwork.add_material(
        job, actor=technicien, token=uuid.uuid4(), quantity="1", unit="pce", label="Joint"
    )
    fieldwork.remove_material(job, outcome.added[0].pk, actor=technicien)
    assert stock(item) == Decimal("10")
    assert not Movement.objects.filter(kind=Kind.CANCEL).exists()


# Unité changée, bornes, corrections du bureau -------------------------------------------------


def test_after_a_unit_change_cancel_is_refused_and_the_screen_removes_without_stock(
    technicien, item, job
):
    movement = take(technicien, item, intervention=job)
    Article.objects.filter(pk=item.pk).update(unit="m")
    refused(services.UNIT_CHANGED_SINCE, movement, technicien)
    assert line_of(movement).removed_at is None
    assert fieldwork.remove_material(job, movement.material_line_id, actor=technicien) is True
    assert line_of(movement).removed_at is not None
    assert stock(item) == Decimal("8") and cancels(movement) == []


def test_a_unit_changed_during_the_cancel_undoes_everything(technicien, item, job, monkeypatch):
    movement = take(technicien, item, intervention=job)
    real = fieldwork.remove_material

    def unit_changed_first(*args, **kwargs):
        Article.objects.filter(pk=item.pk).update(unit="m")
        return real(*args, **kwargs)

    monkeypatch.setattr(services.fieldwork, "remove_material", unit_changed_first)
    refused(services.UNIT_CHANGED_SINCE, movement, technicien)
    assert line_of(movement).removed_at is None and cancels(movement) == []


def test_a_cancel_beyond_the_bounds_is_refused_and_the_screen_removes_without_stock(
    technicien, item, job
):
    movement = take(technicien, item, intervention=job)
    Article.objects.filter(pk=item.pk).update(quantity=LIMIT)
    refused(TOO_LARGE, movement, technicien)
    assert line_of(movement).removed_at is None
    fieldwork.remove_material(job, movement.material_line_id, actor=technicien)
    assert line_of(movement).removed_at is not None
    assert stock(item) == LIMIT and cancels(movement) == []


def test_a_worksite_cancel_beyond_the_bounds_is_refused(technicien, item, site):
    movement = take(technicien, item, worksite=site)
    Article.objects.filter(pk=item.pk).update(quantity=LIMIT)
    refused(TOO_LARGE, movement, technicien)
    assert stock(item) == LIMIT


@pytest.mark.parametrize("correction", ["correct", "remove"])
def test_an_office_correction_never_changes_the_stock(technicien, bureau, item, job, correction):
    movement = take(technicien, item, intervention=job)
    job.refresh_from_db()
    if correction == "correct":
        corrections.correct_material(
            job,
            movement.material_line_id,
            actor=bureau,
            version=job.version,
            quantity="3",
            unit="pce",
            label=item.name,
        )
    else:
        corrections.remove_material(
            job, movement.material_line_id, actor=bureau, version=job.version
        )
    assert stock(item) == Decimal("8")
    refused(services.LINE_GONE, movement, technicien)
    [today] = queries.todays_takes(technicien)
    assert (today.can_cancel, today.refusal) == (False, services.LINE_GONE)


# Écran « Mes prises du jour » -----------------------------------------------------------------


def test_the_cancel_button_and_its_message(field, technicien, item, job):
    movement = take(technicien, item, intervention=job)
    url = reverse("stock:take_cancel", args=[movement.pk])
    page = field.get(reverse("stock:take")).content.decode()
    assert f'action="{url}"' in page and "Annuler la prise" in page
    response = field.post(url, follow=True)
    html = response.content.decode()
    assert "Prise annulée : 2 pce Joint d&#x27;essai 40 mm, de retour au dépôt." in html
    assert "Aucune prise aujourd'hui." in html
    assert stock(item) == Decimal("10")


def test_a_refused_cancel_says_why_and_htmx_goes_back(field, technicien, item, job):
    movement = take(technicien, item, intervention=job)
    factories.force_status(job, "annulee")
    url = reverse("stock:take_cancel", args=[movement.pk])
    response = field.post(url, HTTP_HX_REQUEST="true")
    assert response.status_code == 200 and response["HX-Redirect"] == reverse("stock:take")
    html = field.get(reverse("stock:take")).content.decode()
    assert "Cette intervention n&#x27;est pas ou plus parmi les vôtres : rien ne change." in html
    assert stock(item) == Decimal("8")


def test_no_cancel_button_for_a_line_already_gone(field, technicien, bureau, item, job):
    movement = take(technicien, item, intervention=job)
    job.refresh_from_db()
    corrections.remove_material(job, movement.material_line_id, actor=bureau, version=job.version)
    page = field.get(reverse("stock:take")).content.decode()
    assert reverse("stock:take_cancel", args=[movement.pk]) not in page
    assert "Cette ligne a déjà été retirée ou corrigée : le stock ne change pas." in page


# En même temps (vraies transactions) ----------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_two_cancels_at_once_are_one(technicien, bureau):
    with transaction.atomic():
        item = factories.article(bureau, name="Joint d'essai 40 mm")
        movement = take(technicien, item)
    outcomes = race(
        lambda: services.cancel_take(movement.pk, actor=technicien),
        lambda: services.cancel_take(movement.pk, actor=technicien),
    )
    assert outcomes["second"] == [services.ALREADY_CANCELLED]
    assert len(cancels(movement)) == 1 and stock(item) == Decimal("10")


@pytest.mark.django_db(transaction=True)
def test_two_cancels_of_an_intervention_take_at_once_are_one(technicien, bureau):
    with transaction.atomic():
        item = factories.article(bureau, name="Joint d'essai 40 mm")
        job = factories.planned(bureau, [technicien], timezone.localdate())
        movement = take(technicien, item, intervention=job)
    outcomes = race(
        lambda: services.cancel_take(movement.pk, actor=technicien),
        lambda: services.cancel_take(movement.pk, actor=technicien),
    )
    assert outcomes["second"] == [services.ALREADY_CANCELLED]
    assert len(cancels(movement)) == 1 and stock(item) == Decimal("10")


@pytest.mark.django_db(transaction=True)
def test_a_take_and_a_removal_on_the_same_intervention_do_not_deadlock(technicien, bureau):
    with transaction.atomic():
        item = factories.article(bureau, name="Joint d'essai 40 mm")
        job = factories.planned(bureau, [technicien], timezone.localdate())
        first = take(technicien, item, intervention=job)
    race(
        lambda: take(technicien, item, "1", intervention=job),
        lambda: fieldwork.remove_material(job, first.material_line_id, actor=technicien),
    )
    assert stock(item) == Decimal("9")
    total = sum(Movement.objects.filter(article=item).values_list("quantity", flat=True))
    assert total == Decimal("9")
