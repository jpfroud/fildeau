"""Titre proposé pour un bon (recette du 22.12.2026, R03-3, R03-4, D-750).

Le technicien lit ce titre en gros, dans « À venir » et sur sa fiche : il dit le travail, jamais la
régie, une personne, une adresse ni un montant. D'abord la première phrase du problème lu, sinon
l'objet de l'e-mail nettoyé ; s'il n'en reste pas un vrai mot, rien : le bureau l'écrit.
"""

import re

from apps.directory.models import RequesterKind
from apps.interventions.models import MAX_SUBJECT
from apps.interventions.text import headline

from .models import ReceivedOrder, capital, without_reference
from .people import name_spans, phone_spans
from .places import address_spans
from .problems import Screen, is_floor, screened
from .proposals import message_of
from .requesters import writer_names
from .words import fold

# Réponse ou transfert, en tête de l'objet.
_REPLIES = re.compile(r"(?:(?:re|tr|fw|fwd|aw|wg|rv) ?(?:\[\d+\])? ?: ?)+")
# Ce que presque tous les objets disent sans rien dire du travail.
_GENERIC = re.compile(
    r"\b(?:(?:bons?|ordres?|commandes?|mandats?|demandes?|avis|bt) (?:de |d'|du |des )?"
    r"(?:travail|travaux|intervention|depannage|commande|reparation|devis|regie|service)s?|"
    r"(?:nos|vos|votre|notre) ref(?:erence)?s?|bons?|ordres?|commandes?|mandats?|demandes?|"
    r"references?|ref|dossiers?|objet|concerne|n[o°]s?|numeros?|bt|"
    r"(?:tres |c'est |assez )?urgen(?:t|te|ts|tes|ce|ces)|a traiter|rappel|relance|"
    r"nouveaux?|nouvelles?|ci-joint\w*|piece jointe|pieces jointes|en annexe|svp|merci|bonjour)"
    r"(?![a-z])\.?"
)
# Un montant entier, monnaie comprise (« CHF 450.- »).
_COIN = r"(?:chf|sfr|frs?|francs?|eur|euros?)"
_AMOUNT = r"\d[\d'., ]{0,15}-{0,2}"
_PRICE = re.compile(
    rf"(?<![a-z]){_COIN}\b\.? ?{_AMOUNT}|€ ?{_AMOUNT}|"
    rf"(?<![\d'.,]){_AMOUNT} ?(?:€|(?:{_COIN}|ttc|ht)(?![a-z]))|(?<![\d'.,])\d[\d' ]{{0,9}}[.,]-"
)
# Une suite de chiffres et de signes : numéro de dossier, date, heure.
_NUMBER = re.compile(r"(?<![a-z0-9./-])(?=[a-z0-9./-]*\d{2})[a-z0-9./-]{3,}")
_SEPARATOR = re.compile(r"[\x00]+|[,;:|/()\[\]\"«»!?]+| - |^- ?| -$|\. ")
# Petits mots et mots qui ne disent pas le travail à eux seuls.
_EMPTY = frozenset({
    "a", "au", "aux", "avec", "bon", "ce", "cette", "chez", "de", "des", "du", "en", "et", "est",
    "info", "information", "informations", "intervention", "interventions", "la", "le", "les",
    "locataire", "ou", "par", "pour", "probleme", "question", "rdv", "rendez-vous", "sans", "suite",
    "sur", "travail", "travaux", "un", "une", "votre", "vos", "dans", "photo", "photos", "deux",
    "trois", "plusieurs", "message", "mail", "e-mail", "courriel", "document", "documents",
    "appartement", "immeuble", "logement", "adresse", "etage", "technicien", "passage", "visite",
})  # fmt: skip
_EDGE = re.compile(
    r"(?:(?: |^)(?:au|aux|a|dans|chez|de|d'|du|des|le|la|les|sur|et|ou|pour|par|en|"
    r"sis|sise)){1,12}$"
)
_LEAD = re.compile(r"(?:(?:de|d'|du|des|pour|et|ou|au|a|sur|en|concernant) ?)+(?= |\b)")
EDGES = " -–—:/|,;.'’\"«»()[]"


def _says_something(plain: str) -> bool:
    words = re.findall(r"[a-z][a-z'-]+", plain)
    return any(len(word) > 2 and word not in _EMPTY for word in words) and not is_floor(plain)


def _trimmed(text: str) -> str:
    text = text.strip(EDGES)
    if lead := _LEAD.match(fold(text)):
        text = text[lead.end() :].strip(EDGES)
    if edge := _EDGE.search(fold(text)):
        text = text[: edge.start()].strip(EDGES)
    return text


def shortened(text: str) -> str:
    """Au plus 80 caractères, coupé entre deux mots."""
    if len(text) <= MAX_SUBJECT:
        return text
    head = text[: MAX_SUBJECT + 1].rsplit(" ", 1)[0]
    return (head if len(head) <= MAX_SUBJECT else text[:MAX_SUBJECT]).rstrip(EDGES)


def cleaned(subject: str, screen: Screen, *, reference: str = "", names=()) -> str:
    """L'objet d'un e-mail réduit au travail ; vide s'il ne le dit pas. ``names`` : personnes lues
    dans le bon, retirées même sans « Mme » devant."""
    text = " ".join(subject.split())
    if reply := _REPLIES.match(fold(text)):
        text = text[reply.end() :]
    text = without_reference(text, reference)
    folded = fold(text)
    spans = [*address_spans(text, folded), *name_spans(text, folded), *phone_spans(text)]
    for pattern in (_PRICE, _GENERIC, _NUMBER):
        spans += [match.span() for match in pattern.finditer(folded)]
    for name in names:
        for word in re.findall(r"[a-z][a-z'-]{2,}", fold(name)):
            spans += [match.span() for match in re.finditer(rf"\b{re.escape(word)}\b", folded)]
    chars = list(folded)
    for start, end in spans:
        chars[start:end] = "\x00" * (end - start)
    blank = "".join(chars)
    kept: list[str] = []
    position = 0
    for mark in (*_SEPARATOR.finditer(blank), None):
        start, end = position, mark.start() if mark else len(blank)
        position = mark.end() if mark else end
        part = text[start:end]
        if screen.refuses(part, folded[start:end]):
            continue
        part = _trimmed(part)
        if _says_something(fold(part)) and part not in kept:
            kept.append(part)
    return shortened(capital(", ".join(kept)))


def screen_for(order: ReceivedOrder) -> Screen:
    """Ce que le technicien ne doit lire ni dans le titre ni dans la description de ce bon."""
    message = message_of(order.message_text, order.subject, order.sender_name)
    requester = order.proposed_requester
    if requester is not None and requester.kind == RequesterKind.PARTICULIER:
        requester = None  # son adresse est celle des travaux, son nom n'est pas à cacher
    return Screen.of(requester, writer_names(order.sender, order.sender_name, message))


def told_problem(order: ReceivedOrder) -> str:
    """Le problème lu, relu avec la régie reconnue aujourd'hui (un bon lu avant la recette du
    22.12.2026 pouvait garder un montant). Une phrase : elle commence par une majuscule."""
    return capital(screened(order.proposed_problem, screen_for(order)))


def proposed_title(order: ReceivedOrder) -> str:
    """« Objet » de l'intervention : la première phrase du problème, sinon l'objet de l'e-mail
    nettoyé, sinon rien (R03-3)."""
    if problem := told_problem(order):
        return shortened(capital(headline(problem, MAX_SUBJECT - 1)))
    return cleaned(
        order.subject,
        screen_for(order),
        reference=order.proposed_reference,
        names=(order.proposed_contact_name, order.proposed_concierge_name),
    )
