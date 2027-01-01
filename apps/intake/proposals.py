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

from . import newcomers
from .body import KEPT, Message, clean, read_message
from .models import ProposedFrom, ReadFrom
from .newcomers import NOBODY, Newcomer
from .people import (
    MAX_PHONES,
    Contact,
    concierge_beside,
    elsewhere,
    joined,
    main_contact,
    phones_of,
    same_name,
    same_person,
    written_floor,
    written_lodging,
)
from .places import Address, Choice, read_addresses
from .problems import Screen, letter_in, problem_in, told_in
from .quoted import is_reply
from .requesters import Author, authors, from_sender, from_text, writer_names
from .urgency import is_urgent
from .words import MAX_TEXT, Lines, lines_of, prepared, work_part

_REFERENCE = re.compile(
    r"\b(?:bons? (?:de (?:travail|travaux|commande)|d['’](?:intervention|ordre))|"
    r"ordres? de (?:travail|travaux|service)|commandes? de travaux|mandat|"
    r"n[°º] (?:de|du) (?:bon|mandat|commande)|no (?:de|du) (?:bon|mandat|commande)|bon n[°º]|"
    r"bon no|ordre n[°º]|ordre no|n[°º] d['’]ordre|r[ée]f[ée]rence|r[ée]f|commande n[°º]|"
    r"commande no|bon(?= bt[ -]?\d)|bt(?!-?\d))\.?"
    r"(?: (?:client|r[ée]gie|du bon|de l['’]ordre|de commande|interne|dossier))?"
    r"(?: ?(?:n[°º]|no|nr|num[ée]ro|#))?[ :.#-]{0,3}"
    r"([a-z0-9][a-z0-9/.-]{1,28}[a-z0-9])(?![a-z0-9/-])",
    re.IGNORECASE,
)


# « BT-2026-0304 » seul : la référence, préfixe compris ; une date n'en est pas une.
_BON_NUMBER = re.compile(r"\b(bt[-_]?\d[a-z0-9/._-]{1,28}[a-z0-9])(?![a-z0-9/-])", re.IGNORECASE)
_A_DATE = re.compile(r"\d{1,2}[./-]\d{1,2}[./-](?:\d{2}|\d{4})")
# Une année n'est pas un numéro (D-899) ; « 2026 - 118 » et « 4500 123 456 » se lisent entiers.
_A_YEAR = re.compile(r"(?:19|20)\d{2}")
_AFTER_A_YEAR = re.compile(r" ?[-/] ?\d{1,6}(?![\w./-])")
_GROUPS = re.compile(r"(?: (?!0\d\d \d{3} \d\d \d\d)\d{2,3})+(?! ?[a-z\d./-])", re.IGNORECASE)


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
    address_from: str = ""
    lodging: str = ""
    urgent: bool = False
    # Demandeur lu mais absent du répertoire (R01-7, R04-6).
    newcomer: Newcomer = NOBODY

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
            "address_read_from": self.address_from if address else "",
            "proposed_addresses": [other.as_dict() for other in self.other_addresses],
            "read_requester_name": self.newcomer.name[:200],
            "read_requester_kind": self.newcomer.kind,
            "read_requester_phone": self.newcomer.phone[:MAX_PHONES],
            "read_requester_email": self.newcomer.email[:254],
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
            "proposed_lodging": self.lodging[:100],
            "urgent": self.urgent,
            "proposed_problem": problem,
            "problem_read_from": self.problem_from if problem else "",
        }


# Référence -------------------------------------------------------------------------------


def _whole(token: str, rest: str) -> str:
    """Le numéro entier, lu avec ce qui le suit ; vide pour une année seule ou un téléphone."""
    if _A_YEAR.fullmatch(token):
        number = _AFTER_A_YEAR.match(rest)
        return token + number.group().replace(" ", "") if number else ""
    if token.isdigit() and (groups := _GROUPS.match(rest)):
        return "" if token.startswith("0") else token + groups.group()
    return token


def reference_in(lines: list[str]) -> str:
    """Numéro du bon : derrière « Bon de travail », « Ordre de travaux n° », « Référence »…, sinon
    « BT-2026-0304 » seul. Une date n'en est pas un."""
    for pattern in (_REFERENCE, _BON_NUMBER):
        for line in lines:
            for match in pattern.finditer(line):
                token = match.group(1)
                if not any(char.isdigit() for char in token) or _A_DATE.fullmatch(token):
                    continue
                if whole := _whole(token, line[match.end() :]):
                    return whole
    return ""


# Adresse et immeuble ---------------------------------------------------------------------


def _starts_with(text: str, name: str) -> bool:
    words, start = normalize.address_tokens(text), normalize.address_tokens(name)
    return bool(start) and words[: len(start)] == start


def located(address: Address) -> tuple[Address, Building | None]:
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


def propose(
    text: str,
    sender: str = "",
    body: str = "",
    *,
    sender_name: str = "",
    subject: str = "",
    rank: int = 0,
) -> Proposal:
    """Propositions d'un bon : texte du PDF d'abord, partie du message du corps ensuite.

    Demandeur (expéditeur retenu, adresse, domaine, nom lu), référence et adresse (spéc. 009) ;
    contact sur place, téléphone, étage et problème avec leur provenance (spéc. 026). Le corps
    n'est donné que pour un e-mail qui n'apporte que ce bon (D-447, D-746) ; transféré par le
    bureau, c'est le message transféré qui est lu, et son auteur qui compte (R04-5). ``rank`` :
    la demande à lire dans un e-mail qui en écrit plusieurs (R04-7), la première d'abord."""
    message = message_of(body, subject, sender_name)
    pdf, mail = prepared(work_part(text)), prepared(message.text)
    writers = authors(sender, sender_name, message)
    requester, provenance = _requester(writers, (text, message.text, message.signature))
    proposal = Proposal(requester=requester, proposed_from=provenance)
    proposal.reference = (
        reference_in(pdf.lines)
        or reference_in(lines_of(text))
        or reference_in(mail.lines)
        or reference_in([subject])
    )
    regie = requester if requester and requester.kind != RequesterKind.PARTICULIER else None
    mail = _read_address(proposal, pdf, mail, regie, rank)
    _read_four(proposal, pdf, mail, requester)
    proposal.urgent = any(map(is_urgent, (Lines.of(lines_of(subject)), pdf, mail)))
    if requester is None:
        _read_newcomer(proposal, pdf, message, writers[0] if writers else Author())
    screen = Screen.of(regie, writer_names(sender, sender_name, message))
    proposal.problem = problem_in(pdf, screen) or told_in(letter_in(pdf), screen)
    proposal.problem_from = ReadFrom.PDF
    if not proposal.problem:
        proposal.problem = problem_in(mail, screen) or told_in(mail, screen)
        proposal.problem_from = ReadFrom.EMAIL
    return proposal


def message_of(body: str, subject: str = "", sender_name: str = "") -> Message:
    """Ce qu'un e-mail dit lui-même : le message transféré d'un transfert, jamais celui qu'une
    réponse cite (R04-5)."""
    if not body:
        return Message()
    text, _ = clean(body, MAX_TEXT)
    return read_message(text, reply=is_reply(subject), signer=sender_name)


def _requester(writers: list[Author], texts) -> tuple[Requester | None, str]:
    """Demandeur connu : celui de l'adresse de qui a écrit, sinon la régie nommée dans le bon, le
    message ou sa signature."""
    for writer in writers:
        requester, provenance = from_sender(writer.address)
        if requester is not None:
            return requester, provenance
    for source in texts:
        if source.strip() and (requester := from_text(source)):
            return requester, ProposedFrom.TEXT
    return None, ""


def _read_newcomer(proposal: Proposal, pdf: Lines, message: Message, author: Author) -> None:
    """Demandeur absent du répertoire (R01-7, R04-6) : la régie en tête du bon, sinon celle qui a
    écrit ; sinon un client privé, dont l'adresse est aussi lue sous sa signature."""
    site = current_settings()
    found = newcomers.on_bon(pdf, site.company_name if site else "")
    if found is NOBODY:
        found = newcomers.in_mail(author, message)
    elif not found.email and newcomers.in_mail(author, Message()).name:
        found = replace(found, email=author.address)
    if found is NOBODY and not pdf.lines and message.text:
        found = newcomers.private_client(author, message, proposal.contact_name)
        if found.kind:
            if same_name(proposal.contact_name, found.name) or not proposal.contact_name:
                proposal.contact_name = proposal.phone = ""  # « C'est le demandeur » (D-735)
            if proposal.address is None and not proposal.other_addresses:
                whole = prepared(f"{message.text}\n\n{message.signature}")
                _read_address(proposal, pdf, whole, None)
    proposal.newcomer = found


def _read_address(proposal: Proposal, pdf: Lines, mail: Lines, requester, rank: int = 0) -> Lines:
    """L'adresse du PDF, sinon celle de l'e-mail. Rend les lignes de l'e-mail à lire ensuite :
    avec deux adresses dans l'e-mail, seulement celles de la demande choisie (R04-7)."""
    site = current_settings()
    names = {
        "company": site.company_name if site else "",
        "regie": requester.name if requester else "",
        "regie_address": requester.address if requester else "",
    }
    choice = read_addresses(pdf, **names)
    proposal.address_from = ReadFrom.PDF
    if choice.address is None and not choice.others:
        choice = read_addresses(mail, mail=True, **names)
        proposal.address_from = ReadFrom.EMAIL
        if len(choice.others) > 1:
            offered = sorted(choice.others, key=lambda address: address.line)
            asked = offered[min(rank, len(offered) - 1)]
            choice = Choice(asked, tuple(offered))
            mail = _demand(mail, offered, asked)
    if choice.address is not None:
        proposal.address, proposal.building = located(choice.address)
    proposal.other_addresses = [located(address)[0] for address in choice.others]
    return mail


# « 1) … », « 2. … », « - … » : le début d'une demande dans un e-mail qui en écrit plusieurs.
_ITEM = re.compile(r"(?:\d{1,2} ?[.)]|[-*•·]) ?\S")


def _demand(mail: Lines, offered: list[Address], asked: Address) -> Lines:
    """Les lignes d'une seule des demandes d'un e-mail (R04-7) : jusqu'au numéro ou à la ligne vide
    qui commence la suivante, sinon jusqu'à l'adresse suivante. Deux adresses sur une ligne : on ne
    sait pas à qui est le reste, tout est lu, et deux noms différents ne donnent rien."""

    def start(address: Address, after: int) -> int:
        for line in range(address.line, after, -1):
            if line in mail.gaps or _ITEM.match(mail.folded[line]):
                return line
        return address.line

    lines = sorted({address.line for address in offered})
    if len(lines) < len(offered):
        return mail
    place = lines.index(asked.line)
    begin = start(asked, lines[place - 1]) if place else 0
    if place + 1 == len(lines):
        return mail.part(begin, len(mail.lines))
    following = next(address for address in offered if address.line == lines[place + 1])
    return mail.part(begin, start(following, asked.line))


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
    proposal.lodging = written_lodging(pdf) or written_lodging(mail)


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


# À l'ouverture d'un bon --------------------------------------------------------------------


def recognise(order) -> None:
    """Le demandeur et l'immeuble ajoutés au répertoire depuis la réception de ce bon (R01-7) : sa
    page et son formulaire les montrent. Rien n'est enregistré : ouvrir une page n'écrit rien."""
    if not order.is_open:
        return
    if order.proposed_requester_id is None:
        message = message_of(order.message_text, order.subject, order.sender_name)
        writers = authors(order.sender, order.sender_name, message)
        texts = (order.read_requester_name, message.text, message.signature)
        order.proposed_requester, order.proposed_from = _requester(writers, texts)
    if order.proposed_building_id is None and order.proposed_street:
        address = Address(
            order.proposed_street,
            order.proposed_number,
            order.proposed_postal_code,
            order.proposed_city,
        )
        order.proposed_building = located(address)[1]
