"""Conversion des adresses en coordonnées, par le serveur (lot F12, research.md R3 à R5).

Seule l'adresse d'un lieu part chez le fournisseur (rue, numéro, NPA, localité), jamais un nom
ni un identifiant (FR-010, SC-003). ``transport`` est le seul accès au réseau : les tests le
remplacent par un faux qui enregistre chaque demande (fixture ``geocoder``), et la connexion du
vrai y est bloquée (garde automatique de tests/conftest.py, revue R9).
"""

from dataclasses import dataclass
from http.client import HTTPSConnection
from urllib.parse import urlencode

# Un appel : 3 secondes au plus ; réponse lue sur 256 Kio au plus (R5).
TIMEOUT = 3
MAX_BODY = 256 * 1024


@dataclass(frozen=True)
class Reply:
    """Réponse d'un fournisseur : code HTTP, corps (au plus ``MAX_BODY`` + 1 octets : au-delà,
    la réponse est refusée) et délai annoncé par un 429 (« Retry-After »)."""

    status: int
    body: bytes = b""
    retry_after: str = ""


def transport(host: str, path: str, params: dict[str, str], headers: dict[str, str]) -> Reply:
    """``GET`` vers un hôte fixe, en HTTPS ; aucune redirection suivie (une réponse 3xx est rendue
    telle quelle et ne vaut rien) ; corps lu sur ``MAX_BODY`` + 1 octets au plus."""
    connection = HTTPSConnection(host, timeout=TIMEOUT)
    try:
        connection.request("GET", f"{path}?{urlencode(params)}", headers=headers)
        response = connection.getresponse()
        body = response.read(MAX_BODY + 1)
        return Reply(response.status, body, response.getheader("Retry-After") or "")
    finally:
        connection.close()
