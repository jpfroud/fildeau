"""Point d'appel des notifications du dépôt et textes composés (spec 017, research.md R6) :
une erreur d'un auditeur ne remonte jamais, aucun prix dans les textes."""

import logging
from decimal import Decimal

import pytest

from apps.stock import display, notify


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
        notify.taken(notify.Taken(actor_id=3, text="2 pce Joint (Lou F.)"))
        notify.low(notify.Low(article_id=7, text="À racheter : Joint, 4 pce"))
    assert heard == [notify.Taken(actor_id=3, text="2 pce Joint (Lou F.)")]


def test_a_failing_listener_is_logged_by_its_type_only_and_never_raised(caplog):
    heard = []

    def failing(event):
        raise RuntimeError("détail qui ne doit pas sortir")

    with notify.use(low=[failing, heard.append]), caplog.at_level(logging.ERROR):
        notify.low(notify.Low(article_id=7, text="Stock négatif : Joint, −2 pce"))
    assert heard == [notify.Low(article_id=7, text="Stock négatif : Joint, −2 pce")]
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


def test_the_bell_texts_name_the_article_never_a_price(technicien):
    assert display.taken_text(Decimal("2.00"), "pce", "Joint 40 mm", technicien) == (
        "2 pce Joint 40 mm (Tom T.)"
    )
    assert display.alert_text("Joint 40 mm", Decimal("4"), "pce", has_threshold=True) == (
        "À racheter : Joint 40 mm, 4 pce"
    )
    assert display.alert_text("Joint 40 mm", Decimal("-2"), "pce", has_threshold=True) == (
        "À racheter : Joint 40 mm, \u22122 pce"
    )
    assert display.alert_text("Joint 40 mm", Decimal("-2"), "pce", has_threshold=False) == (
        "Stock négatif : Joint 40 mm, \u22122 pce"
    )
