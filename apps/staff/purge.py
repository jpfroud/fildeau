"""Conservation des absences, des congés et des documents (D-075, D-186, D-423, FR-019, FR-020,
FR-032, research.md R6).

Appelée chaque nuit par la commande ``purge_expired`` (``StaffConfig.purge_expired``). Sans
durée choisie par la Direction, rien n'est effacé, sauf les photos des comptes désactivés
(FR-006). Avec N ans : limite = aujourd'hui moins N ans ; effacés : les demandes de congé et
les absences du planning (retirées ou non) dont le dernier jour est avant la limite, les
droits annuels des années terminées avant elle, et les documents d'un compte désactivé avant
elle (ajoutés avant elle aussi). Le journal reçoit les nombres seulement. Il garde ses propres
lignes (risque résiduel écrit dans D-186 et le modèle de menaces).

La page « Conservation » annonce ce que la prochaine nuit effacera (``coming``, les mêmes règles)
et ce que la dernière a effacé (``last_erasure``) ; une durée qui efface quelque chose se confirme
avant d'être enregistrée (D-711).
"""

from dataclasses import astuple, dataclass
from datetime import date, time, timedelta

from django.db import transaction
from django.utils import timezone

from apps.core.audit import record
from apps.core.models import AuditEntry
from apps.interventions import absences

from . import departures, documents, holidays, photos
from .employees import check_direction
from .models import RETENTION_YEARS, LeaveEntitlement, LeaveRequest, StaffSettings

# Passage de la tâche de nuit, heure suisse (deploy/systemd/fildeau-backup.timer).
NIGHT = time(1, 30)
# Mots du journal (« limite=… demandes=1 absences=1 droits=0 documents=0 photos=0 »).
JOURNAL_WORDS = {
    "demandes": "leaves",
    "absences": "absences",
    "droits": "rights",
    "documents": "documents",
    "photos": "photos",
}


def _counted(number: int, one: str, many: str) -> str:
    """« 1 congé », « 3 congés », « 0 document » : le nombre ne quitte jamais son mot."""
    return f"{number}\u00a0{many if number > 1 else one}"


@dataclass(frozen=True)
class Erased:
    """Ce qu'une nuit efface, en nombres seulement : jamais un nom, ni à l'écran ni au journal."""

    leaves: int = 0
    absences: int = 0
    rights: int = 0
    documents: int = 0
    photos: int = 0

    def __bool__(self) -> bool:
        return any(astuple(self))

    @property
    def by_age(self) -> bool:
        """Quelque chose dépasse la durée choisie. La photo d'un compte désactivé part la nuit
        suivante, avec ou sans durée (FR-006)."""
        return bool(self.leaves or self.absences or self.rights or self.documents)

    @property
    def code(self) -> str:
        """Les nombres montrés par la question, renvoyés avec la réponse."""
        return "-".join(str(number) for number in astuple(self)[:-1])

    @property
    def text(self) -> str:
        """« 1 congé, 1 absence, 0 document » ; droits annuels et photos quand il y en a."""
        parts = [
            _counted(self.leaves, "congé", "congés"),
            _counted(self.absences, "absence", "absences"),
        ]
        if self.rights:
            parts.append(_counted(self.rights, "droit annuel", "droits annuels"))
        parts.append(_counted(self.documents, "document", "documents"))
        if self.photos:
            one, many = "photo de compte désactivé", "photos de comptes désactivés"
            parts.append(_counted(self.photos, one, many))
        return ", ".join(parts)


@transaction.atomic
def save_retention(years: int | None, *, actor) -> bool:
    """Durée de conservation choisie par la Direction (FR-019) ; vide : rien n'est effacé. La vue
    a déjà posé la question d'une durée qui efface (``coming``)."""
    check_direction(actor)
    if years is not None and years not in RETENTION_YEARS:
        raise ValueError(years)
    row, _ = StaffSettings.objects.select_for_update().get_or_create(pk=1)
    if row.retention_years == years:
        return False
    old, row.retention_years = row.retention_years, years
    row.save(update_fields=["retention_years"])
    record(
        "staff.retention",
        actor=actor,
        object_type="staff_settings",
        object_id=1,
        field="retention_years",
        old_value=old or "",
        new_value=years or "",
    )
    return True


def limit_for(today: date, years: int) -> date:
    """Aujourd'hui moins ``years`` ans (un 29 février devient le 28)."""
    try:
        return today.replace(year=today.year - years)
    except ValueError:
        return today.replace(year=today.year - years, day=28)


def next_night() -> date:
    """Jour du prochain passage : aujourd'hui avant 1 h 30, sinon demain."""
    now = timezone.localtime()
    return now.date() if now.time() < NIGHT else now.date() + timedelta(days=1)


# Les règles de la nuit, lues aussi par l'annonce ; celles des absences et des documents sont à côté
# de leur modèle (``absences.ended_before``, ``documents.departed_before``).
def _leaves_before(limit: date):
    return LeaveRequest.objects.filter(end_date__lt=limit)


def _rights_before(limit: date):
    return LeaveEntitlement.objects.filter(year__lt=limit.year)


def coming(years: int | None) -> Erased:
    """Ce que la prochaine nuit effacera avec cette durée : les lectures de ``purge``, comptées."""
    removed_photos = photos.of_inactive(next_night()).count()
    if not years:
        return Erased(photos=removed_photos)
    limit = limit_for(next_night(), years)
    return Erased(
        leaves=_leaves_before(limit).count(),
        absences=absences.ended_before(limit).count(),
        rights=_rights_before(limit).count(),
        documents=documents.departed_before(limit).count(),
        photos=removed_photos,
    )


def last_erasure() -> tuple[date, Erased] | None:
    """Jour et nombres de la dernière nuit qui a effacé quelque chose, lus au journal ; une ligne
    d'une version plus ancienne n'a pas tous les mots."""
    entry = AuditEntry.objects.filter(action="staff.purge").order_by("-at", "-id").first()
    if entry is None:
        return None
    numbers = {}
    for part in entry.new_value.split():
        word, _, number = part.partition("=")
        if word in JOURNAL_WORDS and number.isdecimal():
            numbers[JOURNAL_WORDS[word]] = int(number)
    return timezone.localdate(entry.at), Erased(**numbers)


@transaction.atomic
def purge(today: date | None = None) -> str:
    """Efface ce qui a dépassé la durée de conservation ; rend la ligne du compte rendu."""
    today = today or timezone.localdate()
    # Employés dont le dernier jour est passé : leur accès est fermé depuis 0 h, leur compte l'est
    # maintenant (D-868).
    departures.close_ended(today)
    # Date de départ de chaque compte, tenue même sans durée choisie : le jour où la Direction
    # en choisit une, elle se compte depuis le vrai départ (D-423).
    documents.mark_departures(today)
    removed_photos = photos.purge_inactive()
    years = holidays.current_settings().retention_years
    if not years:
        if removed_photos:
            record("staff.purge", new_value=f"photos={removed_photos}")
        return (
            f"Employés : {removed_photos} photo(s) de compte désactivé effacée(s) ; aucune "
            "durée de conservation choisie, aucune absence, demande ni document effacé."
        )
    limit = limit_for(today, years)
    erased = Erased(
        leaves=_leaves_before(limit).delete()[0],
        absences=absences.purge_ended_before(limit),
        rights=_rights_before(limit).delete()[0],
        documents=documents.purge_departed(limit),
        photos=removed_photos,
    )
    if erased:
        numbers = " ".join(
            f"{word}={getattr(erased, name)}" for word, name in JOURNAL_WORDS.items()
        )
        record("staff.purge", new_value=f"limite={limit:%Y-%m-%d} {numbers}")
    return (
        f"Employés : {erased.leaves} demande(s) de congé, {erased.absences} absence(s), "
        f"{erased.rights} droit(s) annuel(s), {erased.documents} document(s) et "
        f"{erased.photos} photo(s) effacé(s) (conservation : {years} ans)."
    )
