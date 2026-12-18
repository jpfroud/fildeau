"""Gabarits : un commentaire {# … #} de Django tient sur une ligne (sur deux, il s'affiche)."""

from pathlib import Path

APPS = Path(__file__).resolve().parents[2] / "apps"


def test_template_comments_stay_on_one_line():
    # Trouvé le 18.12.2026 (partie C2) : un commentaire sur deux lignes s'affichait sur la fiche
    # du technicien. Les commentaires longs passent par {% comment %} … {% endcomment %}.
    templates = sorted(APPS.rglob("templates/**/*.html"))
    assert templates
    broken = [
        f"{path.relative_to(APPS.parent)}:{number}"
        for path in templates
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if line.count("{#") > line.count("#}")
    ]
    assert not broken, broken
