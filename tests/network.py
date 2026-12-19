"""Tests sans réseau (lot F12, revue R9, D11) : aucun test ne joint un vrai service extérieur.

La garde automatique de tests/conftest.py bloque la connexion du vrai transport de la conversion
des adresses ; un test qui a besoin d'un fournisseur prend la fixture ``geocoder``, un faux
transport qui enregistre chaque demande (hôte, chemin, paramètres, en-têtes) pour SC-003.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from apps.fleet.geocoding import Reply


class NetworkCallBlocked(AssertionError):
    """Un test a voulu joindre un vrai service de conversion des adresses."""


def blocked_connection(*args, **kwargs):
    raise NetworkCallBlocked(
        "Appel réseau interdit dans les tests : prendre la fixture « geocoder » (tests/network.py)."
    )


@dataclass(frozen=True)
class Request:
    """Une demande telle qu'elle serait partie : rien d'autre ne quitte le serveur."""

    host: str
    path: str
    params: dict[str, str]
    headers: dict[str, str]
    timeout: float = 3


# Réponse prévue : une réponse fixe, ou une fonction de la demande (exception comprise : une
# ``OSError`` y simule un fournisseur injoignable).
Answer = Reply | Callable[[Request], Reply]


@dataclass
class FakeGeocoder:
    """Faux transport : enregistre chaque demande et rend la réponse prévue pour son hôte ;
    sans réponse prévue, le test échoue (aucun fournisseur deviné)."""

    requests: list[Request] = field(default_factory=list)
    answers: dict[str, Answer] = field(default_factory=dict)

    def reply(self, host: str, answer: Answer) -> None:
        self.answers[host] = answer

    def __call__(self, host, path, params, headers, timeout=3) -> Reply:
        request = Request(host, path, dict(params), dict(headers), timeout)
        self.requests.append(request)
        assert host in self.answers, f"Aucune réponse prévue pour {host}"
        answer = self.answers[host]
        return answer(request) if callable(answer) else answer
