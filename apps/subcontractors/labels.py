"""Textes montrés au bureau pour un sous-traitant (lot F11 ; FR-006, FR-007, FR-008).

Les mêmes sur la liste, la fiche et le bloc « Sous-traitants » de la fiche d'une entreprise :
fin d'accès en mots et en couleur (jamais la couleur seule), double authentification, nombre
de chantiers. Les états « délai dépassé » ou « pas encore demandée » des comptes du bureau
n'ont pas de sens pour lui : il l'active dès sa première connexion (D-301).
"""

from dataclasses import dataclass
from datetime import date

from apps.accounts.models import User, access_end_days

from . import services


def access(person, today: date, end: date) -> tuple[str, str]:
    """(« Actif jusqu'au 31.03.2027 », « ok ») ou (« Accès terminé le 18.12.2026 », « off ») ;
    ``end`` : le jour où il a pris fin, ou le dernier (``access_end_days``)."""
    if person.access_open(today):
        return f"Actif jusqu'au {end:%d.%m.%Y}", "ok"
    return f"Accès terminé le {end:%d.%m.%Y}", "off"


TWO_FACTOR_ON = "Double authentification activée"
TWO_FACTOR_OFF = "Double authentification à activer"


def two_factor(person) -> str:
    """Lu dans la jointure ``two_factor`` de la requête de la page (aucune lecture de plus)."""
    record_ = getattr(person, "two_factor", None)
    if record_ is not None and record_.confirmed_at is not None:
        return TWO_FACTOR_ON
    return TWO_FACTOR_OFF


def worksites(count: int) -> str:
    if count == 0:
        return "Aucun chantier"
    return f"{count} chantier" if count == 1 else f"{count} chantiers"


def company(person) -> str:
    """« Sanitaire Exemple SA · Sanitaire » ; le nom seul sans métier."""
    firm = person.company
    return f"{firm.name} · {firm.trade}" if firm.trade else firm.name


@dataclass(frozen=True)
class Row:
    """Rangée de la liste et du bloc de la fiche d'une entreprise : les textes de ce module
    (jamais la couleur seule)."""

    person: User
    access: str
    tone: str
    company: str
    two_factor: str
    worksites: str
    short: bool  # une étape finit après son accès (R40-4, D-684)


def rows(people, today: date) -> list[Row]:
    """Les rangées de ces comptes, en trois lectures quel que soit leur nombre : chantiers, jour où
    l'accès a pris fin, étapes qui finissent après lui."""
    people = list(people)
    counts = services.worksite_counts(people)
    ends = access_end_days(people)
    short = services.short_accesses(people)
    found = []
    for person in people:
        access_text, tone = access(person, today, ends[person.pk])
        found.append(
            Row(
                person,
                access_text,
                tone,
                company(person),
                # Dans la rangée, seulement quand elle manque (relecture iPad R-121, D-539) ; la
                # fiche l'écrit toujours.
                "" if two_factor(person) == TWO_FACTOR_ON else TWO_FACTOR_OFF,
                worksites(counts.get(person.pk, 0)),
                short=person.pk in short,
            )
        )
    return found
