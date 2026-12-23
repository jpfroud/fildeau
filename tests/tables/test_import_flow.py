"""Déroulé de l'import (US6, T036, research.md R4, D-346, revue R2, TM-088) : vérification et
aperçu. Une erreur crée 0 ligne (SC-004) ; les lignes déjà présentes sont comptées sans erreur ;
un doublon nomme sa première ligne ; les règles des apps donnent leurs erreurs à blanc ; le
jeton nomme la sorte, le compte et le fichier."""

import time
from decimal import Decimal

import pytest
from django.core import signing
from django.core.exceptions import ValidationError

from apps.core.models import AuditEntry
from apps.directory import services
from apps.interventions.models import Intervention
from apps.stock import services as stock
from apps.stock.models import Article, Family, Movement
from apps.tables.imports import articles, flow, interventions, reading, templates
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
    assert missing.file_error == (
        "Colonnes obligatoires absentes : « Article », « Unité » et « Stock de départ »."
    )


def test_the_token_names_the_kind_the_account_and_the_file(direction, bureau, monkeypatch):
    content = _file(_row("Vanne"))
    token = flow.verify(articles.KIND, "a.csv", content, direction).token
    assert signing.loads(token, salt=flow.SALT) == {
        "kind": "articles",
        "user": direction.pk,
        "sha256": flow.fingerprint(content),
        "new": 1,
        "filled": 0,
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
    old = flow.sign(articles.KIND, direction, content, 1)
    monkeypatch.undo()
    assert flow.token_problem(old, articles.KIND, direction, content) == flow.EXPIRED


def _import(content, user):
    token = flow.verify(articles.KIND, "a.csv", content, user).token
    return flow.run(articles.KIND, "a.csv", content, user, token)


def test_the_import_creates_everything_and_says_so(direction):
    tube = ("Robinetterie", "Tube", "m", "2,5", "", "")
    done = _import(_file(_row("Mitigeur", "4"), tube), direction)
    assert done.summary == "2 articles créés, 0 déjà présent"
    entry = AuditEntry.objects.get(action="import.done")
    assert (entry.object_type, entry.object_id, entry.new_value) == (
        "import",
        "articles",
        done.summary,
    )
    for article in Article.objects.all():  # stock égal à la somme des mouvements
        moves = Movement.objects.filter(article=article)
        assert article.quantity == sum(move.quantity for move in moves) > 0


def test_sending_the_same_file_again_adds_nothing(direction):
    content = _file(_row("Mitigeur"), _row("Vanne"))
    _import(content, direction)
    again = _import(content, direction)
    assert again.summary == "0 article créé, 2 déjà présents"
    assert Article.objects.count() == 2


def test_a_refused_token_imports_nothing(direction):
    content = _file(_row("Mitigeur"))
    for token, reason in (("", flow.NOT_VERIFIED), ("faux", flow.INVALID_PREVIEW)):
        refused = flow.run(articles.KIND, "a.csv", content, direction, token)
        assert (refused.refusal, refused.token != "") == (reason, True)
    other = flow.verify(articles.KIND, "a.csv", _file(_row("Vanne")), direction).token
    assert flow.run(articles.KIND, "a.csv", content, direction, other).refusal == flow.OTHER_FILE
    assert not Article.objects.exists() and not AuditEntry.objects.filter(action="import.done")


def test_a_record_created_after_the_preview_brings_the_preview_back(direction):
    content = _file(_row("Mitigeur"), _row("Vanne"))
    token = flow.verify(articles.KIND, "a.csv", content, direction).token
    family = stock.create_family(actor=direction, name="Robinetterie")
    stock.create_article(
        actor=direction, family=family, name="Vanne", unit="pièce", quantity=Decimal("1")
    )
    back = flow.run(articles.KIND, "a.csv", content, direction, token)
    assert (back.refusal, len(back.new), len(back.present)) == (flow.CHANGED, 1, 1)
    assert Article.objects.count() == 1
    assert flow.run(articles.KIND, "a.csv", content, direction, back.token).created == 1


def test_an_error_at_the_import_creates_nothing(direction, monkeypatch):
    content = _file(_row("Mitigeur"), _row("Vanne"))
    token = flow.verify(articles.KIND, "a.csv", content, direction).token
    create = articles.KIND.create

    def fail_on_the_second(row, *, actor):
        if row["name"] == "Vanne":
            raise ValidationError({"name": "Refus du dépôt."})
        create(row, actor=actor)

    monkeypatch.setattr(articles.KIND, "create", fail_on_the_second)
    back = flow.run(articles.KIND, "a.csv", content, direction, token)
    assert back.errors == [flow.Error(3, "Article", "Refus du dépôt.")]
    assert not Article.objects.exists() and not Family.objects.exists()


def test_a_thousand_valid_lines_in_under_30_seconds(direction):
    content = _file(*(_row(f"Article {index}") for index in range(1000)))
    started = time.perf_counter()
    done = _import(content, direction)
    assert done.created == 1000 and time.perf_counter() - started < 30


def test_the_summary_agrees_with_each_kind():
    assert flow.summary(flow.KINDS["repertoire"], 1, 3) == (
        "1 ligne du répertoire créée, 3 déjà présentes"
    )
    assert flow.summary(flow.KINDS["chantiers"], 0, 1) == "0 chantier créé, 1 déjà présent"
    assert flow.summary(flow.KINDS["interventions"], 2, 1) == (
        "2 interventions créées, 1 déjà présente"
    )
    assert flow.summary(flow.KINDS["repertoire"], 1, 3, 2) == (
        "1 ligne du répertoire créée, 3 déjà présentes, 2 fiches complétées par leur adresse"
    )


def test_a_preview_made_before_the_update_still_imports(direction):
    """Mise en ligne sans coupure (D-071) : le jeton d'un aperçu affiché juste avant ne parle pas
    des fiches complétées ; il vaut encore."""
    content = _file(_row("Mitigeur"))
    data = {"kind": "articles", "user": direction.pk, "sha256": flow.fingerprint(content), "new": 1}
    token = signing.dumps(data, salt=flow.SALT)
    assert flow.run(articles.KIND, "a.csv", content, direction, token).created == 1


JOB_HEAD = (
    "Type de client",
    "Nom du client",
    "Rue",
    "NPA",
    "Localité",
    "Travail",
    "Date d'intervention",
    "N° de facture",
)


def _job(work, day="04.03.2025", reference=""):
    return (
        "Régie",
        "Régie Exemple SA",
        "Chemin des Essais",
        "1200",
        "Genève",
        work,
        day,
        reference,
    )


def test_interventions_without_an_order_are_imported_all_or_nothing(direction):
    """Lot L7 (FR-030) : une ligne en erreur n'en crée aucune ; sinon toutes, closes."""
    services.find_or_create_requester(kind="regie", name="Régie Exemple SA", actor=direction)
    wrong = files.csv_bytes(
        [JOB_HEAD, _job("Mitigeur changé."), _job("Joint refait.", "05.12.2062")]
    )
    preview = flow.verify(interventions.KIND, "i.csv", wrong, direction)
    assert [(error.number, error.column) for error in preview.errors] == [
        (3, "Date d'intervention")
    ]
    assert not Intervention.objects.exists()
    right = files.csv_bytes([JOB_HEAD, _job("Mitigeur changé.", reference="F-1"), _job("Joint.")])
    token = flow.verify(interventions.KIND, "i.csv", right, direction).token
    done = flow.run(interventions.KIND, "i.csv", right, direction, token)
    assert done.summary == "2 interventions créées, 0 déjà présente"
    assert sorted(Intervention.objects.values_list("status", flat=True)) == ["facturee", "terminee"]
    again = flow.run(
        interventions.KIND,
        "i.csv",
        right,
        direction,
        flow.verify(interventions.KIND, "i.csv", right, direction).token,
    )
    assert again.summary == "0 intervention créée, 2 déjà présentes"


def test_a_thousand_interventions_in_under_30_seconds(direction):
    """SC-004 pour la sorte la plus lourde (revue de t1, R1) : chaque ligne crée un immeuble, son
    lieu et une intervention close sous le compteur de l'année ; vérification puis import."""
    services.find_or_create_requester(kind="regie", name="Régie Exemple SA", actor=direction)
    rows = [
        ("Régie", "Régie Exemple SA", f"Rue d'essai {index}", "1200", "Genève", f"Travail {index}.")
        + ("04.03.2025", "")
        for index in range(1000)
    ]
    content = files.csv_bytes([JOB_HEAD, *rows])
    started = time.perf_counter()
    token = flow.verify(interventions.KIND, "i.csv", content, direction).token
    done = flow.run(interventions.KIND, "i.csv", content, direction, token)
    assert done.created == 1000 and time.perf_counter() - started < 30


def test_a_file_too_long_for_its_kind_says_how_to_split_it(direction):
    """D-646 : « Interventions sans bon » prend 2 000 lignes au plus ; au-delà, une seule phrase dit
    en combien de fichiers le partager, sans rien créer ; le modèle le dit aussi."""
    rows = [_job(f"Travail {index}.") for index in range(2_001)]
    content = files.csv_bytes([JOB_HEAD, *rows])
    preview = flow.verify(interventions.KIND, "i.csv", content, direction)
    assert preview.file_error == (
        "Ce fichier a 2\u202f001 lignes ; « Interventions sans bon » en prend 2\u202f000 au plus "
        "par fichier : partagez-le en deux fichiers, puis importez-les l'un après l'autre."
    )
    assert not preview.ok and not Intervention.objects.exists()
    assert "Au plus 2\u202f000 lignes et 5 Mo, un fichier Excel ou CSV." in templates.instructions(
        interventions.KIND
    )
    assert templates.limits(articles.KIND) == templates.LIMITS
