"""Service de la prise (spec 017, US1, T011) : le stock, le mouvement et la ligne de matériel de la
V1 dans une transaction ; refus sans rien enregistrer ; renvoi du même formulaire. Données
fictives, aucun prix."""

import uuid
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions import fieldwork
from apps.interventions.models import MaterialLine
from apps.stock import notify, services
from apps.stock.models import Article, Kind, Movement, StockSettings
from apps.worksites import services as worksite_services
from tests import factories, field_ends
from tests.worksites import make

pytestmark = pytest.mark.django_db


def take(actor, article, quantity="2", *, unit=None, token=None, **target):
    return services.take(
        actor=actor,
        article=article,
        quantity=quantity,
        unit=article.unit if unit is None else unit,
        token=token or uuid.uuid4(),
        **target,
    )


def stock(article) -> Decimal:
    return Article.objects.get(pk=article.pk).quantity


def nothing_recorded(article, quantity="10") -> None:
    assert stock(article) == Decimal(quantity)
    assert not Movement.objects.filter(kind=Kind.TAKE).exists()
    assert not MaterialLine.objects.exists()


def refused(message, *args, **kwargs) -> None:
    with pytest.raises(ValidationError) as caught:
        take(*args, **kwargs)
    assert caught.value.messages == [message]


# Prises enregistrées ----------------------------------------------------------------------


def test_a_take_for_an_intervention_adds_its_material_line(technicien, item, job):
    result = take(technicien, item, "2", intervention=job)
    assert stock(item) == Decimal("8")
    line = MaterialLine.objects.get()
    assert (str(line), line.added_by, line.intervention) == (
        "2 pce · Joint d'essai 40 mm",
        technicien,
        job,
    )
    movement = result.movement
    assert (movement.kind, movement.quantity, movement.unit, movement.balance) == (
        Kind.TAKE,
        Decimal("-2"),
        "pce",
        Decimal("8"),
    )
    assert (movement.intervention, movement.material_line, movement.worksite) == (job, line, None)
    assert movement.actor == technicien and movement.token is not None
    assert AuditEntry.objects.filter(action="material.add", object_id=job.pk).count() == 1


def test_a_take_for_a_worksite_of_the_team(technicien, item, site):
    movement = take(technicien, item, "2", worksite=site).movement
    assert (movement.worksite, movement.intervention, movement.material_line) == (site, None, None)
    assert stock(item) == Decimal("8")
    assert not MaterialLine.objects.exists()


def test_a_take_for_nothing_in_particular(technicien, item):
    movement = take(technicien, item, "3").movement
    assert (movement.worksite, movement.intervention) == (None, None)
    assert stock(item) == Decimal("7")


def test_the_stock_never_blocks_a_take_and_goes_negative(technicien, bureau):
    article = factories.article(bureau, quantity="1")
    assert take(technicien, article, "3").movement.balance == Decimal("-2")
    assert stock(article) == Decimal("-2")


def test_an_office_person_who_goes_to_the_field_takes_too(office_field, item):
    assert take(office_field, item, "1").movement.actor == office_field


def test_an_office_account_alone_never_takes(bureau, item):
    with pytest.raises(PermissionDenied):
        take(bureau, item)
    nothing_recorded(item)


# Refus sans rien enregistrer ---------------------------------------------------------------


def test_a_unit_changed_since_the_form_opened_is_refused(technicien, item, job):
    Article.objects.filter(pk=item.pk).update(unit="m")
    refused(services.UNIT_CHANGED, technicien, item, unit="pce", intervention=job)
    nothing_recorded(item)


def test_an_archived_article_is_refused(technicien, bureau, item):
    Article.objects.filter(pk=item.pk).update(archived_at=timezone.now(), archived_by=bureau)
    refused(services.ARCHIVED, technicien, item)
    nothing_recorded(item)


@pytest.mark.parametrize("status", ["a_poursuivre", "facturee", "non_facturable"])
def test_an_intervention_still_his_but_closed_gives_the_v1_message(technicien, item, job, status):
    """Close par le bureau : un refus neutre, jamais un mot de la facture (D-809)."""
    factories.force_status(job, status)
    job.refresh_from_db()
    with pytest.raises(fieldwork.FieldLockedError) as caught:
        take(technicien, item, intervention=job)
    expected = fieldwork.CLOSED_BY_OFFICE
    if status == "a_poursuivre":
        expected = fieldwork.locked_message(job)
    assert caught.value.messages == [expected]
    nothing_recorded(item)


def test_a_forgotten_take_is_noted_on_a_finished_intervention(technicien, item, job):
    """Recette R60-1 (D-809) : le stock baisse et la ligne s'ajoute, à part du rapport signé ;
    annulée le jour même, la prise revient au dépôt."""
    field_ends.finish(job, actor=technicien, token=uuid.uuid4())
    summary = job.visits.get().summary
    movement = take(technicien, item, "2", intervention=job).movement
    line = MaterialLine.objects.get()
    assert (stock(item), line.visit_id, line.pk) == (Decimal("8"), None, movement.material_line_id)
    services.cancel_take(movement.pk, actor=technicien)
    line.refresh_from_db()
    assert stock(item) == Decimal("10") and line.is_removed
    assert job.visits.get().summary == summary


def test_a_cancelled_intervention_is_no_longer_among_his(technicien, item, job):
    factories.force_status(job, "annulee")
    refused(services.GONE_INTERVENTION, technicien, item, intervention=job)
    nothing_recorded(item)


def test_an_intervention_of_someone_else_is_refused(technicien_b, item, job):
    refused(services.GONE_INTERVENTION, technicien_b, item, intervention=job)
    nothing_recorded(item)


def test_a_finished_worksite_is_refused(technicien, bureau, item):
    worksite = make.worksite(bureau, team=[technicien])
    make.finish(make.step(worksite, bureau), bureau)
    refused(services.CLOSED_WORKSITE, technicien, item, worksite=worksite)
    nothing_recorded(item)


def test_a_cancelled_worksite_is_gone_for_a_technician(technicien, bureau, item, site):
    worksite_services.cancel(site, actor=bureau)
    refused(services.GONE_WORKSITE, technicien, item, worksite=site)
    nothing_recorded(item)


def test_a_cancelled_worksite_is_closed_for_the_office(office_field, bureau, item, site):
    worksite_services.cancel(site, actor=bureau)
    refused(services.CLOSED_WORKSITE, office_field, item, worksite=site)
    nothing_recorded(item)


def test_a_worksite_he_left_is_refused(technicien_b, item, site):
    refused(services.GONE_WORKSITE, technicien_b, item, worksite=site)
    nothing_recorded(item)


def test_a_worksite_in_preparation_is_open(technicien, bureau, item):
    worksite = make.worksite(bureau, team=[technicien])
    assert take(technicien, item, worksite=worksite).movement.worksite == worksite


def test_a_stock_that_would_leave_the_bounds_is_refused(technicien, item):
    Article.objects.filter(pk=item.pk).update(quantity=Decimal("-9999999"))
    refused("Cette quantité est trop grande.", technicien, item, "1")
    assert stock(item) == Decimal("-9999999")


@pytest.mark.parametrize(
    ("quantity", "message"),
    [
        ("0", "La quantité doit être plus grande que 0."),
        ("-1", "La quantité doit être plus grande que 0."),
        ("1,234", "Quantité : deux décimales au plus."),
        ("beaucoup", "Quantité : un nombre, par exemple 2 ou 1,5."),
    ],
)
def test_a_wrong_quantity_is_refused(technicien, item, quantity, message):
    refused(message, technicien, item, quantity)
    nothing_recorded(item)


# Renvoi du même formulaire (FR-013) ----------------------------------------------------------


@pytest.mark.parametrize("target", ["intervention", "worksite", "nothing"])
def test_the_same_form_sent_twice_is_one_take(technicien, item, job, site, target):
    chosen = {"intervention": {"intervention": job}, "worksite": {"worksite": site}}
    token = uuid.uuid4()
    first = take(technicien, item, "2", token=token, **chosen.get(target, {}))
    again = take(technicien, item, "2", token=token, **chosen.get(target, {}))
    assert (again.replayed, again.movement) == (True, first.movement)
    assert Movement.objects.filter(kind=Kind.TAKE).count() == 1
    assert MaterialLine.objects.count() == (1 if target == "intervention" else 0)
    assert stock(item) == Decimal("8")


@pytest.mark.parametrize(
    "change",
    ["article", "quantity", "intervention-to-worksite", "worksite-to-intervention", "nothing"],
)
def test_the_same_form_for_another_take_is_refused(technicien, bureau, item, job, site, change):
    other = factories.article(bureau, name="Coude d'essai 90°", quantity="5")
    token = uuid.uuid4()
    first, second = {"intervention": job}, {"intervention": job}
    article, quantity = item, "2"
    if change == "article":
        article = other
    elif change == "quantity":
        quantity = "3"
    elif change == "intervention-to-worksite":
        second = {"worksite": site}
    elif change == "worksite-to-intervention":
        first = {"worksite": site}
    else:
        second = {}
    take(technicien, item, "2", token=token, **first)
    refused(services.FORM_USED, technicien, article, quantity, token=token, **second)
    assert Movement.objects.filter(kind=Kind.TAKE).count() == 1
    assert MaterialLine.objects.count() == (1 if "intervention" in first else 0)
    assert (stock(item), stock(other)) == (Decimal("8"), Decimal("5"))


def test_the_token_of_another_person_is_refused(technicien, technicien_b, item):
    token = uuid.uuid4()
    take(technicien, item, token=token)
    refused(services.FORM_USED, technicien_b, item, token=token)


# Notifications après la validation seulement (R6) ---------------------------------------------


def test_the_events_leave_after_the_commit_only(
    technicien, bureau, django_capture_on_commit_callbacks
):
    article = factories.article(bureau, name="Joint d'essai 40 mm", quantity="6", threshold="5")
    heard = []
    with notify.use(taken=[heard.append], low=[heard.append]):
        with django_capture_on_commit_callbacks() as callbacks:
            movement = take(technicien, article, "1").movement
            assert heard == []
        for callback in callbacks:
            callback()
    assert heard == [
        notify.Taken(
            take_id=movement.pk,
            actor_id=technicien.pk,
            text="1 pce Joint d'essai 40 mm (Tom T.)",
        ),
        notify.Low(article_id=article.pk),
    ]


def test_no_take_event_when_the_direction_turned_it_off(
    technicien, item, django_capture_on_commit_callbacks
):
    StockSettings.objects.update_or_create(pk=1, defaults={"notify_each_take": False})
    heard = []
    with notify.use(taken=[heard.append]), django_capture_on_commit_callbacks(execute=True):
        take(technicien, item)
    assert heard == []


def test_a_refused_take_sends_nothing(technicien, item, django_capture_on_commit_callbacks):
    heard = []
    with notify.use(taken=[heard.append]), django_capture_on_commit_callbacks(execute=True):
        refused(services.UNIT_CHANGED, technicien, item, unit="m")
    assert heard == []


@pytest.mark.parametrize(
    ("before", "threshold", "taken", "alert"),
    [
        ("6", "5", "1", "À racheter : Joint, il en reste 5 (seuil 5)"),
        ("6", "5", "8", "À racheter : Joint, stock à \u22122 pce (seuil 5)"),
        ("5", "5", "1", None),
        ("4", "5", "6", None),
        ("1", "0", "1", "À racheter : Joint, il n'en reste plus (seuil 0)"),
        ("1", None, "2", "Stock négatif : Joint, \u22121 pce"),
        ("0", None, "1", "Stock négatif : Joint, \u22121 pce"),
        ("-1", None, "1", None),
        ("3", None, "3", None),
    ],
)
def test_the_alert_rule_of_fr_024(
    technicien, bureau, django_capture_on_commit_callbacks, before, threshold, taken, alert
):
    article = factories.article(bureau, name="Joint", quantity="0", threshold=threshold)
    # Un stock de départ n'est jamais négatif : le stock « avant » est posé directement.
    Article.objects.filter(pk=article.pk).update(quantity=Decimal(before))
    article.refresh_from_db()
    heard = []
    with notify.use(low=[heard.append]), django_capture_on_commit_callbacks(execute=True):
        take(technicien, article, taken)
    assert [notify.alert(event.article_id).text for event in heard] == ([alert] if alert else [])


def test_the_line_takes_the_whole_article_name(technicien, bureau, job):
    """Le nom d'un article (120 caractères au plus) tient toujours dans le libellé de la ligne
    de la V1 (200 caractères) : jamais coupé (R3)."""
    name = "Raccord d'essai " + "x" * (120 - len("Raccord d'essai "))
    article = factories.article(bureau, name=name)
    take(technicien, article, "1", intervention=job)
    assert MaterialLine.objects.get().label == name
