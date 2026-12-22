"""Contrôles « pas de prix » : les valeurs tirées au sort n'y comptent plus, rien d'autre ne
s'affaiblit (tests/pages.py ; CI de main du 19.12.2026, jeton CSRF « …opeCHFFSE… »)."""

import pytest
from django.middleware import csrf
from django.urls import reverse

from tests import pages

# Valeurs à la forme des vraies, mais choisies : chacune contient « CHF ».
CSRF_VALUE = "a" * 30 + "CHF" + "b" * 31  # jeton CSRF : 64 lettres et chiffres
OTHER_VALUE = "c" * 30 + "CHF" + "d" * 31  # même forme, dans un champ ordinaire
TOTP_VALUE = "A" * 13 + "CHF" + "B" * 16  # clé de double authentification (base32)
PUSH_VALUE = "B" + "q" * 40 + "CHF" + "q" * 43  # clé publique des notifications (base64url)
SEND_TOKEN = "00000000-0000-4000-8000-000000000000"

CARRIERS = {
    "formulaire": f'<input type="hidden" name="csrfmiddlewaretoken" value="{CSRF_VALUE}">',
    "meta": f'<meta name="csrf-token" content="{CSRF_VALUE}">',
    "hx-headers": f'<body hx-headers=\'{{"X-CSRFToken": "{CSRF_VALUE}"}}\'>',
    "hx-headers échappé": (
        f'<body hx-headers="{{&quot;X-CSRFToken&quot;: &quot;{CSRF_VALUE}&quot;}}">'
    ),
    "nonce": f'<script nonce="{CSRF_VALUE}" src="/static/core/site.js"></script>',
    "double authentification": (
        f'<p><code class="secret-key">{TOTP_VALUE}</code></p>'
        f'<a href="otpauth://totp/Fildeau:tom?secret={TOTP_VALUE}&amp;issuer=Fildeau">Ajouter</a>'
    ),
    "double authentification par groupes": (
        '<code class="secret-key" id="tf-key">'
        + " ".join(TOTP_VALUE[i : i + 4] for i in range(0, len(TOTP_VALUE), 4))
        + "</code>"
    ),
    "notifications": f'<section class="card" id="ntf-activate" data-key="{PUSH_VALUE}">',
}


@pytest.mark.parametrize("carrier", CARRIERS)
def test_a_random_value_containing_chf_passes(carrier):
    page = f"<main><h1>Mes interventions</h1>{CARRIERS[carrier]}</main>"
    assert "CHF" in page
    pages.assert_absent(page, ["CHF", "Prix", "factur"])


@pytest.mark.parametrize(
    "piece",
    [
        "<p>Joint 1/2 à 12,50 CHF</p>",  # texte visible
        '<td title="Prix en CHF">12,50</td>',  # attributs ordinaires
        '<input type="text" name="price" value="12 CHF">',
        '<div data-amount="CHF 12"></div>',
        '<img src="/media/joint.jpg" alt="Joint CHF">',
        f'<input type="hidden" name="reference" value="{OTHER_VALUE}">',
    ],
)
def test_a_price_word_in_the_text_or_an_ordinary_attribute_still_fails(piece):
    page = f"<main>{CARRIERS['formulaire']}{piece}</main>"
    with pytest.raises(pytest.fail.Exception, match="CHF"):
        pages.assert_absent(page, ["CHF"], where="essai")


def test_the_case_stays_that_of_the_check():
    page = "<p>chf et prix</p>"
    pages.assert_absent(page, ["CHF", "Prix"])
    with pytest.raises(pytest.fail.Exception):
        pages.assert_absent(page, "chf")
    with pytest.raises(pytest.fail.Exception):
        pages.assert_absent(page, ["CHF"], ignore_case=True)


def test_a_random_value_is_removed_even_when_the_case_is_ignored():
    page = f"<main>{CARRIERS['formulaire']}<p>Bonjour</p></main>"
    pages.assert_absent(page, ["chf"], ignore_case=True)


def test_only_the_random_values_are_removed():
    page = (
        f'<main title="Accueil">{CARRIERS["formulaire"]}{CARRIERS["notifications"]}'
        f'<input type="hidden" name="token" value="{SEND_TOKEN}" id="id_token">'
        '<p class="hint">Bonjour</p></main>'
    )
    assert pages.random_values(page) == {CSRF_VALUE, PUSH_VALUE, SEND_TOKEN}
    expected = page.replace(CSRF_VALUE, "").replace(PUSH_VALUE, "").replace(SEND_TOKEN, "")
    assert pages.without_random_values(page) == expected


def test_a_short_value_is_never_taken_for_a_random_value():
    page = '<input type="hidden" name="csrfmiddlewaretoken" value="CHF"><script nonce="CHF">'
    assert pages.random_values(page) == set()
    with pytest.raises(pytest.fail.Exception):
        pages.assert_absent(page, ["CHF"])


@pytest.mark.django_db
def test_a_real_csrf_token_containing_chf_no_longer_fails(monkeypatch, login_client, technicien):
    """Le cas de la CI : le jeton du formulaire « Se déconnecter », sur chaque page."""
    client = login_client(technicien)
    monkeypatch.setattr(csrf, "_mask_cipher_secret", lambda secret: CSRF_VALUE)
    page = client.get(reverse("home")).content.decode()
    assert f'name="csrfmiddlewaretoken" value="{CSRF_VALUE}"' in page
    pages.assert_absent(page, ["CHF", "Prix", "facturer"], where="accueil du technicien")
