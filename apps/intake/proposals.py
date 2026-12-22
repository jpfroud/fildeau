"""Propositions tirées d'un bon : régie, référence et adresse de l'immeuble (FR-010, FR-011,
D-173) ; contact sur place, son téléphone, l'étage et le problème (spéc. 026, D-444).

Une proposition n'est qu'un préremplissage : le bureau vérifie et corrige toujours dans le
formulaire. Le texte lu n'est jamais gardé (FR-013). Chaque lecteur a son module : l'adresse
(``places``), le contact, le téléphone et l'étage (``people``), le problème (``problems``), sur
des lignes préparées une fois (``words``). Le texte du PDF passe en premier, la partie du message
du corps de l'e-mail complète ce qu'il n'écrit pas (D-447). Ce qui n'est pas sûr n'est pas rempli,
et la page le dit (FR-003 ; recette du 22.12.2026, D-742 à D-745).
"""

import re
from dataclasses import dataclass, field, replace

from apps.core.site_settings import current_settings
from apps.directory import normalize
from apps.directory.models import Building, Requester, RequesterKind

from .body import KEPT, clean, message_part
from .models import ProposedFrom, ReadFrom, SenderMemory
from .people import (
    MAX_PHONES,
    Contact,
    concierge_beside,
    elsewhere,
    joined,
    main_contact,
    phones_of,
    same_person,
    written_floor,
)
from .places import Address, read_addresses
from .problems import Screen, letter_in, problem_in, told_in
from .words import LEGAL_FORMS, MAX_TEXT, MIN_NAME, Lines, lines_of, prepared, work_part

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

_REFERENCE = re.compile(
    r"\b(?:bons? de travail|ordre de travail|n[°º] de bon|no de bon|n[°º] du bon|bon n[°º]|"
    r"bon no|ordre n[°º]|ordre no|n[°º] d['’]ordre|r[ée]f[ée]rence|r[ée]f|commande n[°º]|"
    r"commande no|bt)\.?"
    r"(?: (?:client|r[ée]gie|du bon|de l['’]ordre|de commande|interne|dossier))?"
    r"(?: ?(?:n[°º]|no|nr|num[ée]ro|#))?[ :.#-]{0,3}"
    r"([a-z0-9][a-z0-9/.-]{1,28}[a-z0-9])(?![a-z0-9/-])",
    re.IGNORECASE,
)


@dataclass
class Proposal:
    requester: Requester | None = None
    proposed_from: str = ""
    reference: str = ""
    address: Address | None = None
    building: Building | None = None
    # Plusieurs adresses possibles : chacune en un toucher (R01-1, R04-7) ; vide si une est sûre.
    other_addresses: list[Address] = field(default_factory=list)
    contact_name: str = ""
    contact_role: str = ""
    contact_from: str = ""
    # Concierge nommé en plus du contact (demande A10, D-618) : nom, téléphone, provenance.
    concierge_name: str = ""
    concierge_phone: str = ""
    concierge_from: str = ""
    phone: str = ""
    phone_from: str = ""
    floor: str = ""
    floor_from: str = ""
    problem: str = ""
    problem_from: str = ""

    def fields(self) -> dict:
        """Valeurs des colonnes « proposed_* » et des provenances d'un bon reçu ; chaque valeur
        tient dans sa colonne (un téléphone trop long n'est pas coupé : rien n'est proposé)."""
        address = self.address
        name = self.contact_name[:200]
        phone = self.phone if len(self.phone) <= MAX_PHONES else ""
        floor = self.floor[:50]
        problem = self.problem[:KEPT]
        concierge = self.concierge_name[:200]
        concierge_phone = self.concierge_phone if len(self.concierge_phone) <= MAX_PHONES else ""
        return {
            "proposed_requester": self.requester,
            "proposed_from": self.proposed_from if self.requester else "",
            "proposed_reference": self.reference[:100],
            "proposed_street": address.street[:200] if address else "",
            "proposed_number": address.number[:20] if address else "",
            "proposed_postal_code": address.postal_code if address else "",
            "proposed_city": address.city[:100] if address else "",
            "proposed_building": self.building,
            "proposed_contact_name": name,
            "proposed_contact_role": self.contact_role if name else "",
            "contact_read_from": self.contact_from if name else "",
            "proposed_contact_phone": phone,
            "phone_read_from": self.phone_from if phone else "",
            "proposed_concierge_name": concierge,
            "proposed_concierge_phone": concierge_phone if concierge else "",
            "concierge_read_from": self.concierge_from if concierge else "",
            "proposed_floor": floor,
            "floor_read_from": self.floor_from if floor else "",
            "proposed_problem": problem,
            "problem_read_from": self.problem_from if problem else "",
        }


# Régie -----------------------------------------------------------------------------------


def _regies():
    return Requester.objects.filter(kind=RequesterKind.REGIE)


def _single(queryset) -> Requester | None:
    found = list(queryset.order_by("pk")[:2])
    return found[0] if len(found) == 1 else None


def _from_sender(sender: str) -> tuple[Requester | None, str]:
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
    domain = sender.rsplit("@", 1)[1]
    if (
        domain
        and domain not in PUBLIC_DOMAINS
        and (found := _single(_regies().filter(email__iendswith=f"@{domain}")))
    ):
        return found, ProposedFrom.DOMAIN
    return None, ""


def _keys(name_key: str) -> set[str]:
    keys = {name_key}
    words = name_key.split()
    while len(words) > 1 and words[-1] in LEGAL_FORMS:
        words = words[:-1]
        keys.add(" ".join(words))
    return {key for key in keys if len(key) >= MIN_NAME}


def _from_text(text: str) -> Requester | None:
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


# Référence -------------------------------------------------------------------------------


def reference_in(lines: list[str]) -> str:
    for line in lines:
        for match in _REFERENCE.finditer(line):
            token = match.group(1)
            if any(char.isdigit() for char in token):
                return token
    return ""


# Adresse et immeuble ---------------------------------------------------------------------


def _starts_with(text: str, name: str) -> bool:
    words, start = normalize.address_tokens(text), normalize.address_tokens(name)
    return bool(start) and words[: len(start)] == start


def _located(address: Address) -> tuple[Address, Building | None]:
    """L'adresse avec la localité du répertoire pour ce NPA (R04-1) et l'immeuble connu ; sans
    NPA, l'immeuble connu s'il est le seul à porter cette rue et ce numéro (R04-3)."""
    known = Building.objects.order_by("pk")
    if address.postal_code:
        cities = known.filter(postal_code=address.postal_code).order_by("city")
        names = cities.values_list("city", flat=True).distinct()
        text = address.tail or address.city
        if name := max((n for n in names if _starts_with(text, n)), key=len, default=""):
            address = replace(address, city=name)
        if building := known.filter(normalized_key=address.key).first():
            return address, building
        key = normalize.building_key(address.street, address.number, address.postal_code, "")
    else:
        key = address.street_key
    same = [
        building
        for building in known.filter(normalized_key__startswith=f"{key} ")[:20]
        if address.postal_code or building.normalized_key[len(key) + 1 :][:4].isdigit()
    ]
    if len(same) != 1:
        return address, None
    found = same[0]
    if address.postal_code:
        return replace(address, city=found.city), found
    return (
        replace(
            address,
            street=found.street,
            number=found.number,
            postal_code=found.postal_code,
            city=found.city,
        ),
        found,
    )


# Ensemble --------------------------------------------------------------------------------


def propose(text: str, sender: str = "", body: str = "") -> Proposal:
    """Propositions d'un bon : texte du PDF d'abord, partie du message du corps ensuite.

    Régie (expéditeur retenu, adresse, domaine, nom lu), référence et adresse (spéc. 009) ;
    contact sur place, téléphone, étage et problème avec leur provenance (spéc. 026). Le corps
    n'est donné que pour un e-mail qui n'apporte que ce bon (D-447, D-449)."""
    message = message_part(clean(body, MAX_TEXT)[0]) if body else ""
    pdf, mail = prepared(work_part(text)), prepared(message)
    requester, provenance = _from_sender(sender)
    if requester is None:
        for source in (text, message):
            if source.strip() and (requester := _from_text(source)):
                provenance = ProposedFrom.TEXT
                break
    proposal = Proposal(requester=requester, proposed_from=provenance)
    proposal.reference = (
        reference_in(pdf.lines) or reference_in(lines_of(text)) or reference_in(mail.lines)
    )
    mail = _read_address(proposal, pdf, mail, requester)
    _read_four(proposal, pdf, mail, requester)
    screen = Screen(
        [requester.name] if requester else [],
        requester.phone if requester else "",
        requester.address if requester else "",
    )
    proposal.problem = problem_in(pdf, screen) or told_in(letter_in(pdf), screen)
    proposal.problem_from = ReadFrom.PDF
    if not proposal.problem:
        proposal.problem = problem_in(mail, screen) or told_in(mail, screen)
        proposal.problem_from = ReadFrom.EMAIL
    return proposal


def _read_address(proposal: Proposal, pdf: Lines, mail: Lines, requester) -> Lines:
    """L'adresse du PDF, sinon celle de l'e-mail. Rend les lignes de l'e-mail à lire ensuite :
    avec deux adresses dans l'e-mail, seulement celles de la première demande (R04-7)."""
    site = current_settings()
    names = {
        "company": site.company_name if site else "",
        "regie": requester.name if requester else "",
        "regie_address": requester.address if requester else "",
    }
    choice = read_addresses(pdf, **names)
    if choice.address is None and not choice.others:
        choice = read_addresses(mail, mail=True, **names)
        if choice.address is not None and len(choice.others) > 1:
            after = [a.line for a in choice.others if a.line > choice.address.line]
            mail = mail.part(0, min(after)) if after else mail
    if choice.address is not None:
        proposal.address, proposal.building = _located(choice.address)
    proposal.other_addresses = [_located(address)[0] for address in choice.others]
    return mail


def _read_four(proposal: Proposal, pdf: Lines, mail: Lines, requester) -> None:
    """Contact, téléphone et étage : ceux du PDF ; ceux du corps pour ce que le PDF n'écrit
    pas du tout (une valeur douteuse du PDF n'est pas complétée, R5)."""
    contact, written = main_contact(pdf)
    mail_contact, _ = main_contact(mail, mail=True)
    chosen, source = (contact, ReadFrom.PDF) if written else (mail_contact, ReadFrom.EMAIL)
    if chosen is not None:
        proposal.contact_name, proposal.contact_role = chosen.name, chosen.role
        proposal.contact_from = source
    concierge, concierge_from = concierge_beside(pdf, mail, chosen)
    in_pdf = (concierge,) if concierge is not None and concierge_from == ReadFrom.PDF else ()
    in_mail = (concierge,) if concierge is not None and concierge_from == ReadFrom.EMAIL else ()
    if concierge is not None:
        text = pdf if in_pdf else mail
        # L'autre contact lu dans le même texte que le concierge, même s'il n'est pas celui
        # qu'on propose : jamais son numéro (revue de recette-corrections, n° 2).
        other = contact if concierge_from == ReadFrom.PDF else mail_contact
        beside = (other,) if other is not None and not same_person(other, concierge) else ()
        proposal.concierge_name, proposal.concierge_from = concierge.name, concierge_from
        proposal.concierge_phone = joined(phones_of(text, concierge, requester, beside))
    numbers, source = phones_of(pdf, contact, requester, in_pdf), ReadFrom.PDF
    if not numbers and mail.lines:
        allowed, holder = _body_phone_holder(contact, written, mail_contact)
        if allowed:
            numbers = phones_of(mail, holder, requester, in_mail, mail=True)
            source = ReadFrom.EMAIL
    if phone := joined(numbers):
        proposal.phone, proposal.phone_from = phone, source
    floor, written = written_floor(pdf)
    source = ReadFrom.PDF
    if not written:
        floor, source = written_floor(mail)[0], ReadFrom.EMAIL
    if floor:
        proposal.floor, proposal.floor_from = floor, source


def _body_phone_holder(contact, written: bool, mail_contact) -> tuple[bool, Contact | None]:
    """Contact dont le téléphone peut venir du corps : celui du corps si le PDF n'en écrit pas
    ou écrit le même ; celui du PDF (son groupe de mots) si le corps n'en nomme pas ; jamais le
    téléphone d'un autre contact ni d'un contact douteux (R5)."""
    if not written:
        return True, mail_contact
    if contact is None:
        return False, None
    if mail_contact is None:
        return True, elsewhere(contact)
    return same_person(contact, mail_contact), mail_contact
