"""Fiche d'un fichier de la liste, une seule page pour les quatre sortes (R52-5, D-696).

Toucher une rangée de « Documents », de la recherche ou du tableau de bord ouvre ce fichier-là :
une pièce jointe ou un plan de chantier comme un document de la rubrique. Avant, il fallait le
retrouver sur la fiche du chantier et le toucher une seconde fois.

Ce module ne lit rien et n'accorde rien : il écrit les adresses de ce que ``catalog.one`` a trouvé
pour cette personne. Chacune contrôle à nouveau ses droits, là où le fichier est gardé.
"""

from dataclasses import dataclass

from django.urls import reverse

from apps.interventions.models import Intervention

from . import catalog, targets
from .models import Nature


@dataclass(frozen=True)
class Links:
    file: str
    target: str = ""  # page de ce à quoi il est rattaché, si cette personne l'ouvre
    edit: str = ""  # gestes du bureau ; vides au terrain et quand l'objet est fermé
    remove: str = ""

    @property
    def download(self) -> str:
        return f"{self.file}?telecharger=1"


def links(row: catalog.Row, *, office: bool) -> Links:
    return _LINKS[row.source](row, office)


def _document(row, office: bool) -> Links:
    target = targets.url(row.target) if office else ""
    if not office and isinstance(row.target, Intervention):
        target = reverse("field:detail", args=[row.target.number])
    return Links(
        file=reverse("documents:file", args=[row.id]),
        target=target,
        edit=reverse("documents:edit", args=[row.id]) if office else "",
        remove=reverse("documents:remove", args=[row.id]) if office else "",
    )


def _attachment(row, office: bool) -> Links:
    """Pièce jointe : la montrer au technicien se règle sur l'intervention, avec les autres."""
    number = row.target.number
    if not office:
        target = reverse("field:detail", args=[number]) + "#documents"
        return Links(file=reverse("attachments:serve", args=[row.id]), target=target)
    return Links(
        file=reverse("attachments:serve", args=[row.id]),
        target=reverse("interventions:detail", args=[number]) + "#pieces-jointes",
        remove=reverse("attachments:remove", args=[row.id]),
    )


def _worksite(row, tab: str) -> str:
    return reverse("worksites:detail", args=[row.target.number]) + f"?onglet={tab}"


def _worksite_document(row, office: bool) -> Links:
    """Plan ou document d'un chantier : ses gestes sont ceux du chantier, avec leurs règles ;
    annulé, plus rien ne change (le bureau le réactive d'abord)."""
    key = [row.target.number, row.id]
    changes = office and not row.target.is_cancelled
    return Links(
        file=reverse("worksites:document_file", args=key),
        target=_worksite(row, "plans" if row.nature == Nature.PLAN else "documents"),
        edit=reverse("worksites:document_edit", args=key) if changes else "",
        remove=reverse("worksites:document_remove", args=key) if changes else "",
    )


def _worksite_photo(row, office: bool) -> Links:
    return Links(
        file=reverse("worksites:photo", args=[row.target.number, row.id]),
        target=_worksite(row, "photos"),
    )


_LINKS = {
    catalog.DOC: _document,
    catalog.ATT: _attachment,
    catalog.WSDOC: _worksite_document,
    catalog.WSPHOTO: _worksite_photo,
}
