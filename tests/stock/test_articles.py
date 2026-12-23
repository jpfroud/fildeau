"""Familles et articles du bureau (spec 017, US2, T018) : unicité, stock de départ, journal par
élément, écran périmé, archivage, sommes d'argent refusées. Données fictives, aucun prix."""

import uuid
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.core.models import AuditEntry
from apps.interventions.forms_field import NEGATIVE, TOO_LARGE
from apps.interventions.models import MaterialLine
from apps.stock import services
from apps.stock.models import LIMIT, Article, Family, Kind, Movement
from tests import factories

pytestmark = pytest.mark.django_db


def refused(call, *args, **kwargs):
    """Messages du refus : par champ (dictionnaire) ou sans champ (liste)."""
    with pytest.raises(ValidationError) as caught:
        call(*args, **kwargs)
    error = caught.value
    return error.message_dict if hasattr(error, "error_dict") else error.messages


def new_article(actor, family, name="Joint 40 mm", **values):
    values = {"unit": "pce", "quantity": Decimal("10"), "threshold": None, "location": ""} | values
    return services.create_article(actor=actor, family=family, name=name, **values)


def edit(article, actor, **changes):
    article.refresh_from_db()
    values = {
        "version": article.version,
        "family": article.family,
        "name": article.name,
        "unit": article.unit,
        "threshold": article.threshold,
        "location": article.location,
    } | changes
    return services.update_article(article, actor=actor, **values)


# Familles -----------------------------------------------------------------------------------


def test_a_family_is_unique_ignoring_case_and_extra_spaces(bureau):
    family = services.create_family(actor=bureau, name="  Raccords   cuivre ")
    assert family.name == "Raccords cuivre"
    assert refused(services.create_family, actor=bureau, name="raccords CUIVRE") == {
        "name": [services.FAMILY_TAKEN]
    }
    entry = AuditEntry.objects.get(action="stock.family.create")
    assert (entry.object_id, entry.new_value) == (str(family.pk), "Raccords cuivre")


def test_a_family_is_renamed_once_with_its_journal(bureau):
    family = services.create_family(actor=bureau, name="Raccords")
    assert services.rename_family(family, actor=bureau, name="Raccords laiton") is True
    assert services.rename_family(family, actor=bureau, name="Raccords laiton") is False
    entry = AuditEntry.objects.get(action="stock.family.rename")
    assert (entry.old_value, entry.new_value) == ("Raccords", "Raccords laiton")


def test_a_case_only_rename_is_a_change(bureau):
    family = services.create_family(actor=bureau, name="raccords")
    assert services.rename_family(family, actor=bureau, name="Raccords") is True


def test_a_rename_to_another_family_name_is_refused(bureau):
    services.create_family(actor=bureau, name="Raccords")
    other = services.create_family(actor=bureau, name="Joints")
    assert refused(services.rename_family, other, actor=bureau, name="RACCORDS") == {
        "name": [services.FAMILY_TAKEN]
    }


def test_only_an_empty_family_is_removed(bureau):
    family = services.create_family(actor=bureau, name="Raccords")
    services.archive(new_article(bureau, family), actor=bureau)
    assert refused(services.remove_family, family, actor=bureau) == [services.FAMILY_NOT_EMPTY]
    empty = services.create_family(actor=bureau, name="Vide")
    assert services.remove_family(empty, actor=bureau) == "Vide"
    assert not Family.objects.filter(pk=empty.pk).exists()
    assert AuditEntry.objects.filter(action="stock.family.remove", old_value="Vide").exists()


# Sommes d'argent (D-290, R8) ----------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Joint 12 CHF",
        "chf12",
        "Prix spécial",
        "5 francs",
        "Fr. 3",
        "20.–",
        "20.-",
        "Joint 3 €",
        "EUR 4",
        "SFr 2",
        # Régression : ISSUE-001, monnaie collée au nombre ou « Fr » sans point acceptés.
        # Trouvé par /qa le 2026-12-19 (rapport : .local/qa-f9/run-20261219T132302Z).
        "Joints 12CHF",
        "Joint 12EUR",
        "Fr 12 joints",
        "Joint 12 fr",
        "Joint 12fr",
        "1 franc",
    ],
)
def test_a_sum_of_money_is_recognised(text):
    assert services.has_money(text)


@pytest.mark.parametrize(
    "text",
    [
        "Montant de bâti-support",
        "Joint 40 mm",
        "Europe",
        "Chfoo",
        "Tube 15.5 m",
        "Étagère 3",
        "Frein de porte",
        "Coude 90°",
        "Frein 12 mm",
        "Joint 12 frontal",
    ],
)
def test_ordinary_words_are_not_money(text):
    assert not services.has_money(text)


def test_long_runs_of_spaces_keep_the_same_answer():
    """Alerte CodeQL py/polynomial-redos (PR 56) : une longue suite d'espaces entre le nombre et
    la monnaie, ou après « Fr », donne la même réponse qu'une seule espace."""
    spaces = " " * 50_000
    assert services.has_money(f"Joint 12{spaces}fr")
    assert services.has_money(f"Fr{spaces}12 joints")
    assert services.has_money(f"20{spaces}.{spaces}–")
    assert not services.has_money(f"Joint 12{spaces}")
    assert not services.has_money(f"Frein{spaces}12 mm")
    assert not services.has_money(spaces)


def test_money_is_refused_in_every_text_read_by_the_field(bureau):
    family = services.create_family(actor=bureau, name="Raccords")
    assert refused(services.create_family, actor=bureau, name="Prix bas") == {
        "name": [services.MONEY]
    }
    # Régression : ISSUE-001 (/qa du 2026-12-19), les deux familles acceptées dans le navigateur.
    for name in ("Joints 12CHF", "Fr 12 joints"):
        assert refused(services.create_family, actor=bureau, name=name) == {
            "name": [services.MONEY]
        }
    assert refused(
        new_article, bureau, family, name="Joint 2 CHF", unit="CHF", location="Fr. 5"
    ) == {"name": [services.MONEY], "unit": [services.MONEY], "location": [services.MONEY]}
    assert refused(services.rename_family, family, actor=bureau, name="Raccords 3 €") == {
        "name": [services.MONEY]
    }
    assert not Article.objects.exists()


# Articles -----------------------------------------------------------------------------------


def test_an_article_starts_with_its_start_movement(bureau):
    family = services.create_family(actor=bureau, name="Raccords")
    article = new_article(
        bureau, family, threshold=Decimal("5"), location="  Étagère   3 ", name=" Joint  40 mm "
    )
    assert (article.name, article.location, article.quantity, article.version) == (
        "Joint 40 mm",
        "Étagère 3",
        Decimal("10"),
        1,
    )
    movement = Movement.objects.get(article=article)
    assert (movement.kind, movement.quantity, movement.balance, movement.unit) == (
        Kind.START,
        Decimal("10"),
        Decimal("10"),
        "pce",
    )
    assert movement.actor == bureau
    assert AuditEntry.objects.get(action="stock.article.create").new_value == "10 pce"


def test_a_start_stock_of_zero_is_accepted(bureau):
    family = services.create_family(actor=bureau, name="Raccords")
    assert new_article(bureau, family, quantity=Decimal("0")).quantity == 0


@pytest.mark.parametrize(
    ("quantity", "message"), [(Decimal("-1"), NEGATIVE), (LIMIT + 1, TOO_LARGE)]
)
def test_a_start_stock_outside_the_bounds_is_refused(bureau, quantity, message):
    family = services.create_family(actor=bureau, name="Raccords")
    assert refused(new_article, bureau, family, quantity=quantity) == {"quantity": [message]}


def test_an_article_name_is_unique_in_its_family_only(bureau):
    raccords = services.create_family(actor=bureau, name="Raccords")
    pvc = services.create_family(actor=bureau, name="PVC")
    new_article(bureau, raccords, name="Coude 90°")
    assert refused(new_article, bureau, raccords, name="COUDE  90°") == {
        "name": [services.ARTICLE_TAKEN]
    }
    assert new_article(bureau, pvc, name="Coude 90°").family == pvc


def test_the_name_of_an_archived_article_asks_to_reactivate_it(bureau):
    family = services.create_family(actor=bureau, name="Raccords")
    services.archive(new_article(bureau, family, name="Coude 90°"), actor=bureau)
    assert refused(new_article, bureau, family, name="coude 90°") == {
        "name": [services.ARTICLE_TAKEN_ARCHIVED]
    }


def test_an_article_in_a_family_removed_meanwhile_is_refused(bureau):
    family = services.create_family(actor=bureau, name="Raccords")
    Family.objects.filter(pk=family.pk).delete()
    assert refused(new_article, bureau, family) == {"family": [services.FAMILY_GONE]}


# Modification -------------------------------------------------------------------------------


def test_each_changed_field_is_journaled_and_the_stock_never_changes(bureau):
    article = factories.article(bureau, name="Joint", threshold="5", location="A")
    other = services.create_family(actor=bureau, name="Autre famille d'essai")
    old_family = article.family.name
    changed = edit(article, bureau, family=other, name="Joint 40", threshold=Decimal("3"))
    assert changed == ["Famille", "Nom", "Seuil"]
    entries = AuditEntry.objects.filter(action="stock.article.update").order_by("pk")
    assert [(e.field, e.old_value, e.new_value) for e in entries] == [
        ("Famille", old_family, "Autre famille d'essai"),
        ("Nom", "Joint", "Joint 40"),
        ("Seuil", "5", "3"),
    ]
    article.refresh_from_db()
    assert (article.version, article.quantity, article.family) == (2, Decimal("10"), other)


def test_an_update_without_change_writes_nothing(bureau, item):
    assert edit(item, bureau) == []
    item.refresh_from_db()
    assert item.version == 1
    assert not AuditEntry.objects.filter(action="stock.article.update").exists()


def test_a_threshold_is_removed(bureau):
    article = factories.article(bureau, threshold="5")
    assert edit(article, bureau, threshold=None) == ["Seuil"]
    assert AuditEntry.objects.get(action="stock.article.update").new_value == ""


@pytest.mark.parametrize("meanwhile", ["update", "archive", "reactivate"])
def test_a_stale_screen_is_refused_without_overwriting(bureau, item, meanwhile):
    if meanwhile == "reactivate":
        services.archive(item, actor=bureau)
    item.refresh_from_db()
    seen = item.version
    {
        "update": lambda: edit(item, bureau, location="Étagère 9"),
        "archive": lambda: services.archive(item, actor=bureau),
        "reactivate": lambda: services.reactivate(item, actor=bureau),
    }[meanwhile]()
    with pytest.raises(services.StaleArticleError):
        edit(item, bureau, version=seen, name="Écrasé ?")
    item.refresh_from_db()
    assert item.name == "Joint d'essai 40 mm"


def test_a_take_meanwhile_does_not_make_the_screen_stale(technicien, bureau, item):
    services.take(actor=technicien, article=item, quantity="2", unit="pce", token=uuid.uuid4())
    assert edit(item, bureau, version=1, location="Étagère 2") == ["Emplacement"]
    item.refresh_from_db()
    assert item.quantity == Decimal("8")


def test_a_rename_or_new_unit_leaves_past_movements_and_lines(technicien, bureau, item, job):
    services.take(
        actor=technicien,
        article=item,
        quantity="2",
        unit="pce",
        token=uuid.uuid4(),
        intervention=job,
    )
    edit(item, bureau, name="Joint 40 mm renommé", unit="m", counted=Decimal("8"))
    line = MaterialLine.objects.get()
    assert (line.label, line.unit) == ("Joint d'essai 40 mm", "pce")
    past = Movement.objects.exclude(kind=Kind.UNIT)
    assert set(past.values_list("unit", flat=True)) == {"pce"}


def test_an_update_onto_a_name_taken_in_the_arrival_family_is_refused(bureau, item):
    other = services.create_family(actor=bureau, name="Autre famille d'essai")
    new_article(bureau, other, name="Joint d'essai 40 mm")
    assert refused(edit, item, bureau, family=other) == {"name": [services.ARTICLE_TAKEN]}


def test_money_is_refused_on_update(bureau, item):
    assert refused(edit, item, bureau, location="Prix : 3.-") == {"location": [services.MONEY]}


# Archivage ----------------------------------------------------------------------------------


def test_archive_and_reactivate_take_effect_once(bureau, item):
    assert services.archive(item, actor=bureau) is True
    assert services.archive(item, actor=bureau) is False
    item.refresh_from_db()
    assert (item.is_archived, item.archived_by, item.version) == (True, bureau, 2)
    assert services.reactivate(item, actor=bureau) is True
    assert services.reactivate(item, actor=bureau) is False
    item.refresh_from_db()
    assert (item.is_archived, item.archived_by, item.version) == (False, None, 3)
    assert AuditEntry.objects.filter(action="stock.article.archive").count() == 1
    assert AuditEntry.objects.filter(action="stock.article.reactivate").count() == 1


def test_an_archived_article_stays_editable(bureau, item):
    services.archive(item, actor=bureau)
    assert edit(item, bureau, location="Réserve") == ["Emplacement"]
