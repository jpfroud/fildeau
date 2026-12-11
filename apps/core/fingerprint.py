"""Empreintes des données (CA-10, FR-017) : comptages par table et empreinte des fichiers.

Aucune valeur de donnée n'est lue ni écrite : seulement des nombres de lignes et des
empreintes SHA-256. Les tables volatiles changent sans action métier (sessions,
tentatives de connexion) : elles sont exclues des comparaisons. Leur liste est tenue ici
seulement.
"""

import hashlib
from pathlib import Path

from django.conf import settings
from django.db import connections

VOLATILE_TABLES = frozenset(
    {
        "django_session",
        "axes_accessattempt",
        "axes_accesslog",
        "axes_accessfailurelog",
        "axes_accessattemptexpiration",
    }
)
# Métadonnées que Django recrée depuis le code après chaque `migrate` (signal post_migrate) :
# un nouveau modèle y ajoute des lignes. Pas des données métier ; les attributions de droits
# qui en dépendent restent comptées dans leurs propres tables.
DERIVED_TABLES = frozenset({"django_content_type", "auth_permission"})
IGNORED_TABLES = VOLATILE_TABLES | DERIVED_TABLES | {"django_migrations"}


def table_counts(connection) -> dict[str, int]:
    counts: dict[str, int] = {}
    with connection.cursor() as cursor:
        for table in sorted(connection.introspection.table_names(cursor)):
            if table in IGNORED_TABLES:
                continue
            # Nom issu de l'introspection de la base, cité par le moteur : pas d'entrée externe.
            query = f"SELECT COUNT(*) FROM {connection.ops.quote_name(table)}"  # noqa: S608  # nosec B608
            cursor.execute(query)
            counts[table] = cursor.fetchone()[0]
    return counts


def files_digest(root: Path) -> dict[str, object]:
    """Empreinte de l'ensemble des fichiers : chemin relatif et SHA-256 de chaque fichier."""
    digest = hashlib.sha256()
    count = 0
    if root.is_dir():
        files = sorted(
            (path for path in root.rglob("*") if path.is_file()),
            key=lambda path: path.relative_to(root).as_posix(),
        )
        for path in files:
            file_hash = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    file_hash.update(chunk)
            relative = path.relative_to(root).as_posix().encode("utf-8")
            digest.update(relative + b"\0" + file_hash.hexdigest().encode("ascii") + b"\n")
            count += 1
    return {"count": count, "sha256": digest.hexdigest()}


def manifest(connection=None, media_root: Path | None = None) -> dict[str, object]:
    connection = connection or connections["default"]
    root = Path(media_root) if media_root is not None else Path(settings.MEDIA_ROOT)
    return {
        "tables": table_counts(connection),
        "files": files_digest(root),
        "version": settings.FILDEAU_VERSION,
    }


def compare(before: dict, after: dict) -> list[str]:
    """Écarts entre deux manifestes. Une table ajoutée est acceptée ; tout le reste compte."""
    problems: list[str] = []
    after_tables = after.get("tables", {})
    for table, count in sorted(before.get("tables", {}).items()):
        if table in IGNORED_TABLES:
            continue
        if table not in after_tables:
            problems.append(f"table disparue : {table}")
        elif after_tables[table] != count:
            problems.append(f"{table} : {count} ligne(s) avant, {after_tables[table]} après")
    if before.get("files") != after.get("files"):
        problems.append("fichiers : nombre ou empreinte différents")
    return problems
