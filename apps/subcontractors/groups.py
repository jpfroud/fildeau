"""Groupe de discussion d'un chantier, suivi par ses sous-traitants (spec 018, R6, D-308).

Le récepteur de ``worksites.signals.team_changed`` recalcule tout à chaque geste : la
réconciliation est idempotente, juste après une course et ne dépend pas de l'ordre des gestes.
Elle tourne dans la transaction du geste, sous le verrou de la ligne du chantier (déjà pris
par le service ; repris ici, sans effet dans la même transaction, pour un appel hors d'un
service) : une erreur annule le geste.

- Sous-traitants voulus : comptes actifs (``is_active``) dans l'équipe d'une étape non retirée
  d'un chantier non annulé ; la fin d'accès ne change rien (il ne se connecte plus).
- Au premier, le groupe est créé (nom « numéro · nom du chantier » coupé pour tenir dans les
  60 caractères avec son suffixe « (2) »… si le nom est pris, chaque essai dans un point de
  sauvegarde), avec le responsable, l'équipe par défaut et les équipes des étapes (comptes
  actifs du personnel) ; ensuite les sous-traitants suivent les étapes, et un employé qui
  arrive au chantier est ajouté (cahier de recette V6, D-624) ; aucun employé n'est retiré tout
  seul, ni rajouté après un retrait : ils se gèrent à la main (FR-027).
- Le lien n'est jamais retiré : un chantier annulé perd ses sous-traitants et retrouve le même
  groupe s'il est rétabli. Un groupe archivé suit toujours les étapes (cloisonnement, TM-074).

Une fin annoncée (``end_announced``) s'écrit dans le groupe au nom du sous-traitant, s'il en
est membre et que le groupe est actif ; les membres sont prévenus comme pour tout message.

Groupe de l'entreprise (lot L7, US9 ; FR-031 à FR-033, D-512 à D-514, D-519) : à chaque geste
sur un compte sous-traitant (création, modification, même sans changement, fin d'accès), sous
les verrous des entreprises touchées, pris ensemble dans l'ordre des identifiants après celui
du compte et avant tout groupe. Créé quand un compte actif a un accès qui court (nom de
l'entreprise, la personne qui agit, la Direction, le Bureau et les comptes actifs) ; ensuite
seuls les comptes de l'entreprise changent. Archivé quand plus aucun accès ne court, réactivé
quand un accès reprend, et seulement alors : ``CompanyGroup.access_open`` garde l'état qui a
décidé, un geste de la Direction à la main reste. La nuit (``nightly``) fait de même sans
personne, et crée le groupe des entreprises enregistrées avant le lot ; une entreprise en
échec n'arrête pas les autres.
"""

import logging
import uuid
from dataclasses import dataclass
from functools import partial
from itertools import count

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import Company, Role
from apps.chat import services as chat
from apps.chat.models import MAX_NAME, Event, Kind, Membership
from apps.worksites.models import Step, Worksite

from .models import CompanyGroup, WorksiteGroup

NAME_TRIES = 50
logger = logging.getLogger(__name__)


def numbered(head: str, name: str, attempt: int) -> str:
    """« tête nom », suffixe « (n) » dès le deuxième essai, 60 caractères au plus."""
    suffix = "" if attempt == 1 else f" ({attempt})"
    room = MAX_NAME - len(head) - len(suffix)
    return f"{head}{name[:room].rstrip()}{suffix}"


def group_name(worksite: Worksite, attempt: int) -> str:
    """« numéro · nom » du chantier."""
    return numbered(f"{worksite.number} · ", worksite.name, attempt)


def company_group_name(company: Company, attempt: int) -> str:
    """Nom de l'entreprise (120 caractères au plus) coupé pour tenir dans un nom de groupe."""
    return numbered("", company.name, attempt)


def _in_steps(worksite: Worksite):
    return Step.team.through.objects.filter(
        step__worksite=worksite, step__removed_at__isnull=True
    ).values("user_id")


def wanted_subcontractors(worksite: Worksite) -> list:
    if worksite.cancelled_at is not None:
        return []
    return list(
        get_user_model()
        .objects.filter(role=Role.SOUS_TRAITANT, is_active=True, pk__in=_in_steps(worksite))
        .order_by("last_name", "first_name", "pk")
    )


def _employees(worksite: Worksite) -> list:
    """Responsable, équipe par défaut et équipes des étapes : comptes actifs du personnel."""
    users = get_user_model().objects.staff().filter(is_active=True)
    chosen = users.filter(pk__in=_in_steps(worksite)) | users.filter(pk__in=worksite.team.all())
    if worksite.manager_id:
        chosen = chosen | users.filter(pk=worksite.manager_id)
    return list(chosen.distinct().order_by("last_name", "first_name", "pk"))


def _name_taken(error: IntegrityError) -> bool:
    return "chat_group_active_name_unique" in str(error)


def _create(name_for, *, actor, members, on_behalf=None):
    """Groupe lié créé sous le premier nom libre : chaque essai dans un point de sauvegarde."""
    for attempt in count(1):
        try:
            with transaction.atomic():
                return chat.linked_create(
                    actor=actor, name=name_for(attempt), members=members, on_behalf=on_behalf
                )
        except IntegrityError as error:
            if not _name_taken(error) or attempt >= NAME_TRIES:
                raise
    raise AssertionError("inaccessible")  # pragma: no cover


def _sync_subcontractors(group, wanted: list, *, actor) -> None:
    """Sous-traitants du groupe ramenés à ceux voulus, avec les lignes d'information."""
    present = set(
        Membership.objects.filter(group=group, user__role=Role.SOUS_TRAITANT).values_list(
            "user_id", flat=True
        )
    )
    missing = [person for person in wanted if person.pk not in present]
    if missing:
        chat.linked_add(group, actor=actor, users=missing)
    gone = present - {person.pk for person in wanted}
    for person in get_user_model().objects.filter(pk__in=gone).order_by("pk"):
        chat.linked_remove(group, actor=actor, user=person)


def _add_employees(group, worksite: Worksite, *, actor) -> None:
    """Employés arrivés au chantier depuis la création du groupe (cahier de recette V6), avec la
    ligne d'information et la notification ; pas un employé retiré du groupe ou qui l'a quitté."""
    present = set(Membership.objects.filter(group=group).values_list("user_id", flat=True))
    removed = set(
        group.messages.filter(kind=Kind.EVENT, event=Event.REMOVED).values_list(
            "subject_id", flat=True
        )
    )
    missing = [person for person in _employees(worksite) if person.pk not in present | removed]
    if missing:
        chat.linked_add(group, actor=actor, users=missing)


def reconcile(worksite: Worksite, *, actor) -> None:
    """Le groupe du chantier et ses sous-traitants, d'après l'état écrit des étapes."""
    worksite = Worksite.objects.select_for_update().get(pk=worksite.pk)
    wanted = wanted_subcontractors(worksite)
    link = WorksiteGroup.objects.select_related("group").filter(worksite=worksite).first()
    if link is None:
        if wanted:
            group = _create(
                partial(group_name, worksite),
                actor=actor,
                members=_employees(worksite) + wanted,
            )
            WorksiteGroup.objects.create(worksite=worksite, group=group)
        return
    _sync_subcontractors(link.group, wanted, actor=actor)
    if worksite.cancelled_at is None:
        _add_employees(link.group, worksite, actor=actor)


def on_team_changed(sender, *, worksite, actor, **kwargs) -> None:
    reconcile(worksite, actor=actor)


def announced_text(step: Step) -> str:
    text = f"Fin annoncée pour l'étape « {step.label} » : le {step.announced_end:%d.%m.%Y}."
    return f"{text}\n{step.announced_note}" if step.announced_note else text


def on_end_announced(sender, *, step, actor, **kwargs) -> None:
    """Ligne de la fin annoncée dans le groupe du chantier (FR-025), au nom du sous-traitant."""
    link = WorksiteGroup.objects.select_related("group").filter(worksite=step.worksite_id).first()
    if link is None or not link.group.is_active:
        return
    if not Membership.objects.filter(group=link.group, user=actor).exists():
        return
    chat.post(link.group, author=actor, text=announced_text(step), token=uuid.uuid4())


# Groupe de l'entreprise (lot L7, US9) ---------------------------------------------------------


def member_reason(group) -> str:
    """Page des membres (R-67) : pourquoi le sous-traitant entre et sort tout seul. Dans le groupe
    d'un chantier, il suit les étapes (la fin d'accès n'y change rien) ; dans celui de son
    entreprise, son compte. Point d'extension de ``apps/chat/links.py``."""
    if WorksiteGroup.objects.filter(group=group).exists():
        return "selon ses étapes"
    if CompanyGroup.objects.filter(group=group).exists():
        return "avec son compte"
    return ""


def company_accounts(company: Company) -> list:
    """Comptes actifs de l'entreprise : les membres que Fildeau tient dans son groupe."""
    return list(
        get_user_model()
        .objects.filter(role=Role.SOUS_TRAITANT, is_active=True, company=company)
        .order_by("last_name", "first_name", "pk")
    )


def _office() -> list:
    """Comptes actifs de la Direction et du Bureau : membres à la création du groupe ; les
    employés s'y gèrent ensuite à la main (FR-032)."""
    return list(
        get_user_model()
        .objects.filter(is_active=True, role__in=[Role.DIRECTION, Role.BUREAU])
        .order_by("last_name", "first_name", "pk")
    )


def _access_open(people, today) -> bool:
    return any(person.access_open(today) for person in people)


def _create_company_group(company: Company, people, *, actor, on_behalf=None):
    group = _create(
        partial(company_group_name, company),
        actor=actor,
        members=_office() + people,
        on_behalf=on_behalf,
    )
    CompanyGroup.objects.create(company=company, group=group, access_open=True)


def _reactivate(group, *, actor) -> bool:
    """Réactivé sous son nom, ou sous le premier nom libre si un groupe actif l'a repris.
    Déjà actif (rouvert à la main) : rien (False)."""
    base = group.name
    for attempt in count(1):
        try:
            with transaction.atomic():
                return chat.linked_reactivate(
                    group, actor=actor, name=None if attempt == 1 else numbered("", base, attempt)
                )
        except IntegrityError as error:
            if not _name_taken(error) or attempt >= NAME_TRIES:
                raise
    raise AssertionError("inaccessible")  # pragma: no cover


def _follow_access(link: CompanyGroup, is_open: bool, *, actor) -> str:
    """Archivé quand plus aucun accès ne court, réactivé quand un accès reprend, et seulement
    quand l'accès de l'entreprise change (FR-033) : rend « archived », « reactivated » ou « »
    (rien quand le groupe était déjà dans cet état, archivé ou rouvert à la main : revue GStack)."""
    if link.access_open == is_open:
        return ""
    if is_open:
        outcome = "reactivated" if _reactivate(link.group, actor=actor) else ""
    else:
        outcome = "archived" if chat.linked_archive(link.group, actor=actor) else ""
    link.access_open = is_open
    link.save(update_fields=["access_open"])
    return outcome


def reconcile_companies(companies, *, actor, today=None) -> None:
    """Groupes des entreprises touchées par un geste sur un compte (FR-031 à FR-033), dans la
    transaction du geste : les entreprises verrouillées ensemble, en une lecture, dans l'ordre
    des identifiants (deux changements d'entreprise croisés ne se bloquent pas, revue R5)."""
    pks = sorted({company.pk for company in companies if company is not None})
    if not pks:
        return
    today = today or timezone.localdate()
    for company in list(Company.objects.select_for_update().filter(pk__in=pks).order_by("pk")):
        people = company_accounts(company)
        is_open = _access_open(people, today)
        link = CompanyGroup.objects.select_related("group").filter(company=company).first()
        if link is None:
            if is_open:
                _create_company_group(company, people, actor=actor)
            continue
        _sync_subcontractors(link.group, people, actor=actor)
        _follow_access(link, is_open, actor=actor)


@dataclass
class Night:
    """Compte rendu du passage de la nuit, en nombres seulement."""

    created: int = 0
    archived: int = 0
    reactivated: int = 0
    failed: int = 0

    def line(self) -> str:
        if not (self.created or self.archived or self.reactivated or self.failed):
            return ""
        return (
            f"Groupes des entreprises : {self.created} créé(s), {self.archived} archivé(s), "
            f"{self.reactivated} réactivé(s), {self.failed} en erreur."
        )


def _night(pk: int, today) -> str:
    company = Company.objects.select_for_update().get(pk=pk)
    people = company_accounts(company)
    is_open = _access_open(people, today)
    link = CompanyGroup.objects.select_related("group").filter(company=company).first()
    if link is None:
        if not is_open:
            return ""
        # Entreprise d'avant le lot : sans personne, au nom de qui l'a enregistrée (D-514).
        _create_company_group(company, people, actor=None, on_behalf=company.created_by)
        return "created"
    return _follow_access(link, is_open, actor=None)


def nightly(today=None) -> Night:
    """Passage de la nuit (D-519) : chaque entreprise qui a un compte ou un groupe, dans sa
    transaction ; une entreprise en échec est notée (type d'erreur seul) et n'arrête pas les
    autres."""
    today = today or timezone.localdate()
    night = Night()
    linked = CompanyGroup.objects.values("company_id")
    candidates = (
        Company.objects.filter(Q(subcontractors__isnull=False) | Q(pk__in=linked))
        .distinct()
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    for pk in list(candidates):
        try:
            with transaction.atomic():
                outcome = _night(pk, today)
        except Exception as error:
            logger.error(
                "Groupe de l'entreprise %s : passage de la nuit en échec (%s).",
                pk,
                type(error).__name__,
            )
            night.failed += 1
            continue
        if outcome:
            setattr(night, outcome, getattr(night, outcome) + 1)
    return night
