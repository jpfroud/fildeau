"""Ligne de contexte de l'en-tête (N-G16, D-365) : aucun « · » devant une pastille, pour qu'une
ligne qui passe à la ligne ne finisse jamais sur un point seul (relecture de la PR 77, D-468)."""

from django.template.loader import render_to_string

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
    assert line.count('<span aria-hidden="true">·</span>') == 1  # entre le travail et la rue
    assert f'<span>Rue Fictive 1</span><span class="{PILL}">Planifiée</span>' in line


def test_a_plain_state_keeps_its_dot():
    line = _line(work="Dépannage", state="Planifiée")
    assert '<span aria-hidden="true">·</span><span>Planifiée</span>' in line
