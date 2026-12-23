"""Champs remplis par le navigateur sur le fond sombre (D-356).

Safari (Trousseau d'iCloud) et Chrome peignent un champ rempli automatiquement en jaune pâle ou
en bleu clair, texte noir, par une règle du navigateur que la page ne peut pas remplacer
(``background-color`` avec ``!important``) : sur la connexion sombre, l'identifiant et le mot de
passe ressortaient en clair. Aucun navigateur piloté par les essais ne remplit un champ tout
seul : ces tests gardent les règles qui recouvrent ce fond et gardent le texte lisible.
"""

import re
from pathlib import Path

SITE_CSS = Path(__file__).resolve().parents[2] / "apps" / "core" / "static" / "core" / "site.css"
FIELDS = ("input", "select", "textarea")


def _rules(pseudo: str) -> list[tuple[str, str]]:
    """(sélecteur, déclarations) des règles dont le sélecteur contient ce pseudo-élément."""
    css = re.sub(r"/\*.*?\*/", "", SITE_CSS.read_text(encoding="utf-8"), flags=re.S)
    return [
        (selector.strip(), body)
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
        if pseudo in selector
    ]


def _covering(rules: list[tuple[str, str]], field: str, focused: bool) -> str:
    """Déclarations qui s'appliquent à ce champ rempli (au focus ou non)."""
    found = []
    for selector, body in rules:
        for part in selector.split(","):
            part = part.strip()
            if part.startswith(f"{field}:-webkit-autofill") and part.endswith(":focus") == focused:
                found.append(body)
    return " ".join(found)


def test_autofilled_fields_keep_the_field_colour_and_the_text_colour():
    rules = _rules(":-webkit-autofill")
    assert rules, "aucune règle pour les champs remplis par le navigateur"
    for field in FIELDS:
        body = _covering(rules, field, focused=False)
        # Ombre intérieure de la couleur du champ, plus grande que lui : le fond du navigateur
        # ne se voit plus ; le texte garde sa couleur (le navigateur l'impose en noir).
        assert re.search(r"box-shadow:\s*inset 0 0 0 \d{3,}px var\(--field\)", body), field
        assert re.search(r"-webkit-text-fill-color:\s*var\(--text\)", body), field


def test_focus_ring_survives_on_an_autofilled_field():
    # L'ombre qui recouvre le fond remplace celle du focus : l'anneau cyan revient avec elle.
    for field in FIELDS:
        body = _covering(_rules(":-webkit-autofill"), field, focused=True)
        assert re.search(r"box-shadow:\s*inset 0 0 0 \d{3,}px var\(--field\)", body), field
        assert "0 0 0 3px rgba(34, 211, 245, 0.18)" in body, field
