"""Contraintes du modèle du dépôt (spec 017, data-model.md) : chaque règle tient en base, même
sans passer par les services. Données fictives."""

import uuid
from decimal import Decimal

import pytest
from django.db import DataError, IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from apps.interventions.models import MaterialLine
from apps.stock.models import LIMIT, Article, Family, Kind, Movement, StockSettings
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db


def refused(constraint: str, create) -> None:
    """L'écriture est refusée par cette contrainte, nommée dans l'erreur de la base."""
    with pytest.raises(IntegrityError) as caught, transaction.atomic():
        create()
    assert constraint in str(caught.value)


def movement(article, actor, **fields):
    values = {
        "article": article,
        "kind": Kind.ENTRY,
        "quantity": Decimal("1"),
        "unit": article.unit,
        "balance": article.quantity + 1,
        "actor": actor,
    }
    return Movement.objects.create(**values | fields)


@pytest.fixture
def item(bureau):
    return factories.article(bureau, name="Joint d'essai 40 mm", quantity="10")


@pytest.fixture
def line(bureau, technicien):
    intervention = factories.intervention(bureau)
    return MaterialLine.objects.create(
        intervention=intervention,
        quantity=Decimal("1"),
        unit="pce",
        label="Joint d'essai 40 mm",
        added_by=technicien,
    )


# Familles et articles -------------------------------------------------------------------


def test_a_family_name_is_unique_whatever_the_case(bureau):
    factories.family(bureau, name="Raccords")
    refused("stock_family_name_unique", lambda: factories.family(bureau, name="RACCORDS"))


def test_a_family_name_is_never_empty(bureau):
    refused("stock_family_name_given", lambda: Family.objects.create(name="", created_by=bureau))


def test_an_article_name_is_unique_in_its_family_only(bureau):
    first = factories.family(bureau)
    factories.article(bureau, first, name="Coude 90°")
    refused("stock_article_name_unique", lambda: factories.article(bureau, first, name="coude 90°"))
    other = factories.article(bureau, factories.family(bureau), name="Coude 90°")
    assert other.pk


@pytest.mark.parametrize(
    ("fields", "constraint"),
    [
        ({"name": ""}, "stock_article_name_given"),
        ({"unit": ""}, "stock_article_unit_given"),
        ({"threshold": Decimal("-0.01")}, "stock_article_threshold_positive"),
        ({"version": 0}, "stock_article_version_positive"),
        ({"archived_at": timezone.now()}, "stock_article_archived_together"),
    ],
)
def test_an_article_keeps_its_rules(bureau, fields, constraint):
    values = {"family": factories.family(bureau), "name": "Té d'essai", "unit": "pce"}
    refused(constraint, lambda: Article.objects.create(created_by=bureau, **values | fields))


def test_an_article_may_go_negative_down_to_the_limit(bureau):
    found = Article.objects.create(
        family=factories.family(bureau), name="Té", unit="pce", quantity=-LIMIT, created_by=bureau
    )
    assert found.is_negative


@pytest.mark.parametrize("quantity", [LIMIT + Decimal("0.01"), -LIMIT - Decimal("0.01")])
def test_the_column_holds_the_limits_of_a_stock(bureau, quantity):
    """Bornes de la ligne de matériel de la V1 (D-299) : la colonne refuse au-delà."""
    with pytest.raises(DataError), transaction.atomic():
        Article.objects.create(
            family=factories.family(bureau),
            name="Té",
            unit="pce",
            quantity=quantity,
            created_by=bureau,
        )


@pytest.mark.parametrize(
    ("quantity", "threshold", "negative", "low"),
    [
        ("5", None, False, False),
        ("5", "5", False, True),
        ("4", "5", False, True),
        ("6", "5", False, False),
        ("0", "0", False, True),
        ("-1", "5", True, False),
        ("-1", None, True, False),
    ],
)
def test_the_state_shown_is_negative_first_then_to_buy(bureau, quantity, threshold, negative, low):
    found = factories.article(bureau, quantity="0", threshold=threshold)
    found.quantity = Decimal(quantity)
    assert (found.is_negative, found.is_low) == (negative, low)


def test_a_family_with_an_article_is_never_deleted(item):
    with pytest.raises(ProtectedError):
        item.family.delete()


def test_an_article_with_movements_is_never_deleted(item):
    with pytest.raises(ProtectedError):
        item.delete()


# Mouvements -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "quantity"),
    [
        (Kind.TAKE, "1"),
        (Kind.TAKE, "0"),
        (Kind.CANCEL, "-1"),
        (Kind.CANCEL, "0"),
        (Kind.ENTRY, "-1"),
        (Kind.ENTRY, "0"),
        (Kind.START, "-1"),
    ],
)
def test_the_sign_of_a_quantity_follows_its_kind(item, bureau, kind, quantity):
    extra = {"token": uuid.uuid4()} if kind == Kind.TAKE else {}
    if kind == Kind.CANCEL:
        extra["cancels"] = movement(item, bureau, kind=Kind.TAKE, quantity=-1, token=uuid.uuid4())
    refused(
        "stock_movement_quantity_sign",
        lambda: movement(item, bureau, kind=kind, quantity=Decimal(quantity), **extra),
    )


def test_an_inventory_may_find_no_difference(item, bureau):
    found = movement(item, bureau, kind=Kind.COUNT, quantity=0, balance=item.quantity)
    assert found.quantity == 0


def test_an_inventory_never_counts_below_zero(item, bureau):
    refused(
        "stock_movement_count_balance",
        lambda: movement(item, bureau, kind=Kind.COUNT, quantity=-11, balance=-1),
    )


def test_a_changed_unit_counts_again_and_keeps_the_old_stock(item, bureau):
    """D-693 : le stock redit dans la nouvelle unité, jamais sous zéro ; la note garde l'ancien."""
    for quantity in (-8, 0, 8):
        found = movement(item, bureau, kind=Kind.UNIT, quantity=quantity, balance=2, note="10 pce")
        assert found.note == "10 pce"
    refused(
        "stock_movement_count_balance",
        lambda: movement(item, bureau, kind=Kind.UNIT, quantity=-11, balance=-1),
    )


def test_a_starting_stock_is_its_own_balance(item, bureau):
    refused(
        "stock_movement_start_balance",
        lambda: movement(item, bureau, kind=Kind.START, quantity=3, balance=4),
    )


@pytest.mark.parametrize("field", ["quantity", "balance"])
def test_quantities_and_balances_stay_within_the_limits(item, bureau, field):
    with pytest.raises(DataError), transaction.atomic():
        movement(item, bureau, **{field: LIMIT + Decimal("0.01")})


def test_a_movement_has_a_unit_and_a_known_kind(item, bureau):
    refused("stock_movement_unit_given", lambda: movement(item, bureau, unit=""))
    refused("stock_movement_kind_valid", lambda: movement(item, bureau, kind="sale"))


def test_only_entries_and_inventories_carry_a_note(item, bureau):
    assert movement(item, bureau, note="Livraison d'essai").note
    refused(
        "stock_movement_note_kinds",
        lambda: movement(item, bureau, kind=Kind.TAKE, quantity=-1, token=uuid.uuid4(), note="x"),
    )


def test_a_take_always_carries_its_token(item, technicien):
    refused(
        "stock_movement_take_token",
        lambda: movement(item, technicien, kind=Kind.TAKE, quantity=-1),
    )


def test_only_a_take_carries_a_token_or_a_target(item, bureau, line):
    for fields in (
        {"token": uuid.uuid4()},
        {"intervention": line.intervention, "material_line": line},
        {"worksite": make.worksite(bureau)},
    ):
        refused(
            "stock_movement_take_fields", lambda fields=fields: movement(item, bureau, **fields)
        )


def test_a_material_line_goes_with_its_intervention(item, technicien, line):
    take = {"kind": Kind.TAKE, "quantity": -1, "token": uuid.uuid4()}
    refused(
        "stock_movement_line_with_intervention",
        lambda: movement(item, technicien, intervention=line.intervention, **take),
    )
    refused(
        "stock_movement_line_with_intervention",
        lambda: movement(item, technicien, material_line=line, **take),
    )


def test_a_take_is_never_for_an_intervention_and_a_worksite(item, bureau, technicien, line):
    refused(
        "stock_movement_one_target",
        lambda: movement(
            item,
            technicien,
            kind=Kind.TAKE,
            quantity=-1,
            token=uuid.uuid4(),
            intervention=line.intervention,
            material_line=line,
            worksite=make.worksite(bureau),
        ),
    )


def test_only_a_cancellation_names_a_take_and_always_does(item, technicien):
    take = movement(item, technicien, kind=Kind.TAKE, quantity=-1, token=uuid.uuid4())
    refused("stock_movement_cancel_target", lambda: movement(item, technicien, kind=Kind.CANCEL))
    refused("stock_movement_cancel_target", lambda: movement(item, technicien, cancels=take))


def test_a_token_a_line_and_a_cancelled_take_are_used_once(item, technicien, line):
    token = uuid.uuid4()
    take = movement(
        item,
        technicien,
        kind=Kind.TAKE,
        quantity=-1,
        token=token,
        intervention=line.intervention,
        material_line=line,
    )
    refused(
        "stock_movement_token_unique",
        lambda: movement(item, technicien, kind=Kind.TAKE, quantity=-1, token=token),
    )
    refused(
        "stock_movement_line_unique",
        lambda: movement(
            item,
            technicien,
            kind=Kind.TAKE,
            quantity=-1,
            token=uuid.uuid4(),
            intervention=line.intervention,
            material_line=line,
        ),
    )
    movement(item, technicien, kind=Kind.CANCEL, cancels=take)
    refused(
        "stock_movement_cancels_unique",
        lambda: movement(item, technicien, kind=Kind.CANCEL, cancels=take),
    )


def test_the_factory_keeps_the_stock_equal_to_its_movements(item):
    assert [(m.kind, m.quantity, m.balance) for m in item.movements.all()] == [
        (Kind.START, Decimal("10.00"), Decimal("10.00"))
    ]


# Réglage --------------------------------------------------------------------------------


def test_the_settings_have_a_single_row_created_on_first_read(db):
    first = StockSettings.load()
    assert first.pk == 1 and first.notify_each_take is True
    assert StockSettings.load().pk == 1
    assert StockSettings.objects.count() == 1
    refused("stock_settings_single_row", lambda: StockSettings.objects.create(id=2))
