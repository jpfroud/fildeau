"""Deux personnes sur le même bon (recette du 22.12.2026, R07-1, D-748) : la seconde ne perd pas ce
qu'elle a écrit. Ses champs qui ne sont pas dans l'intervention de sa collègue lui sont montrés, à
recopier. Rien n'est enregistré, ni écrit au journal.
"""

from dataclasses import dataclass

from apps.core.normalize import text as plain
from apps.directory.models import Building, Location, LocationKind, Person, Requester
from apps.directory.pickers import MORE_CONTACTS
from apps.interventions.forms import RequestForm
from apps.interventions.models import Priority

# Les contacts sur place après le premier (D-872).
MORE_LABELS = {
    f"Contact sur place {number}": prefix for number, prefix in enumerate(MORE_CONTACTS, start=2)
}


@dataclass(frozen=True)
class Written:
    """Un champ écrit par la seconde personne, et ce que l'intervention porte à sa place."""

    label: str
    value: str
    kept: str = ""


def _joined(*parts) -> str:
    return ", ".join(str(part).strip() for part in parts if str(part or "").strip())


def _key(value: str) -> str:
    """Lettres et chiffres seulement : ni une espace, ni un accent, ni la forme d'un téléphone ne
    font une différence à recopier."""
    return plain(value).replace(" ", "")


def _place_text(kind: str, designation: str, floor: str) -> str:
    if not (designation or floor):
        return ""
    kind = kind if kind in LocationKind.values else LocationKind.LOGEMENT
    return Location(kind=kind, designation=designation, floor=floor).place


class _Sent:
    """Le formulaire tel qu'il a été envoyé ; un choix du répertoire y est un numéro."""

    def __init__(self, data) -> None:
        self.data = data

    def text(self, name: str) -> str:
        limit = getattr(RequestForm.base_fields.get(name), "max_length", None) or 5000
        return str(self.data.get(name) or "").replace("\r\n", "\n").strip()[:limit]

    def chosen(self, model, name: str):
        value = self.text(name)
        if not (value.isascii() and value.isdecimal() and len(value) < 10):
            return None
        return model.objects.filter(pk=int(value)).first()

    def person(self, prefix: str) -> str:
        if self.data.get(f"{prefix}_remove"):
            return ""  # « Retirer ce contact » (D-872)
        if person := self.chosen(Person, f"{prefix}_id"):
            return _joined(person.name, person.phone)
        return _joined(self.text(f"{prefix}_name"), self.text(f"{prefix}_phone"))

    def requester(self, prefix: str) -> str:
        if chosen := self.chosen(Requester, f"{prefix}_id"):
            return chosen.name
        return self.text(f"{prefix}_name")

    def building(self) -> str:
        if chosen := self.chosen(Building, "building_id"):
            return str(chosen)
        street = f"{self.text('street')} {self.text('number')}"
        return _joined(street, f"{self.text('postal_code')} {self.text('city')}")

    def place(self) -> str:
        if location := self.chosen(Location, "location_id"):
            return location.place
        return _place_text(self.text("location_kind"), self.text("designation"), self.text("floor"))

    def fields(self) -> dict[str, str]:
        return {
            "Demandeur": self.requester("requester"),
            "Adresse": self.building(),
            "Lieu": self.place(),
            "Contact sur place": self.person("contact"),
            **{label: self.person(prefix) for label, prefix in MORE_LABELS.items()},
            "Concierge": self.person("concierge"),
            "Objet": self.text("subject"),
            "Description": self.text("description"),
            "Priorité": dict(Priority.choices).get(self.text("priority"), ""),
            "Référence du bon": self.text("work_order_ref"),
            "Personne à facturer": self.requester("invoice"),
        }


def _kept(intervention) -> dict[str, str]:
    building = intervention.location.building
    concierge = building.concierge
    # Le même contact à une autre place n'est pas à recopier : chacun se cherche parmi tous.
    contacts = "\u00a0; ".join(
        _joined(c.person.name, c.person.phone) for c in intervention.contacts
    )
    invoice = intervention.invoice_recipient
    return {
        "Demandeur": intervention.requester.name,
        "Adresse": str(building),
        "Lieu": intervention.location.place,
        "Contact sur place": contacts,
        **dict.fromkeys(MORE_LABELS, contacts),
        "Concierge": _joined(concierge.name, concierge.phone) if concierge else "",
        "Objet": intervention.subject,
        "Description": intervention.description,
        "Priorité": intervention.get_priority_display(),
        "Référence du bon": intervention.work_order_ref,
        "Personne à facturer": invoice.name if invoice else "",
    }


def not_kept(data, intervention) -> list[Written]:
    """Champs écrits qui ne sont pas dans l'intervention ; tous, si le bon n'en a pas."""
    kept = _kept(intervention) if intervention is not None else {}
    found = []
    for label, value in _Sent(data).fields().items():
        current = kept.get(label, "")
        if _key(value) and _key(value) not in _key(current):
            found.append(Written(label, value, current))
    return found
