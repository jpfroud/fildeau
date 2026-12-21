"""Sorte « Répertoire » : clients et immeubles (US6, T035 ; data-model.md « Répertoire »).

Une ligne : un client, et au besoin un immeuble ; un même client peut revenir sur plusieurs
lignes avec des immeubles différents. Client présent : un seul client de ce type et de ce nom
normalisé (plusieurs : erreur) ; immeuble présent : même adresse normalisée. Rien de présent
n'est changé (D-343) : ni le téléphone ni l'e-mail d'un client déjà là, ni la gérance d'un
immeuble déjà là. Un immeuble créé sur la ligne d'une régie a cette régie pour gérance.
"""

from collections import Counter

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from apps.directory import normalize
from apps.directory import services as directory
from apps.directory.forms import clean_postal_code
from apps.directory.models import Building, Requester, RequesterKind

from . import values
from .base import NEW, PRESENT, Column, Kind, Line, Problem

LABELS = [label for _value, label in RequesterKind.choices]
KINDS = {values.heading(label): value for value, label in RequesterKind.choices}
BAD_KIND = f"Écrivez {', '.join(LABELS[:-1])} ou {LABELS[-1]}."
BAD_EMAIL = "Écrivez une adresse e-mail valide, par exemple nom@example.com."
ADDRESS = "Avec une adresse, la rue, le NPA et la localité sont obligatoires."
NAMESAKES = (
    "Plusieurs clients de ce type portent ce nom dans Fildeau : "
    "l'import ne sait pas lequel prendre."
)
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


def postal_code(value) -> str:
    cleaned = values.text(value)
    return clean_postal_code(cleaned) if cleaned else ""


def place(row: dict) -> str:
    """Clé de l'adresse de la ligne, « » sans adresse."""
    if not row.get("street"):
        return ""
    return normalize.building_key(row["street"], row["number"], row["postal_code"], row["city"])


class Directory(Kind):
    slug = "repertoire"
    title = "Répertoire"
    one, many = "ligne du répertoire", "lignes du répertoire"
    feminine = True
    columns = (
        Column("Type de client", "kind", required=True, read=client_kind, example="Régie"),
        Column("Nom du client", "name", required=True, limit=200, example="Exemple Gérance SA"),
        Column("Téléphone", "phone", limit=50, example="022 000 00 00"),
        Column("E-mail", "email", read=_email, limit=254, example="contact@example.com"),
        Column("Rue", "street", limit=200, example="Rue des Essais"),
        Column("Numéro", "number", limit=20, example="12"),
        Column("NPA", "postal_code", read=postal_code, example="1200"),
        Column("Localité", "city", limit=100, example="Genève"),
    )
    notes = (
        f"Type de client : {', '.join(LABELS)}.",
        "Une ligne par client, et au besoin un immeuble : rue, NPA et localité ensemble.",
        "Un client ou un immeuble déjà présent n'est ni repris ni changé.",
    )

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
        clients = Counter(
            Requester.objects.filter(name_key__in=names).values_list("kind", "name_key")
        )
        wanted = {place(line.values) for line in lines} - {""}
        known = set(
            Building.objects.filter(normalized_key__in=wanted).values_list(
                "normalized_key", flat=True
            )
        )
        found = []
        for line in lines:
            client = clients[(line.values["kind"], normalize.name_key(line.values["name"]))]
            if client > 1:
                found.append(Problem("Nom du client", NAMESAKES))
            elif client == 1 and place(line.values) in known | {""}:
                found.append(PRESENT)
            else:
                found.append(NEW)
        return found

    def create(self, row: dict, *, actor) -> None:
        known = Requester.objects.filter(
            kind=row["kind"], name_key=normalize.name_key(row["name"])
        ).exists()
        details = {} if known else {"phone": row["phone"], "email": row["email"]}
        client, _ = directory.find_or_create_requester(
            kind=row["kind"], name=row["name"], actor=actor, **details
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
