"""Sorte « Répertoire » : clients et immeubles (US6, T035 ; data-model.md « Répertoire »).

Une ligne : un client, et au besoin un immeuble ; un même client peut revenir sur plusieurs
lignes avec des immeubles différents. Client présent : un seul client de ce type et de ce nom
normalisé (plusieurs : erreur) ; immeuble présent : même adresse normalisée. Rien de présent
n'est changé (D-343) : ni le téléphone ni l'e-mail d'un client déjà là, ni la gérance d'un
immeuble déjà là. Un immeuble créé sur la ligne d'une régie a cette régie pour gérance.

L'adresse d'un client privé (particulier, propriétaire, administration) va aussi sur sa fiche,
jamais par-dessus une adresse déjà écrite (R56-1, D-731) : la première du fichier compte, et une
fiche déjà là sans adresse la reçoit. L'aperçu dit l'un et l'autre, et combien de téléphones ont
retrouvé le 0 qu'Excel leur avait enlevé (R56-10, D-732).
"""

from collections import defaultdict
from collections.abc import Sequence

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from apps.directory import addresses, normalize
from apps.directory import services as directory
from apps.directory.forms import clean_postal_code
from apps.directory.models import Building, Requester, RequesterKind

from . import values
from .base import (
    FILLED,
    NEW,
    PRESENT,
    Column,
    Kind,
    Line,
    Problem,
    address_text,
    line_numbers,
)

LABELS = [label for _value, label in RequesterKind.choices]
KINDS = {values.heading(label): value for value, label in RequesterKind.choices}
BAD_KIND = f"Écrivez {', '.join(LABELS[:-1])} ou {LABELS[-1]}."
BAD_EMAIL = "Écrivez une adresse e-mail valide, par exemple nom@example.com."
ADDRESS = "Avec une adresse, la rue, le NPA et la localité sont obligatoires."
NAMESAKES = (
    "Plusieurs clients de ce type portent ce nom dans Fildeau : "
    "l'import ne sait pas lequel prendre."
)
KEPT = "kept"  # marque : la fiche du client a déjà une autre adresse
KEPT_ONE = "Ligne {lines} : le client a déjà une adresse sur sa fiche, elle n'est pas changée."
KEPT_SOME = "Lignes {lines} : le client a déjà une adresse sur sa fiche, elle n'est pas changée."
FILLED_ONE = (
    "1 client déjà présent n'a pas d'adresse sur sa fiche : celle du fichier y est ajoutée "
    "(ligne {lines})."
)
FILLED_SOME = (
    "{count} clients déjà présents n'ont pas d'adresse sur leur fiche : celle du fichier y est "
    "ajoutée (lignes {lines})."
)
# Marques : la fiche du client est déjà là, ou naît d'une ligne du dessus.
KNOWN, AGAIN = "known", "again"
ZERO = "zero"  # marque : la fiche créée reçoit un téléphone complété par un 0
SAME = " · même client que plus haut"
ZERO_ONE = "1 téléphone complété par un 0."
ZERO_SOME = "{count} téléphones complétés par un 0."
PLACE = ("Rue", "Numéro", "NPA", "Localité")
PLACE_NEEDED = ("Rue", "NPA", "Localité")


def client_kind(value) -> str:
    cleaned = values.text(value)
    if not cleaned:
        return ""
    found = KINDS.get(values.heading(cleaned))
    if found is None:
        raise ValidationError(BAD_KIND)
    return found


def _email(value) -> str:
    cleaned = values.text(value)
    if cleaned:
        try:
            validate_email(cleaned)
        except ValidationError:
            raise ValidationError(BAD_EMAIL) from None
    return cleaned


def _phone(value) -> str:
    return normalize.phone(values.text(value))


def postal_code(value) -> str:
    cleaned = values.text(value)
    return clean_postal_code(cleaned) if cleaned else ""


def place(row: dict) -> str:
    """Clé de l'adresse de la ligne, « » sans adresse."""
    if not row.get("street"):
        return ""
    return normalize.building_key(row["street"], row["number"], row["postal_code"], row["city"])


def sheet_address(row: dict) -> str:
    """L'adresse de la ligne pour la fiche d'un client privé ; « » sans adresse, ou pour une régie :
    la ligne porte alors l'adresse d'un immeuble qu'elle gère."""
    if row["kind"] == RequesterKind.REGIE or not row.get("street"):
        return ""
    return addresses.written(
        street=row["street"],
        number=row["number"],
        postal_code=row["postal_code"],
        city=row["city"],
    )


def _marked(lines: Sequence[Line], mark: str) -> list[int]:
    return sorted(line.number for line in lines if mark in line.marks)


class Directory(Kind):
    slug = "repertoire"
    title = "Répertoire"
    one, many = "ligne du répertoire", "lignes du répertoire"
    feminine = True
    columns = (
        Column("Type de client", "kind", required=True, read=client_kind, example="Régie"),
        Column("Nom du client", "name", required=True, limit=200, example="Exemple Gérance SA"),
        Column("Téléphone", "phone", read=_phone, limit=50, example="022 000 00 00"),
        Column("E-mail", "email", read=_email, limit=254, example="contact@example.com"),
        Column("Rue", "street", limit=200, example="Rue des Essais"),
        Column("Numéro", "number", limit=20, example="12"),
        Column("NPA", "postal_code", read=postal_code, example="1200"),
        Column("Localité", "city", limit=100, example="Genève"),
    )
    notes = (
        f"Type de client : {', '.join(LABELS)}.",
        "Une ligne par client, et au besoin un immeuble : rue, NPA et localité ensemble.",
        "L'adresse d'un particulier, d'un propriétaire ou d'une administration va aussi sur sa "
        "fiche, si elle n'en a pas encore.",
        "Un client ou un immeuble déjà présent n'est ni repris ni changé.",
    )
    shown = ("Client", "Type", "Téléphone", "E-mail", "Adresse")
    created_link = "Voir les fiches créées"
    completed_link = "Voir les fiches complétées"
    list_route = "directory:index"

    def rules(self, line: Line) -> None:
        given = [title for title in PLACE if values.text(line.cells.get(title))]
        if given:
            for title in PLACE_NEEDED:
                if title not in given:
                    line.refuse(title, ADDRESS)

    def key(self, row: dict) -> tuple:
        return (row["kind"], normalize.name_key(row["name"]), place(row))

    def look_up(self, lines: list[Line]) -> list:
        names = {normalize.name_key(line.values["name"]) for line in lines}
        sheets = defaultdict(list)  # l'adresse écrite sur chaque fiche de ce type et de ce nom
        for kind, key, address in Requester.objects.filter(name_key__in=names).values_list(
            "kind", "name_key", "address"
        ):
            sheets[(kind, key)].append(address)
        wanted = {place(line.values) for line in lines} - {""}
        known = set(
            Building.objects.filter(normalized_key__in=wanted).values_list(
                "normalized_key", flat=True
            )
        )
        found = []
        written: dict[tuple, str] = {}  # l'adresse que la fiche aura après les lignes du dessus
        first: dict[tuple, Line] = {}  # la ligne qui crée la fiche de chaque nouveau client
        for line in lines:
            client = (line.values["kind"], normalize.name_key(line.values["name"]))
            there = sheets.get(client, [])
            if len(there) > 1:
                found.append(Problem("Nom du client", NAMESAKES))
                continue
            if there:
                line.marks.add(KNOWN)
            else:
                self._details(first.setdefault(client, line), line)
            address = sheet_address(line.values)
            before = written.setdefault(client, there[0].strip() if there else "")
            if address and not before:
                written[client] = address
                if there:
                    line.marks.add(FILLED)
            elif address and not addresses.same(before, address):
                line.marks.add(KEPT)
            found.append(PRESENT if there and place(line.values) in known | {""} else NEW)
        return found

    def _details(self, sheet: Line, line: Line) -> None:
        """Le téléphone et l'e-mail de la fiche à créer : les premiers écrits sur ses lignes."""
        if sheet is not line:
            line.marks.add(AGAIN)
        phone = line.values["phone"]
        if phone and (sheet is line or not sheet.values["phone"]):
            sheet.values["phone"] = phone
            if phone != values.text(line.cells.get("Téléphone")):
                sheet.marks.add(ZERO)
        sheet.values["email"] = sheet.values["email"] or line.values["email"]

    def announce(self, lines: list[Line], present: Sequence[Line] = ()) -> list[str]:
        """Les téléphones complétés, les fiches déjà là qui reçoivent leur adresse, puis celles dont
        l'adresse reste."""
        said = []
        zeros = len(_marked(lines, ZERO))
        if zeros:
            said.append(ZERO_ONE if zeros == 1 else ZERO_SOME.format(count=zeros))
        for mark, one, some in ((FILLED, FILLED_ONE, FILLED_SOME), (KEPT, KEPT_ONE, KEPT_SOME)):
            numbers = _marked([*lines, *present], mark)
            if numbers:
                text = some if numbers[1:] else one
                said.append(text.format(count=len(numbers), lines=line_numbers(numbers)))
        return said

    def show(self, line: Line) -> tuple[str, ...]:
        row, name = line.values, line.values["name"]
        phone, email = row["phone"], row["email"]
        if line.marks & {KNOWN, AGAIN}:
            # Sa fiche n'est pas changée : son téléphone et son e-mail ne sont pas écrits.
            phone = email = ""
            name += " · client déjà présent" if KNOWN in line.marks else SAME
        return name, RequesterKind(row["kind"]).label, phone, email, address_text(row)

    def create(self, row: dict, *, actor) -> None:
        known = Requester.objects.filter(
            kind=row["kind"], name_key=normalize.name_key(row["name"])
        ).exists()
        details = {} if known else {"phone": row["phone"], "email": row["email"]}
        client, _ = directory.find_or_create_requester(
            kind=row["kind"],
            name=row["name"],
            actor=actor,
            address=sheet_address(row),
            **details,
        )
        if row["street"]:
            directory.find_or_create_building(
                street=row["street"],
                number=row["number"],
                postal_code=row["postal_code"],
                city=row["city"],
                actor=actor,
                managing_agency=client if row["kind"] == RequesterKind.REGIE else None,
            )


KIND = Directory()
