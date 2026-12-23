"""Lectures du terrain (spec 017, US1, T014) : recherche, familles, interventions et chantiers
proposés, « Mes prises du jour ». Données fictives, aucun prix."""

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.interventions.models import MaterialLine
from apps.stock import queries, services
from apps.stock.models import Article, Movement
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db


def _take(actor, article, quantity="1", **target):
    return services.take(
        actor=actor,
        article=article,
        quantity=quantity,
        unit=article.unit,
        token=uuid.uuid4(),
        **target,
    ).movement


# Recherche ----------------------------------------------------------------------------------


def test_nothing_is_offered_without_two_letters_or_a_family(item):
    for typed in ("", " ", "j", "-"):
        found = queries.field_articles(typed)
        assert (found.articles, found.asked) == ([], False), typed


def test_each_word_is_a_piece_of_the_name_family_or_place(bureau):
    family = factories.family(bureau, name="Raccords d'essai")
    elbow = factories.article(bureau, family, name="Coude 90°", location="Étagère B")
    factories.article(bureau, family, name="Joint 40 mm", location="Étagère A")
    assert queries.field_articles("ETAGERE b").articles == [elbow]
    assert queries.field_articles("raccords coude").articles == [elbow]
    assert queries.field_articles("coude joint").articles == []


def test_archived_articles_are_never_offered(bureau, item):
    Article.objects.filter(pk=item.pk).update(archived_at=timezone.now(), archived_by=bureau)
    assert queries.field_articles("joint").articles == []
    assert queries.family_articles(item.family).total == 0
    assert item.family not in queries.field_families()


def test_at_most_twenty_by_family_then_name(bureau):
    second = factories.family(bureau, name="Zinguerie d'essai")
    first = factories.family(bureau, name="Arrosage d'essai")
    for number in range(queries.FIELD_RESULTS):
        factories.article(bureau, second, name=f"Pièce d'essai {number:02d}")
    early = factories.article(bureau, first, name="Pièce d'essai A")
    found = queries.field_articles("piece")
    assert found.more and len(found.articles) == queries.FIELD_RESULTS
    assert found.articles[0] == early


def test_a_family_lists_its_active_articles(bureau, item):
    other = factories.article(bureau, item.family, name="Bouchon d'essai")
    factories.article(bureau, name="D'une autre famille")
    found = queries.family_articles(item.family)
    assert (found.rows, found.total, found.pages) == ([other, item], 2, 1)


def test_only_families_with_an_active_article_are_offered(bureau, item):
    factories.family(bureau, name="Famille vide d'essai")
    assert queries.field_families() == [item.family]


# Interventions et chantiers proposés -------------------------------------------------------


def test_only_his_planned_or_running_interventions_in_planning_order(
    bureau, technicien, technicien_b
):
    today = timezone.localdate()
    later = factories.planned(bureau, [technicien], today + timedelta(days=2))
    first = factories.planned(bureau, [technicien], today)
    done = factories.planned(bureau, [technicien], today)
    factories.force_status(done, "terminee")
    factories.planned(bureau, [technicien_b], today)
    assert list(queries.open_interventions(technicien)) == [first, later]


def test_only_the_active_worksites_he_can_open(bureau, technicien, technicien_b):
    running = make.worksite(bureau, name="Villa A d'essai", team=[technicien])
    make.step(running, bureau)
    preparing = make.worksite(bureau, name="Villa B d'essai", team=[technicien])
    finished = make.worksite(bureau, name="Villa C d'essai", team=[technicien])
    make.finish(make.step(finished, bureau), bureau)
    make.worksite(bureau, name="Villa D d'essai", team=[technicien_b])
    assert queries.open_worksites(technicien) == [running, preparing]


# « Mes prises du jour » ---------------------------------------------------------------------


def test_todays_takes_are_his_of_the_swiss_day_latest_first(technicien, technicien_b, item):
    _take(technicien_b, item)
    yesterday = _take(technicien, item)
    Movement.objects.filter(pk=yesterday.pk).update(created_at=timezone.now() - timedelta(days=1))
    first = _take(technicien, item, "1")
    second = _take(technicien, item, "2")
    takes = queries.todays_takes(technicien)
    assert [take.movement for take in takes] == [second, first]
    assert [take.quantity for take in takes] == [2, 1]
    assert all(take.can_cancel for take in takes)


def test_a_removed_line_says_why_it_cannot_be_cancelled(technicien, bureau, item, job):
    _take(technicien, item, intervention=job)
    MaterialLine.objects.update(removed_at=timezone.now(), removed_by=bureau)
    # Même si l'unité change ensuite : la ligne retirée est la raison donnée.
    Article.objects.filter(pk=item.pk).update(unit="m")
    [take] = queries.todays_takes(technicien)
    assert (take.can_cancel, take.refusal) == (False, queries.LINE_GONE)


def test_a_take_without_line_whose_unit_changed_cannot_be_cancelled(technicien, item):
    _take(technicien, item)
    Article.objects.filter(pk=item.pk).update(unit="m")
    [take] = queries.todays_takes(technicien)
    assert (take.can_cancel, take.refusal) == (False, queries.UNIT_CHANGED_SINCE)


def test_todays_takes_read_the_same_with_one_or_twenty_takes(
    technicien, item, job, site, django_assert_max_num_queries
):
    _take(technicien, item, intervention=job)
    with django_assert_max_num_queries(1):
        assert len(queries.todays_takes(technicien)) == 1
    for number in range(19):
        target = [{"intervention": job}, {"worksite": site}, {}][number % 3]
        _take(technicien, item, **target)
    with django_assert_max_num_queries(1):
        assert len(queries.todays_takes(technicien)) == 20
