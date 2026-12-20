"""Bibliothèque de carte copiée dans le dépôt (lot F12, research.md R1, revue D8, CHK037) : chaque
fichier est épinglé par son empreinte ; toute modification devient une décision, avec la même
double vérification (registre npm et page de téléchargement de Leaflet) et ce test mis à jour
(runbook, « Mettre à jour la bibliothèque de carte »)."""

import base64
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "apps" / "fleet" / "static" / "fleet" / "leaflet"
# Leaflet 1.9.4, archive leaflet-1.9.4.tgz du registre npm (intégrité sha512 vérifiée le
# 19.12.2026) ; package.json réduit au nom, à la version et à la licence.
SHA256 = {
    "LICENSE": "53e8dc25862014e4324741ca18fbe3611e11d42ef69f59f86ea8c5389647d4cb",
    "images/layers-2x.png": "066daca850d8ffbef007af00b06eac0015728dee279c51f3cb6c716df7c42edf",
    "images/layers.png": "1dbbe9d028e292f36fcba8f8b3a28d5e8932754fc2215b9ac69e4cdecf5107c6",
    "images/marker-icon-2x.png": "00179c4c1ee830d3a108412ae0d294f55776cfeb085c60129a39aa6fc4ae2528",
    "images/marker-icon.png": "574c3a5cca85f4114085b6841596d62f00d7c892c7b03f28cbfa301deb1dc437",
    "images/marker-shadow.png": "264f5c640339f042dd729062cfc04c17f8ea0f29882b538e3848ed8f10edb4da",
    "leaflet.css": "a7837102824184820dfa198d1ebcd109ff6d0ff9a2672a074b9a1b4d147d04c6",
    "leaflet.js": "db49d009c841f5ca34a888c96511ae936fd9f5533e90d8b2c4d57596f4e5641a",
    "leaflet.js.map": "600a10dc5cd110de0699510d322afcbe01c7ca90b4c5f48adc20314c70aac753",
    "package.json": "0ac29541a1383a990976364dd5b55130126ed7b825c729ec7f7a2de6d24ac276",
}
# Empreintes d'intégrité publiées sur la page de téléchargement de Leaflet (seconde source).
PUBLISHED = {
    "leaflet.js": "sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=",
    "leaflet.css": "sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=",
}


def test_each_copied_file_is_the_verified_one_and_nothing_else():
    files = {path.relative_to(ROOT).as_posix() for path in ROOT.rglob("*") if path.is_file()}
    assert files == set(SHA256)
    for name, digest in SHA256.items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name


def test_the_script_and_stylesheet_match_the_published_integrity():
    for name, integrity in PUBLISHED.items():
        digest = base64.b64encode(hashlib.sha256((ROOT / name).read_bytes()).digest()).decode()
        assert f"sha256-{digest}" == integrity, name


def test_the_manifest_names_only_the_library_its_version_and_licence():
    manifest = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    assert manifest == {"name": "leaflet", "version": "1.9.4", "license": "BSD-2-Clause"}


def test_every_file_the_stylesheet_and_script_name_exists():
    """Le stockage des fichiers statiques (empreintes de WhiteNoise) suit ces références et
    refuse un fichier manquant : la construction de l'image échouerait."""
    css = (ROOT / "leaflet.css").read_text(encoding="utf-8")
    named = {url for _, url in re.findall(r"url\((['\"]?)([^)'\"]+)\1\)", css)}
    images = {url for url in named if not url.startswith(("#", "data:"))}
    assert images == {"images/layers.png", "images/layers-2x.png", "images/marker-icon.png"}
    assert all((ROOT / url).is_file() for url in images)
    script = (ROOT / "leaflet.js").read_text(encoding="utf-8")
    assert re.findall(r"^//# sourceMappingURL=(\S+)$", script, re.M) == ["leaflet.js.map"]
