"""Empreintes des données (FR-017, lacune 6) : comptages et SHA-256, jamais de valeurs."""

import io
import json

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from apps.core.fingerprint import (
    DERIVED_TABLES,
    IGNORED_TABLES,
    VOLATILE_TABLES,
    compare,
    files_digest,
    manifest,
    table_counts,
)

pytestmark = pytest.mark.django_db


def test_counts_cover_business_tables_but_not_volatile_ones(technicien, bureau):
    counts = table_counts(connection)
    assert counts["accounts_user"] == 2
    assert "core_auditentry" in counts
    assert not IGNORED_TABLES & counts.keys()
    assert "django_migrations" in IGNORED_TABLES
    assert "django_session" in VOLATILE_TABLES


def test_manifest_contains_no_data_value(make_user, tmp_path):
    make_user("valeur.confidentielle", first_name="Confidentiel")
    text = json.dumps(manifest(media_root=tmp_path))
    assert "confidentiel" not in text.lower()


def test_files_digest_is_stable_and_detects_changes(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "photo.jpg").write_bytes(b"\xff\xd8 contenu")
    (tmp_path / "plan.pdf").write_bytes(b"%PDF fictif")
    first = files_digest(tmp_path)
    assert first["count"] == 2
    assert files_digest(tmp_path) == first

    (tmp_path / "plan.pdf").write_bytes(b"%PDF modifie")
    assert files_digest(tmp_path)["sha256"] != first["sha256"]

    (tmp_path / "plan.pdf").write_bytes(b"%PDF fictif")
    (tmp_path / "plan.pdf").rename(tmp_path / "autre.pdf")
    assert files_digest(tmp_path)["sha256"] != first["sha256"]


def test_files_digest_of_missing_folder_is_empty(tmp_path):
    assert files_digest(tmp_path / "absent")["count"] == 0


BEFORE = {
    "tables": {"accounts_user": 3, "core_auditentry": 10, "django_session": 4},
    "files": {"count": 2, "sha256": "aa"},
}


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        (BEFORE, []),
        (
            {**BEFORE, "tables": {**BEFORE["tables"], "django_session": 0}},
            [],
        ),
        (
            {**BEFORE, "tables": {**BEFORE["tables"], "intervention": 0}},
            [],
        ),
        (
            {**BEFORE, "tables": {"accounts_user": 3, "django_session": 4}},
            ["table disparue : core_auditentry"],
        ),
        (
            {**BEFORE, "tables": {**BEFORE["tables"], "accounts_user": 2}},
            ["accounts_user : 3 ligne(s) avant, 2 après"],
        ),
        (
            {**BEFORE, "files": {"count": 2, "sha256": "bb"}},
            ["fichiers : nombre ou empreinte différents"],
        ),
    ],
    ids=["identique", "volatile", "table-ajoutee", "table-disparue", "comptage", "fichiers"],
)
def test_compare(after, expected):
    assert compare(BEFORE, after) == expected


def test_metadata_added_by_migrate_for_a_new_model_is_not_a_data_change(technicien, tmp_path):
    """Après `migrate`, Django ajoute le type de contenu et les permissions d'un nouveau
    modèle (post_migrate) : le déploiement ne doit pas y voir une modification des données."""
    before = manifest(media_root=tmp_path)
    new_model = ContentType.objects.create(app_label="essai", model="nouveaumodele")
    Permission.objects.create(
        content_type=new_model, codename="view_nouveaumodele", name="Can view nouveau modele"
    )
    after = manifest(media_root=tmp_path)
    assert compare(before, after) == []
    assert not DERIVED_TABLES & after["tables"].keys()

    # Une donnée métier modifiée reste détectée.
    technicien.delete()
    assert "accounts_user : 1 ligne(s) avant, 0 après" in compare(
        before, manifest(media_root=tmp_path)
    )


def test_command_writes_and_compares_manifests(technicien, tmp_path, settings):
    settings.MEDIA_ROOT = str(tmp_path / "media")
    before, after = tmp_path / "m1.json", tmp_path / "m2.json"
    call_command("data_fingerprint", "--output", str(before))
    call_command("data_fingerprint", "--output", str(after))
    out = io.StringIO()
    call_command("data_fingerprint", "--compare", str(before), str(after), stdout=out)
    assert "identiques" in out.getvalue()

    technicien.delete()
    call_command("data_fingerprint", "--output", str(after))
    with pytest.raises(CommandError, match="accounts_user"):
        call_command("data_fingerprint", "--compare", str(before), str(after))


def test_command_prints_json_by_default(tmp_path, settings):
    settings.MEDIA_ROOT = str(tmp_path)
    out = io.StringIO()
    call_command("data_fingerprint", "--json", stdout=out)
    data = json.loads(out.getvalue())
    assert set(data) == {"tables", "files", "version"}
