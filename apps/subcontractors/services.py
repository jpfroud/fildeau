"""Gestes du bureau sur les comptes des sous-traitants (lot F11, spec 018 ; FR-003, FR-004,
FR-010, FR-012, D-300).

Chaque geste ne vise qu'un compte sous-traitant, se fait dans une transaction sur la ligne
verrouillée du compte et s'inscrit au journal, sans mot de passe ni secret. L'entreprise est
choisie dans le répertoire ou reprise par la clé de son nom (``Company.objects.for_name``).
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.db import transaction
from django.db.models import Count, F
from django.utils import timezone

from apps.accounts import lockout, two_factor
from apps.accounts.models import END_ACCESS, Company, Role, User
from apps.core.audit import record
from apps.notifications.models import Device
from apps.worksites.models import Step

from . import groups

# Fin d'accès saisie : d'aujourd'hui à 366 jours après le jour de la saisie (FR-004).
ACCESS_DAYS = 366
# Champs que la fiche modifie ; l'identifiant et le rôle sont fixés à la création (FR-005).
EDITABLE = ("first_name", "last_name", "phone", "email", "company", "access_ends_on")


def latest_access_end(today: date | None = None) -> date:
    return (today or timezone.localdate()) + timedelta(days=ACCESS_DAYS)


@dataclass(frozen=True)
class CompanyChoice:
    """Entreprise du répertoire, ou nom et métier d'une entreprise à reprendre ou créer."""

    existing: Company | None = None
    name: str = ""
    trade: str = ""

    def resolve(self, actor) -> Company:
        if self.existing is not None:
            return self.existing
        return Company.objects.for_name(self.name, self.trade, actor=actor)


def subcontractors():
    return User.objects.filter(role=Role.SOUS_TRAITANT)


def _locked(person) -> User:
    return subcontractors().select_for_update(of=("self",)).get(pk=person.pk)


@transaction.atomic
def create_subcontractor(
    *, actor, username, first_name, last_name, phone, email, company, access_ends_on, password
) -> User:
    """Compte neuf : rôle « Sous-traitant », mot de passe provisoire à changer (D-301)."""
    firm = company.resolve(actor)
    person = User(
        username=username,
        first_name=first_name,
        last_name=last_name,
        phone=phone,
        email=email,
        role=Role.SOUS_TRAITANT,
        company=firm,
        access_ends_on=access_ends_on,
        must_change_password=True,
        is_field_worker=False,
    )
    person.set_password(password)
    person.save()
    record(
        "subcontractor.create",
        actor=actor,
        object_type="account",
        object_id=person.pk,
        new_value=f"{person.username} ({firm.name}), accès jusqu'au {access_ends_on:%d.%m.%Y}",
    )
    groups.reconcile_companies([firm], actor=actor)  # groupe de l'entreprise (lot L7, US9)
    return person


@transaction.atomic
def update_subcontractor(person, *, actor, company: CompanyChoice, **values) -> list[str]:
    """Noms, coordonnées, entreprise et fin d'accès ; une fin d'accès nouvelle rétablit
    l'accès, sans les sessions d'avant s'il était terminé (D-881). Ligne verrouillée ; la page
    prévient qui remplacerait une valeur changée entre-temps (``core.seen``, D-661). Rend les
    champs changés."""
    current = _locked(person)
    values["company"] = company.resolve(actor)
    before = {name: getattr(current, name) for name in EDITABLE}
    was_open = current.access_open()
    changed = [name for name in EDITABLE if name in values and values[name] != before[name]]
    for name in changed:
        setattr(current, name, values[name])
    if "access_ends_on" in changed and not was_open:
        current.close_sessions(*changed)
    elif changed:
        current.save(update_fields=changed)
    # Même sans changement, la fiche enregistrée remet le groupe de l'entreprise d'aplomb ; un
    # changement d'entreprise touche l'ancienne et la nouvelle (lot L7, FR-032, revue Q3).
    groups.reconcile_companies([before["company"], current.company], actor=actor)
    if not changed:
        return []
    ends = "access_ends_on" in changed
    record(
        "subcontractor.update",
        actor=actor,
        object_type="account",
        object_id=current.pk,
        field=", ".join(changed),
        old_value=before["access_ends_on"].isoformat() if ends else "",
        new_value=current.access_ends_on.isoformat() if ends else "",
    )
    return changed


@transaction.atomic
def end_access(person, *, actor) -> bool:
    """« Mettre fin à l'accès » (FR-012) : fin d'accès à hier, sessions fermées et appareils
    reconnus caducs (``sessions_revoked_at``, D-164), appareils des notifications retirés.
    Un accès déjà terminé ne change pas."""
    current = _locked(person)
    today = timezone.localdate()
    if not current.access_open(today):
        groups.reconcile_companies([current.company], actor=actor)
        return False
    before = current.access_ends_on
    current.access_ends_on = today - timedelta(days=1)
    current.sessions_revoked_at = timezone.now()
    current.save(update_fields=["access_ends_on", "sessions_revoked_at"])
    Device.objects.filter(user=current).delete()
    record(
        END_ACCESS,
        actor=actor,
        object_type="account",
        object_id=current.pk,
        old_value=before.isoformat(),
    )
    groups.reconcile_companies([current.company], actor=actor)  # archivé si c'était le dernier
    return True


def remove_ended_devices(today: date | None = None) -> int:
    """Tâche de nuit (R10, FR-012) : appareils des comptes dont l'accès a pris fin, au jour de
    Genève. Seul un sous-traitant a une fin d'accès (contrainte
    ``accounts_user_subcontractor_fields``) ; « Mettre fin à l'accès » les retire déjà, une fin
    atteinte d'elle-même les laisse jusqu'à la nuit, sans envoi (aucune notification créée)."""
    today = today or timezone.localdate()
    removed, _ = Device.objects.filter(user__access_ends_on__lt=today).delete()
    return removed


@transaction.atomic
def reset_password(person, password: str, *, actor) -> None:
    """Nouveau mot de passe provisoire : à changer, sessions fermées et appareils retirés des
    notifications (D-541 ; journal sans valeur)."""
    _locked(person).set_provisional_password(password)
    record("subcontractor.password_reset", actor=actor, object_type="account", object_id=person.pk)


def blocked_until(person, today: date) -> datetime | None:
    """Fin du blocage après trop de mots de passe faux (D-713) ; ``None`` aussi quand son accès a
    pris fin : bloqué ou non, il n'entre pas."""
    return lockout.of_account(person.username) if person.access_open(today) else None


def unlock(person, *, actor) -> bool:
    """« Débloquer » (D-713), au journal ; faux si sa connexion n'était plus bloquée."""
    return lockout.release(person, actor=actor, action="subcontractor.unlock")


def reset_two_factor(person, *, actor) -> None:
    """Réinitialisation par le service des comptes (T2, D-166) : il réactive l'application
    avant toute autre page ; sessions fermées, journal ``account.2fa_reset``."""
    two_factor.reset(person, actor)


# --- Équipes des étapes (FR-013) -------------------------------------------------------------


def open_steps():
    """Étapes qui donnent un chantier : non retirées, d'un chantier non annulé (terminées
    comprises)."""
    return Step.objects.filter(removed_at__isnull=True, worksite__cancelled_at__isnull=True)


def worksite_counts(people) -> dict[int, int]:
    """Nombre de chantiers de chaque compte, en une lecture (agrégat par compte)."""
    links = Step.team.through.objects.filter(
        user_id__in=[person.pk for person in people], step__in=open_steps()
    )
    totals = links.values("user_id").annotate(total=Count("step__worksite", distinct=True))
    return {row["user_id"]: row["total"] for row in totals}


def short_accesses(people) -> set[int]:
    """Ceux dont une étape finit après leur accès (R40-4, D-684), sur un chantier pas encore
    facturé : ``crew.ends_early`` en base, en une lecture."""
    waiting = open_steps().filter(done_at__isnull=True, worksite__invoice_reference="")
    links = Step.team.through.objects.filter(
        user_id__in=[person.pk for person in people],
        step__in=waiting,
        step__end_date__gt=F("user__access_ends_on"),
    )
    return set(links.values_list("user_id", flat=True))


def steps_of(person):
    return (
        open_steps()
        .filter(team=person)
        .select_related("worksite")
        .order_by("start_date", "end_date", "pk")
    )
