"""La photo en grand, sur fond noir, dans l'application (recette R33-2 et R33-3, D-679).

Une seule page pour les photos d'un chantier, d'une intervention et d'un groupe : la photo entière,
« Fermer », « Précédente », « Suivante », ses voisines en petit, son étape, qui et quand. Des liens
seulement : tout marche sans script. Chaque application dit, à chaque demande, quelles photos la
personne peut voir et dans quel ordre ; l'image vient de son adresse habituelle, qui refait ses
propres contrôles.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from django.http import Http404, HttpResponse
from django.shortcuts import render

# Photos en petit sous la grande, elle comprise : une seule rangée, même à 320 px de large.
STRIP = 6


@dataclass(frozen=True)
class Slide:
    pk: int
    url: str  # sa propre page
    image: str
    thumb: str
    name: str
    title: str  # son étape, son étiquette ou son groupe
    author: str
    at: datetime


def show(
    request,
    album: Sequence[int],
    pk: int,
    slides: Callable[[Sequence[int]], Iterable[Slide]],
    *,
    close: str,
    by_link: bool = False,
) -> HttpResponse:
    """Page de la photo ``pk`` ; ``album`` : les numéros des photos que la personne peut voir, dans
    l'ordre ; ``slides`` : ce qu'il faut écrire de celles qu'on lui demande (six au plus, jamais
    tout l'album) ; ``close`` : la page où mène « Fermer » ; ``by_link`` : toujours par ce lien,
    qui dit l'endroit exact, plutôt que par un retour en arrière."""
    if pk not in album:
        raise Http404
    rank = album.index(pk)
    first = max(0, min(rank - STRIP // 2, len(album) - STRIP))
    near = album[first : first + STRIP]
    found = {slide.pk: slide for slide in slides(near)}
    if pk not in found:  # retirée à l'instant
        raise Http404
    context = {
        "slide": found[pk],
        "rank": rank + 1,
        "total": len(album),
        "previous": found.get(album[rank - 1]) if rank else None,
        "next": found.get(album[rank + 1]) if rank + 1 < len(album) else None,
        "strip": [
            (number, found[item]) for number, item in enumerate(near, first + 1) if item in found
        ],
        "close": close,
        "by_link": by_link,
    }
    return render(request, "core/photo_viewer.html", context)
