"""Phrases types du compte rendu (F1, US3, D-196 ; FR-019 à FR-022, contracts/routes.md).

La Direction les gère dans « Paramètres » : ajouter, modifier, classer, désactiver, réactiver ;
une phrase n'est jamais supprimée. 100 phrases actives au plus, contrôlé sous un verrou : deux
ajouts en même temps ne dépassent pas la limite. Une phrase modifiée ou désactivée ne change
aucun texte déjà écrit : le compte rendu en garde une copie (FR-022). Tout passe au journal.
Aucune phrase n'est fournie d'avance.
"""

from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import Max

from apps.core.audit import record

from .colors import LOCK_NAMESPACE
from .fieldwork import MAX_REPORT, clean_report
from .models import MAX_PHRASE, StockPhrase
from .text import squeeze

MAX_ACTIVE = 100
LOCK_PHRASES = 0x50485241  # « PHRA »
UP = "up"
DOWN = "down"

EMPTY = "Écrivez la phrase."
TOO_LONG = f"Une phrase fait {MAX_PHRASE} caractères au plus."
TOO_MANY = (
    f"{MAX_ACTIVE} phrases actives au plus : désactivez-en une avant d'en ajouter ou d'en "
    "réactiver une autre."
)
# Au compte rendu (FR-020) : rien n'est ajouté, le texte écrit reste tel quel.
NOT_OFFERED = (
    "Cette phrase n'est plus proposée : rien n'est ajouté. Les phrases du moment sont ci-dessous."
)
REPORT_TOO_LONG = (
    f"Avec cette phrase, le compte rendu dépasserait {MAX_REPORT} caractères : rien n'est ajouté."
)


def clean_text(value) -> str:
    """Espaces réduits ; ni vide ni plus de 200 caractères (FR-019)."""
    text = squeeze(value)
    if not text:
        raise ValidationError(EMPTY)
    if len(text) > MAX_PHRASE:
        raise ValidationError(TOO_LONG)
    return text


def active() -> list[StockPhrase]:
    """Phrases proposées au compte rendu, dans l'ordre choisi par la Direction."""
    return list(StockPhrase.objects.filter(active=True))


def appended(text: str, phrase_id) -> str:
    """Le texte envoyé, puis la phrase active sur une nouvelle ligne (FR-020) ; rien n'est
    effacé. Phrase inconnue ou désactivée, ou texte trop long : ``ValidationError``."""
    try:
        phrase = StockPhrase.objects.get(pk=int(phrase_id), active=True)
    except TypeError, ValueError, StockPhrase.DoesNotExist:
        raise ValidationError(NOT_OFFERED) from None
    written = clean_report(text)
    combined = f"{written}\n{phrase.text}" if written else phrase.text
    if len(combined) > MAX_REPORT:
        raise ValidationError(REPORT_TOO_LONG)
    return combined


def _lock() -> None:
    """Un seul changement de la liste à la fois (fin de la transaction : verrou rendu)."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [LOCK_NAMESPACE, LOCK_PHRASES])


def _check_room() -> None:
    if StockPhrase.objects.filter(active=True).count() >= MAX_ACTIVE:
        raise ValidationError(TOO_MANY)


def _journal(action: str, phrase, *, actor, field="", old="", new="") -> None:
    record(
        action,
        actor=actor,
        object_type="phrase",
        object_id=phrase.pk,
        field=field,
        old_value=old,
        new_value=new,
    )


@transaction.atomic
def create(text, *, actor) -> StockPhrase:
    text = clean_text(text)
    _lock()
    _check_room()
    last = StockPhrase.objects.aggregate(last=Max("position"))["last"] or 0
    phrase = StockPhrase.objects.create(text=text, position=last + 1)
    _journal("phrase.create", phrase, actor=actor, field="text", new=text)
    return phrase


@transaction.atomic
def update(phrase_id: int, text, *, actor) -> bool:
    """Nouveau texte de la phrase ; faux s'il est inchangé. Les textes écrits ne changent pas."""
    text = clean_text(text)
    _lock()
    phrase = StockPhrase.objects.get(pk=phrase_id)
    if phrase.text == text:
        return False
    old, phrase.text = phrase.text, text
    phrase.save(update_fields=["text"])
    _journal("phrase.update", phrase, actor=actor, field="text", old=old, new=text)
    return True


@transaction.atomic
def move(phrase_id: int, direction: str, *, actor) -> bool:
    """Échange la phrase avec sa voisine du dessus ou du dessous ; faux en bout de liste.
    Les rangs sont d'abord renumérotés (1, 2, 3…) : jamais deux phrases au même rang."""
    if direction not in (UP, DOWN):
        raise ValidationError("Direction inconnue.")
    _lock()
    phrases = list(StockPhrase.objects.order_by("position", "pk"))
    index = next(number for number, phrase in enumerate(phrases) if phrase.pk == phrase_id)
    other = index - 1 if direction == UP else index + 1
    if not 0 <= other < len(phrases):
        return False
    phrases[index], phrases[other] = phrases[other], phrases[index]
    changed = []
    for position, phrase in enumerate(phrases, start=1):
        if phrase.position != position:
            phrase.position = position
            changed.append(phrase)
    StockPhrase.objects.bulk_update(changed, ["position"])
    moved = phrases[other]
    _journal("phrase.move", moved, actor=actor, field="position", old=index + 1, new=other + 1)
    return True


@transaction.atomic
def set_active(phrase_id: int, value: bool, *, actor) -> bool:
    """Désactive ou réactive la phrase ; faux si rien ne change. Réactiver respecte la limite."""
    _lock()
    phrase = StockPhrase.objects.get(pk=phrase_id)
    if phrase.active == value:
        return False
    if value:
        _check_room()
    phrase.active = value
    phrase.save(update_fields=["active"])
    _journal("phrase.reactivate" if value else "phrase.deactivate", phrase, actor=actor)
    return True
