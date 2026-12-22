"""Ligne de contexte de l'en-tête (N-G16, D-365) : aucun « · » devant une pastille (D-468), et un
séparateur qui disparaît quand la ligne se coupe là, jamais seul à son bout (I-20, D-407)."""

from django.template.loader import render_to_string

from apps.core.templatetags.texts import dot

PILL = "status status--planned"


def _line(**context) -> str:
    return render_to_string("core/_head_context.html", context)


def test_no_dot_before_the_pills():
    line = _line(
        work="Dépannage",
        street="Rue Fictive 1",
        state="Planifiée",
        state_class=PILL,
        late="Date passée",
    )
    assert "·" not in line and line.count(dot()) == 1  # entre le travail et la rue
    assert f'<span>Rue Fictive 1</span> <span class="{PILL}">Planifiée</span>' in line


def test_a_plain_state_keeps_its_dot():
    line = _line(work="Dépannage", state="Planifiée")
    assert f"<span>Dépannage</span>{dot()}<span>Planifiée</span>" in line
