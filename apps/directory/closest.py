"""« Vouliez-vous dire : Mme Camille Modèle ? » (constat R09-9, D-783).

« Camile Modèle » ou « régie Exmple », notés au téléphone, ne trouvaient rien, et la fiche se créait
une deuxième fois. Quand une recherche ne trouve rien, et seulement alors, les noms et les rues du
répertoire sont relus : chaque mot tapé doit y être à une ou deux lettres près.
"""

from apps.accounts.models import Company

from . import normalize
from .models import Building, Person, Requester

SHOWN = 5
READ = 20_000  # fiches relues, au plus, de chaque sorte : les dernières

# Ce qui se dit avant un nom, sans en faire partie.
_TITLES = {"m", "mr", "mme", "mlle", "monsieur", "madame", "mademoiselle", "famille", "et"}
_SHORT = 4  # « de », « du », « rue » : un mot si court ne décide de rien


def _allowed(word: str) -> int:
    """Une lettre près, deux dès six lettres."""
    return 1 if len(word) < 6 else 2


def distance(typed: str, word: str, most: int) -> int:
    """Lettres à ajouter, retirer, changer ou intervertir pour que ``typed`` commence ``word`` ;
    ``most + 1`` au-delà de ``most``."""
    if len(typed) - len(word) > most:
        return most + 1
    before, row = [], list(range(len(word) + 1))
    for i, letter in enumerate(typed, 1):
        after = [i]
        for j, other in enumerate(word, 1):
            cost = min(row[j] + 1, after[j - 1] + 1, row[j - 1] + (letter != other))
            if i > 1 and j > 1 and letter == word[j - 2] and typed[i - 2] == other:
                cost = min(cost, before[j - 2] + 1)
            after.append(cost)
        if min(after) > most:
            return most + 1
        before, row = row, after
    return min(row)


class _Typed:
    """Les mots tapés, et à combien de lettres d'un nom ils sont ; un mot déjà comparé ne l'est pas
    deux fois : dix mille noms n'ont que quelques milliers de mots."""

    def __init__(self, words: list[str]):
        self.words = {word: {} for word in words if not word.isdigit() and word not in _TITLES}
        self.enough = any(len(word) >= _SHORT for word in self.words)

    def away_from(self, name: list[str]) -> tuple[int, int] | None:
        """Lettres de différence, puis lettres en trop du nom ; rien si un mot est trop loin."""
        letters = extra = 0
        for word, known in self.words.items():
            short = len(word) < _SHORT
            most = 0 if short else _allowed(word)
            best = most + 1, 0
            for other in name:
                if other not in known:
                    known[other] = distance(word, other, most), abs(len(other) - len(word))
                best = min(best, known[other])
            if best[0] > most and not short:
                return None
            letters, extra = letters + best[0], extra + best[1]
        return letters, extra


def _names():
    for model in (Person, Requester, Company):
        rows = model.objects.order_by("-pk").values_list("name", "name_key")[:READ]
        for name, key in rows.iterator():
            yield name, key.split()


def _streets():
    rows = Building.objects.order_by("street").values_list("street", flat=True).distinct()[:READ]
    for street in rows.iterator():
        yield street, normalize.address_tokens(street)


def closest(text: str) -> list[str]:
    """Cinq noms ou rues au plus, du plus proche au plus lointain."""
    found: dict[str, tuple] = {}
    for words, rows in (
        (normalize.tokens(text), _names()),
        (normalize.address_tokens(text), _streets()),
    ):
        typed = _Typed(words)
        if not typed.enough:
            continue
        for name, key in rows:
            away = typed.away_from(key)
            if away is not None and away < found.get(name, (99, 0)):
                found[name] = away
    return sorted(found, key=lambda name: (found[name], normalize.name_key(name)))[:SHOWN]
