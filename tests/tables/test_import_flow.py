"""Déroulé de l'import (US6, T036, research.md R4, D-346, revue R2, TM-088) : vérification et
aperçu. Une erreur crée 0 ligne (SC-004) ; les lignes déjà présentes sont comptées sans erreur ;
un doublon nomme sa première ligne ; les règles des apps donnent leurs erreurs à blanc ; le
jeton nomme la sorte, le compte et le fichier."""

import time
from decimal import Decimal

import pytest
from django.core import signing
from django.core.exceptions import ValidationError

from apps.stock import services as stock
from apps.stock.models import Article, Family
from apps.tables.imports import articles, flow, reading
from tests.tables import files

pytestmark = pytest.mark.django_db

HEAD = ("Famille", "Article", "Unité", "Stock de départ", "Seuil d'alerte", "Emplacement")


def _file(*rows):
    return files.csv_bytes([HEAD, *rows])


def _row(name, quantity="5"):
    return ("Robinetterie", name, "pièce", quantity, "", "")


def test_a_line_in_error_creates_nothing(direction):
    content = _file(_row("Mitigeur"), _row("Robinet", "-1"), _row("Vanne"))
    preview = flow.verify(articles.KIND, "articles.csv", content, direction)
    assert [(error.number, error.column) for error in preview.errors] == [(3, "Stock de départ")]
    assert not preview.ok and preview.token == ""
    assert Article.objects.count() == Family.objects.count() == 0


def test_present_lines_are_counted_and_nothing_is_written(direction):
    family = stock.create_family(actor=direction, name="Robinetterie")
    stock.create_article(
        actor=direction, family=family, name="Mitigeur", unit="pièce", quantity=Decimal("1")
    )
    preview = flow.verify(articles.KIND, "a.csv", _file(_row("mitigeur"), _row("Vanne")), direction)
    assert preview.ok and preview.token
    assert ([line.number for line in preview.present], [line.number for line in preview.new]) == (
        [2],
        [3],
    )
    assert Article.objects.count() == 1


def test_a_duplicate_names_the_line_above(direction):
    preview = flow.check(articles.KIND, "a.csv", _file(_row("Vanne"), _row("VANNE")))
    assert preview.errors == [flow.Error(3, "", flow.above(2))]


def test_the_rules_of_the_apps_give_their_errors_in_the_dry_run(direction, monkeypatch):
    def refuse(row, *, actor):
        if row["name"] == "Vanne":
            raise ValidationError({"name": "Refus du dépôt."})
        stock.create_family(actor=actor, name="Essai")

    monkeypatch.setattr(articles.KIND, "create", refuse)
    preview = flow.verify(articles.KIND, "a.csv", _file(_row("Mitigeur"), _row("Vanne")), direction)
    assert preview.errors == [flow.Error(3, "Article", "Refus du dépôt.")]
    assert [line.number for line in preview.new] == [2]
    assert not Family.objects.exists()  # l'essai réussi est annulé aussitôt


def test_errors_shown_are_capped_with_their_total(direction):
    content = _file(*(_row(f"Article {index}", "-1") for index in range(250)))
    preview = flow.verify(articles.KIND, "a.csv", content, direction)
    assert (len(preview.errors), len(preview.shown)) == (250, flow.SHOWN)


def test_an_unreadable_file_or_missing_column_is_one_message(direction):
    empty = flow.verify(articles.KIND, "a.csv", b"", direction)
    assert (empty.file_error, empty.token) == (reading.EMPTY, "")
    missing = flow.verify(
        articles.KIND, "a.csv", files.csv_bytes([("Famille",), ("x",)]), direction
    )
    assert "Colonne obligatoire absente" in missing.file_error


def test_the_token_names_the_kind_the_account_and_the_file(direction, bureau, monkeypatch):
    content = _file(_row("Vanne"))
    token = flow.verify(articles.KIND, "a.csv", content, direction).token
    assert signing.loads(token, salt=flow.SALT) == {
        "kind": "articles",
        "user": direction.pk,
        "sha256": flow.fingerprint(content),
    }
    assert flow.token_problem(token, articles.KIND, direction, content) == ""
    assert flow.token_problem("", articles.KIND, direction, content) == flow.NOT_VERIFIED
    assert (
        flow.token_problem(token + "x", articles.KIND, direction, content) == flow.INVALID_PREVIEW
    )
    assert flow.token_problem(token, articles.KIND, bureau, content) == flow.INVALID_PREVIEW
    other = flow.KINDS["repertoire"]
    assert flow.token_problem(token, other, direction, content) == flow.OTHER_KIND
    assert flow.token_problem(token, articles.KIND, direction, content + b"x") == flow.OTHER_FILE
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now - flow.MAX_AGE - 60)
    old = flow.sign(articles.KIND, direction, content)
    monkeypatch.undo()
    assert flow.token_problem(old, articles.KIND, direction, content) == flow.EXPIRED
