"""Dépôt (spécification 017, D-291, D-293) : la Direction est prévenue des prises et des
articles à racheter.

Inscrit au démarrage auprès de ``apps/stock/notify.py``, la seule porte du dépôt pour les
notifications (tests/test_boundaries.py). Appelé après la validation du mouvement ; une erreur
est journalisée par la porte, jamais propagée : le mouvement reste enregistré (FR-025). Les
textes viennent du dépôt, déjà composés sans prix ni adresse ; vers l'appareil, le libellé
seulement.
"""

from apps.stock import notify as stock

from . import services
from .models import Kind


def on_taken(event) -> None:
    """Une prise, si le réglage « Prévenir la Direction à chaque prise » est actif (le dépôt
    ne l'émet pas sinon)."""
    services.notify_stock_taken(event)


def on_low(event) -> None:
    """Article à racheter ou en stock négatif : chaque compte Direction actif, l'auteur du
    mouvement compris (personne n'a fait le geste de prévenir : ``actor=None``, D-291)."""
    services.notify(
        services.direction_accounts(),
        Kind.STOCK_LOW,
        actor=None,
        stock_article_id=event.article_id,
        facts=event.text,
    )


def register() -> None:
    stock.register("taken", on_taken)
    stock.register("low", on_low)
