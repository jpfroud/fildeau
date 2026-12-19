"""Prises en même temps, en vraies transactions (spec 017, T012 ; SC-001, SC-003, revue R2).

Dix prises simultanées comptent toutes ; le même formulaire envoyé deux fois au même instant
n'enregistre qu'une prise, sans erreur ; deux envois du même jeton pour deux articles sans verrou
commun se départagent par la contrainte unique, sans erreur 500. Données fictives.
"""

import threading
import uuid
from decimal import Decimal

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.interventions.models import MaterialLine
from apps.stock import services
from apps.stock.models import Article, Family, Kind, Movement
from tests import factories
from tests.locks import race
from tests.worksites import make

pytestmark = pytest.mark.django_db(transaction=True)

TARGETS = ["intervention", "worksite", "nothing"]


# Les services du bureau verrouillent leurs lignes : ici, hors de la transaction d'un test, ils
# tournent chacun dans la sienne.
@pytest.fixture
def job(bureau, technicien):
    with transaction.atomic():
        return factories.planned(bureau, [technicien], timezone.localdate())


@pytest.fixture
def site(bureau, technicien):
    with transaction.atomic():
        worksite = make.worksite(bureau, team=[technicien])
        make.step(worksite, bureau, start=make.today())
        return worksite


def together(actions) -> list:
    """Toutes les opérations partent ensemble (barrière), chacune dans sa transaction."""
    barrier = threading.Barrier(len(actions))
    results, errors = [None] * len(actions), []

    def run(index, action):
        try:
            barrier.wait(timeout=10)
            with transaction.atomic():
                results[index] = action()
        except Exception as error:  # remonté par l'assertion ci-dessous
            errors.append(error)
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=pair) for pair in enumerate(actions)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert errors == []
    return results


def _target(name, job, site) -> dict:
    return {"intervention": {"intervention": job}, "worksite": {"worksite": site}}.get(name, {})


def _take(actor, article, target, token=None, quantity="1"):
    return lambda: services.take(
        actor=actor,
        article=article,
        quantity=quantity,
        unit=article.unit,
        token=token or uuid.uuid4(),
        **target,
    )


@pytest.mark.parametrize("name", TARGETS)
def test_ten_takes_at_once_all_count(technicien, item, job, site, name):
    target = _target(name, job, site)
    results = together([_take(technicien, item, target) for _ in range(10)])
    assert all(not result.replayed for result in results)
    assert Article.objects.get(pk=item.pk).quantity == Decimal("0")
    movements = Movement.objects.filter(article=item, kind=Kind.TAKE)
    assert movements.count() == 10
    assert sorted(m.balance for m in movements) == [Decimal(n) for n in range(10)]
    assert MaterialLine.objects.count() == (10 if name == "intervention" else 0)


@pytest.mark.parametrize("name", TARGETS)
def test_the_same_form_twice_at_the_same_instant_is_one_take(technicien, item, job, site, name):
    target = _target(name, job, site)
    token = uuid.uuid4()
    outcomes = race(_take(technicien, item, target, token), _take(technicien, item, target, token))
    assert outcomes["second"].replayed and not outcomes["first"].replayed
    assert outcomes["second"].movement == outcomes["first"].movement
    assert Movement.objects.filter(kind=Kind.TAKE).count() == 1
    assert MaterialLine.objects.count() == (1 if name == "intervention" else 0)
    assert Article.objects.get(pk=item.pk).quantity == Decimal("9")


def test_one_token_for_two_articles_at_once_is_settled_without_error(technicien, bureau, item):
    """Sans verrou commun (deux articles, sans cible), la contrainte unique du jeton refuse le
    second envoi : il reçoit « Ce formulaire a déjà servi », jamais une erreur (revue R2)."""
    other = factories.article(bureau, name="Coude d'essai 90°", quantity="5")
    token = uuid.uuid4()
    outcomes = race(_take(technicien, item, {}, token), _take(technicien, other, {}, token))
    assert outcomes["second"] == [services.FORM_USED]
    assert Movement.objects.filter(kind=Kind.TAKE).count() == 1
    assert Article.objects.get(pk=other.pk).quantity == Decimal("5")


def test_one_token_for_two_interventions_at_once_is_settled_without_error(
    technicien, bureau, item, job
):
    """Le même formulaire envoyé au même instant pour deux interventions (choix changé après un
    retour arrière) : sans verrou commun, le jeton d'envoi de la V1 refuse le second, qui reçoit
    « Ce formulaire a déjà servi », jamais une erreur 500 (revue R2).

    Régression : trouvée par /gstack-review le 2026-12-19 ; l'erreur de doublon du jeton de la
    V1 remontait telle quelle."""
    with transaction.atomic():
        other = factories.planned(bureau, [technicien], timezone.localdate())
    token = uuid.uuid4()
    outcomes = race(
        _take(technicien, item, {"intervention": job}, token),
        _take(technicien, item, {"intervention": other}, token),
    )
    assert outcomes["second"] == [services.FORM_USED]
    assert Movement.objects.filter(kind=Kind.TAKE).count() == 1
    assert MaterialLine.objects.count() == 1
    assert Article.objects.get(pk=item.pk).quantity == Decimal("9")


# Bureau (US2, US4) --------------------------------------------------------------------------


def test_a_count_waiting_for_a_take_is_refused_and_nothing_is_lost(technicien, bureau, item):
    seen = services.last_movement(item)
    outcomes = race(
        _take(technicien, item, {}, quantity="2"),
        lambda: services.count(item, actor=bureau, counted=Decimal("21"), unit="pce", seen=seen),
    )
    assert outcomes["second"] == [services.stock_changed(Article.objects.get(pk=item.pk))]
    assert Article.objects.get(pk=item.pk).quantity == Decimal("8")


def test_an_entry_waiting_for_a_count_comes_after_it(bureau, item):
    seen = services.last_movement(item)
    race(
        lambda: services.count(item, actor=bureau, counted=Decimal("4"), unit="pce", seen=seen),
        lambda: services.entry(item, actor=bureau, quantity=Decimal("20"), unit="pce"),
    )
    article = Article.objects.get(pk=item.pk)
    total = sum(Movement.objects.filter(article=item).values_list("quantity", flat=True))
    assert article.quantity == total == Decimal("24")


def test_an_article_created_while_its_family_is_removed(bureau):
    with transaction.atomic():
        family = factories.family(bureau, name="Famille d'essai")

    def create():
        return services.create_article(
            actor=bureau, family=family, name="Joint", unit="pce", quantity=Decimal("1")
        )

    outcomes = race(lambda: services.remove_family(family, actor=bureau), create)
    assert outcomes["second"] == [services.FAMILY_GONE]
    assert not Article.objects.exists()


def test_a_family_removed_while_an_article_is_created_in_it(bureau):
    with transaction.atomic():
        family = factories.family(bureau, name="Famille d'essai")
    outcomes = race(
        lambda: services.create_article(
            actor=bureau, family=family, name="Joint", unit="pce", quantity=Decimal("1")
        ),
        lambda: services.remove_family(family, actor=bureau),
    )
    assert outcomes["second"] == [services.FAMILY_NOT_EMPTY]
    assert Article.objects.filter(family=family).count() == 1


def test_an_article_moved_into_a_family_being_removed(bureau, item):
    with transaction.atomic():
        arrival = factories.family(bureau, name="Arrivée d'essai")

    def move():
        return services.update_article(
            item,
            actor=bureau,
            version=1,
            family=arrival,
            name=item.name,
            unit=item.unit,
            threshold=None,
            location="",
        )

    outcomes = race(lambda: services.remove_family(arrival, actor=bureau), move)
    assert outcomes["second"] == [services.FAMILY_GONE]
    assert Article.objects.get(pk=item.pk).family_id == item.family_id


def test_two_families_with_the_same_name_at_once(bureau):
    outcomes = race(
        lambda: services.create_family(actor=bureau, name="Raccords"),
        lambda: services.create_family(actor=bureau, name="raccords"),
    )
    assert outcomes["second"] == [services.FAMILY_TAKEN]
    assert Family.objects.count() == 1
