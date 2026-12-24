"""Point d'appel des notifications du dépôt et textes composés (spec 017, research.md R6) :
une erreur d'un auditeur ne remonte jamais, aucun prix dans les textes."""

import logging
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.stock import display, notify
from apps.stock.models import Article


def test_an_unknown_event_is_refused():
    with pytest.raises(ValueError):
        notify.register("sold", lambda event: None)
    with pytest.raises(ValueError), notify.use(sold=[]):
        pass


def test_each_listener_hears_its_event_once():
    heard = []

    def listener(event):
        heard.append(event)

    with notify.use():
        notify.register("taken", listener)
        notify.register("taken", listener)
        notify.taken(notify.Taken(take_id=9, actor_id=3, text="2 pce Joint (Lou F.)"))
        notify.cancelled(notify.Cancelled(take_id=9, text="2 pce Joint (Lou F.)"))
        notify.low(notify.Low(article_id=7))
        notify.changed(notify.Changed(article_id=7))
    assert heard == [notify.Taken(take_id=9, actor_id=3, text="2 pce Joint (Lou F.)")]


def test_a_failing_listener_is_logged_by_its_type_only_and_never_raised(caplog):
    heard = []

    def failing(event):
        raise RuntimeError("détail qui ne doit pas sortir")

    with notify.use(low=[failing, heard.append]), caplog.at_level(logging.ERROR):
        notify.low(notify.Low(article_id=7))
    assert heard == [notify.Low(article_id=7)]
    assert "RuntimeError" in caplog.text
    assert "détail" not in caplog.text


def test_use_restores_the_listeners_afterwards():
    def kept(event):
        pass

    with notify.use(taken=[kept]):
        with notify.use():
            assert notify._listeners["taken"] == []
        assert notify._listeners["taken"] == [kept]


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("2", "2"),
        ("2.00", "2"),
        ("1.50", "1,5"),
        ("0.25", "0,25"),
        ("-2", "\u22122"),
        ("-0.5", "\u22120,5"),
        ("0", "0"),
        ("1000", "1000"),
    ],
)
def test_a_quantity_is_written_like_the_material_line(value, text):
    assert display.quantity_text(Decimal(value)) == text


@pytest.mark.parametrize(
    ("quantity", "unit", "text"),
    [
        ("1", "boîte", "1 boîte"),
        ("3", "boîte", "3 boîtes"),
        ("4", "rouleau", "4 rouleaux"),
        ("2", "sac", "2 sacs"),
        ("-2", "sac", "\u22122 sacs"),
        ("0", "boîte", "0 boîte"),
        ("1.5", "rouleau", "1,5 rouleau"),
        ("12", "pce", "12 pce"),
        ("12", "m", "12 m"),
        ("2.5", "kg", "2,5 kg"),
        ("12", "pièce", "12 pièces"),
        ("12", "Cartouche", "12 Cartouche"),
    ],
)
def test_the_unit_agrees_with_its_number(quantity, unit, text):
    """Une unité du menu s'accorde ; une autre, venue d'une liste importée, reste comme écrite
    (D-690)."""
    assert display.amount_text(Decimal(quantity), unit) == text


def test_the_text_of_a_take_names_the_article_never_a_price(technicien):
    assert display.taken_text(Decimal("2.00"), "pce", "Joint 40 mm", technicien) == (
        "2 pce Joint 40 mm (Tom T.)"
    )
    assert display.taken_text(Decimal("2.00"), "boîte", "Vis 4 mm", technicien) == (
        "2 boîtes Vis 4 mm (Tom T.)"
    )


@pytest.mark.parametrize(
    ("quantity", "threshold", "unit", "text"),
    [
        ("8", "8", "pce", "À racheter : Joint 40 mm, il en reste 8 (seuil 8)"),
        ("3", "4", "rouleau", "À racheter : Joint 40 mm, il en reste 3 rouleaux (seuil 4)"),
        ("0", "8", "pce", "À racheter : Joint 40 mm, il n'en reste plus (seuil 8)"),
        ("-2", "8", "pce", "À racheter : Joint 40 mm, stock à \u22122 pce (seuil 8)"),
        ("-2", None, "pce", "Stock négatif : Joint 40 mm, \u22122 pce"),
        ("22", "8", "pce", "Stock suffisant : Joint 40 mm, il en reste 22 (seuil 8)"),
        ("3", None, "m", "Stock à jour : Joint 40 mm, il en reste 3 m"),
        ("0", None, "pce", "Stock à jour : Joint 40 mm, il n'en reste plus"),
    ],
)
def test_the_alert_says_what_is_left_never_what_to_buy(quantity, threshold, unit, text):
    """« À racheter : …, 8 pce » se lisait « en racheter 8 » (recette du 22.12.2026, D-687)."""
    article = Article(
        name="Joint 40 mm",
        unit=unit,
        quantity=Decimal(quantity),
        threshold=None if threshold is None else Decimal(threshold),
    )
    assert display.alert_text(article) == text


def test_the_alert_of_an_archived_article_says_so():
    article = Article(name="Joint 40 mm", unit="pce", quantity=Decimal("1"), threshold=Decimal("8"))
    article.archived_at = timezone.now()
    assert display.alert_text(article) == "Article archivé : Joint 40 mm"


def test_an_article_that_no_longer_exists_has_no_alert(db):
    assert notify.alert(987654) is None
