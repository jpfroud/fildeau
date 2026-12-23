"""Harnais « données intactes après migration » (CA-10).

LAST_DEPLOYED est l'état des migrations de la dernière version déployée sur le dev partagé.
Depuis la mise en ligne automatique (D-078, ADR-0005), la session d'un lot n'attend pas son
déploiement : le lot suivant le relève dans son premier commit, depuis le résumé du dernier
run « Déployer le dev partagé » (docs/plans/current.md, « Économie de crédits »). En retard,
il reste sûr : le test part alors d'un état plus ancien. Le test ramène la base de test à
cet état, y crée des données fictives avec les modèles de l'époque, migre jusqu'à la tête et
vérifie que les comptages et l'empreinte des fichiers sont identiques. Données fictives
seulement. Les modèles historiques n'ont pas les méthodes du code : les clés normalisées
sont donc écrites ici directement.
"""

import hashlib
import uuid
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from apps.core.fingerprint import compare, manifest

# Version en service sur le dev partagé au 21.12.2026 : c967440 (PR 62, libellés de
# l'historique, lot F7), relevée au lot F15 (T005, T042) depuis le run 50694243906 ; elle porte
# aussi la PR 57 (géolocalisation des véhicules, lot F12), fusionnée avant elle. Ses migrations
# les plus récentes : fleet 0001 et notifications 0008 (lot F12), worksites 0002 (lot F7),
# stock 0001 (lot F9) ; les autres n'ont pas changé depuis la PR 53. Le lot F15 n'en ajoute
# aucune.
LAST_DEPLOYED = [
    ("accounts", "0003_subcontractors"),
    ("core", "0004_auditentry_object_index"),
    ("directory", "0001_initial"),
    ("interventions", "0010_counted_and_outside"),
    ("intake", "0001_initial"),
    ("staff", "0002_workschedule"),
    ("notifications", "0008_vehicles"),
    ("worksites", "0003_step_announced_end"),
    ("chat", "0001_initial"),
    ("maintenance", "0001_initial"),
    ("documents", "0001_initial"),
    ("timesheets", "0001_initial"),
    ("stock", "0001_initial"),
    ("fleet", "0001_initial"),
    ("subcontractors", "0001_initial"),
]

FICTITIOUS_PDF = b"%PDF-1.4\n% fichier fictif\n%%EOF\n"
FICTITIOUS_JPEG = b"\xff\xd8\xff\xe0 photo fictive \xff\xd9"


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
    _create_fictitious_l1_data(historical_apps, media_root, actor=users[1], worker=users[2])


def _appointment(historical_apps) -> dict:
    """Rendez-vous fictif de L2, si cet état des migrations le connaît."""
    if _model(historical_apps, "interventions", "Assignment") is None:
        return {"status": "a_planifier"}
    return {
        "status": "planifiee",
        "appointment_start_date": date(2026, 12, 14),
        "appointment_end_date": date(2026, 12, 15),
        "appointment_slot": "heure",
        "start_time": time(7, 30),
        "end_time": time(12),
    }


def _create_fictitious_l1_data(historical_apps, media_root: Path, *, actor, worker) -> None:
    """Répertoire, demande, pièce jointe, réglages et planning fictifs, si ces modèles existent."""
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
        created_by=actor,
        **_appointment(historical_apps),
    )
    if (assignment_model := _model(historical_apps, "interventions", "Assignment")) is not None:
        assignment_model.objects.create(intervention=intervention, worker=worker, assigned_by=actor)
    _create_fictitious_l3_data(historical_apps, media_root, intervention, worker=worker)
    _create_fictitious_l4_data(historical_apps, intervention)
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
    if (notification_model := _model(historical_apps, "notifications", "Notification")) is not None:
        # Une notification de la version en service, gardée telle quelle par les migrations qui
        # suivent (lot F6 : les types des demandes de correction, notifications 0006) ; partie
        # d'un état plus ancien, elle traverse aussi le groupe et le nombre de messages (0002),
        # le type « Bon reçu » (0003), le chantier (0004) et les entretiens (0005).
        notification_model.objects.create(
            recipient=worker, kind="assigned", intervention=intervention, text="Affectation"
        )


def _create_fictitious_l3_data(historical_apps, media_root: Path, intervention, *, worker) -> None:
    """Heures, matériel, compte rendu, motif, démarrage, jeton d'envoi et photo fictifs du
    terrain, si ces modèles existent (T134)."""
    if (time_model := _model(historical_apps, "interventions", "TimeEntry")) is None:
        return
    at = datetime(2026, 12, 14, 7, 30, tzinfo=UTC)
    # Le motif reste après une reprogrammation (D-035) : permis sur une intervention planifiée.
    type(intervention).objects.filter(pk=intervention.pk).update(
        report="Compte rendu fictif.",
        report_updated_at=at,
        report_updated_by=worker,
        continue_reason_kind="autre",
        continue_reason="Motif fictif.",
    )
    _model(historical_apps, "interventions", "Assignment").objects.filter(
        intervention=intervention, worker=worker
    ).update(started_at=at)
    name = "pieces-jointes/2026/photo-fictive.jpg"
    path = media_root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(FICTITIOUS_JPEG)
    _model(historical_apps, "interventions", "Attachment").objects.create(
        intervention=intervention,
        file=name,
        original_name="photo.jpg",
        content_type="image/jpeg",
        size=len(FICTITIOUS_JPEG),
        sha256=hashlib.sha256(FICTITIOUS_JPEG).hexdigest(),
        kind="photo",
        visible_to_field=True,
        uploaded_by=worker,
    )
    time_model.objects.create(
        intervention=intervention,
        worker=worker,
        entered_by=worker,
        day=date(2026, 12, 14),
        start_time=time(8),
        end_time=time(10),
    )
    _model(historical_apps, "interventions", "MaterialLine").objects.create(
        intervention=intervention, quantity=2, unit="pce", label="Joint fictif", added_by=worker
    )
    _model(historical_apps, "interventions", "FieldSubmission").objects.create(
        token=uuid.UUID(int=1), intervention=intervention, actor=worker
    )


def _create_fictitious_l4_data(historical_apps, intervention) -> None:
    """Une intervention facturée avec sa référence et une annulée avec son motif, si ces champs
    existent (T151, D-044 à D-046)."""
    model = type(intervention)
    if not any(field.name == "invoice_ref" for field in model._meta.get_fields()):
        return
    common = {
        "requester_id": intervention.requester_id,
        "location_id": intervention.location_id,
        "description": "Demande fictive.",
        "priority": "normal",
        "created_by_id": intervention.created_by_id,
    }
    model.objects.create(
        number="2026-0002", status="facturee", invoice_ref="FA-FICTIVE-1", **common
    )
    model.objects.create(
        number="2026-0003", status="annulee", closing_reason="Motif fictif.", **common
    )
    _model(historical_apps, "interventions", "InterventionCounter").objects.filter(
        year=2026
    ).update(last_number=3)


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

        started = timezone.now() - timedelta(minutes=1)
        executor = MigrationExecutor(connection)
        executor.migrate(head)

        assert compare(before, manifest(media_root=tmp_path)) == []
        head_apps = executor.loader.project_state(head).apps
        notifications = head_apps.get_model("notifications", "Notification")
        assert list(
            notifications.objects.values_list("kind", "count", "chat_group", "worksite")
        ) == [("assigned", 1, None, None)]
        # D-556 : pour un compte déjà créé, les 30 jours partent de la mise en ligne.
        accounts = head_apps.get_model("accounts", "User")
        assert accounts.objects.filter(provisional_since__gte=started).count() == 3
    finally:
        MigrationExecutor(connection).migrate(head)


@pytest.mark.django_db(transaction=True)
def test_fictitious_data_covers_the_models_of_l1_to_l4(tmp_path):
    """Le jeu fictif remplit chaque modèle de L1 à L4, fichier compris : L5 partira de là."""
    loader = MigrationExecutor(connection).loader
    head_apps = loader.project_state(loader.graph.leaf_nodes()).apps
    _create_fictitious_data(head_apps, tmp_path)
    found = manifest(media_root=tmp_path)
    for table in (
        "directory_occupancy",
        "interventions_assignment",
        "interventions_timeentry",
        "interventions_materialline",
        "interventions_fieldsubmission",
        "core_sitesettings",
    ):
        assert found["tables"][table] == 1, table
    # Le bon de L1 et une photo du terrain, chacun avec son fichier (T134).
    assert found["tables"]["interventions_attachment"] == 2
    assert found["files"]["count"] == 2
    # Compte rendu, motif et démarrage de L3 (T134).
    interventions = head_apps.get_model("interventions", "Intervention").objects
    intervention = interventions.get(number="2026-0001")
    assert intervention.report and intervention.report_updated_by_id
    assert intervention.continue_reason_kind == "autre" and intervention.continue_reason
    assert head_apps.get_model("interventions", "Assignment").objects.get().started_at
    # Facturée avec sa référence, annulée avec son motif (L4, T151).
    assert found["tables"]["interventions_intervention"] == 3
    assert interventions.get(status="facturee").invoice_ref == "FA-FICTIVE-1"
    assert interventions.get(status="annulee").closing_reason == "Motif fictif."
