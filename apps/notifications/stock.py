"""Dépôt (spécification 017, D-291, D-293) : la Direction est prévenue des prises et des
articles à racheter ; ses lignes restent vraies ensuite (D-686, D-687).

Inscrit au démarrage auprès de ``apps/stock/notify.py``, la seule porte du dépôt pour les
notifications (tests/test_boundaries.py). Appelé après la validation du mouvement ; une erreur
est journalisée par la porte, jamais propagée : le mouvement reste enregistré (FR-025). Les
textes viennent du dépôt, déjà composés sans prix ni adresse ; vers l'appareil, le libellé
seulement.
"""

from apps.stock import notify as stock

from . import services


def on_taken(event) -> None:
    """Une prise, si le réglage « Prévenir la Direction à chaque prise » est actif (le dépôt
    ne l'émet pas sinon)."""
    services.notify_stock_taken(event)


def on_cancelled(event) -> None:
    """Une prise annulée, réglage actif ou non : la ligne qui l'annonçait le dit."""
    services.tell_stock_cancelled(event)


def on_low(event) -> None:
    """Article à racheter ou en stock négatif."""
    services.notify_stock_low(event.article_id)


def on_changed(event) -> None:
    """Un article a changé sans passer à son seuil."""
    services.tell_stock_changed(event.article_id)


def register() -> None:
    stock.register("taken", on_taken)
    stock.register("cancelled", on_cancelled)
    stock.register("low", on_low)
    stock.register("changed", on_changed)
