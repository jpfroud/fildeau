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
  actifs du personnel). Ensuite, un employé ajouté à une étape y entre aussi, prévenu comme
  tout ajout (constat R45-5, V6 du cahier, D-624) ; personne n'en sort avec sa dernière étape,
  et celui que quelqu'un a retiré du groupe n'y revient pas tout seul : le reste des employés
  se gère à la main (FR-027).
- Le lien n'est jamais retiré : un chantier annulé perd ses sous-traitants et retrouve le même
  groupe s'il est rétabli. Un groupe archivé suit toujours les étapes (cloisonnement, TM-074).

Une fin annoncée (``end_announced``) s'écrit dans le groupe au nom du sous-traitant, s'il en
est membre et que le groupe est actif ; les membres sont prévenus comme pour tout message.
"""

import uuid
from itertools import count

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from apps.accounts.models import Role
from apps.chat import services as chat
from apps.chat.models import MAX_NAME, Event, Membership, Message
from apps.worksites.models import Step, Worksite

from .models import WorksiteGroup

NAME_TRIES = 50


def group_name(worksite: Worksite, attempt: int) -> str:
    """« numéro · nom », suffixe « (n) » dès le deuxième essai, 60 caractères au plus."""
    head = f"{worksite.number} · "
    suffix = "" if attempt == 1 else f" ({attempt})"
    room = MAX_NAME - len(head) - len(suffix)
    return f"{head}{worksite.name[:room].rstrip()}{suffix}"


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


def _joining_employees(worksite: Worksite, group) -> list:
    """Employés actifs des équipes d'étapes pas encore membres, que personne n'a retirés du
    groupe (D-624)."""
    members = Membership.objects.filter(group=group).values("user_id")
    removed = Message.objects.filter(
        group=group, event=Event.REMOVED, subject__isnull=False
    ).values("subject_id")
    return list(
        get_user_model()
        .objects.staff()
        .filter(is_active=True, pk__in=_in_steps(worksite))
        .exclude(pk__in=members)
        .exclude(pk__in=removed)
        .order_by("last_name", "first_name", "pk")
    )


def _create(worksite: Worksite, actor, wanted: list):
    members = _employees(worksite) + wanted
    for attempt in count(1):
        try:
            with transaction.atomic():
                return chat.linked_create(
                    actor=actor, name=group_name(worksite, attempt), members=members
                )
        except IntegrityError as error:
            if "chat_group_active_name_unique" not in str(error) or attempt >= NAME_TRIES:
                raise
    raise AssertionError("inaccessible")  # pragma: no cover


def reconcile(worksite: Worksite, *, actor) -> None:
    """Le groupe du chantier et ses sous-traitants, d'après l'état écrit des étapes."""
    worksite = Worksite.objects.select_for_update().get(pk=worksite.pk)
    wanted = wanted_subcontractors(worksite)
    link = WorksiteGroup.objects.select_related("group").filter(worksite=worksite).first()
    if link is None:
        if wanted:
            group = _create(worksite, actor, wanted)
            WorksiteGroup.objects.create(worksite=worksite, group=group)
        return
    group = link.group
    present = set(
        Membership.objects.filter(group=group, user__role=Role.SOUS_TRAITANT).values_list(
            "user_id", flat=True
        )
    )
    wanted_ids = {person.pk for person in wanted}
    missing = [person for person in wanted if person.pk not in present]
    if missing:
        chat.linked_add(group, actor=actor, users=missing)
    gone = present - wanted_ids
    if gone:
        for person in get_user_model().objects.filter(pk__in=gone).order_by("pk"):
            chat.linked_remove(group, actor=actor, user=person)
    if worksite.cancelled_at is None and group.is_active:
        joining = _joining_employees(worksite, group)
        if joining:
            chat.linked_add(group, actor=actor, users=joining)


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
