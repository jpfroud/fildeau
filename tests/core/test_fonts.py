"""Police de l'application (lot L8, D-450 et D-451) : fichiers épinglés par leur empreinte, comme
la bibliothèque de carte. scripts/build_fonts.py les refait et affiche les nouvelles sommes."""

import hashlib
import re
from pathlib import Path

import pytest
from django.urls import reverse

CORE = Path(__file__).resolve().parents[2] / "apps" / "core" / "static" / "core"
FONTS = CORE / "fonts"
SHA256 = {
    "LICENSE": "1a54a25c3b06206e87fbffe665f525b814f6fb576317d9821a1a19ee6f41a69e",
    "fildeau-sans-narrow.woff2": "912fe83668e85bf9bb6bebc86d8ebc59cd3b1abffd74db5942d9ac15f2c65a81",
    "fildeau-sans.woff2": "636ac3023001f5c5b534279bc4b069151eb17a00c88d4a0b535484a68a3471e2",
}


def _faces():
    css = (CORE / "site.css").read_text(encoding="utf-8")
    return [face for face in re.findall(r"@font-face \{(.*?)\}", css, re.S) if "url(" in face]


def test_each_font_file_is_the_built_one_and_nothing_else():
    assert {path.name for path in FONTS.iterdir()} == set(SHA256)
    for name, digest in SHA256.items():
        assert hashlib.sha256((FONTS / name).read_bytes()).hexdigest() == digest, name


def test_the_fonts_stay_light_for_a_phone():
    assert sum(path.stat().st_size for path in FONTS.glob("*.woff2")) < 120_000


def test_the_licence_reserves_no_font_name():
    """Police modifiée : une licence avec un nom réservé interdirait de garder ce nom."""
    licence = (FONTS / "LICENSE").read_text(encoding="utf-8")
    assert "SIL OPEN FONT LICENSE Version 1.1" in licence
    owners = [line for line in licence.splitlines() if line.startswith("Copyright 2")]
    assert len(owners) == 1 and "Reserved Font Name" not in owners[0]


def test_the_stylesheet_serves_both_files_from_the_site_and_never_hides_the_text():
    """Un nom, deux largeurs ; le texte s'affiche tout de suite avec la police de l'appareil."""
    faces = _faces()
    named = {re.search(r'url\("([^"]+)"\)', face).group(1): face for face in faces}
    assert set(named) == {"fonts/fildeau-sans.woff2", "fonts/fildeau-sans-narrow.woff2"}
    assert all((CORE / url).is_file() for url in named)
    assert "font-stretch: 100%" in named["fonts/fildeau-sans.woff2"]
    assert "font-stretch: 82%" in named["fonts/fildeau-sans-narrow.woff2"]
    assert all("font-display: swap" in face for face in faces)


@pytest.mark.django_db
def test_only_the_phone_loads_its_font_early(client):
    """Le bureau n'emploie ce fichier que pour ses grands titres : il ne le demande pas d'avance."""
    page = client.get(reverse("accounts:login")).content.decode()
    links = re.findall(r'<link rel="preload"[^>]*>', page)
    assert len(links) == 1
    assert "core/fonts/fildeau-sans" in links[0] and "narrow" not in links[0]
    assert 'media="(max-width: 63.99rem)"' in links[0]
    assert "crossorigin" in links[0]
