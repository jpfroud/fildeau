"""Harnais « données intactes après migration » (CA-10).

LAST_DEPLOYED est l'état des migrations de la dernière version déployée sur le dev partagé :
le mettre à jour à chaque livraison, après le déploiement. Le test ramène la base de test à
cet état, y crée des données fictives avec les modèles de l'époque, migre jusqu'à la tête et
vérifie que les comptages et l'empreinte des fichiers sont identiques. Données fictives
seulement. Les modèles historiques n'ont pas les méthodes du code : les clés normalisées
sont donc écrites ici directement.
"""

import hashlib
from datetime import date
from pathlib import Path

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from apps.core.fingerprint import compare, manifest

# Version en service sur le dev partagé : 63972ad (PR 9, déployée le 12.12.2026). Ses
# migrations sont celles de L1 (eee928c) : les PR 7 à 9 n'en ont ajouté aucune (vérifié le
# 12.12.2026 en comparant apps/*/migrations des deux commits).
LAST_DEPLOYED = [
    ("accounts", "0001_initial"),
    ("core", "0002_sitesettings"),
    ("directory", "0001_initial"),
    ("interventions", "0002_attachment"),
]

FICTITIOUS_PDF = b"%PDF-1.4\n% fichier fictif\n%%EOF\n"


def _model(historical_apps, app_label: str, name: str):
    """Modèle de cet état des migrations, ou None s'il n'existait pas encore."""
    try:
        return historical_apps.get_model(app_label, name)
    except LookupError:
        return None


def _create_fictitious_data(historical_apps, media_root: Path) -> None:
    user_model = historical_apps.get_model("accounts", "User")
    audit_model = historical_apps.get_model("core", "AuditEntry")
    users = []
    for index, role in enumerate(["direction", "bureau", "technicien"]):
        user = user_model.objects.create(
            username=f"fictif.{index}", role=role, password="!", is_field_worker=index == 2
        )
        audit_model.objects.create(at=timezone.now(), actor=user, action="test.fictif")
        users.append(user)
    _create_fictitious_l1_data(historical_apps, media_root, actor=users[1])


def _create_fictitious_l1_data(historical_apps, media_root: Path, *, actor) -> None:
    """Répertoire, demande, pièce jointe et réglages fictifs, si ces modèles existent."""
    if (requester_model := _model(historical_apps, "directory", "Requester")) is None:
        return
    requester = requester_model.objects.create(
        kind="regie", name="Régie Fictive", name_key="regie fictive"
    )
    building = _model(historical_apps, "directory", "Building").objects.create(
        street="Rue Fictive",
        number="1",
        postal_code="1000",
        city="Exempleville",
        normalized_key="rue fictive 1 1000 exempleville",
        managing_agency=requester,
    )
    location = _model(historical_apps, "directory", "Location").objects.create(
        building=building,
        kind="logement",
        floor="1",
        designation="A",
        floor_key="1",
        designation_key="a",
    )
    person = _model(historical_apps, "directory", "Person").objects.create(
        name="Personne Fictive", name_key="personne fictive"
    )
    _model(historical_apps, "directory", "Occupancy").objects.create(
        location=location, person=person, start_date=date(2026, 1, 1)
    )
    if (intervention_model := _model(historical_apps, "interventions", "Intervention")) is None:
        return
    _model(historical_apps, "interventions", "InterventionCounter").objects.create(
        year=2026, last_number=1
    )
    intervention = intervention_model.objects.create(
        number="2026-0001",
        requester=requester,
        location=location,
        onsite_contact=person,
        onsite_contact_role="occupant",
        description="Demande fictive.",
        priority="normal",
        status="a_planifier",
        created_by=actor,
    )
    if (attachment_model := _model(historical_apps, "interventions", "Attachment")) is not None:
        name = "pieces-jointes/2026/fictif.pdf"
        path = media_root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(FICTITIOUS_PDF)
        attachment_model.objects.create(
            intervention=intervention,
            file=name,
            original_name="bon.pdf",
            content_type="application/pdf",
            size=len(FICTITIOUS_PDF),
            sha256=hashlib.sha256(FICTITIOUS_PDF).hexdigest(),
            kind="bon",
            visible_to_field=False,
            uploaded_by=actor,
        )
    if (settings_model := _model(historical_apps, "core", "SiteSettings")) is not None:
        settings_model.objects.create(pk=1, company_name="Entreprise Fictive")


@pytest.mark.django_db(transaction=True)
def test_fictitious_data_is_intact_after_migrating_to_head(tmp_path):
    head = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        executor = MigrationExecutor(connection)
        executor.migrate(LAST_DEPLOYED)
        executor.loader.build_graph()
        _create_fictitious_data(executor.loader.project_state(LAST_DEPLOYED).apps, tmp_path)
        before = manifest(media_root=tmp_path)
        assert before["tables"]["accounts_user"] == 3

        MigrationExecutor(connection).migrate(head)

        assert compare(before, manifest(media_root=tmp_path)) == []
    finally:
        MigrationExecutor(connection).migrate(head)


@pytest.mark.django_db(transaction=True)
def test_fictitious_data_covers_the_models_of_l1(tmp_path):
    """Le jeu fictif remplit chaque modèle de L1, fichier compris : L2 partira de cet état."""
    loader = MigrationExecutor(connection).loader
    head_apps = loader.project_state(loader.graph.leaf_nodes()).apps
    _create_fictitious_data(head_apps, tmp_path)
    found = manifest(media_root=tmp_path)
    for table in (
        "directory_occupancy",
        "interventions_intervention",
        "interventions_attachment",
        "core_sitesettings",
    ):
        assert found["tables"][table] == 1, table
    assert found["files"]["count"] == 1
