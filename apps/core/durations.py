"""Une durée, écrite (« 2 h 30 », ``duration_label``) et saisie partout de la même façon.

Saisie en deux petits champs à chiffres, « h » et « min » (R-96, D-545). Un seul composant pour
tous les écrans : heures d'une intervention (terrain et bureau), heures supplémentaires et durée
comptée. Le clavier à chiffres de l'iPhone n'a ni « h » ni « : » : « 1 h 30 » ne pouvait pas s'y
écrire dans un seul champ. Sans script.

Le formulaire reçoit le même texte qu'avec un seul champ (« 1:30 », « 1,5 », « 20 min »), lu par
``apps.interventions.counted.parse_minutes``. Les heures seules acceptent encore « 1,5 » et, au
clavier de l'ordinateur, « 1 h 30 ».
"""

from django import forms
from django.core.exceptions import ValidationError

WHOLE_HOURS = "Avec des minutes, écrivez les heures en un nombre entier."
MINUTES_RANGE = "Les minutes vont de 0 à 59."


def duration_label(minutes: int) -> str:
    """« 2 h », « 2 h 30 » ou « 45 min »."""
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h {rest:02d}" if rest else f"{hours} h"


class DurationInput(forms.MultiWidget):
    """« h » et « min » côte à côte, chacun avec son unité (``core/_duration.html``)."""

    template_name = "core/_duration.html"
    # Un libellé, pas un titre de groupe : la même mise en page que les autres champs.
    use_fieldset = False

    def __init__(self, attrs=None):
        boxes = {
            "h": forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
            "min": forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
        }
        super().__init__(boxes, attrs)

    def id_for_label(self, id_):
        return f"{id_}_0" if id_ else id_

    def use_required_attribute(self, initial):
        return False  # l'une des deux cases peut rester vide

    def decompress(self, value):
        """Une durée déjà connue, en minutes."""
        if not value:
            return ["", ""]
        hours, minutes = divmod(value, 60)
        return [str(hours), f"{minutes:02d}"]

    def value_from_datadict(self, data, files, name):
        boxes = super().value_from_datadict(data, files, name)
        if boxes == [None, None]:
            # Page ouverte avant la mise à jour : un seul champ, au nom d'avant (D-071).
            return [data.get(name), None]
        return boxes


class DurationField(forms.CharField):
    """Le texte des deux cases, comme s'il avait été écrit d'un trait."""

    widget = DurationInput

    def __init__(self, *, max_length=12, **kwargs):
        super().__init__(max_length=max_length, **kwargs)
        self.widget.widgets[1].attrs["aria-label"] = f"{self.label}, minutes"

    def to_python(self, value):
        hours, minutes = ((part or "").strip() for part in value or ("", ""))
        if not minutes:
            return super().to_python(hours)
        if not hours:
            return super().to_python(f"{minutes} min")
        if not hours.isdigit():
            raise ValidationError(WHOLE_HOURS)
        # « ² » est un chiffre pour ``isdigit``, pas pour ``int``.
        if minutes.isdecimal() and (len(minutes) > 2 or int(minutes) > 59):
            raise ValidationError(MINUTES_RANGE)
        return super().to_python(f"{hours}:{minutes.zfill(2)}")
