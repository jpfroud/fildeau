"""Les photos d'un chantier, l'une après l'autre (recette R33-2 à R33-4, D-679, D-680).

L'onglet « Photos » les range par étape, dans l'ordre du chantier, la plus récente d'abord ;
celles sans étape à la fin. Une photo touchée ailleurs s'ouvre avec ses voisines : celles de son
étape, de son observation ou de son travail supplémentaire. Le groupe se lit sur la photo
elle-même, jamais dans l'adresse : personne n'ouvre par là une photo qu'il ne voit pas.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from apps.core.photo_viewer import Slide

from .access import author_name
from .models import Photo, Worksite

WITHOUT_STEP = "Sans étape"
STEP, OBSERVATION, WORK = "etape", "observation", "travail"
_COLUMNS = {STEP: "step_id", OBSERVATION: "observation_id", WORK: "extra_work_id"}


def kept(worksite: Worksite):
    return Photo.objects.filter(worksite=worksite, removed_at__isnull=True)


def tab_order(worksite: Worksite) -> list[int]:
    """Numéros des photos dans l'ordre de l'onglet « Photos » (``sheets.photo_groups``)."""
    by_step = (F("step__start_date").asc(nulls_last=True), "step__end_date", "step_id")
    photos = kept(worksite).order_by(*by_step, "-uploaded_at", "-pk")
    return list(photos.values_list("pk", flat=True))


@dataclass(frozen=True)
class Album:
    """Les photos parmi lesquelles une photo s'ouvre, et la page où mène « Fermer »."""

    worksite: Worksite
    within: str
    pks: list
    close: str

    def slides(self, pks: Sequence[int]) -> Iterable[Slide]:
        number = self.worksite.number
        query = f"?dans={self.within}" if self.within else ""
        photos = kept(self.worksite).filter(pk__in=pks)
        for photo in photos.select_related("step", "uploaded_by__company"):
            yield Slide(
                pk=photo.pk,
                url=reverse("worksites:photo_open", args=[number, photo.pk]) + query,
                image=reverse("worksites:photo", args=[number, photo.pk]),
                thumb=reverse("worksites:photo_thumb", args=[number, photo.pk]),
                name=photo.original_name,
                title=photo.step.label if photo.step else WITHOUT_STEP,
                author=author_name(photo.uploaded_by),
                at=timezone.localtime(photo.uploaded_at),
            )


def album(worksite: Worksite, photo: Photo, within: str, user) -> Album:
    """Les voisines de ``photo``, d'où elle a été ouverte (``?dans=`` : son étape, son
    observation, son travail supplémentaire) ; tout l'onglet « Photos » sinon. Un sous-traitant
    n'apprend jamais qu'une photo vient d'un travail supplémentaire (D-330)."""
    sheet = reverse("worksites:detail", args=[worksite.number])
    column = _COLUMNS.get(within)
    group = getattr(photo, column) if column else None
    if group is None or (within == WORK and user.is_subcontractor):
        close = f"{sheet}?onglet=photos#photo-{photo.pk}"
        return Album(worksite, "", tab_order(worksite), close)
    photos = kept(worksite).filter(**{column: group}).order_by("-uploaded_at", "-pk")
    pks = list(photos.values_list("pk", flat=True))
    return Album(worksite, within, pks, f"{sheet}#{within}-{group}")
