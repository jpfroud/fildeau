"""Propositions tirées d'un bon : régie, référence et adresse de l'immeuble (FR-010, FR-011, D-173).

Une proposition n'est qu'un préremplissage : le bureau vérifie et corrige toujours dans le
formulaire. Le texte lu n'est jamais gardé (FR-013). Les expressions régulières n'ont pas de
répétitions imbriquées et travaillent ligne par ligne, espaces réduits, sur un texte coupé à
50 000 caractères : l'analyse reste rapide même sur un texte fabriqué exprès (R12).
"""

import re
from dataclasses import dataclass

from apps.directory import normalize
from apps.directory.models import Building, Requester, RequesterKind

from .models import ProposedFrom, SenderMemory

MAX_TEXT = 50_000
MAX_LINE = 500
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
_STREET = re.compile(
    r"\b((?:rue|avenue|av|chemin|ch|chem|route|rte|boulevard|bd|boul|place|pl|quai|"
    r"promenade|prom|all[ée]e|impasse|imp|passage|sentier|ruelle|rampe|square|esplanade|"
    r"cours|clos|parc|voie|mont[ée]e|faubourg|fbg|cit[ée]|carrefour)\.? [^\d,;:()]{1,60}?)"
    r",? (\d{1,4}(?: ?(?:bis|ter|[a-z]))?)\b",
    re.IGNORECASE,
)
_PLACE = re.compile(
    r"(?<![\d-])(?:ch-)?([1-9]\d{3}) ([^\W\d_][\w'’.-]*(?: [^\W\d_][\w'’.-]*){0,3})", re.I
)
# NPA cherché juste après le numéro de la rue (ou au début de la ligne suivante).
PLACE_WINDOW = 60
_PLACE_STOP = frozenset({"tel", "tél", "téléphone", "telephone", "fax", "e-mail", "email",
                         "www", "case", "cp", "suisse", "switzerland"})  # fmt: skip
NEAR_WORDS = frozenset({
    "immeuble", "adresse", "lieu", "objet", "concerne", "batiment", "logement", "appartement",
})  # fmt: skip


@dataclass
class Address:
    street: str
    number: str
    postal_code: str
    city: str
    near: bool = False

    @property
    def key(self) -> str:
        return normalize.building_key(self.street, self.number, self.postal_code, self.city)


@dataclass
class Proposal:
    requester: Requester | None = None
    proposed_from: str = ""
    reference: str = ""
    address: Address | None = None
    building: Building | None = None

    def fields(self) -> dict:
        """Valeurs des colonnes « proposed_* » d'un bon reçu."""
        address = self.address
        return {
            "proposed_requester": self.requester,
            "proposed_from": self.proposed_from if self.requester else "",
            "proposed_reference": self.reference[:100],
            "proposed_street": address.street[:200] if address else "",
            "proposed_number": address.number[:20] if address else "",
            "proposed_postal_code": address.postal_code if address else "",
            "proposed_city": address.city[:100] if address else "",
            "proposed_building": self.building,
        }


def lines_of(text: str) -> list[str]:
    """Lignes non vides, espaces réduits à une seule, coupées : base de toutes les analyses."""
    lines = (" ".join(line.split())[:MAX_LINE] for line in str(text or "")[:MAX_TEXT].splitlines())
    return [line for line in lines if line]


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


# Adresse ---------------------------------------------------------------------------------


def _place(text: str) -> tuple[str, str] | None:
    match = _PLACE.search(text)
    if match is None:
        return None
    words = []
    for word in match.group(2).split():
        if normalize.text(word) in _PLACE_STOP or word.casefold() in _PLACE_STOP:
            break
        words.append(word)
    city = " ".join(words).strip(" .,-")
    return (match.group(1), city) if city else None


def addresses_in(lines: list[str]) -> list[Address]:
    """Adresses suisses « <voie> <nom> <numéro> », NPA et localité sur la ligne ou la suivante."""
    found = []
    for index, line in enumerate(lines):
        for match in _STREET.finditer(line):
            place = _place(line[match.end() : match.end() + PLACE_WINDOW])
            if place is None and index + 1 < len(lines):
                place = _place(lines[index + 1][:PLACE_WINDOW])
            if place is None:
                continue
            nearby = normalize.text(" ".join(lines[max(0, index - 1) : index + 1])).split()
            found.append(
                Address(
                    street=" ".join(match.group(1).split()).strip(" ,"),
                    number=match.group(2).replace(" ", ""),
                    postal_code=place[0],
                    city=place[1],
                    near=bool(NEAR_WORDS.intersection(nearby)),
                )
            )
    return found


def _requester_keys(requester: Requester | None) -> set[str]:
    if requester is None or not requester.address:
        return set()
    return {address.key for address in addresses_in(lines_of(requester.address))}


def choose_address(addresses: list[Address], requester: Requester | None) -> Address | None:
    """L'adresse de l'immeuble avant celle de la régie (FR-011) : d'abord près des mots
    « immeuble », « adresse », « objet »… ; jamais l'adresse de la régie proposée."""
    excluded = _requester_keys(requester)
    candidates = [address for address in addresses if address.key not in excluded]
    near = [address for address in candidates if address.near]
    return (near or candidates or [None])[0]


# Ensemble --------------------------------------------------------------------------------


def propose(text: str, sender: str = "") -> Proposal:
    """Régie (expéditeur retenu, adresse, domaine, nom lu), référence et adresse proposées."""
    requester, provenance = _from_sender(sender)
    lines = lines_of(text)
    if requester is None and lines and (requester := _from_text(text)):
        provenance = ProposedFrom.TEXT
    proposal = Proposal(requester=requester, proposed_from=provenance)
    if not lines:
        return proposal
    proposal.reference = reference_in(lines)
    proposal.address = choose_address(addresses_in(lines), requester)
    if proposal.address:
        proposal.building = Building.objects.filter(normalized_key=proposal.address.key).first()
    return proposal
