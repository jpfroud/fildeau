"""« Supprimer cette fiche » (constat R09-13, D-784).

Une adresse mal lue dans un e-mail, une personne en double : la fiche restait pour toujours dans les
listes et dans chaque saisie. Elle se supprime si rien ne s'y rattache, et seulement alors : chaque
lien de la base qui garde une fiche (``PROTECT``), de quelque application qu'il vienne, la fait
rester. Un immeuble part avec ses lieux, vides eux aussi.
"""

from collections import Counter, defaultdict
from functools import cached_property

from django.db import transaction
from django.db.models import PROTECT, ProtectedError, Q
from django.urls import reverse

from apps.core.audit import record as journal

from .models import Building, Location, Occupancy, Person, Requester

KINDS = {"building": Building, "location": Location, "person": Person, "requester": Requester}


def _attached(records) -> Counter:
    """Ce qui garde ces fiches, compté par modèle ; les lieux d'un immeuble ne le gardent pas, ce
    qui s'y rattache, si."""
    links = defaultdict(Q)
    for link in records.model._meta.get_fields(include_hidden=True):
        if link.auto_created and not link.concrete and getattr(link, "on_delete", None) is PROTECT:
            links[link.related_model] |= Q(**{f"{link.field.name}__in": records})
    found = Counter()
    for model, link in links.items():
        rows = model._base_manager.filter(link)
        if model is Location:
            found.update(_attached(rows))
        elif count := rows.count():
            found[model] += count
    return found


class Removal:
    """Ce que la page montre sous « Supprimer cette fiche » : la question, ou ce qui la garde."""

    def __init__(self, record):
        self.record = record
        self.kind = next(kind for kind, model in KINDS.items() if isinstance(record, model))
        self.name = str(record)

    @property
    def url(self) -> str:
        return reverse(f"directory:{self.kind}_remove", args=[self.record.pk])

    @cached_property
    def places(self) -> list[Location]:
        """Les lieux d'un immeuble, qui partent avec lui (l'adresse seule ne se nomme pas)."""
        return list(self.record.locations.named()) if self.kind == "building" else []

    @cached_property
    def _found(self) -> Counter:
        return _attached(type(self.record).objects.filter(pk=self.record.pk))

    @property
    def kept(self) -> str:
        """« 3 interventions et 1 occupant » ; vide si rien ne s'y rattache."""
        words = []
        for model, count in self._found.items():
            one, many = model._meta.verbose_name, model._meta.verbose_name_plural
            if model is Occupancy:
                one, many = (
                    ("logement", "logements")
                    if self.kind == "person"
                    else ("occupant", "occupants")
                )
            words.append(f"{count} {one if count == 1 else many}")
        return " et ".join(filter(None, [", ".join(words[:-1]), *words[-1:]]))

    @property
    def several(self) -> bool:
        return sum(self._found.values()) > 1

    @property
    def by_occupants(self) -> bool:
        """Un occupant enregistré par erreur se retire d'abord (R09-4)."""
        return self.kind != "person" and Occupancy in self._found


@transaction.atomic
def _delete(removal: Removal, *, actor) -> None:
    record = removal.record
    gone = [(removal.kind, record.pk, removal.name)]
    if removal.kind == "building":
        # Verrouillés aussi : ce qui s'y rattache au même instant est vu, et garde l'immeuble.
        for place in record.locations.select_for_update():
            gone.append(("location", place.pk, str(place)))
            place.delete()
    record.delete()
    for kind, pk, name in gone:
        journal(f"{kind}.remove", actor=actor, object_type=kind, object_id=pk, old_value=name)


def remove(record, *, actor) -> Removal | None:
    """La fiche verrouillée par la vue, supprimée pour de bon avec sa ligne au journal ; sinon rien
    n'est touché, et ce qui la garde est rendu."""
    removal = Removal(record)
    try:
        _delete(removal, actor=actor)
    except ProtectedError:
        return removal
    return None
