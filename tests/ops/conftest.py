"""Fixtures des tests d'exploitation : un /srv/fildeau fictif dans un dossier temporaire."""

import pytest

# La commande fildeau ne tourne que sur le serveur Linux (verrou fcntl).
pytest.importorskip("fcntl", reason="commande fildeau : serveur Linux seulement")

from tests.ops.fake_site import FakeSite  # noqa: E402
from tests.ops.fakes import (  # noqa: E402
    DEMO_SECRETS,
    DIGEST_A,
    PREPROD_ENV,
    PREPROD_SECRETS,
    FakeServer,
    fildeau,
)


@pytest.fixture
def site():
    """Site simulé, en HTTP local, pour la sonde de mise en ligne (D-078)."""
    with FakeSite() as fake:
        yield fake


@pytest.fixture
def server_root(tmp_path, monkeypatch):
    root = tmp_path / "srv" / "fildeau"
    (root / "config").mkdir(parents=True)
    (root / "data" / "media").mkdir(parents=True)
    (root / "PROTECTED_DATA").write_text("Données réelles\n", encoding="utf-8")
    # Domaine réservé aux tests (RFC 6761) : aucun nom réel.
    (root / "config" / ".env").write_text("FILDEAU_DOMAIN=fildeau.exemple.test\n", encoding="utf-8")
    (root / "data" / "media" / "devis.pdf").write_bytes(b"%PDF fictif")
    monkeypatch.setenv("FILDEAU_ROOT", str(root))
    return root


@pytest.fixture
def server(server_root):
    """Premier déploiement : aucune version en service."""
    return FakeServer(server_root)


@pytest.fixture
def in_service(server_root, server):
    """Une version en service (DIGEST_A) servie par app, son image présente sur le serveur."""
    (server_root / "state" / "switch").mkdir(parents=True)
    (server_root / "state" / "current").write_text(DIGEST_A + "\n", encoding="utf-8")
    server.local_images.add(DIGEST_A)
    server.running["app"] = fildeau.image_ref(DIGEST_A)
    return server


# --- Préproduction (spec 013) : seconde instance du même serveur ---------------------------


@pytest.fixture
def preprod_root(tmp_path, monkeypatch, server_root):
    """/srv/fildeau-preprod fictif, à côté de la production (fichiers d'exploitation
    lus dans celle-ci) : marque FICTITIOUS_DATA, config/.env de la préproduction."""
    root = tmp_path / "srv" / "fildeau-preprod"
    (root / "config").mkdir(parents=True)
    (root / "data" / "media").mkdir(parents=True)
    (root / "FICTITIOUS_DATA").write_text("Données fictives\n", encoding="utf-8")
    values = {**PREPROD_ENV, "FILDEAU_ROOT": str(root), **PREPROD_SECRETS}
    (root / "config" / ".env").write_text(
        "".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8"
    )
    (root / "config" / "demo.env").write_text(
        "".join(f"{key}={value}\n" for key, value in DEMO_SECRETS.items()), encoding="utf-8"
    )
    (root / "data" / "media" / "photo-fictive.jpg").write_bytes(b"JPEG fictif")
    monkeypatch.setenv("FILDEAU_PREPROD_ROOT", str(root))
    return root


@pytest.fixture
def preprod(preprod_root):
    """Préproduction sans version en service (premier déploiement)."""
    return FakeServer(preprod_root)


@pytest.fixture
def preprod_in_service(preprod_root, preprod):
    """Préproduction avec une version en service (DIGEST_A)."""
    (preprod_root / "state" / "switch").mkdir(parents=True)
    (preprod_root / "state" / "current").write_text(DIGEST_A + "\n", encoding="utf-8")
    preprod.local_images.add(DIGEST_A)
    preprod.running["app"] = fildeau.image_ref(DIGEST_A)
    return preprod
