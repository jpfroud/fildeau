"""Propositions tirées d'un bon : régie, référence et adresse de l'immeuble (FR-010, FR-011,
D-173) ; contact sur place, son téléphone, l'étage et le problème (spéc. 026, D-444).

Une proposition n'est qu'un préremplissage : le bureau vérifie et corrige toujours dans le
formulaire. Le texte lu n'est jamais gardé (FR-013). Chaque lecteur a son module : l'adresse
(``places``), le contact, le téléphone et l'étage (``people``), le problème (``problems``), sur
des lignes préparées une fois (``words``). Le texte du PDF passe en premier, la partie du message
du corps de l'e-mail complète ce qu'il n'écrit pas (D-447) ; en cas de doute (deux valeurs
différentes), rien n'est proposé (FR-003).
"""

import re
from dataclasses import dataclass

from apps.directory import normalize
from apps.directory.models import Building, Requester, RequesterKind

from .body import KEPT, clean, message_part
from .models import ProposedFrom, ReadFrom, SenderMemory
from .people import (
    MAX_PHONES,
    Contact,
    concierge_beside,
    joined,
    main_contact,
    phones_of,
    same_person,
    written_floor,
)
from .places import Address, addresses_in, choose_address
from .problems import problem_in
from .words import MAX_TEXT, Lines, lines_of

MIN_NAME = 4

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
# Formes juridiques en fin de nom : « Régie du Lac SA » est aussi trouvée écrite « Régie du Lac ».
LEGAL_FORMS = ("sa", "sarl", "ag", "gmbh", "snc", "cie")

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


# Ensemble --------------------------------------------------------------------------------


def propose(text: str, sender: str = "", body: str = "") -> Proposal:
    """Propositions d'un bon : texte du PDF d'abord, partie du message du corps ensuite.

    Régie (expéditeur retenu, adresse, domaine, nom lu), référence et adresse (spéc. 009) ;
    contact sur place, téléphone, étage et problème avec leur provenance (spéc. 026). Le corps
    n'est donné que pour un e-mail qui n'apporte que ce bon (D-447, D-449)."""
    message = message_part(clean(body, MAX_TEXT)[0]) if body else ""
    lines, message_lines = lines_of(text), lines_of(message)
    requester, provenance = _from_sender(sender)
    if requester is None:
        for source, source_lines in ((text, lines), (message, message_lines)):
            if source_lines and (requester := _from_text(source)):
                provenance = ProposedFrom.TEXT
                break
    proposal = Proposal(requester=requester, proposed_from=provenance)
    proposal.reference = reference_in(lines) or reference_in(message_lines)
    proposal.address = choose_address(addresses_in(lines), requester) or choose_address(
        addresses_in(message_lines), requester
    )
    if proposal.address:
        proposal.building = Building.objects.filter(normalized_key=proposal.address.key).first()
    _read_four(proposal, Lines.of(lines), Lines.of(message_lines), requester)
    proposal.problem, proposal.problem_from = problem_in(text), ReadFrom.PDF
    if not proposal.problem:
        proposal.problem, proposal.problem_from = problem_in(message), ReadFrom.EMAIL
    return proposal


def _read_four(proposal: Proposal, pdf: Lines, mail: Lines, requester) -> None:
    """Contact, téléphone et étage : ceux du PDF ; ceux du corps pour ce que le PDF n'écrit
    pas du tout (une valeur douteuse du PDF n'est pas complétée, R5)."""
    contact, written = main_contact(pdf)
    mail_contact, _ = main_contact(mail)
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
            numbers, source = phones_of(mail, holder, requester, in_mail), ReadFrom.EMAIL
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
        return True, Contact(contact.name, contact.role, contact.group)
    return same_person(contact, mail_contact), mail_contact
