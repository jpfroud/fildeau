"""Une action sans retour demande d'abord (décision 11 du plan, D-392).

Un bouton qui retire, efface, annule, arrête, désactive, déconnecte, défait, ferme, fait quitter,
met fin à un accès ou réinitialise n'agit jamais au premier clic. Il est dans un encadré (élément
details) qui dit ce qui va disparaître, avec le bouton rouge et « Annuler » (core/_cancel.html) ;
ou sur une page qui pose la question, avec le bouton rouge et un lien « Annuler ». Un nouveau
bouton de ce genre sans confirmation fait échouer ces essais : une exception s'écrit ici, avec sa
raison (retour possible en un clic).
Lecture des gabarits ; deux pages rendues pour le lien « Annuler ».
"""

import re
from pathlib import Path

import pytest
from django.conf import settings
from django.template.loader import render_to_string
from django.test import RequestFactory

APPS = Path(settings.BASE_DIR) / "apps"
VERBS = re.compile(
    r"(Retirer|Effacer|Supprimer|Annuler|Arrêter|Désactiver|Déconnecter|Défaire|Fermer|Quitter"
    r"|Vider"
    # Gestes du bureau sur un compte (relecture « décidé contre fait », point 18 de f4).
    r"|Mettre fin|Réinitialiser)\b"
)
FORM = re.compile(r"<form\b([^>]*)>(.*?)</form>", re.S)
BUTTON = re.compile(r"<button\b([^>]*)>(.*?)</button>", re.S)
DETAILS = re.compile(r"<details\b([^>]*)>|</details>")
TEMPLATE_CODE = re.compile(r"{[{%#].*?[}%#]}|<[^>]+>", re.S)
CANCEL = '{% include "core/_cancel.html"'
CANCEL_LINK = re.compile(r"<a\b[^>]*>\s*Annuler\s*</a>")

# Gestes qui se défont en un clic, ou qui relèvent d'un autre lot : leur raison est écrite.
EXEMPT = {
    ("interventions/phrases/update.html", "Désactiver"): "« Réactiver » rend la phrase en un clic.",
    ("stock/_today.html", "Annuler"): (
        "c'est le retour de la prise qu'on vient de noter ; la prise se refait aussitôt."
    ),
    ("notifications/boxes/office.html", "Retirer"): (
        "urgences, lot L4b : la proposition se refait par « Nouvel envoi » ; confirmation à "
        "ajouter dans ce lot."
    ),
}


def _templates():
    for path in sorted(APPS.glob("*/templates/**/*.html")):
        yield path.as_posix().split("/templates/", 1)[1], path.read_text(encoding="utf-8")


def _label(inner: str) -> str:
    return " ".join(TEMPLATE_CODE.sub(" ", inner).split())


def _in_details(text: str, position: int) -> bool:
    depth = 0
    for match in DETAILS.finditer(text, 0, position):
        depth += 1 if match.group(0).startswith("<details") else -1
    return depth > 0


def _erasing_buttons():
    """(gabarit, verbe, classes du bouton, corps du formulaire, dans un encadré) de chaque bouton
    d'envoi qui efface, d'un formulaire envoyé en POST."""
    for name, text in _templates():
        for form in FORM.finditer(text):
            attributes, body = form.groups()
            if 'method="post"' not in attributes.lower() and "hx-post" not in body:
                continue
            for button in BUTTON.finditer(body):
                attrs, inner = button.groups()
                if re.search(r'type="(button|reset)"', attrs):
                    continue
                verb = VERBS.match(_label(inner))
                if verb:
                    classes = re.search(r'class="([^"]*)"', attrs)
                    yield (
                        name,
                        verb.group(1),
                        classes.group(1).split() if classes else [],
                        body,
                        _in_details(text, form.start()),
                    )


def test_the_scan_finds_the_erasing_buttons():
    """Garde de l'essai lui-même : une erreur de lecture ne laisse pas tout passer en silence."""
    found = list(_erasing_buttons())
    assert len(found) >= 25
    assert {verb for _, verb, *_ in found} >= {
        "Retirer",
        "Effacer",
        "Annuler",
        "Arrêter",
        "Mettre fin",
        "Réinitialiser",
    }


def test_every_erasing_button_asks_first():
    unconfirmed = []
    for name, verb, classes, body, in_box in _erasing_buttons():
        if (name, verb) in EXEMPT:
            continue
        on_page = CANCEL_LINK.search(body) is not None
        boxed = in_box and CANCEL in body
        if not (boxed or on_page) or "danger" not in classes:
            unconfirmed.append(f"{name} : « {verb} … »")
    assert unconfirmed == []


def test_exemptions_are_still_needed():
    seen = {(name, verb) for name, verb, *_ in _erasing_buttons()}
    assert set(EXEMPT) <= seen


def test_every_confirmation_box_says_what_goes_and_offers_annuler():
    """Chaque encadré « remove » : une phrase dit ce qui part, et « Annuler » le referme."""
    missing = []
    for name, text in _templates():
        for match in DETAILS.finditer(text):
            attributes = match.group(1) or ""
            if not re.search(r'class="[^"]*\b(remove|thumb-remove)\b', attributes):
                continue
            end = text.find("</details>", match.end())
            box = text[match.end() : end]
            if CANCEL not in box or "<p>" not in box:
                missing.append(name)
    assert missing == []


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        ({}, ">Annuler</a>"),
        ({"cancel_label": "Garder le chantier"}, ">Garder le chantier</a>"),
    ],
)
def test_annuler_closes_the_box_or_reloads_the_same_page(context, expected):
    request = RequestFactory().get("/chantiers/12/?onglet=photos")
    html = render_to_string("core/_cancel.html", context, request=request)
    assert 'href="/chantiers/12/?onglet=photos"' in html
    assert "data-close" in html
    assert expected in html
