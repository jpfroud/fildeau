"""Règles d'écriture des chantiers : numéro, fiche, étapes, fin, réouverture, annulation, facture.

Chaque geste verrouille le chantier (``select_for_update``) avant de lire son état : deux gestes
simultanés ne se croisent pas (un chantier facturé pendant qu'on termine une étape, deux fins
de la même étape). Chaque changement passe au journal (FR-008) : ``object_type`` « worksite »
pour la fiche, « worksite_step » pour une étape. À appeler dans une requête (transaction).
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.audit import record
from apps.core.models import AuditEntry
from apps.interventions.appointments import AppointmentSlot

from . import late, notify, signals, states
from .models import ExtraWork, Step, Worksite, WorksiteCounter

INVOICED = (
    "Ce chantier est facturé : ses étapes ne changent plus. Effacez d'abord la référence de "
    "facture si une étape doit changer."
)
# Au terrain, le même refus sans parler de facture (D-221) : « Terminé » seulement.
FROZEN_FOR_FIELD = "Ce chantier est terminé : ses étapes ne changent plus."
INVOICED_CODE = "invoiced"
# De la fiche, ce sur quoi la facture a été faite (R38-2, D-674).
SHEET_FROZEN = "Chantier facturé : effacez d'abord la référence de facture."
FROZEN_FIELDS = ("quote_reference", "quote_amount", "hours_budget")
CANCELLED = "Ce chantier est annulé : réactivez-le d'abord."
STEP_DONE = "Une étape terminée ne se retire pas : rouvrez-la d'abord."
STEP_USED = (
    "Cette étape a des photos, des observations ou des travaux supplémentaires : "
    "elle ne se retire pas."
)
NOT_FINISHED = (
    "Le chantier n'est pas terminé : la référence de facture attend la fin de ses étapes."
)
NO_CANCEL_INVOICED = "Un chantier facturé ne s'annule pas."
COVER_GONE = "Cette photo n'est plus sur le chantier : choisissez-en une autre."
STEP_GONE = "Cette étape a été retirée."
NOT_DONE = "Cette étape n'est pas terminée."
# Fin annoncée par un sous-traitant (lot F11, FR-025, D-309).
ANNOUNCE_DAYS = 366
ANNOUNCE_PAST = "La fin annoncée ne peut pas être passée : choisissez aujourd'hui ou plus tard."
ANNOUNCE_EARLY = "L'étape commence le {:%d.%m.%Y} : choisissez ce jour ou un jour plus tard."
ANNOUNCE_FAR = "La fin annoncée tient dans l'année : 366 jours au plus à partir d'aujourd'hui."
ANNOUNCE_DONE = "Cette étape est terminée : sa fin ne s'annonce plus."

# Éléments de la fiche suivis au journal, avec leur nom lisible (historique du bureau).
WORKSITE_FIELDS = {
    "name": "Nom",
    "requester": "Client",
    "building": "Lieu",
    "contact_name": "Contact sur place",
    "contact_phone": "Téléphone du contact",
    "quote_reference": "Référence du devis",
    "quote_amount": "Montant du devis",
    "hours_budget": "Budget d'heures",
    "manager": "Responsable",
    "cover": "Photo du chantier",
}
STEP_FIELDS = {"label": "Libellé", "start_date": "Début", "end_date": "Fin"}
TEAM = "team"
WITHOUT_PHOTO = "sans_photo"
TEAM_LABEL = "Équipe"
# Moment de l'étape (spec 024, FR-007) : une entrée au journal pour les trois champs ensemble,
# ancien et nouveau moment en toutes lettres.
MOMENT_FIELDS = ("slot", "start_time", "end_time")
MOMENT = "moment"
MOMENT_LABEL = "Moment"
ALL_DAY_WORDS = "toute la journée"


def _moment_text(moment) -> str:
    """« toute la journée », « le matin », « l'après-midi », « de 10:00 à 15:30 »."""
    return moment.in_a_sentence or ALL_DAY_WORDS


def allocate_number(day: date | None = None) -> str:
    """Numéro « CH-AAAA-NNN » (D-222) : année du jour à Zurich, suite propre à chaque année,
    trois chiffres au moins (au-delà de 999, quatre ou plus)."""
    day = day or timezone.localdate()
    with transaction.atomic():
        # Ligne de l'année verrouillée : deux créations simultanées ont deux numéros distincts.
        counter, _ = WorksiteCounter.objects.select_for_update().get_or_create(year=day.year)
        counter.last_number += 1
        counter.save(update_fields=["last_number"])
    return f"CH-{day.year}-{counter.last_number:03d}"


def _locked(worksite: Worksite) -> Worksite:
    return Worksite.objects.select_for_update().get(pk=worksite.pk)


def _names(users) -> str:
    return ", ".join(sorted(user.display_name for user in users))


def shown(value) -> str:
    """Valeur lisible au journal : date suisse, nom d'une personne, sinon le texte."""
    if value is None:
        return ""
    if isinstance(value, date):
        return f"{value:%d.%m.%Y}"
    return getattr(value, "display_name", None) or str(value)


def _journal(obj, before: dict, *, actor, labels: dict, action: str, object_type: str):
    """Une entrée par élément changé, avec ses valeurs avant et après (bureau seulement)."""
    changed = []
    for name, old in before.items():
        new = getattr(obj, name)
        if old == new:
            continue
        record(
            action,
            actor=actor,
            object_type=object_type,
            object_id=obj.pk,
            field=name,
            old_value=shown(old),
            new_value=shown(new),
        )
        changed.append(labels[name])
    return changed


def _set_team(obj, team, *, actor, action: str, object_type: str) -> bool:
    """Équipe remplacée et notée au journal si elle change (noms, jamais d'autre donnée)."""
    before = set(obj.team.all())
    after = set(team)
    if before == after:
        return False
    obj.team.set(after)
    record(
        action,
        actor=actor,
        object_type=object_type,
        object_id=obj.pk,
        field=TEAM,
        old_value=_names(before),
        new_value=_names(after),
    )
    return True


# Fiche du chantier -------------------------------------------------------------------------


def create_worksite(*, actor, name, requester, building, team=(), **details) -> Worksite:
    """Chantier « En préparation », numéroté à l'envoi (FR-002) ; ``details`` : référence et
    montant du devis, budget d'heures (lot F7), responsable."""
    worksite = Worksite.objects.create(
        number=allocate_number(),
        name=name,
        requester=requester,
        building=building,
        created_by=actor,
        **details,
    )
    worksite.team.set(team)
    record(
        "worksite.create",
        actor=actor,
        object_type="worksite",
        object_id=worksite.pk,
        new_value=f"{worksite.number} {worksite.name}",
    )
    return worksite


def update_worksite(worksite: Worksite, *, actor, team=None, **values) -> list[str]:
    """Fiche modifiée ; une entrée au journal par élément changé. Rend les éléments changés.

    Refusé sur un chantier annulé (D-224) ; sur un chantier facturé, le devis et le budget
    d'heures ne changent plus (D-674), le reste de la fiche oui."""
    current = _locked(worksite)
    if current.is_cancelled:
        raise ValidationError(CANCELLED)
    unknown = set(values) - set(WORKSITE_FIELDS)
    if unknown:
        raise ValueError(sorted(unknown))
    if current.is_invoiced:
        frozen = [name for name in FROZEN_FIELDS if name in values]
        if changed := [name for name in frozen if values[name] != getattr(current, name)]:
            raise ValidationError(dict.fromkeys(changed, SHEET_FROZEN))
    cover = values.get("cover")
    # Relue sous le verrou, que le retrait d'une photo prend aussi : retirée pendant que la fiche
    # était ouverte, elle n'est pas choisie.
    if cover is not None and not current.photos.filter(pk=cover.pk, removed_at=None).exists():
        raise ValidationError(COVER_GONE)
    before = {name: getattr(current, name) for name in values}
    for name, value in values.items():
        setattr(current, name, value)
    current.full_clean(exclude=["number", "team"])
    current.save()
    changed = _journal(
        current,
        before,
        actor=actor,
        labels=WORKSITE_FIELDS,
        action="worksite.update",
        object_type="worksite",
    )
    if team is not None and _set_team(
        current, team, actor=actor, action="worksite.update", object_type="worksite"
    ):
        changed.append(TEAM_LABEL)
    worksite.refresh_from_db()
    return changed


def set_cover(worksite: Worksite, photo, *, actor) -> bool:
    """Photo du chantier choisie parmi ses photos non retirées (ou aucune)."""
    if photo is not None and (photo.worksite_id != worksite.pk or photo.is_removed):
        raise ValidationError("Choisissez une photo de ce chantier.")
    if worksite.cover_id == (photo.pk if photo else None):
        return False
    update_worksite(worksite, actor=actor, cover=photo)
    return True


def cancel(worksite: Worksite, *, actor) -> bool:
    """Annulation (FR-062) : refusée si le chantier est facturé ; rien n'est effacé."""
    current = _locked(worksite)
    if current.is_cancelled:
        return False
    if current.is_invoiced:
        raise ValidationError(NO_CANCEL_INVOICED)
    current.cancelled_at, current.cancelled_by = timezone.now(), actor
    current.save(update_fields=["cancelled_at", "cancelled_by", "updated_at"])
    record("worksite.cancel", actor=actor, object_type="worksite", object_id=current.pk)
    _team_changed(current, actor)
    with notify.record(actor):
        notify.worksite_cancelled(current)
    return True


def restore(worksite: Worksite, *, actor) -> bool:
    """Réactivation d'un chantier annulé, tel qu'il était (FR-062)."""
    current = _locked(worksite)
    if not current.is_cancelled:
        return False
    current.cancelled_at = current.cancelled_by = None
    current.save(update_fields=["cancelled_at", "cancelled_by", "updated_at"])
    record("worksite.restore", actor=actor, object_type="worksite", object_id=current.pk)
    _team_changed(current, actor)
    with notify.record(actor):
        notify.worksite_restored(current)
    return True


def set_invoice(worksite: Worksite, reference: str, *, actor, today: date | None = None) -> bool:
    """Référence de facture saisie, corrigée ou effacée sur un chantier terminé (FR-061). Corrigée,
    c'est la même facture : sa date et ce qu'elle comprend ne changent pas. Effacée, puis la même
    remise : elle retrouve sa date (D-673)."""
    reference = " ".join(str(reference or "").split())
    current = _locked(worksite)
    if current.is_cancelled:
        raise ValidationError(CANCELLED)
    row = Worksite.objects.with_progress(today or timezone.localdate()).get(pk=current.pk)
    if not (row.steps_total and row.steps_done == row.steps_total):
        raise ValidationError(NOT_FINISHED)
    old = current.invoice_reference
    if old == reference:
        return False
    if not reference:
        current.invoiced_at = current.invoiced_by = None
    elif not old:
        _open_invoice(current, reference, actor)
    current.invoice_reference = reference
    current.full_clean(exclude=["number", "team"])
    current.save(update_fields=["invoice_reference", "invoiced_at", "invoiced_by", "updated_at"])
    record(
        "worksite.invoice",
        actor=actor,
        object_type="worksite",
        object_id=current.pk,
        field="invoice_reference",
        old_value=old,
        new_value=reference,
    )
    return True


def same_invoice(worksite: Worksite, reference: str) -> list[str]:
    """Numéros des autres chantiers facturés avec cette référence, majuscules ignorées : une
    facture peut en couvrir deux, une faute de frappe aussi (R38-6, D-677)."""
    others = Worksite.objects.filter(invoice_reference__iexact=reference).exclude(pk=worksite.pk)
    return list(others.order_by("number").values_list("number", flat=True))


def _invoice_journal(worksite: Worksite) -> list[AuditEntry]:
    """Références de facture notées sur ce chantier, de la première à la dernière."""
    return list(
        AuditEntry.objects.filter(
            object_type="worksite", object_id=str(worksite.pk), field="invoice_reference"
        )
        .select_related("actor")
        .order_by("at", "pk")
    )


def _first_noted(journal: list[AuditEntry], reference: str):
    """Moment et auteur de la facture qui porte cette référence, ou ``None`` si elle n'a jamais
    été notée ici. Une référence corrigée est encore la même facture."""
    known, opened = {}, None
    for entry in journal:
        name = entry.new_value.casefold()
        if not (entry.old_value and opened):
            opened = known.get(name, (entry.at, entry.actor))
        if name:
            known[name] = opened
        else:
            opened = None
    return known.get(reference.casefold())


def _open_invoice(current: Worksite, reference: str, actor, *, since=None) -> None:
    """Facture notée sur un chantier qui n'en a pas (D-673). Nouvelle : du jour, elle comprend les
    travaux classés « À facturer », sauf ceux notés ou classés après ``since`` (brouillon bexio
    préparé avant). La même remise après avoir été effacée : elle retrouve sa date et son auteur
    (première saisie au journal) et ce qu'elle comprenait, sans ce qui est venu depuis."""
    works = ExtraWork.objects.filter(worksite=current, removed_at__isnull=True)
    journal = _invoice_journal(current)
    noted = _first_noted(journal, reference)
    if noted is None:
        current.invoiced_at, current.invoiced_by = timezone.now(), actor
        works.update(after_invoice=False)
    else:
        current.invoiced_at, current.invoiced_by = noted[0], noted[1] or actor
        since = journal[-1].at
    if since is not None:
        later = Q(created_at__gt=since) | Q(classified_at__gt=since)
        works.filter(later).update(after_invoice=True)


@transaction.atomic
def invoice_by_system(
    worksite: Worksite,
    reference: str,
    *,
    prepared_by,
    prepared_at: datetime | None = None,
    today=None,
) -> bool:
    """Chantier « facturé » d'après bexio (spec 022, FR-030 ; revue RV2) : relecture seule.

    Mêmes règles que ``set_invoice`` : chantier terminé et non annulé, sinon refusé ; une
    référence déjà saisie à la main n'est jamais remplacée (rend faux) ; ``invoiced_by`` est la
    personne qui a préparé le brouillon ; journal « Système » (sans auteur). Un travail noté ou
    classé après ``prepared_at`` n'était pas dans le brouillon : il reste à facturer (D-673).
    """
    reference = " ".join(str(reference or "").split())
    current = _locked(worksite)
    if current.is_cancelled:
        raise ValidationError(CANCELLED)
    row = Worksite.objects.with_progress(today or timezone.localdate()).get(pk=current.pk)
    if not (row.steps_total and row.steps_done == row.steps_total):
        raise ValidationError(NOT_FINISHED)
    if current.invoice_reference:
        return False
    _open_invoice(current, reference, prepared_by, since=prepared_at)
    current.invoice_reference = reference
    current.full_clean(exclude=["number", "team"])
    current.save(update_fields=["invoice_reference", "invoiced_at", "invoiced_by", "updated_at"])
    record(
        "bexio.invoiced",
        object_type="worksite",
        object_id=current.pk,
        field="invoice_reference",
        new_value=reference,
    )
    return True


# Étapes ------------------------------------------------------------------------------------


def _team_changed(worksite: Worksite, actor) -> None:
    """Les personnes du chantier ont pu changer (lot F11, R6) : les apps du dessus le savent
    dans la transaction du geste, le verrou du chantier pris."""
    signals.team_changed.send(sender=Worksite, worksite=worksite, actor=actor)


def _check_steps_open(worksite: Worksite) -> None:
    """Gestes sur les étapes : refusés sur un chantier annulé ou facturé (D-224)."""
    if worksite.is_cancelled:
        raise ValidationError(CANCELLED)
    if worksite.is_invoiced:
        raise ValidationError(INVOICED, code=INVOICED_CODE)


def _locked_step(step: Step) -> tuple[Worksite, Step]:
    worksite = _locked(step.worksite)
    current = Step.objects.select_for_update().get(pk=step.pk)
    current.worksite = worksite
    return worksite, current


def add_step(
    worksite: Worksite,
    *,
    actor,
    label,
    start_date,
    end_date,
    team,
    slot=AppointmentSlot.JOURNEE.value,
    start_time=None,
    end_time=None,
) -> Step:
    """Étape datée avec son équipe (FR-005) et son moment (spec 024 ; « Toute la journée » sans
    précision) ; refusée sur un chantier facturé ou annulé."""
    current = _locked(worksite)
    _check_steps_open(current)
    step = Step(
        worksite=current,
        label=label,
        start_date=start_date,
        end_date=end_date,
        slot=slot,
        start_time=start_time,
        end_time=end_time,
    )
    step.full_clean(exclude=["team"])
    step.save()
    step.team.set(team)
    when = states.step_dates(start_date, end_date)
    if not step.moment.all_day:
        when = f"{when}, {step.moment.in_a_sentence}"
    record(
        "worksite.step_add",
        actor=actor,
        object_type="worksite_step",
        object_id=step.pk,
        new_value=f"{label} ({when})",
    )
    _team_changed(current, actor)
    with notify.record(actor):
        notify.added(step)
    return step


def update_step(step: Step, *, actor, team=None, **values) -> list[str]:
    """Libellé, dates, moment et équipe d'une étape non retirée ; au journal, élément par
    élément (le moment en une entrée)."""
    worksite, current = _locked_step(step)
    _check_steps_open(worksite)
    if current.removed_at is not None:
        raise ValidationError(STEP_GONE)
    unknown = set(values) - set(STEP_FIELDS) - set(MOMENT_FIELDS)
    if unknown:
        raise ValueError(sorted(unknown))
    with notify.record(actor), notify.watch(current):
        before = {name: getattr(current, name) for name in values if name in STEP_FIELDS}
        moment_before = current.moment
        for name, value in values.items():
            setattr(current, name, value)
        current.full_clean(exclude=["team"])
        current.save()
        changed = _journal(
            current,
            before,
            actor=actor,
            labels=STEP_FIELDS,
            action="worksite.step_update",
            object_type="worksite_step",
        )
        if current.moment != moment_before:
            record(
                "worksite.step_update",
                actor=actor,
                object_type="worksite_step",
                object_id=current.pk,
                field=MOMENT,
                old_value=_moment_text(moment_before),
                new_value=_moment_text(current.moment),
            )
            changed.append(MOMENT_LABEL)
        if team is not None and _set_team(
            current, team, actor=actor, action="worksite.step_update", object_type="worksite_step"
        ):
            changed.append(TEAM_LABEL)
            _team_changed(worksite, actor)
        return changed


def remove_step(step: Step, *, actor) -> bool:
    """Retrait doux (FR-005) : seulement une étape non terminée, sans photo, observation ni
    travail supplémentaire (lot F7) non retirés."""
    worksite, current = _locked_step(step)
    _check_steps_open(worksite)
    if current.removed_at is not None:
        return False
    if current.done_at is not None:
        raise ValidationError(STEP_DONE)
    if (
        current.photos.filter(removed_at__isnull=True).exists()
        or current.observations.filter(removed_at__isnull=True).exists()
        or current.extra_works.filter(removed_at__isnull=True).exists()
    ):
        raise ValidationError(STEP_USED)
    with notify.record(actor), notify.watch(current):
        current.removed_at, current.removed_by = timezone.now(), actor
        current.save(update_fields=["removed_at", "removed_by"])
    record(
        "worksite.step_remove",
        actor=actor,
        object_type="worksite_step",
        object_id=current.pk,
        old_value=current.label,
    )
    _team_changed(worksite, actor)
    return True


@dataclass(frozen=True)
class Finish:
    """Issue d'une demande de fin : faite, déjà faite, ou rappel « sans photo » (FR-012)."""

    done: bool = False
    already: bool = False
    needs_photo: bool = False


def step_has_photo(step: Step) -> bool:
    """Photos non retirées de l'étape, celles de ses observations et de ses travaux
    supplémentaires comprises (elles portent l'étape)."""
    return step.photos.filter(removed_at__isnull=True).exists()


def finish_step(step: Step, *, actor, without_photo: bool = False) -> Finish:
    """Fin d'une étape : verrou de l'étape ; une fin déjà faite ne change rien (deux fins
    simultanées : une seule enregistrée) ; sans photo et sans « Terminer quand même », rien
    n'est changé et le rappel est demandé. Le droit (équipe, responsable, bureau) est vérifié
    par la vue."""
    worksite, current = _locked_step(step)
    _check_steps_open(worksite)
    if current.removed_at is not None:
        raise ValidationError(STEP_GONE)
    if current.done_at is not None:
        return Finish(already=True)
    with_photo = step_has_photo(current)
    if not without_photo and not with_photo:
        return Finish(needs_photo=True)
    current.done_at, current.done_by = timezone.now(), actor
    current.save(update_fields=["done_at", "done_by"])
    record(
        "worksite.step_done",
        actor=actor,
        object_type="worksite_step",
        object_id=current.pk,
        # « Terminée sans photo » se lit dans l'historique du bureau.
        field="" if with_photo else WITHOUT_PHOTO,
        new_value=current.label,
    )
    return Finish(done=True)


def reopen_step(step: Step, *, actor) -> bool:
    """Réouverture (FR-013) : l'étape redevient « En cours » ou « À venir » selon ses dates ;
    la fin et la réouverture restent au journal (qui, quand)."""
    worksite, current = _locked_step(step)
    _check_steps_open(worksite)
    if current.removed_at is not None:
        raise ValidationError(STEP_GONE)
    if current.done_at is None:
        return False
    current.done_at = current.done_by = None
    current.save(update_fields=["done_at", "done_by"])
    record(
        "worksite.step_reopen",
        actor=actor,
        object_type="worksite_step",
        object_id=current.pk,
        new_value=current.label,
    )
    return True


def check_announced_end(step: Step, end: date, today: date) -> None:
    """Fin annoncée de aujourd'hui à 366 jours, jamais avant le début de l'étape (R39-5, D-685) :
    la règle du formulaire, relue par le service."""
    if end < today:
        raise ValidationError(ANNOUNCE_PAST)
    if end < step.start_date:
        raise ValidationError(ANNOUNCE_EARLY.format(step.start_date))
    if end > today + timedelta(days=ANNOUNCE_DAYS):
        raise ValidationError(ANNOUNCE_FAR)


def announce_end(step: Step, *, actor, end: date, note: str = "") -> bool:
    """Fin annoncée par un sous-traitant de l'équipe (lot F11, FR-025, D-309) : une étape non
    retirée et non terminée d'un chantier ni annulé ni facturé ; une nouvelle annonce remplace
    la précédente. Au journal : l'ancienne date, la nouvelle suivie de la remarque (200
    caractères, trop pour « field »). Le droit (sous-traitant de l'équipe) est vérifié par la
    vue. Rend False si la même personne annonce la même date avec la même remarque."""
    worksite, current = _locked_step(step)
    _check_steps_open(worksite)
    if current.removed_at is not None:
        raise ValidationError(STEP_GONE)
    if current.done_at is not None:
        raise ValidationError(ANNOUNCE_DONE)
    check_announced_end(current, end, timezone.localdate())
    if (current.announced_end, current.announced_note, current.announced_by_id) == (
        end,
        note,
        actor.pk,
    ):
        return False
    old = current.announced_end
    current.announced_end, current.announced_note = end, note
    current.announced_by, current.announced_at = actor, timezone.now()
    current.full_clean(exclude=["team"])
    current.save(update_fields=["announced_end", "announced_note", "announced_by", "announced_at"])
    record(
        "worksite.step_announce",
        actor=actor,
        object_type="worksite_step",
        object_id=current.pk,
        field="announced_end",
        old_value=old.isoformat() if old else "",
        new_value=f"{end.isoformat()} {note}".strip(),
    )
    signals.end_announced.send(sender=Step, step=current, actor=actor)
    # Au-delà de la fin prévue, la Direction est prévenue comme pour un retard (V7, D-534) ; pas
    # une deuxième fois pour la même date avec une autre remarque.
    late.announced(current, actor=actor, previous=old)
    return True
