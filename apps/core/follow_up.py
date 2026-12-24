"""La suite proposée sous le message d'un enregistrement, par une app du dessus (D-721).

``core`` ne connaît pas les apps qui l'utilisent : la mise en route (« À faire pour démarrer », app
``staff``) s'inscrit ici au démarrage ; elle rend son point suivant, ou rien. Appelée seulement
quand la page dit qu'un enregistrement est fait.
"""

from collections.abc import Callable

from django.utils.html import format_html_join
from django.utils.safestring import SafeString

Maker = Callable[..., str]
_makers: list[Maker] = []


def register(maker: Maker) -> Maker:
    """Appelée au démarrage par l'app qui propose une suite (une seule fois par fonction)."""
    if maker not in _makers:
        _makers.append(maker)
    return maker


def after_saving(request) -> SafeString:
    """Ce que les apps inscrites proposent sur cette page, écrit par leurs gabarits."""
    return format_html_join("", "{}", ((maker(request),) for maker in _makers))
