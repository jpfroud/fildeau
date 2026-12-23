"""« Urgent » écrit sur un bon (recette du 22.12.2026, R01-6, D-753).

Une régie le dit de dix façons : « TRÈS URGENT », « Priorité : urgente », « à réparer en urgence ».
Ne compte jamais ce qui dit le contraire (« non urgent »), une condition (« en cas d'urgence »), un
numéro à appeler (« service d'urgence »), un tarif, ni les cases d'un formulaire (« normal /
urgent ») : dans le doute, rien.
"""

import re

from .words import Lines, sentences

_URGENT = re.compile(
    r"(?<![a-z])urgent(?:e|es|s)?(?![a-z])|(?<![a-z])(?:en |toute )urgence(?![a-z])"
)
# « intervention d'urgence », « à réparer d'urgence » ; jamais « sortie d'urgence ».
_AT_ONCE = re.compile(
    r"(?:(?:^|[,;:(-] ?)|(?:intervention|depannage|travaux|reparation|passage|demande|passer|venir|"
    r"[a-z]{2,20}(?:er|ir|re)) )d'urgence(?![a-z])"
)
# « URGENCE - fuite » ; un numéro derrière, c'est celui à appeler.
_ALONE = re.compile(r"(?:tres |grosse |grande )?urgence(?![a-z])(?! ?:? ?(?:non|aucune|24|\d))")
_DENIED = re.compile(
    r"(?<![a-z])(?:non|pas|peu|ni|aucune?|sans|rien|moins)"
    r"(?:[ -]+(?:du tout|tres|si|vraiment|forcement|particulierement|trop|encore|une?|de)){0,3}"
    r"(?:[ -]+d')?[ -]*$"
)
_REFUSED = re.compile(r" ?[:?]{0,2} ?(?:non|aucune)(?![a-z])")
_ONLY_IF = re.compile(
    r"(?<![a-z])(?:en cas|au cas|cas d|si(?! possible)|lorsque|lorsqu|quand|"
    r"pour (?:toutes?|tous|les|vos|des))(?![a-z])"
)
# Un tarif, des conditions, ou les cases d'un formulaire où l'autre choix est aussi écrit.
_NOT_THIS_WORK = re.compile(
    r"(?<![a-z])(?:majoration|majorations|tarifs?|supplements?|forfaits?|factur\w{0,10}|devis|"
    r"normale?|standard|ordinaire|planifiable)(?![a-z])"
)
MAX_BEFORE = 60


def _said(sentence: str) -> bool:
    if _NOT_THIS_WORK.search(sentence):
        return False
    found = [*_URGENT.finditer(sentence), *_AT_ONCE.finditer(sentence)]
    if alone := _ALONE.match(sentence):
        found.append(alone)
    for match in found:
        before = sentence[max(0, match.start() - MAX_BEFORE) : match.start()]
        # « pas d'urgence » : le mot qui nie est devant « d'urgence ».
        if _DENIED.search(before) or _REFUSED.match(sentence, match.end()):
            continue
        if not _ONLY_IF.search(before):
            return True
    return False


def is_urgent(text: Lines) -> bool:
    """La régie demande de venir vite, en toutes lettres."""
    return any(
        _said(folded[start:end].strip(" -*!•"))
        for line, folded in zip(text.lines, text.folded, strict=True)
        if "urgen" in folded
        for start, end in sentences(line, folded)
    )
