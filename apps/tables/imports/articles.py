"""Sorte « Articles du dépôt » (US6, T035, FR-023 ; data-model.md « Articles du dépôt »).

Article déjà présent : même nom, sans majuscules, dans la même famille, archivé compris
(contrainte du dépôt). Famille absente : créée, et annoncée à l'aperçu. Créé par
``services.create_article``, qui note le stock de départ comme mouvement « START » ; aucun
montant dans les textes (règle du dépôt : les techniciens les lisent).
"""

from collections.abc import Sequence

from apps.stock import services as stock
from apps.stock.display import amount_text, quantity_text, whole_refusal
from apps.stock.models import MAX_FAMILY, MAX_LOCATION, MAX_NAME, MAX_UNIT, Article, Family

from . import values
from .base import NEW, PRESENT, Column, Kind, Line, same


def _threshold(value):
    return values.quantity(value, zero=False)


class Articles(Kind):
    slug = "articles"
    title = "Articles du dépôt"
    one, many = "article", "articles"
    named = "Article"
    columns = (
        Column(
            "Famille",
            "family",
            required=True,
            limit=MAX_FAMILY,
            example="Robinetterie",
            names=("Catégorie",),
        ),
        Column(
            "Article",
            "name",
            required=True,
            limit=MAX_NAME,
            example="Mitigeur d'évier",
            names=("Désignation", "Nom de l'article", "Nom"),
        ),
        Column("Unité", "unit", required=True, limit=MAX_UNIT, example="pièce"),
        Column(
            "Stock de départ",
            "quantity",
            required=True,
            read=values.quantity,
            example="12",
            names=("Stock", "Quantité", "En stock"),
        ),
        Column(
            "Seuil d'alerte",
            "threshold",
            read=_threshold,
            example="3",
            names=("Seuil", "Stock minimum", "Minimum"),
        ),
        Column(
            "Emplacement",
            "location",
            limit=MAX_LOCATION,
            example="Étagère A2",
            names=("Rangement", "Place"),
        ),
    )
    notes = (
        "Une ligne par article ; un article déjà présent dans sa famille est laissé de côté.",
        "Une famille absente est créée.",
        "Aucun prix ni montant : les techniciens lisent ces textes.",
    )
    shown = ("Article", "Famille", "Stock de départ", "Seuil d'alerte", "Emplacement")
    created_link = "Voir les articles créés"
    list_route = "stock:index"

    def rules(self, line: Line) -> None:
        for column in self.columns:
            text = line.values.get(column.key)
            if isinstance(text, str) and stock.has_money(text):
                line.refuse(column.title, stock.MONEY)
            # Pièces, boîtes, rouleaux et sacs : des nombres entiers (D-690).
            if column.key in ("quantity", "threshold"):
                refusal = whole_refusal(text, line.values.get("unit") or "")
                if refusal:
                    line.refuse(column.title, refusal)

    def key(self, row: dict) -> tuple:
        return (same(row["family"]), same(row["name"]))

    def look_up(self, lines: list[Line]) -> list:
        found = {
            (same(family), same(name))
            for family, name in Article.objects.values_list("family__name", "name")
        }
        return [PRESENT if self.key(line.values) in found else NEW for line in lines]

    def announce(self, lines: list[Line], present: Sequence[Line] = ()) -> list[str]:
        known = {same(name) for name in Family.objects.values_list("name", flat=True)}
        wanted = {same(line.values["family"]): line.values["family"] for line in lines}
        new = sorted((name for key, name in wanted.items() if key not in known), key=same)
        return [f"Familles à créer : {len(new)} ({', '.join(new)})"] if new else []

    def show(self, line: Line) -> tuple[str, ...]:
        row = line.values
        known = Family.objects.filter(name__iexact=row["family"])
        return (
            row["name"],
            known.values_list("name", flat=True).first() or row["family"],
            amount_text(row["quantity"], row["unit"]),
            quantity_text(row["threshold"]) if row["threshold"] else "",
            row["location"],
        )

    def create(self, row: dict, *, actor) -> None:
        family = Family.objects.filter(name__iexact=row["family"]).first()
        if family is None:
            family = stock.create_family(actor=actor, name=row["family"])
        stock.create_article(
            actor=actor,
            family=family,
            name=row["name"],
            unit=row["unit"],
            quantity=row["quantity"],
            threshold=row["threshold"],
            location=row["location"],
        )


KIND = Articles()
