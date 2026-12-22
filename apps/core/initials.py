"""Initiales d'une personne (spec 002, FR-011 ; D-074, D-547) : la seule façon de les écrire.

Fonctions pures, sans lecture de la base. Une page qui montre des collègues passe par
``apps.accounts.initials`` : chaque compte y a sa pastille, la même partout.
"""

from collections import defaultdict

# Des initiales qui s'allongent restent courtes ; au-delà, un numéro (homonymes, D-074).
MAX_INITIALS = 4


def _capitalized(text: str) -> str:
    return text[:1].upper() + text[1:].lower()


def _letters(text: str) -> str:
    """Lettres seulement (accents gardés) : « Le Gall » donne « LeGall »."""
    return "".join(character for character in text if character.isalpha())


def _digits(text: str) -> str:
    """Chiffres d'un nom, gardés dans les initiales : « Technicien 2 » donne « 2 »."""
    return "".join(character for character in text if character in "0123456789")


def _candidates(person) -> list[str]:
    """Initiales de plus en plus longues : le nom s'allonge, puis le prénom."""
    first, last = _letters(person.first_name), _letters(person.last_name)
    digits = _digits(f"{person.first_name}{person.last_name}")
    if first and last:
        found = [
            _capitalized(first[:size_first]) + _capitalized(last[:size_last]) + digits
            for size_first in range(1, MAX_INITIALS)
            for size_last in range(1, MAX_INITIALS - size_first + 1)
        ]
    elif first or last:
        name = first or last
        found = [name[:2].upper() + digits] + [
            _capitalized(name[:size]) + digits for size in range(3, MAX_INITIALS + 1)
        ]
    else:
        username = person.username
        found = [username[:2].upper()] + [username[:size] for size in range(3, MAX_INITIALS + 1)]
    return list(dict.fromkeys(found))


def _clashes(shown: dict[int, str]) -> list[list[int]]:
    groups = defaultdict(list)
    for pk, label in shown.items():
        groups[label.casefold()].append(pk)
    return [group for group in groups.values() if len(group) > 1]


def distinct_initials(people) -> dict[int, str]:
    """Initiales distinctes parmi ces personnes (FR-011, D-074).

    Première lettre du prénom et du nom, plus les chiffres du nom (« DT2 ») ; celles qui se
    ressemblent (sans tenir compte des majuscules) s'allongent d'une lettre à la fois jusqu'à
    se distinguer, par exemple « JDu » et « JDr » ; sans prénom ni nom, les premières lettres
    du nom du compte. Des homonymes restent courts : numérotés dans l'ordre de leurs comptes
    (« LR1 », « LR2 »), jamais le nom du compte en entier.
    """
    people = {person.pk: person for person in people}
    options = {pk: _candidates(person) for pk, person in people.items()}
    level = dict.fromkeys(options, 0)
    while True:
        shown = {pk: options[pk][level[pk]] for pk in options}
        clashing = [
            pk for group in _clashes(shown) for pk in group if level[pk] < len(options[pk]) - 1
        ]
        if not clashing:
            break
        for pk in clashing:
            level[pk] += 1
    for group in _clashes(shown):
        for number, pk in enumerate(sorted(group, key=lambda pk: people[pk].username), start=1):
            shown[pk] = f"{options[pk][0]}{number}"
    return shown


def own_initials(person) -> str:
    """Les initiales d'une personne seule, à côté de son nom entier : rien à distinguer."""
    return _candidates(person)[0] or "?"
