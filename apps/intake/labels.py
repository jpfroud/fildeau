"""Mots des champs d'un bon (« Immeuble », « Locataire », « Travaux demandés ») : une seule liste
pour les tableaux d'un e-mail, dont chaque ligne est « mot, valeur », et pour les PDF dont le mot
est seul sur sa ligne et la valeur dessous (R01-10).

Expressions sur du texte plié (``words.fold`` : minuscules sans accents, un signe pour un signe).
"""

import re

_OF = r"(?:(?:de|du|des|d') ?(?:l'|la )?)"
PROBLEM = (
    r"(?:description(?: (?:du probleme|des travaux|du defaut|de la panne|de l'intervention|"
    r"de la demande))?|detail des travaux|probleme(?: (?:signale|constate|annonce))?|"
    r"nature (?:des travaux|du probleme|de l'intervention)|"
    r"travaux(?: (?:demandes?|a (?:effectuer|executer|faire|realiser|prevoir)|souhaites?))?|"
    r"intervention demandee|motif(?: de (?:l'intervention|la demande))?|"
    r"defaut(?: (?:constate|signale))?|derangement|panne|constat)"
)
PHONE = (
    r"(?:(?:n[o°]s?|numeros?) (?:de )?)?(?:telephones?|tels?|natels?|mobiles?|portables?|gsm)"
    r"(?:\.? (?:(?:du |de la )?(?:locataire|concierge|contact)|prive|portable|mobile|"
    r"prof(?:essionnel)?|domicile|bureau|fixe))?"
)
# Mots qui, à eux seuls, montrent un bloc de champs écrit par la régie (R03-5).
STRONG = (
    rf"(?:immeubles?(?: sise?)?|batiments?|adresse {_OF}(?:travaux|intervention|immeuble|chantier|"
    rf"execution|locataire)|lieux?(?: {_OF}(?:travaux|intervention|chantier|execution))?|chantier|"
    r"objet loue|etage|appartement|logement|"
    r"(?:n[o°]|numero) (?:de |d'|du )?(?:appartement|logement)|"
    rf"(?:nom(?: et prenom)? ?{_OF}?)?locataires?|occupant(?:es?|s|\(e\))?|contact sur place|"
    rf"personne (?:sur place|a contacter)|concierge|{PROBLEM})"
)
_FIELD = (
    rf"(?:{STRONG}|{PHONE}|adresse(?: {_OF}(?:facturation|correspondance|facture))?|"
    r"(?:n[o°]|numero) (?:de |du |d')?(?:bon|commande|ordre|dossier|locataire|immeuble)|"
    r"reference|ref|bon de travail(?: n[o°])?|ordre de travail|commande|mandat|"
    r"proprietaire|mandant|regie|gerance|gerante?|facturation|facture a|destinataire|"
    r"npa(?: ?[/,&-] ?(?:ville|localite|lieu))?|localite|ville|date|delai|remarques?|priorite|"
    r"e-?mail|courriel|objet|concerne)"
)
_BULLET = r"(?:[-*•·] ?)?"
# Une ligne, ou une cellule, qui n'est qu'un mot de champ.
FIELD = re.compile(rf"{_BULLET}{_FIELD}\.? ?:?")
# Une ligne « Mot : valeur » d'un bloc de champs de la régie.
STRONG_FIELD = re.compile(rf"{_BULLET}{STRONG}\.? ?: ?\S")
# Une ligne qui commence la description des travaux.
PROBLEM_START = re.compile(rf"{_BULLET}{PROBLEM}(?: [a-z'()]{{1,15}}){{0,3}} ?: ?")
# Toute ligne « Quelques mots : » commence un autre champ.
ANY_LABEL = re.compile(r"[a-z][a-z' ()°/-]{0,40}:(?: |$)")


# Titre d'un bon avec son numéro (« Bon de travail n° BT-2026-0042 »).
BON_NUMBER = re.compile(r"(?:bons?|ordres?|commande|mandat)(?![a-z])[^\d]{0,40}\d")
_DATA = re.compile(rf"{_BULLET}(?:{STRONG}|{PHONE}|adresse)\.? ?:?")


def is_field(folded: str) -> bool:
    """Un mot de champ seul sur sa ligne ou dans sa cellule (« Locataire », « Étage : »)."""
    return bool(FIELD.fullmatch(folded))


def is_data(folded: str) -> bool:
    """Un mot de champ qui attend une valeur, pas un titre (« Bon de travail »)."""
    return bool(_DATA.fullmatch(folded))
