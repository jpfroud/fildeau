"""Ce que chacun recevra sur ses appareils (constat P43-12) : une phrase par personne, écrite
d'après les types que Fildeau lui envoie vraiment. Chaque morceau dit les types qu'il annonce ;
tests/notifications/test_audience.py vérifie que chaque type est annoncé à ceux qui le reçoivent,
et à eux seuls : un type ajouté demande ses mots."""

from apps.accounts.models import Role

from .models import CREW_KINDS, DIRECTION_KINDS, OFFICE_KINDS, Kind
from .services import GROUP_KINDS

Part = tuple[str, frozenset]

# La Direction et le Bureau (``services.office_accounts``).
OFFICE: Part = (
    "le suivi des urgences envoyées, les bons reçus, les entretiens à planifier",
    OFFICE_KINDS,
)
# La Direction seule.
DIRECTION: Part = (
    "les congés demandés ou annulés par l'équipe, les demandes de correction des heures, les "
    "étapes de chantier en retard, le dépôt (prises et stock à racheter), les échéances des "
    "véhicules",
    DIRECTION_KINDS,
)
# Ceux qui interviennent sur le terrain, quel que soit leur rôle.
FIELD: Part = (
    "les urgences, vos interventions (prévues, changées ou annulées), vos étapes de chantier, ce "
    "qui change dans vos heures",
    frozenset(
        {
            Kind.URGENT,
            Kind.URGENT_OFFER,
            Kind.ASSIGNED,
            Kind.REMOVED,
            Kind.MOVED,
            Kind.CANCELLED,
            Kind.REOPENED,
            Kind.HOURS_ANSWER,
            Kind.HOURS_CHANGED,
        }
    )
    | CREW_KINDS,
)
# Chaque employé ; jamais un sous-traitant (``services.notify``).
STAFF: Part = (
    "vos congés et absences, vos rendez-vous",
    frozenset({Kind.LEAVE_DECISION, Kind.MEETING_ADDED, Kind.MEETING_MOVED, Kind.MEETING_REMOVED}),
)
# Un sous-traitant : ses étapes de chantier, et ses groupes (spec 024, FR-015).
SITES: Part = ("les changements de vos étapes de chantier", CREW_KINDS)
GROUPS: Part = ("les messages de vos groupes", GROUP_KINDS)


def parts(user) -> list[Part]:
    """Les morceaux de la phrase de cette personne, dans l'ordre."""
    if user.role == Role.SOUS_TRAITANT:
        return [SITES, GROUPS]
    found = []
    if user.role == Role.DIRECTION:
        found += [OFFICE, DIRECTION]
    elif user.role == Role.BUREAU:
        found.append(OFFICE)
    if user.is_field_worker:
        found.append(FIELD)
    return [*found, STAFF, GROUPS]


def devices_sentence(user) -> str:
    """« Recevez sur cet appareil … », en une phrase."""
    texts = [text for text, _kinds in parts(user)]
    listed = f"{', '.join(texts[:-1])} et {texts[-1]}"
    return f"Recevez sur cet appareil {listed}, même quand Fildeau est fermé."
