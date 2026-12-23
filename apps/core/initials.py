"""Initiales et nom court d'une personne (spec 002, FR-011 ; D-074, D-547, D-768) : la seule façon
de les écrire.

Fonctions pures, sans lecture de la base. Une page qui montre des collègues passe par
``apps.accounts.initials`` : chaque compte y a sa pastille et son nom court, les mêmes partout.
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


def _short_names(person) -> list[str]:
    """Noms courts de plus en plus longs : « Jean D. », « Jean Du. »… jusqu'au nom entier ; les
    chiffres du nom restent (« Démo T. 2 »)."""
    first, last = person.first_name.strip(), person.last_name.strip()
    if not first or not last:
        return [first or last or person.username]
    digits = _digits(last)
    word = "".join(character for character in last if character not in digits).strip()
    if not word:
        return [f"{first} {digits}"]
    word = word[:1].upper() + word[1:]
    cut = [word[:size].rstrip(" -'’") + "." for size in range(1, max(len(word), 2))]
    found = [" ".join(filter(None, (first, name, digits))) for name in [*cut, word]]
    return list(dict.fromkeys(found))


def _clashes(shown: dict[int, str]) -> list[list[int]]:
    """Comptes qui se liraient pareil : ni les majuscules ni un point ne les distinguent."""
    groups = defaultdict(list)
    for pk, label in shown.items():
        groups[label.replace(".", "").casefold()].append(pk)
    return [group for group in groups.values() if len(group) > 1]


def _distinct(people, candidates, numbered: str) -> dict[int, str]:
    """Une écriture par personne, la plus courte qui la distingue des autres : celles qui se
    ressemblent s'allongent d'un cran à la fois. Des homonymes restent courts : numérotés dans
    l'ordre de leurs comptes, jamais le nom du compte en entier."""
    people = {person.pk: person for person in people}
    options = {pk: candidates(person) for pk, person in people.items()}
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
            shown[pk] = numbered.format(options[pk][0], number)
    return shown


def distinct_initials(people) -> dict[int, str]:
    """Initiales distinctes parmi ces personnes (FR-011, D-074).

    Première lettre du prénom et du nom, plus les chiffres du nom (« DT2 ») ; celles qui se
    ressemblent s'allongent, par exemple « JDu » et « JDr » ; sans prénom ni nom, les premières
    lettres du nom du compte. Homonymes : « LR1 », « LR2 ».
    """
    return _distinct(people, _candidates, "{}{}")


def distinct_short_names(people) -> dict[int, str]:
    """Noms courts distincts parmi ces personnes (D-768) : « Jean D. » seul, « Jean Du. » et
    « Jean Dr. » à deux ; sans prénom ou sans nom, l'autre, sinon le nom du compte. Homonymes :
    « Léa R. 1 », « Léa R. 2 », dans l'ordre de leurs pastilles."""
    people = list(people)
    shown = _distinct(people, _short_names, "{} {}")
    for person in people:
        names = _short_names(person)
        # Une seule lettre en moins (« Martine. ») n'est pas plus court que le nom entier.
        if len(names) > 2 and shown[person.pk] == names[-2]:
            shown[person.pk] = names[-1]
    return shown
