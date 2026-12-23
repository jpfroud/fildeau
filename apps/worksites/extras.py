"""Travaux supplémentaires d'un chantier (spec 020, US1 et US2 ; D-330, D-331, D-673).

Vie d'un travail supplémentaire :

```
 noter (équipe ou bureau) ──▶ À classer ──classer──▶ À facturer
                                │  ▲                   │  ▲
                                │  └──── classer ──────┘  │
                                └──classer──▶ Non facturable ──classer──┘
 classement : bureau seulement, reclassable tant que le chantier n'est pas facturé
 retirer (doux) : l'auteur tant que « À classer », le bureau tant que rien n'est figé (chantier
                  ni annulé ni facturé) ; ses photos restent photos du chantier (R1)
 chantier facturé (D-673) : ce qui a été classé avant la facture est figé avec elle ; « À
                  facturer » se lit alors « Compris dans la facture … ». Le reste (pas encore
                  classé, noté ou classé après elle : ``after_invoice``) se classe ou se retire
                  encore, en un geste, et peut être dit « Compris dans la facture »
```

Un travail ne se modifie jamais (D-330) : on le retire, puis on le note de nouveau. Chaque
geste verrouille le chantier (``select_for_update``) avant de lire son état (research.md R8) :
un classement ne passe pas pendant la saisie de la référence de facture ; deux classements
simultanés passent l'un après l'autre. Journal au type « worksite » du chantier, champ
``extra:<id>``, lu par l'historique du bureau. Aucune notification (D-330). Le terrain
n'apprend jamais l'état d'un travail : le refus du retrait à son auteur ne le nomme pas.
"""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from apps.core.audit import record

from . import files
from .models import ExtraWork, ExtraWorkState, Step, Worksite

CANCELLED = "Ce chantier est annulé : réactivez-le d'abord."
INVOICED = (
    "Chantier facturé : les travaux classés avant la facture ne changent plus. Effacez d'abord "
    "la référence de facture pour en corriger un, puis remettez-la : sa date est gardée."
)
NO_INVOICE = "Ce chantier n'est pas encore facturé : aucune facture ne comprend ce travail."
# Au terrain, le refus ne dit ni l'état ni la facturation (D-330, FR-006).
NO_LONGER_REMOVABLE = "Ce travail ne peut plus être retiré : demandez au bureau."
GONE = "Ce travail supplémentaire a été retiré."
# « Compris dans la facture » : un geste du bureau et ce qu'il lit, jamais un état en base.
INCLUDED = "included"
LABELS = {**dict(ExtraWorkState.choices), INCLUDED: "Compris dans la facture"}
AFTER_INVOICE = "Noté après la facture"
# Les gestes du bureau, avec un verbe : un bouton ne se lit pas comme un état (R35-3).
GESTURES = {
    ExtraWorkState.BILLABLE.value: "Classer à facturer",
    ExtraWorkState.NOT_BILLABLE.value: "Classer non facturable",
    INCLUDED: LABELS[INCLUDED],
}
EXCERPT = 80


def journal_field(work: ExtraWork) -> str:
    return f"extra:{work.pk}"


def excerpt(text: str) -> str:
    """Début de la description, sur une ligne (journal, libellés des boutons)."""
    flat = " ".join(text.split())
    return flat if len(flat) <= EXCERPT else f"{flat[: EXCERPT - 1].rstrip()}…"


def reading(worksite: Worksite, work: ExtraWork) -> str:
    """Ce que le bureau lit d'un travail : son état, ou ``INCLUDED`` quand la facture du chantier
    le comprend (D-673)."""
    billable = work.state == ExtraWorkState.BILLABLE
    if billable and worksite.is_invoiced and not work.after_invoice:
        return INCLUDED
    return work.state


def label(worksite: Worksite, work: ExtraWork) -> str:
    """« À facturer », « Compris dans la facture RE-2027-0031 »… : l'écran et le journal."""
    state = reading(worksite, work)
    return f"{LABELS[state]} {worksite.invoice_reference}" if state == INCLUDED else LABELS[state]


def note(worksite: Worksite, work: ExtraWork) -> str:
    """« Noté après la facture », tant que la facture ne le comprend pas."""
    if not work.after_invoice:
        return ""
    if worksite.is_invoiced and work.created_at < worksite.invoiced_at:
        return ""  # noté avant elle, décidé après
    return AFTER_INVOICE


def settled(worksite: Worksite, work: ExtraWork) -> bool:
    """Figé avec la facture : elle est venue après sa décision (D-673)."""
    if not worksite.is_invoiced or work.after_invoice:
        return False
    return work.classified_at is not None and work.classified_at <= worksite.invoiced_at


def choices(worksite: Worksite, work: ExtraWork) -> tuple[str, ...]:
    """Gestes de classement montrés au bureau : ceux que ``classify`` accepterait."""
    if worksite.is_cancelled or settled(worksite, work):
        return ()
    now = reading(worksite, work)
    return tuple(
        choice
        for choice in GESTURES
        if choice != now and (choice != INCLUDED or worksite.is_invoiced)
    )


def removable(worksite: Worksite, work: ExtraWork, user) -> bool:
    """« Retirer » montré seulement quand ``remove`` le permettrait (même règle, sans verrou) :
    le bureau tant que rien ne le fige, l'auteur tant que « À classer »."""
    if work.removed_at is not None or worksite.is_cancelled:
        return False
    if user.allows("office"):
        return not settled(worksite, work)
    return work.author_id == user.pk and work.state == ExtraWorkState.TO_CLASSIFY


def to_decide(worksite_ids) -> dict[int, int]:
    """Nombre de travaux « À classer » de ces chantiers, annulés exclus (R35-1, D-805) : ce que le
    bureau doit encore décider ; une seule requête. Jamais montré au terrain (D-330)."""
    return dict(
        ExtraWork.objects.filter(
            worksite_id__in=worksite_ids,
            worksite__cancelled_at__isnull=True,
            removed_at__isnull=True,
            state=ExtraWorkState.TO_CLASSIFY,
        )
        .order_by()
        .values_list("worksite_id")
        .annotate(count=Count("pk"))
    )


def _locked(worksite: Worksite) -> Worksite:
    return Worksite.objects.select_for_update().get(pk=worksite.pk)


def add(worksite: Worksite, *, actor, text: str, step: Step | None = None, reduced=()) -> ExtraWork:
    """Travail noté avec ses photos déjà réduites (``files.reduce_all``) ; « À classer » ;
    « Noté après la facture » si le chantier est facturé à cet instant (D-331)."""
    with transaction.atomic():
        current = files.locked_open(worksite)
        files.check_step(current, step)
        work = ExtraWork.objects.create(
            worksite=current,
            step=step,
            text=text,
            author=actor,
            after_invoice=current.is_invoiced,
        )
        record(
            "worksite.extra_add",
            actor=actor,
            object_type="worksite",
            object_id=current.pk,
            field=journal_field(work),
            new_value=excerpt(text),
        )
        if reduced:
            files.add_photos(current, reduced, actor=actor, extra_work=work)
    return work


@transaction.atomic
def classify(work: ExtraWork, choice: str, *, actor) -> bool:
    """« À facturer », « Non facturable » ou, sur un chantier facturé, « Compris dans la facture »,
    par le bureau (la vue le vérifie) ; refusé sur un chantier annulé, pour un travail retiré ou
    figé avec la facture ; même décision : rien n'est écrit."""
    if choice not in GESTURES:
        raise ValueError(choice)
    current = _locked(work.worksite)
    locked = ExtraWork.objects.select_for_update().get(pk=work.pk)
    if locked.removed_at is not None:
        raise ValidationError(GONE)
    if current.is_cancelled:
        raise ValidationError(CANCELLED)
    if settled(current, locked):
        raise ValidationError(INVOICED)
    if choice == INCLUDED and not current.is_invoiced:
        raise ValidationError(NO_INVOICE)
    if reading(current, locked) == choice:
        return False
    before = label(current, locked)
    locked.state = ExtraWorkState.BILLABLE if choice == INCLUDED else choice
    if current.is_invoiced:
        locked.after_invoice = choice != INCLUDED
    locked.classified_at, locked.classified_by = timezone.now(), actor
    locked.save(update_fields=["state", "after_invoice", "classified_at", "classified_by"])
    record(
        "worksite.extra_classify",
        actor=actor,
        object_type="worksite",
        object_id=current.pk,
        field=journal_field(locked),
        old_value=before,
        new_value=label(current, locked),
    )
    return True


@transaction.atomic
def remove(work: ExtraWork, *, actor) -> bool:
    """Retrait doux (D-330) : son auteur tant qu'il est « À classer » ; le bureau tant que le
    chantier n'est pas annulé et que la facture ne l'a pas figé (D-673). Déjà retiré : rien ne
    change. Ses photos restent photos du chantier ; aucun fichier n'est effacé (revue technique,
    R1)."""
    office = actor.allows("office")
    current = _locked(work.worksite)
    locked = ExtraWork.objects.select_for_update().get(pk=work.pk)
    if not office and locked.author_id != actor.pk:
        raise PermissionDenied
    if locked.removed_at is not None:
        return False
    if current.is_cancelled:
        raise ValidationError(CANCELLED)
    if office and settled(current, locked):
        raise ValidationError(INVOICED)
    if not office and locked.state != ExtraWorkState.TO_CLASSIFY:
        raise ValidationError(NO_LONGER_REMOVABLE)
    locked.removed_at, locked.removed_by = timezone.now(), actor
    locked.save(update_fields=["removed_at", "removed_by"])
    record(
        "worksite.extra_remove",
        actor=actor,
        object_type="worksite",
        object_id=current.pk,
        field=journal_field(locked),
        old_value=excerpt(locked.text),
    )
    return True
