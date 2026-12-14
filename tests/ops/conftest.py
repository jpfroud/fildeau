"""Fixtures des tests d'exploitation : un /srv/fildeau fictif dans un dossier temporaire."""

import pytest

# La commande fildeau ne tourne que sur le serveur Linux (verrou fcntl).
pytest.importorskip("fcntl", reason="commande fildeau : serveur Linux seulement")

from tests.ops.fake_site import FakeSite  # noqa: E402
from tests.ops.fakes import DIGEST_A, FakeServer, fildeau  # noqa: E402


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
