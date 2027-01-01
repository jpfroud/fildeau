"""Une question avant d'enregistrer, quand une saisie juste en apparence est sans doute une erreur
ou ferait perdre quelque chose (D-900, D-901, D-902).

Dans ``clean`` du formulaire, la case ne paraît qu'au besoin ; rien n'est enregistré tant qu'elle
n'est pas cochée. ``subject`` est ce qui a été montré : une case cochée pour une autre date ou une
autre personne ne vaut pas accord, la question est reposée.

    confirmed(self, "far_date", why="…", label="Oui, …", subject=f"{day:%Y-%m-%d}")
"""

from django import forms


class _Asked(forms.CheckboxInput):
    """Cochée seulement par ``checked`` : un accord donné pour autre chose ne se réaffiche pas."""

    def value_from_datadict(self, data, files, name):
        return False


def confirmed(form, name: str, *, why: str, label: str, subject: str) -> bool:
    """Vrai si la personne a accepté exactement ``subject`` ; sinon la case et sa raison."""
    agreed = form.data.get(form.add_prefix(name)) == subject
    attrs = {"value": subject} | ({"checked": True} if agreed else {})
    form.fields[name] = forms.BooleanField(required=False, label=label, widget=_Asked(attrs=attrs))
    if not agreed:
        form.add_error(name, why)
    return agreed
