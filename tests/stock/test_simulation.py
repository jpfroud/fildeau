"""Simulation de 500 opérations du dépôt (spec 017, US5, T034 ; SC-005, FR-014, FR-017, D-292).

Prises pour une intervention, un chantier ou rien, annulations, retraits sur l'écran
« Matériel », corrections et retraits du bureau, changements d'unité, entrées et inventaires, au
hasard (graine fixe). Après chaque opération : pour chaque article, le stock est la somme de ses
mouvements et le stock après de son dernier mouvement. À la fin : une prise annulée a sa ligne
retirée ; une ligne venue du dépôt retirée sans annulation de sa prise l'a été par le bureau ou
après un changement d'unité. Données fictives, aucun prix.
"""

import random
import uuid
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db.models import Sum

from apps.interventions import corrections, fieldwork
from apps.interventions.models import Intervention, MaterialLine
from apps.stock import services
from apps.stock.models import Article, Kind, Movement
from tests import factories

pytestmark = pytest.mark.django_db

OPERATIONS = 500
UNITS = ("pce", "m", "lot")


def check_stock(article_ids) -> None:
    for article in Article.objects.filter(pk__in=article_ids):
        moves = Movement.objects.filter(article=article)
        total = moves.aggregate(total=Sum("quantity"))["total"]
        last = moves.order_by("-created_at", "-pk").first()
        assert article.quantity == total == last.balance, article.name


def test_five_hundred_random_operations_keep_the_stock_right(
    technicien, office_field, bureau, job, site
):
    rng = random.Random(17)
    family = factories.family(bureau)
    articles = [
        factories.article(bureau, family, name=f"Article d'essai {number}", quantity="20")
        for number in range(3)
    ]
    ids = [article.pk for article in articles]
    workers = [technicien, office_field]
    after_unit_change: set[int] = set()
    done = {"take": 0, "cancel": 0, "screen": 0, "office": 0, "unit": 0, "entry": 0, "count": 0}

    def pick_take():
        takes = list(Movement.objects.filter(kind=Kind.TAKE).order_by("pk"))
        return rng.choice(takes) if takes else None

    for _ in range(OPERATIONS):
        article = Article.objects.get(pk=rng.choice(ids))
        worker = technicien
        operation = rng.choices(
            ["take", "cancel", "screen", "office", "unit", "entry", "count"],
            weights=[40, 15, 10, 8, 4, 12, 11],
        )[0]
        try:
            if operation == "take":
                target = rng.choice([{"intervention": job}, {"worksite": site}, {}])
                worker = rng.choice(workers) if not target.get("intervention") else technicien
                services.take(
                    actor=worker,
                    article=article,
                    quantity=str(rng.randint(1, 5)),
                    unit=article.unit,
                    token=uuid.uuid4(),
                    **target,
                )
            elif operation == "cancel":
                movement = pick_take()
                if movement is None:
                    continue
                services.cancel_take(movement.pk, actor=movement.actor)
            elif operation == "screen":
                movement = pick_take()
                if movement is None or movement.material_line_id is None:
                    continue
                changed = Article.objects.get(pk=movement.article_id).unit != movement.unit
                line = MaterialLine.objects.get(pk=movement.material_line_id)
                if fieldwork.remove_material(job, line.pk, actor=movement.actor) and changed:
                    after_unit_change.add(line.pk)
            elif operation == "office":
                movement = pick_take()
                if movement is None or movement.material_line_id is None:
                    continue
                version = Intervention.objects.get(pk=job.pk).version
                if rng.random() < 0.5:
                    corrections.remove_material(
                        job, movement.material_line_id, actor=bureau, version=version
                    )
                else:
                    corrections.correct_material(
                        job,
                        movement.material_line_id,
                        actor=bureau,
                        version=version,
                        quantity=str(rng.randint(1, 9)),
                        unit="pce",
                        label="Matériel corrigé",
                    )
            elif operation == "unit":
                services.update_article(
                    article,
                    actor=bureau,
                    version=article.version,
                    family=article.family,
                    name=article.name,
                    unit=rng.choice([unit for unit in UNITS if unit != article.unit]),
                    threshold=article.threshold,
                    location=article.location,
                    counted=Decimal(rng.randint(0, 30)),
                    seen=services.last_movement(article),
                )
            elif operation == "entry":
                services.entry(
                    article, actor=bureau, quantity=Decimal(rng.randint(1, 10)), unit=article.unit
                )
            else:
                services.count(
                    article,
                    actor=bureau,
                    counted=Decimal(rng.randint(0, 30)),
                    unit=article.unit,
                    seen=services.last_movement(article),
                )
        except ValidationError:
            pass  # refus attendu (déjà annulée, ligne retirée, unité changée…) : rien n'a changé
        else:
            done[operation] += 1
        check_stock(ids)

    # Chaque sorte d'opération a vraiment eu lieu.
    assert all(done.values()), done
    takes = Movement.objects.filter(kind=Kind.TAKE).select_related("material_line")
    cancelled = set(Movement.objects.filter(kind=Kind.CANCEL).values_list("cancels", flat=True))
    for movement in takes:
        line = movement.material_line
        if movement.pk in cancelled and line is not None:
            assert line.removed_at is not None, movement.pk
        if line is not None and line.removed_at is not None and movement.pk not in cancelled:
            assert line.removed_by == bureau or line.pk in after_unit_change, movement.pk
