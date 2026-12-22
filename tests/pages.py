"""Chercher un mot interdit (prix, facturation) dans une page, sans ses valeurs tirées au sort.

Les contrôles « pas de prix ni de facturation chez le technicien » cherchent des mots dans le
HTML. Or chaque page porte des valeurs tirées au sort à chaque affichage : le jeton CSRF
(64 lettres et chiffres) contenait « CHF » dans la CI de ``main`` du 19.12.2026
(``…opeCHFFSE…``). ``assert_absent`` retire ces valeurs avant de chercher, et seulement elles :
le texte visible et tous les autres attributs restent contrôlés, avec les mêmes mots et la même
casse. Tout nouveau contrôle de ce genre passe par ici (tests/test_pages.py).

``as_read`` rend la page comme on la lit, ses séparateurs dessinés remis en « · ».
"""

import re
from collections.abc import Iterable

import pytest

# Chaque motif capture une valeur tirée au sort, retirée ensuite partout où elle paraît. Au moins
# 16 caractères : une valeur courte n'est jamais un jeton et ne doit rien effacer d'autre.
RANDOM_VALUES = (
    # Jeton CSRF : champ caché de {% csrf_token %}, balise meta et en-têtes HTMX (hx-headers).
    re.compile(r'name="csrfmiddlewaretoken" value="([A-Za-z0-9]{16,})"'),
    re.compile(r'<meta\b[^>]*\bname="csrf-token"[^>]*\bcontent="([A-Za-z0-9]{16,})"'),
    re.compile(r'<meta\b[^>]*\bcontent="([A-Za-z0-9]{16,})"[^>]*\bname="csrf-token"'),
    re.compile(
        r'(?:"|&quot;|&#34;)X-CSRFToken(?:"|&quot;|&#34;)\s*:\s*'
        r'(?:"|&quot;|&#34;)([A-Za-z0-9]{16,})'
    ),
    # Nonce de la CSP (balises script, style et link).
    re.compile(r'\bnonce="([A-Za-z0-9+/=_-]{16,})"'),
    # Jeton d'envoi tiré au sort (UUID) des formulaires du terrain et des groupes.
    re.compile(r'name="[\w-]*token" value="([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})"'),
    # Clé de la double authentification : texte de la page (d'un bloc ou par groupes de 4, avec
    # ou sans autre attribut, D-379) et adresse otpauth://.
    re.compile(r'<code class="secret-key"[^>]*>([A-Z2-7]{4}(?: ?[A-Z2-7]{4}){3,})</code>'),
    re.compile(r"\bsecret=([A-Z2-7]{16,})"),
    # Clé publique des notifications (VAPID), tirée au sort par les tests.
    re.compile(r'id="ntf-activate" data-key="([A-Za-z0-9_-]{16,})"'),
)


def as_read(page: str) -> str:
    """La page comme on la lit : chaque séparateur dessiné (« {% dot %} », D-407) y est « · »."""
    return page.replace('<span class="dot"> </span>', " · ")


def random_values(page: str) -> set[str]:
    """Les valeurs tirées au sort que porte la page (jetons, nonce, clés)."""
    return {value for pattern in RANDOM_VALUES for value in pattern.findall(page)}


def without_random_values(page: str) -> str:
    """La page, chaque valeur tirée au sort retirée partout où elle paraît ; le reste intact."""
    for value in sorted(random_values(page), key=len, reverse=True):
        page = page.replace(value, "")
    return page


def assert_absent(
    page: str, words: str | Iterable[str], where=None, *, ignore_case: bool = False
) -> None:
    """Aucun de ces mots dans la page, ses valeurs tirées au sort retirées.

    Même casse que le mot donné, sauf ``ignore_case`` (le contrôle comparait des minuscules).
    Sinon l'essai échoue en nommant le mot, l'endroit (``where``) et le passage trouvé."""
    stable = without_random_values(page)
    if ignore_case:
        stable = stable.lower()
    for word in (words,) if isinstance(words, str) else words:
        found = stable.find(word.lower() if ignore_case else word)
        if found >= 0:
            place = "" if where is None else f" ({where})"
            passage = stable[max(0, found - 60) : found + len(word) + 60]
            pytest.fail(f"« {word} » dans la page{place} : …{passage}…")
