"""Imports en même temps (US6, T036, revue R2, TM-088), sur de vraies connexions séparées.

Deux « Importer » du même aperçu : le verrou propre à l'import les fait passer l'un après
l'autre ; le second trouve tout « déjà présent », ne crée rien et ramène l'aperçu. La
vérification ne garde aucun verrou d'une ligne à l'autre : une seconde connexion prend le
compteur des chantiers entre deux lignes, et l'essai à blanc ne consomme aucun numéro.
"""

import threading

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.directory import services
from apps.interventions.models import InterventionCounter
from apps.stock.models import Article
from apps.tables.imports import articles, flow, interventions, worksites
from apps.worksites.models import WorksiteCounter
from tests.tables import files

pytestmark = pytest.mark.django_db(transaction=True)


def _together(*works):
    """Chaque travail sur sa propre connexion, en même temps ; rend valeurs ou erreurs."""
    results = [{} for _ in works]

    def target(work, result):
        try:
            result["value"] = work()
        except Exception as error:  # noqa: BLE001 : l'erreur est rendue à l'essai
            result["error"] = error
        finally:
            connection.close()

    threads = [
        threading.Thread(target=target, args=pair) for pair in zip(works, results, strict=True)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    return results


def test_two_imports_of_the_same_preview_create_each_line_once(make_user):
    user = make_user("direction.import", role="direction")
    head = ("Famille", "Article", "Unité", "Stock de départ")
    rows = [("Joints", "Joint ½", "pièce", "10"), ("Joints", "Joint ¾", "pièce", "5")]
    content = files.csv_bytes([head, *rows])
    token = flow.verify(articles.KIND, "a.csv", content, user).token
    start = threading.Barrier(2)

    def import_it():
        start.wait(10)
        return flow.run(articles.KIND, "a.csv", content, user, token)

    values = [outcome["value"] for outcome in _together(import_it, import_it)]
    assert sorted(type(value).__name__ for value in values) == ["Done", "Preview"]
    back = next(value for value in values if isinstance(value, flow.Preview))
    assert (back.refusal, len(back.present), len(back.new)) == (flow.CHANGED, 2, 0)
    assert Article.objects.count() == 2


def _lock_counter():
    with transaction.atomic():
        year = timezone.localdate().year
        WorksiteCounter.objects.select_for_update(nowait=True).get(year=year)
    return True


def test_the_check_keeps_no_lock_from_one_line_to_the_next(make_user, monkeypatch):
    user = make_user("direction.import", role="direction")
    services.find_or_create_requester(kind="particulier", name="Camille Exemple", actor=user)
    year = timezone.localdate().year
    WorksiteCounter.objects.create(year=year, last_number=0)
    head = ("Nom du chantier", "Type de client", "Nom du client", "Rue", "NPA", "Localité")
    place = ("Particulier", "Camille Exemple", "Chemin des Essais", "1200", "Genève")
    content = files.csv_bytes([head, ("Villa Exemple", *place), ("Maison Exemple", *place)])
    taken = []
    create = worksites.KIND.create

    def watched(row, *, actor):
        if row["name"] == "Maison Exemple":  # la ligne d'avant est déjà annulée
            taken.extend(_together(_lock_counter))
        create(row, actor=actor)

    monkeypatch.setattr(worksites.KIND, "create", watched)
    with transaction.atomic():  # la transaction de la requête : un point de reprise par ligne
        preview = flow.verify(worksites.KIND, "c.csv", content, user)
    assert preview.ok and len(preview.new) == 2
    assert taken == [{"value": True}]
    assert WorksiteCounter.objects.get(year=year).last_number == 0  # aucun numéro à blanc


def _lock_intervention_counter():
    with transaction.atomic():
        year = timezone.localdate().year
        InterventionCounter.objects.select_for_update(nowait=True).get(year=year)
    return True


def test_the_check_of_interventions_keeps_no_counter_lock(make_user, monkeypatch):
    """Lot L7 (D-476, R12) : l'essai à blanc d'une intervention de l'année ne garde pas le
    compteur des interventions d'une ligne à l'autre et ne consomme aucun numéro."""
    user = make_user("direction.import", role="direction")
    services.find_or_create_requester(kind="regie", name="Régie Exemple SA", actor=user)
    year = timezone.localdate().year
    InterventionCounter.objects.create(year=year, last_number=0)
    today = timezone.localdate().strftime("%d.%m.%Y")
    head = ("Type de client", "Nom du client", "Rue", "NPA", "Localité", "Travail")
    place = ("Régie", "Régie Exemple SA", "Chemin des Essais", "1200", "Genève")
    rows = [(*head, "Date d'intervention")]
    rows += [(*place, work, today) for work in ("Mitigeur changé.", "Joint refait.")]
    taken = []
    create = interventions.KIND.create

    def watched(row, *, actor):
        if row["description"] == "Joint refait.":  # la ligne d'avant est déjà annulée
            taken.extend(_together(_lock_intervention_counter))
        create(row, actor=actor)

    monkeypatch.setattr(interventions.KIND, "create", watched)
    with transaction.atomic():
        preview = flow.verify(interventions.KIND, "i.csv", files.csv_bytes(rows), user)
    assert preview.ok and len(preview.new) == 2
    assert taken == [{"value": True}]
    assert InterventionCounter.objects.get(year=year).last_number == 0
