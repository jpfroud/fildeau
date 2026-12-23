"""Demandeur d'un bon : la régie du répertoire reconnue à son expéditeur ou à son nom (FR-010,
D-173), une personne connue par son adresse e-mail (R04-6), et les noms qui désignent celui qui a
écrit (R03-3, D-750) : l'auteur, quand le bureau a transféré l'e-mail (R04-5)."""

import re
from dataclasses import dataclass

from django.contrib.auth import get_user_model

from apps.directory import normalize
from apps.directory.models import Requester, RequesterKind

from .body import Message
from .models import MailboxState, ProposedFrom, SenderMemory
from .words import LEGAL_FORMS, MAX_TEXT, MIN_NAME

# Messageries publiques : leur domaine ne désigne pas une régie (R5).
PUBLIC_DOMAINS = frozenset({
    "aol.com", "bluemail.ch", "bluewin.ch", "free.fr", "gmail.com", "gmx.ch", "gmx.com",
    "gmx.de", "gmx.net", "googlemail.com", "hispeed.ch", "hotmail.ch", "hotmail.com",
    "hotmail.fr", "icloud.com", "ik.me", "laposte.net", "live.com", "mac.com", "mail.com",
    "me.com", "msn.com", "netplus.ch", "orange.fr", "outlook.com", "outlook.fr", "pm.me",
    "proton.me", "protonmail.ch", "protonmail.com", "sunrise.ch", "swissonline.ch",
    "tutanota.com", "vtxnet.ch", "wanadoo.fr", "web.de", "yahoo.com", "yahoo.fr",
    "yandex.com",
})  # fmt: skip


def own_domain(address: str) -> str:
    """Domaine d'une adresse e-mail, s'il est à quelqu'un ; vide pour une messagerie publique."""
    domain = address.rsplit("@", 1)[1].lower() if "@" in address else ""
    return "" if domain in PUBLIC_DOMAINS else domain


def writer_names(sender: str, sender_name: str, message: Message) -> list[str]:
    """Noms de ceux qui ont écrit : l'expéditeur et, s'il transfère, l'auteur du message."""
    names = names_of(sender_name, sender)
    return [*names, *names_of(message.writer_name, message.writer)]


def names_of(sender_name: str, sender: str) -> list[str]:
    """Noms qui désignent celui qui a écrit : son nom affiché (deux mots au moins) et celui de son
    domaine (« regie-exemple.test » : « regie-exemple »)."""
    names = [part for part in re.split(r"[,;|()/]| - ", sender_name) if len(part.split()) > 1]
    if domain := own_domain(sender):
        names.append(domain.rsplit(".", 1)[0].rsplit(".", 1)[-1])
    return names


# Celui qui a écrit -------------------------------------------------------------------------


@dataclass(frozen=True)
class Author:
    address: str = ""
    name: str = ""


def is_internal(address: str) -> bool:
    """Une adresse de l'entreprise : celle de la boîte des bons, son domaine (sauf une messagerie
    publique), ou celle d'une personne de Fildeau. Elle ne désigne jamais un demandeur."""
    if "@" not in address:
        return False
    box = MailboxState.objects.filter(id=1).values_list("address", flat=True).first() or ""
    if address == box or (own_domain(address) and own_domain(address) == own_domain(box)):
        return True
    return get_user_model().objects.filter(email__iexact=address).exists()


def authors(sender: str, sender_name: str, message: Message) -> list[Author]:
    """Qui a pu écrire, le plus sûr d'abord : l'expéditeur, sauf quelqu'un de l'entreprise, puis
    l'auteur du message transféré (R04-5)."""
    found = [Author(sender, sender_name), Author(message.writer, message.writer_name)]
    return [one for one in found if one.address and not is_internal(one.address)]


# Régie -----------------------------------------------------------------------------------


def _regies():
    return Requester.objects.filter(kind=RequesterKind.REGIE)


def _single(queryset) -> Requester | None:
    found = list(queryset.order_by("pk")[:2])
    return found[0] if len(found) == 1 else None


def from_sender(sender: str) -> tuple[Requester | None, str]:
    """La régie d'une adresse e-mail : retenue, la même que sa fiche, ou son domaine ; pour les
    autres demandeurs, seulement la même adresse que leur fiche (R04-6)."""
    if not sender or "@" not in sender:
        return None, ""
    memory = (
        SenderMemory.objects.filter(address=sender, ambiguous=False)
        .select_related("requester")
        .first()
    )
    if memory and memory.requester.kind == RequesterKind.REGIE:
        return memory.requester, ProposedFrom.SENDER
    if found := _single(_regies().filter(email__iexact=sender)):
        return found, ProposedFrom.EMAIL
    if found := _single(Requester.objects.filter(email__iexact=sender)):
        return found, ProposedFrom.EMAIL
    domain = own_domain(sender)
    if domain and (found := _single(_regies().filter(email__iendswith=f"@{domain}"))):
        return found, ProposedFrom.DOMAIN
    return None, ""


def _keys(name_key: str) -> set[str]:
    keys = {name_key}
    words = name_key.split()
    while len(words) > 1 and words[-1] in LEGAL_FORMS:
        words = words[:-1]
        keys.add(" ".join(words))
    return {key for key in keys if len(key) >= MIN_NAME}


def from_text(text: str) -> Requester | None:
    """Nom normalisé d'une régie du répertoire trouvé dans le texte, le plus long d'abord."""
    haystack = f" {normalize.text(text[:MAX_TEXT])} "
    if haystack.isspace():
        return None
    best: tuple[int, int] | None = None  # (longueur, régie)
    tie = False
    for pk, name_key in _regies().values_list("pk", "name_key"):
        for key in _keys(name_key):
            if f" {key} " not in haystack:
                continue
            if best is None or len(key) > best[0]:
                best, tie = (len(key), pk), False
            elif len(key) == best[0] and pk != best[1]:
                tie = True
    if best is None or tie:
        return None
    return Requester.objects.get(pk=best[1])
