"""L'ordre des listes du Répertoire (constats R09-10 et R09-11, D-783).

Une personne se range à son nom de famille, comme dans un carnet d'adresses : « Mme Camille de
Modèle » à « de Modèle », puis « Camille ». Un immeuble se range à sa rue, puis à son numéro : 1,
9, 10, 12, 12 bis. Tout se calcule en base sur ce qui est déjà écrit, sans colonne de plus ; pour
les 12 000 personnes de dix ans de travail, un dixième de seconde.
"""

from django.db.models import Case, F, Func, Q, TextField, Value, When
from django.db.models.functions import Coalesce, Collate, Lower, NullIf, RTrim

# Gardées avec le nom qui les suit : « de Modèle », « von der Modèle ».
_PARTICLES = "de|du|des|la|le|les|von|van|der|den|da|di|do|dos|das|del|della|el|zu|zum|zur|ten|ter"
# Une entreprise garde son nom entier : « Immobilière Modèle SA » est à « I », pas à « S ».
_FIRMS = "sa|sàrl|sarl|ag|gmbh|cie|ppe|fondation|société|coopérative|immobilière|régie|gérance"
_FIRM = rf"\m(?:{_FIRMS})\M"
# Le nom de famille n'est pas toujours le dernier mot ; partout ailleurs, il l'est.
_SPECIAL = rf"\m(?:{_PARTICLES}|{_FIRMS})\M|[(,;]"
# Avec sa particule, sans ce qui est écrit après une virgule ou entre parenthèses.
_FAMILY = rf"\m((?:(?:{_PARTICLES})\s+)*[^\s(,;]+)\s*(?:[(,;].*)?$"
# Dans la clé du nom (``normalize.name_key``) : la civilité n'est pas un prénom, et « Famille
# Modèle » ou « M. et Mme Modèle », qui n'en ont pas, passent avant « Ada Modèle ».
_TITLES = (
    "^(?:(?:famille|fam|mm|mmes|(?:m|mme) (?:et )?(?:m|mme)) .*"
    "|(?:(?:m|mr|mme|mlle|dr|me|monsieur|madame|mademoiselle) )+)"
)

_ACCENTED = "àáâãäåçèéêëìíîïñòóôõöøùúûüýÿœæ’"
_PLAIN = "aaaaaaceeeeiiiinoooooouuuuyyoa'"

# Ce qui suit la rue dans la clé d'un immeuble (``normalize.building_key``) : numéro, NPA, localité.
# Une plage a deux numéros (« 12 14 », D-895).
_HOUSE = "[0-9]+[a-z0-9]*( [0-9]+[a-z0-9]*)?"
_AFTER_STREET = f"( {_HOUSE})? [0-9]{{4,5}}( [a-z0-9 ]*)?$"
_NUMBER = f" ({_HOUSE}) [0-9]{{4,5}}( [a-z0-9 ]*)?$"


def _replace(field, pattern: str, by: str, flags: str = "") -> Func:
    patterns = Value(pattern), Value(by), Value(flags)
    return Func(field, *patterns, function="REGEXP_REPLACE", output_field=TextField())


def _part(field, pattern: str, flags: str = "") -> Func:
    """Ce que le premier groupe du motif trouve ; vide (NULL) sinon."""
    where = Value(pattern), Value(1), Value(1), Value(flags), Value(1)
    return Func(field, *where, function="REGEXP_SUBSTR", output_field=TextField())


def _letters(field) -> Collate:
    """Sans accents ni majuscules, comparé signe par signe, quelle que soit la langue du serveur."""
    accents = Value(_ACCENTED + _ACCENTED.upper()), Value(_PLAIN * 2)
    plain = Func(field, *accents, function="TRANSLATE", output_field=TextField())
    return Collate(Lower(plain), "C")


def numbered(field) -> Collate:
    """Chaque nombre sur six chiffres : « 9 » vient avant « 10 »."""
    padded = _replace(field, "([0-9]+)", r"00000\1", "g")
    return Collate(_replace(padded, "[0-9]*([0-9]{6})", r"\1", "g"), "C")


def family(*, whole: Q | None = None) -> Collate:
    """Le nom de famille, avec sa particule ; ``whole`` : ceux qui se rangent à leur nom entier,
    comme une entreprise."""
    entire = {"then": F("name")}
    last = Func(
        RTrim("name"), Value(" "), Value(-1), function="SPLIT_PART", output_field=TextField()
    )
    special = Case(
        When(name__iregex=_FIRM, **entire),
        default=Coalesce(_part("name", _FAMILY, "i"), F("name"), output_field=TextField()),
        output_field=TextField(),
    )
    name = Case(
        *([When(whole, **entire)] if whole else []),
        When(name__iregex=_SPECIAL, then=special),
        default=last,
        output_field=TextField(),
    )
    return _letters(name)


def names(*, whole: Q | None = None) -> list:
    """Par nom de famille, puis par prénom."""
    first = Collate(_replace("name_key", _TITLES, ""), "C")
    return [family(whole=whole), first, "name_key", "pk"]


def addresses() -> list:
    """Par rue, puis par numéro, où qu'il ait été tapé ; la localité départage."""
    number = Coalesce(
        NullIf(Lower("number"), Value("")),
        _part("normalized_key", _NUMBER),
        Value(""),
        output_field=TextField(),
    )
    street = _replace("normalized_key", _AFTER_STREET, "")
    return [Collate(street, "C"), numbered(number), "normalized_key"]
