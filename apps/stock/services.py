"""Services du dépôt (spec 017) : chaque écriture du stock passe ici, sous verrou, dans la
transaction de son mouvement ; aucun prix nulle part (D-106).

Ordre des verrous, partout (plan.md, « Prise » ; R2) :

    intervention (fieldwork.add_material / remove_material)
        → chantier (ligne du chantier, select_for_update(of=("self",)))
            → famille (création, modification qui change la famille)
                → article (select_for_update)

Jamais un verrou d'intervention ou de chantier après celui d'un article : le retrait d'une ligne
verrouille l'intervention avant que l'auditeur du dépôt verrouille l'article, comme la prise.

Les notifications partent après la validation (``transaction.on_commit``), par le point d'appel
``notify`` : le mouvement est enregistré même si elles échouent (FR-025).
"""

import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.http import Http404
from django.utils import timezone

from apps.core.audit import record
from apps.interventions import fieldwork
from apps.interventions.forms_field import NEGATIVE, TOO_LARGE, parse_quantity
from apps.worksites import states
from apps.worksites.access import worksites_visible_to
from apps.worksites.models import Worksite

from . import display, notify
from .models import LIMIT, Article, Family, Kind, Movement, StockSettings

# Contraintes qui tranchent deux envois simultanés du même formulaire sans verrou commun (revue
# R2) : le jeton de la prise ; pour deux interventions différentes, celui de la V1 (clé de
# ``FieldSubmission``), écrit avant la prise (/gstack-review du 19.12.2026).
ONE_TAKE_PER_FORM = "stock_movement_token_unique"
ONE_SUBMISSION_PER_FORM = "interventions_fieldsubmission_pkey"

GONE_INTERVENTION = "Cette intervention n'est pas ou plus parmi les vôtres : rien n'est enregistré."
GONE_WORKSITE = "Ce chantier n'est pas ou plus parmi les vôtres : rien n'est enregistré."
CLOSED_WORKSITE = "Ce chantier n'est plus en cours : rien n'est enregistré."
ARCHIVED = "Cet article est archivé : il ne peut plus être pris."
UNIT_CHANGED = "L'unité de l'article a changé : vérifiez la quantité."
FORM_USED = fieldwork.FORM_USED_ELSEWHERE


@dataclass(frozen=True)
class TakeResult:
    """Une prise enregistrée, ou déjà reçue (renvoi du même formulaire : rien de plus)."""

    movement: Movement
    replayed: bool = False


def squeeze(text) -> str:
    return " ".join(str(text or "").split())


def day_bounds(day=None) -> tuple[datetime, datetime]:
    """Début et fin du jour suisse (``TIME_ZONE``) : les prises « du jour » (FR-015, FR-016)."""
    day = day or timezone.localdate()
    zone = timezone.get_current_timezone()
    start = datetime.combine(day, time.min, tzinfo=zone)
    return start, datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone)


# Prise ------------------------------------------------------------------------------------


def take(*, actor, article, quantity, unit, token, intervention=None, worksite=None) -> TakeResult:
    """« J'ai pris » (plan.md, « Prise », étapes 1 à 5) : le stock baisse, un mouvement « Prise »
    est noté et, pour une intervention, la ligne de matériel de la V1 est ajoutée, le tout dans
    une transaction. Le stock ne bloque jamais une prise : il peut devenir négatif (FR-012).

    ``unit`` est l'unité vue à l'ouverture du formulaire (revue R3) ; ``token`` le jeton de ce
    formulaire. Un renvoi pour le même article, la même cible et la même quantité reçoit la
    réponse normale ; sinon ``ValidationError(FORM_USED)`` et rien n'est enregistré (FR-013).
    """
    if intervention is not None and worksite is not None:
        raise ValueError("Une prise vise une intervention, un chantier, ou rien.")
    if not actor.allows("field"):
        raise PermissionDenied
    quantity = parse_quantity(quantity)
    unit = squeeze(unit)
    if refusal := display.whole_refusal(quantity, unit):
        raise ValidationError(refusal)
    target = (getattr(intervention, "pk", None), getattr(worksite, "pk", None))
    try:
        with transaction.atomic():
            return _take(actor, article, quantity, unit, token, intervention, worksite, target)
    except IntegrityError as error:
        if not any(name in str(error) for name in (ONE_TAKE_PER_FORM, ONE_SUBMISSION_PER_FORM)):
            raise
    # Deux envois simultanés du même jeton sans verrou commun (deux articles, ou deux
    # interventions, après un retour arrière) : le premier a gagné, ce second reçoit la réponse
    # de renvoi (R2) ; un jeton pris par un autre formulaire du terrain est refusé de même.
    found = Movement.objects.filter(token=token).first()
    if found is None:
        raise ValidationError(FORM_USED)
    return _replay(found, actor, article, quantity, target)


def _take(actor, article, quantity, unit, token, intervention, worksite, target) -> TakeResult:
    line = None
    if intervention is not None:
        try:
            outcome = fieldwork.add_material(
                intervention,
                actor=actor,
                token=token,
                quantity=quantity,
                unit=unit,
                label=article.name,
            )
        except Http404:
            # Retirée à la personne, annulée, ou numéro forgé : sans dire si elle existe.
            raise ValidationError(GONE_INTERVENTION) from None
        if outcome.replayed:
            found = Movement.objects.filter(token=token).first()
            if found is None:
                raise ValidationError(FORM_USED)
            return _replay(found, actor, article, quantity, target)
        line = outcome.added[0]
    elif worksite is not None:
        _lock_worksite(worksite, actor)
    locked = Article.objects.select_for_update().get(pk=article.pk)
    found = Movement.objects.filter(token=token).first()
    if found is not None:
        return _replay(found, actor, article, quantity, target)
    if locked.is_archived:
        raise ValidationError(ARCHIVED)
    if locked.unit != unit:
        raise ValidationError(UNIT_CHANGED)
    before = locked.quantity
    balance = before - quantity
    if balance < -LIMIT:
        raise ValidationError(TOO_LARGE)
    locked.quantity = balance
    locked.save(update_fields=["quantity"])
    movement = Movement.objects.create(
        article=locked,
        kind=Kind.TAKE,
        quantity=-quantity,
        unit=locked.unit,
        balance=balance,
        actor=actor,
        intervention_id=line.intervention_id if line else None,
        material_line=line,
        worksite_id=target[1],
        token=token,
    )
    events = []
    if StockSettings.load().notify_each_take:
        text = display.taken_text(quantity, locked.unit, locked.name, actor)
        told = notify.Taken(take_id=movement.pk, actor_id=actor.pk, text=text)
        events.append((notify.taken, told))
    events.append(_stock_event(locked, before, balance))
    _emit_after_commit(events)
    return TakeResult(movement=movement)


def _lock_worksite(worksite, actor) -> Worksite:
    """Ligne du chantier verrouillée parmi ceux que la personne voit, puis son état relu par une
    lecture d'agrégats à part : PostgreSQL refuse ``FOR UPDATE`` avec ``GROUP BY`` (revue T6)."""
    current = (
        worksites_visible_to(actor).select_for_update(of=("self",)).filter(pk=worksite.pk).first()
    )
    if current is None:
        raise ValidationError(GONE_WORKSITE)
    today = timezone.localdate()
    row = Worksite.objects.with_progress(today).get(pk=current.pk)
    if not states.summary(row, today).is_active:
        raise ValidationError(CLOSED_WORKSITE)
    return current


def _replay(found: Movement, actor, article, quantity: Decimal, target) -> TakeResult:
    """Réponse à un formulaire déjà reçu (FR-013) : la même prise, rien de plus ; un autre
    envoi du même formulaire est refusé et le bloc atomique défait (ligne comprise)."""
    same = (
        found.kind == Kind.TAKE
        and found.actor_id == actor.pk
        and found.article_id == article.pk
        and (found.intervention_id, found.worksite_id) == target
        and -found.quantity == quantity
    )
    if not same:
        raise ValidationError(FORM_USED)
    return TakeResult(movement=found, replayed=True)


# Alertes ----------------------------------------------------------------------------------


def crossed(before: Decimal, after: Decimal, threshold: Decimal | None) -> bool:
    """FR-024 : avec un seuil (0 compris), du dessus du seuil au seuil ou en dessous, même
    directement sous zéro ; déjà au seuil ou en dessous, rien. Sans seuil : de 0 ou plus à
    moins de 0."""
    if threshold is None:
        return before >= 0 > after
    return before > threshold >= after


def _stock_event(article: Article, before: Decimal, after: Decimal) -> tuple:
    """Une prise ou un inventaire vient de changer le stock, sous le verrou de l'article : alerte
    « À racheter » ou « Stock négatif » au passage du seuil, jamais pour un article archivé
    (revue R7) ; sinon la ligne déjà reçue suit (D-687)."""
    if not article.is_archived and crossed(before, after, article.threshold):
        return notify.low, notify.Low(article_id=article.pk)
    return _changed(article)


def _changed(article: Article) -> tuple:
    """L'article n'est plus ce que disait sa ligne « À racheter » : elle suit, sans alerte."""
    return notify.changed, notify.Changed(article_id=article.pk)


def _emit_after_commit(events: list) -> None:
    def emit():
        for send, event in events:
            send(event)

    transaction.on_commit(emit)


# Familles et articles (US2 ; plan « Entrées, inventaires, articles ») ----------------------
#
# Verrous, toujours dans cet ordre : famille, puis article. La création d'un article et le
# retrait d'une famille verrouillent la famille (ils ne se croisent pas) ; une modification qui
# change la famille verrouille d'abord la famille d'arrivée. Un doublon levé par une contrainte
# d'unicité (deux enregistrements simultanés) donne le message du doublon, jamais une erreur.

# Textes lus par le terrain (nom, famille, unité, emplacement) : aucune somme d'argent (D-290,
# R8). « montant » reste permis, mot du métier (montant de bâti-support, seconde relecture).
# Une monnaie se reconnaît seule ou collée au nombre (« 12CHF », « chf12 ») ; « Fr » sans point
# seulement contre un nombre (« Fr 12 », « 12 fr »), pour laisser « Frein 12 mm » (QA, ISSUE-001).
# Des espaces répétées suivent toujours un chiffre ou « fr » lus, jamais un regard en arrière :
# sinon CodeQL y voit un motif lent sur une longue suite d'espaces (py/polynomial-redos, PR 56).
_MONEY = re.compile(
    r"(?:\b|(?<=\d))(?:chf|sfr|eur(?:os?)?)(?=\d|\b)|\bfrancs?\b|\bprix\b|\bfr\.|\bfr\s*\d"
    r"|\d\s*fr\b|€|\d\s*\.\s*[–-]",
    re.IGNORECASE,
)
MONEY = "Les techniciens lisent ce texte : n'y écrivez aucune somme d'argent."
FAMILY_TAKEN = "Une famille porte déjà ce nom."
FAMILY_GONE = "Cette famille a été retirée entre-temps : choisissez-en une autre."
FAMILY_NOT_EMPTY = (
    "Cette famille contient encore des articles, archivés compris : déplacez-les d'abord dans "
    "une autre famille."
)
ARTICLE_TAKEN = "Un article de cette famille porte déjà ce nom."
ARTICLE_TAKEN_ARCHIVED = "Un article archivé de cette famille porte déjà ce nom : réactivez-le."
STALE = (
    "Cet article a été modifié par quelqu'un d'autre pendant que vous le corrigiez. Rien n'est "
    "enregistré : voici la version à jour."
)
FAMILY_UNIQUE = "stock_family_name_unique"
ARTICLE_UNIQUE = "stock_article_name_unique"
FAMILY_TYPE = "stock_family"
ARTICLE_TYPE = "stock_article"

# Éléments d'un article journalisés un par un (data-model.md §Journal, FR-021).
FIELD_LABELS = {
    "family": "Famille",
    "name": "Nom",
    "unit": "Unité",
    "threshold": "Seuil",
    "location": "Emplacement",
}


SAME_MOMENT = (
    "Quelqu'un vient de modifier cet article. Rien n'est enregistré : vérifiez, puis enregistrez "
    "de nouveau."
)
COUNT_AGAIN = "L'unité change : comptez le stock et redites le seuil dans la nouvelle."


class StaleArticleError(ValidationError):
    """Écran de modification périmé : une autre modification, un archivage ou une réactivation
    est passé depuis son ouverture (FR-006)."""


def has_money(text) -> bool:
    return bool(_MONEY.search(str(text or "")))


def _check_texts(**texts) -> None:
    errors = {name: MONEY for name, text in texts.items() if has_money(text)}
    if errors:
        raise ValidationError(errors)


def _check_whole(unit: str, **quantities) -> None:
    """Pièces, boîtes, rouleaux et sacs : des nombres entiers (D-690), dits près de leur champ."""
    errors = {
        name: refusal
        for name, quantity in quantities.items()
        if (refusal := display.whole_refusal(quantity, unit))
    }
    if errors:
        raise ValidationError(errors)


def _check_start(quantity: Decimal, field: str = "quantity") -> None:
    if quantity < 0:
        raise ValidationError({field: NEGATIVE})
    if quantity > LIMIT:
        raise ValidationError({field: TOO_LARGE})


@contextmanager
def _unique_as(constraint: str, errors: dict):
    """Le doublon levé par cette contrainte (enregistrements simultanés) devient un message ;
    le point de sauvegarde garde la transaction de la requête utilisable."""
    try:
        with transaction.atomic():
            yield
    except IntegrityError as error:
        if constraint not in str(error):
            raise
        raise ValidationError(errors) from None


def _locked_family(pk, *, field: str = "family") -> Family:
    found = Family.objects.select_for_update().filter(pk=pk).first()
    if found is None:
        raise ValidationError({field: FAMILY_GONE})
    return found


def _check_duplicate(family: Family, name: str, *, exclude=None) -> None:
    clash = Article.objects.filter(family=family, name__iexact=name)
    if exclude is not None:
        clash = clash.exclude(pk=exclude)
    found = clash.only("archived_at").first()
    if found is not None:
        raise ValidationError(
            {"name": ARTICLE_TAKEN_ARCHIVED if found.archived_at else ARTICLE_TAKEN}
        )


def _shown(key: str, value) -> str:
    if value is None or value == "":
        return ""
    if key == "family":
        return value.name
    if key == "threshold":
        return display.quantity_text(value)
    return str(value)


def create_family(*, actor, name) -> Family:
    """Nouvelle famille, unique sans tenir compte des majuscules ni des espaces en trop."""
    name = squeeze(name)
    _check_texts(name=name)
    if Family.objects.filter(name__iexact=name).exists():
        raise ValidationError({"name": FAMILY_TAKEN})
    with _unique_as(FAMILY_UNIQUE, {"name": FAMILY_TAKEN}):
        family = Family.objects.create(name=name, created_by=actor)
    record(
        "stock.family.create",
        actor=actor,
        object_type=FAMILY_TYPE,
        object_id=family.pk,
        new_value=name,
    )
    return family


def rename_family(family: Family, *, actor, name) -> bool:
    """Nouveau nom ; ``False`` s'il ne change rien."""
    name = squeeze(name)
    _check_texts(name=name)
    locked = _locked_family(family.pk, field="name")
    if locked.name == name:
        return False
    if Family.objects.filter(name__iexact=name).exclude(pk=locked.pk).exists():
        raise ValidationError({"name": FAMILY_TAKEN})
    old = locked.name
    locked.name = name
    with _unique_as(FAMILY_UNIQUE, {"name": FAMILY_TAKEN}):
        locked.save(update_fields=["name"])
    record(
        "stock.family.rename",
        actor=actor,
        object_type=FAMILY_TYPE,
        object_id=locked.pk,
        old_value=old,
        new_value=name,
    )
    return True


def remove_family(family: Family, *, actor) -> str:
    """Retire une famille vide (aucun article, archivés compris) ; rend son nom."""
    locked = Family.objects.select_for_update().filter(pk=family.pk).first()
    if locked is None:
        raise ValidationError(FAMILY_GONE)
    if Article.objects.filter(family=locked).exists():
        raise ValidationError(FAMILY_NOT_EMPTY)
    name, pk = locked.name, locked.pk
    locked.delete()
    record(
        "stock.family.remove", actor=actor, object_type=FAMILY_TYPE, object_id=pk, old_value=name
    )
    return name


def create_article(*, actor, family, name, unit, quantity, threshold=None, location="") -> Article:
    """Nouvel article et son mouvement « Stock de départ » (FR-003, FR-014)."""
    name, unit, location = squeeze(name), squeeze(unit), squeeze(location)
    _check_texts(name=name, unit=unit, location=location)
    quantity = Decimal(quantity)
    _check_start(quantity)
    _check_whole(unit, quantity=quantity, threshold=threshold)
    locked = _locked_family(family.pk)
    _check_duplicate(locked, name)
    with _unique_as(ARTICLE_UNIQUE, {"name": ARTICLE_TAKEN}):
        article = Article.objects.create(
            family=locked,
            name=name,
            unit=unit,
            quantity=quantity,
            threshold=threshold,
            location=location,
            created_by=actor,
        )
    Movement.objects.create(
        article=article,
        kind=Kind.START,
        quantity=quantity,
        unit=unit,
        balance=quantity,
        actor=actor,
    )
    record(
        "stock.article.create",
        actor=actor,
        object_type=ARTICLE_TYPE,
        object_id=article.pk,
        new_value=display.amount_text(quantity, unit),
    )
    return article


def recounts(article: Article) -> bool:
    """Changer l'unité de cet article demande de recompter (R51-5, D-693) : il a un stock ou un
    seuil, et leurs nombres ne veulent plus rien dire dans une autre unité."""
    return bool(article.quantity) or article.threshold is not None


def _recounted(locked: Article, counted: Decimal | None, unit: str, seen: int | None) -> Decimal:
    """Le stock redit dans la nouvelle unité, refusé comme un inventaire si un mouvement est
    passé depuis l'ouverture ; 0 quand il n'y avait rien à redire."""
    if counted is None:
        if recounts(locked):
            raise ValidationError({"unit": COUNT_AGAIN})
        return Decimal(0)
    if seen is not None and last_movement(locked) != seen:
        raise StockChangedError(stock_changed(locked))
    _check_start(counted, "stock")
    _check_whole(unit, stock=counted)
    if abs(counted - locked.quantity) > LIMIT:
        raise ValidationError({"stock": TOO_LARGE})
    return counted


def update_article(
    article: Article,
    *,
    actor,
    version: int,
    family,
    name,
    unit,
    threshold,
    location,
    counted: Decimal | None = None,
    seen: int | None = None,
) -> list[str]:
    """Famille, nom, unité, seuil et emplacement (FR-006). Le stock ne se corrige pas ici, sauf
    avec l'unité (D-693) : ``counted`` le redit dans la nouvelle, et l'histoire de l'article garde
    un mouvement « Unité changée ». Refusée si l'écran est périmé ; rend les éléments changés
    (rien n'est écrit s'il n'y en a aucun)."""
    name, unit, location = squeeze(name), squeeze(unit), squeeze(location)
    _check_texts(name=name, unit=unit, location=location)
    _check_whole(unit, threshold=threshold)
    current = Article.objects.filter(pk=article.pk).values_list("family_id", flat=True).first()
    arrival = _locked_family(family.pk) if family.pk != current else None
    locked = Article.objects.select_for_update().select_related("family").get(pk=article.pk)
    if locked.version != version:
        raise StaleArticleError(STALE)
    target = arrival or locked.family
    values = {
        "family": target,
        "name": name,
        "unit": unit,
        "threshold": threshold,
        "location": location,
    }
    changed = [
        key
        for key, value in values.items()
        if (locked.family_id != target.pk if key == "family" else getattr(locked, key) != value)
    ]
    if not changed:
        return []
    if "family" in changed or "name" in changed:
        _check_duplicate(target, name, exclude=locked.pk)
    before = {key: _shown(key, getattr(locked, key)) for key in changed}
    recount = None
    if "unit" in changed:
        stock = _recounted(locked, counted, unit, seen)
        recount = Movement(
            article=locked,
            kind=Kind.UNIT,
            quantity=stock - locked.quantity,
            unit=unit,
            balance=stock,
            note=display.amount_text(locked.quantity, locked.unit),
            actor=actor,
        )
        locked.quantity = stock
    for key in changed:
        setattr(locked, key, values[key])
    locked.version += 1
    with _unique_as(ARTICLE_UNIQUE, {"name": ARTICLE_TAKEN}):
        locked.save()
    if recount is not None:
        recount.save()
    for key in changed:
        record(
            "stock.article.update",
            actor=actor,
            object_type=ARTICLE_TYPE,
            object_id=locked.pk,
            field=FIELD_LABELS[key],
            old_value=before[key],
            new_value=_shown(key, values[key]),
        )
    _emit_after_commit([_changed(locked)])
    return [FIELD_LABELS[key] for key in changed]


def archive(article: Article, *, actor) -> bool:
    """Archive l'article (plus proposé aux prises) ; sans effet s'il l'est déjà."""
    locked = Article.objects.select_for_update().get(pk=article.pk)
    if locked.archived_at is not None:
        return False
    locked.archived_at, locked.archived_by = timezone.now(), actor
    locked.version += 1
    locked.save(update_fields=["archived_at", "archived_by", "version"])
    record("stock.article.archive", actor=actor, object_type=ARTICLE_TYPE, object_id=locked.pk)
    _emit_after_commit([_changed(locked)])
    return True


def reactivate(article: Article, *, actor) -> bool:
    """Réactive l'article, sans alerte ; sans effet s'il est actif."""
    locked = Article.objects.select_for_update().get(pk=article.pk)
    if locked.archived_at is None:
        return False
    locked.archived_at, locked.archived_by = None, None
    locked.version += 1
    locked.save(update_fields=["archived_at", "archived_by", "version"])
    record("stock.article.reactivate", actor=actor, object_type=ARTICLE_TYPE, object_id=locked.pk)
    return True


# Entrées et inventaires (US4 ; plan « Entrées, inventaires, articles ») --------------------


class StockChangedError(ValidationError):
    """Inventaire refusé : un mouvement est passé depuis l'ouverture de l'écran (FR-023)."""


def stock_changed(article: Article) -> str:
    return (
        "Le stock a changé pendant votre saisie : il est maintenant de "
        f"{display.amount_text(article.quantity, article.unit)}. Vérifiez votre comptage, "
        "puis recommencez."
    )


def last_movement(article: Article) -> int:
    """Dernier mouvement de l'article (le plus grand numéro) : l'inventaire le garde à
    l'ouverture de l'écran et le compare sous le verrou."""
    return Movement.objects.filter(article=article).aggregate(last=Max("pk"))["last"] or 0


def entry(article: Article, *, actor, quantity, unit, note="") -> Movement:
    """Entrée (FR-022) : le stock monte de la quantité livrée ; refusée si l'unité a changé
    depuis l'ouverture (revue R3) ; jamais d'alerte (le stock monte), la ligne « À racheter »
    déjà reçue suit (D-687)."""
    quantity = Decimal(quantity)
    _check_whole(unit, quantity=quantity)
    locked = Article.objects.select_for_update().get(pk=article.pk)
    if locked.unit != unit:
        raise ValidationError({"quantity": UNIT_CHANGED})
    balance = locked.quantity + quantity
    if balance > LIMIT:
        raise ValidationError({"quantity": TOO_LARGE})
    locked.quantity = balance
    locked.save(update_fields=["quantity"])
    movement = Movement.objects.create(
        article=locked,
        kind=Kind.ENTRY,
        quantity=quantity,
        unit=unit,
        balance=balance,
        note=squeeze(note),
        actor=actor,
    )
    _emit_after_commit([_changed(locked)])
    return movement


def count(article: Article, *, actor, counted, unit, seen: int, note="") -> Movement:
    """Inventaire (FR-023) : le stock devient la quantité comptée, l'écart est noté. Refusé si
    un mouvement est passé depuis l'ouverture (``seen``) ou si l'unité a changé ; alerte
    possible (R6), jamais pour un article archivé (revue R7)."""
    counted = Decimal(counted)
    _check_whole(unit, quantity=counted)
    locked = Article.objects.select_for_update().get(pk=article.pk)
    if last_movement(locked) != seen:
        raise StockChangedError(stock_changed(locked))
    if locked.unit != unit:
        raise ValidationError({"quantity": UNIT_CHANGED})
    before = locked.quantity
    gap = counted - before
    if abs(gap) > LIMIT:
        raise ValidationError({"quantity": TOO_LARGE})
    locked.quantity = counted
    locked.save(update_fields=["quantity"])
    movement = Movement.objects.create(
        article=locked,
        kind=Kind.COUNT,
        quantity=gap,
        unit=unit,
        balance=counted,
        note=squeeze(note),
        actor=actor,
    )
    _emit_after_commit([_stock_event(locked, before, counted)])
    return movement


# Réglage de la Direction (US3 ; FR-023, D-293) ------------------------------------------------


def _yes_no(value: bool) -> str:
    return "oui" if value else "non"


def update_settings(*, actor, notify_each_take: bool) -> bool:
    """« Prévenir la Direction à chaque prise » : vaut pour les prises suivantes ; les alertes de
    seuil ne se coupent pas. Journal ``stock.settings.update`` (ancien, nouveau) ; rend vrai si
    le réglage a changé."""
    StockSettings.load()
    found = StockSettings.objects.select_for_update().get(pk=1)
    before = found.notify_each_take
    if before == notify_each_take:
        return False
    found.notify_each_take = notify_each_take
    found.updated_at = timezone.now()
    found.updated_by = actor
    found.save()
    record(
        "stock.settings.update",
        actor=actor,
        object_type="stock_settings",
        object_id=found.pk,
        field="notify_each_take",
        old_value=_yes_no(before),
        new_value=_yes_no(notify_each_take),
    )
    return True


# Annulation d'une prise (US5 ; plan « Annulation », R4) --------------------------------------
#
#   « Annuler » (le jour même) ─┬─ intervention ─► fieldwork.remove_material (verrou de
#                               │                  l'intervention, règles de la V1) ─► auditeur
#                               │                  on_material_removed (verrou de l'article,
#                               │                  « Prise annulée ») ; rien de noté : tout défait
#                               └─ chantier ou rien ─► verrou de l'article seul, « Prise annulée »
#   Retrait sur l'écran « Matériel » ─► le même auditeur, le jour même aussi : une prise d'un autre
#   jour ne se retire plus, « demandez au bureau » (D-689). Corrections du bureau : aucun auditeur,
#   le stock ne change pas et la prise ne s'annule plus (D-292).

LINE_GONE = "Cette ligne a déjà été retirée ou corrigée : le stock ne change pas."
UNIT_CHANGED_SINCE = "L'unité de l'article a changé depuis la prise : le stock ne change pas."
GONE_TO_CANCEL = "Cette intervention n'est pas ou plus parmi les vôtres : rien ne change."
NOT_TODAY = "Cette prise n'est pas d'aujourd'hui : demandez au bureau. Rien ne change."
ALREADY_CANCELLED = "Cette prise est déjà annulée."
CANCELS_UNIQUE = "stock_movement_cancels_unique"


def _cancel_refusal(locked: Article, take: Movement) -> str:
    """Raison de garder la prise, lue sous le verrou de l'article (FR-017) ; vide sinon."""
    if locked.unit != take.unit:
        return UNIT_CHANGED_SINCE
    if locked.quantity - take.quantity > LIMIT:
        return TOO_LARGE
    return ""


def _note_cancel(locked: Article, take: Movement, actor) -> Movement:
    """« Prise annulée » : la quantité revient au stock (FR-016) ; sous le verrou de l'article.
    La ligne de la cloche qui annonçait la prise le dit (D-686)."""
    balance = locked.quantity - take.quantity
    locked.quantity = balance
    locked.save(update_fields=["quantity"])
    movement = Movement.objects.create(
        article=locked,
        kind=Kind.CANCEL,
        quantity=-take.quantity,
        unit=take.unit,
        balance=balance,
        actor=actor,
        cancels=take,
    )
    text = display.taken_text(-take.quantity, take.unit, locked.name, take.actor)
    told = notify.Cancelled(take_id=take.pk, text=text)
    _emit_after_commit([(notify.cancelled, told), _changed(locked)])
    return movement


def is_from_today(take: Movement) -> bool:
    """Prise du jour suisse : la seule que son auteur annule ou retire (FR-016, FR-017)."""
    start, end = day_bounds()
    return start <= take.created_at < end


def cancel_for_line(line, actor) -> Movement | None:
    """Auditeur du retrait d'une ligne par son auteur (``fieldwork.remove_material``), dans sa
    transaction, sous le verrou de l'intervention puis celui de l'article (R2) : annule la prise
    de cette ligne si elle vient du dépôt et n'est pas encore annulée. Refuse une prise d'un autre
    jour, et la ligne reste (D-689). Ne note rien, sans refuser, si l'unité a changé ou si la
    remise sortirait le stock des bornes : la ligne est retirée, la prise reste (FR-017)."""
    take = Movement.objects.filter(material_line_id=line.pk, kind=Kind.TAKE).first()
    if take is None:
        return None
    if not is_from_today(take):
        raise ValidationError(NOT_TODAY)
    locked = Article.objects.select_for_update().get(pk=take.article_id)
    if Movement.objects.filter(cancels=take).exists() or _cancel_refusal(locked, take):
        return None
    return _note_cancel(locked, take, actor)


def cancel_take(take_id: int, *, actor) -> Movement:
    """« Annuler » de « Mes prises du jour » (FR-016) : une prise de la personne, du jour suisse.
    Http404 pour la prise d'une autre personne ; chaque refus est une ``ValidationError`` avec
    son message, et rien ne change."""
    take = (
        Movement.objects.select_related("article", "material_line", "intervention")
        .filter(pk=take_id, actor=actor, kind=Kind.TAKE)
        .first()
    )
    if take is None:
        raise Http404("Prise introuvable.")
    if not is_from_today(take):
        raise ValidationError(NOT_TODAY)
    if Movement.objects.filter(cancels=take).exists():
        raise ValidationError(ALREADY_CANCELLED)
    if take.intervention_id is not None:
        return _cancel_with_line(take, actor)
    return _cancel_alone(take, actor)


def _cancel_with_line(take: Movement, actor) -> Movement:
    """Prise d'une intervention : la ligne est retirée par la V1 (ses refus), l'auditeur note
    « Prise annulée » ; s'il n'a rien noté, la raison est donnée et tout est défait."""
    if take.material_line.removed_at is not None:
        raise ValidationError(LINE_GONE)
    if take.article.unit != take.unit:
        raise ValidationError(UNIT_CHANGED_SINCE)
    try:
        with transaction.atomic():
            removed = fieldwork.remove_material(
                take.intervention, take.material_line_id, actor=actor
            )
            cancel = Movement.objects.filter(cancels=take).first()
            if not removed:
                raise ValidationError(ALREADY_CANCELLED if cancel else LINE_GONE)
            if cancel is None:
                current = Article.objects.get(pk=take.article_id)
                raise ValidationError(_cancel_refusal(current, take) or LINE_GONE)
            return cancel
    except Http404:
        # Intervention retirée à la personne : sans dire si elle existe (contracts/routes.md).
        raise ValidationError(GONE_TO_CANCEL) from None


def _cancel_alone(take: Movement, actor) -> Movement:
    """Prise d'un chantier ou sans rien : sous le seul verrou de l'article, même si le chantier
    a été fermé ou quitté depuis (D-292) ; la contrainte unique en dernier rempart."""
    with transaction.atomic():
        locked = Article.objects.select_for_update().get(pk=take.article_id)
        if Movement.objects.filter(cancels=take).exists():
            raise ValidationError(ALREADY_CANCELLED)
        reason = _cancel_refusal(locked, take)
        if reason:
            raise ValidationError(reason)
        try:
            with transaction.atomic():
                return _note_cancel(locked, take, actor)
        except IntegrityError as error:
            if CANCELS_UNIQUE in str(error):
                raise ValidationError(ALREADY_CANCELLED) from None
            raise
