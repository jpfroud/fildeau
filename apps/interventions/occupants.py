"""Le contact est l'occupant, et le répertoire en note un autre dans ce logement (constats R09-1 et
R09-3, D-782).

Un bon arrive au nom de M. Nouveau Modèle ; la fiche du logement dit encore Mme Ancienne Modèle.
Le répertoire ne change jamais tout seul : la fiche de l'intervention le dit au bureau, qui répond
« M. Nouveau Modèle y habite maintenant » (l'ancienne occupante garde sa ligne, avec sa sortie) ou
« Laisser » (la même question ne revient plus, pour cette demande ni pour une autre).
"""

from datetime import date

from django import forms
from django.utils import timezone

from apps.core.audit import record
from apps.core.models import AuditEntry
from apps.directory import services as directory
from apps.directory.forms import entered_before
from apps.directory.models import Occupancy

from .models import ContactRole
from .services import PLANNABLE

KEPT = "occupancy.kept"
CHANGED = "La fiche a changé depuis que vous l'avez ouverte : rien n'est enregistré."


def received_on(intervention) -> date:
    """Le jour de la demande : la date d'entrée proposée, le contact habite là au plus tard."""
    return timezone.localdate(intervention.created_at)


def _kept(contact, noted: Occupancy) -> dict:
    """« Laisser » vaut pour ce contact et cette occupation, quelle que soit la demande."""
    return {
        "action": KEPT,
        "object_type": "occupancy",
        "object_id": str(noted.pk),
        "field": f"contact:{contact.pk}",
    }


def living_contact(intervention):
    """Le premier contact sur place noté « Occupant », s'il y en a un (D-872)."""
    roles = (one.person for one in intervention.contacts if one.role == ContactRole.OCCUPANT)
    return next(roles, None)


def still_noted(intervention) -> Occupancy | None:
    """L'occupant du jour que le contact de cette demande contredit, s'il y en a un."""
    location, contact = intervention.location, living_contact(intervention)
    if contact is None or intervention.status not in PLANNABLE or not location.is_logement:
        return None
    noted = directory.current_occupancy(location)
    if (
        noted is None
        # Un des contacts, parfois en deux fiches : il habite toujours là, l'autre avec lui.
        or noted.person.name_key in {one.person.name_key for one in intervention.contacts}
        # Arrivé depuis la demande : c'est elle qui date, pas le répertoire.
        or noted.start_date > received_on(intervention)
        # Le contact a déjà sa ligne dans ce logement : il en est parti, ou il est annoncé.
        or location.occupancies.filter(person=contact).exists()
        or AuditEntry.objects.filter(**_kept(contact, noted)).exists()
    ):
        return None
    return noted


def seen(intervention, noted: Occupancy) -> str:
    """Ce que la page montrait : une réponse à une autre question n'enregistre rien."""
    return f"{living_contact(intervention).pk}-{noted.pk}"


def leave(intervention, noted: Occupancy, *, actor) -> None:
    kept = _kept(living_contact(intervention), noted)
    record(**kept, actor=actor, new_value=intervention.number)


class MovedInForm(forms.Form):
    """« … y habite maintenant » : la date d'entrée, qui est aussi la sortie de l'autre."""

    start_date = forms.DateField(
        label="Depuis le",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        error_messages={"required": "Indiquez la date d'entrée."},
    )

    def __init__(self, *args, location, **kwargs):
        self.location = location
        super().__init__(*args, **kwargs)

    def clean_start_date(self) -> date:
        day = self.cleaned_data["start_date"]
        last = directory.last_entered(self.location)
        if last and day < last.start_date:
            raise forms.ValidationError(entered_before(last))
        return day


def question(intervention, form: MovedInForm | None = None) -> dict:
    """Ce qu'il faut à la fiche pour demander ; vide quand il n'y a rien à demander."""
    noted = still_noted(intervention)
    if noted is None:
        return {}
    initial = {"start_date": received_on(intervention)}
    return {
        "noted": noted,
        "living_contact": living_contact(intervention),
        "noted_seen": seen(intervention, noted),
        "moved_form": form or MovedInForm(location=intervention.location, initial=initial),
    }
