"""Conservation des absences, des congés et des documents (D-075, D-186, D-423, FR-019, FR-020,
FR-032, research.md R6).

Appelée chaque nuit par la commande ``purge_expired`` (``StaffConfig.purge_expired``). Sans
durée choisie par la Direction, rien n'est effacé, sauf les photos des comptes désactivés
(FR-006). Avec N ans : limite = aujourd'hui moins N ans ; effacés : les demandes de congé et
les absences du planning (retirées ou non) dont le dernier jour est avant la limite, les
droits annuels des années terminées avant elle, et les documents d'un compte désactivé avant
elle (ajoutés avant elle aussi). Le journal reçoit les nombres seulement. Il garde ses propres
lignes (risque résiduel écrit dans D-186 et le modèle de menaces).
"""

from datetime import date

from django.db import transaction
from django.utils import timezone

from apps.core.audit import record
from apps.interventions import absences

from . import documents, holidays, photos
from .employees import check_direction
from .models import RETENTION_YEARS, LeaveEntitlement, LeaveRequest, StaffSettings


@transaction.atomic
def save_retention(years: int | None, *, actor) -> bool:
    """Durée de conservation choisie par la Direction (FR-019) ; vide : rien n'est effacé."""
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


@transaction.atomic
def purge(today: date | None = None) -> str:
    """Efface ce qui a dépassé la durée de conservation ; rend la ligne du compte rendu."""
    today = today or timezone.localdate()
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
    leaves = LeaveRequest.objects.filter(end_date__lt=limit).delete()[0]
    removed_absences = absences.purge_ended_before(limit)
    rights = LeaveEntitlement.objects.filter(year__lt=limit.year).delete()[0]
    removed_documents = documents.purge_departed(limit)
    if leaves or removed_absences or rights or removed_documents or removed_photos:
        record(
            "staff.purge",
            new_value=(
                f"limite={limit:%Y-%m-%d} demandes={leaves} absences={removed_absences} "
                f"droits={rights} documents={removed_documents} photos={removed_photos}"
            ),
        )
    return (
        f"Employés : {leaves} demande(s) de congé, {removed_absences} absence(s), {rights} "
        f"droit(s) annuel(s), {removed_documents} document(s) et {removed_photos} photo(s) "
        f"effacé(s) (conservation : {years} ans)."
    )
