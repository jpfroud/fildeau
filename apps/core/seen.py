"""Deux personnes corrigent la même fiche : la deuxième n'efface plus la correction de la première
sans un mot (recette du 22.12.2026, D-661).

Une intervention et un rendez-vous ont leur numéro de version (D-039). Les autres fiches portent,
dans un champ caché, l'empreinte de chaque valeur montrée à l'ouverture. À l'enregistrement, si une
valeur a changé depuis et que cet envoi la remplacerait, rien n'est écrit : la saisie reste à
l'écran, le message nomme les champs et mène à la dernière version. Un second appui, ou deux
personnes qui écrivent la même chose, n'effacent rien : ils passent.

    class RequesterForm(SeenMixin, forms.ModelForm): …       # son gabarit affiche ``form.seen``

    requester = locked(request, Requester.objects.all(), pk=pk)
    form = RequesterForm(request.POST or None, instance=requester)

Une page de « Paramètres » prend sa seule ligne par ``locked_row(request, StaffSettings)``.

Le formulaire reçoit les valeurs enregistrées (``instance`` ou ``initial``) à l'envoi aussi : c'est
à elles que l'empreinte se compare, sous le verrou de ``locked``. Une page ouverte avant la mise à
jour n'a pas d'empreinte : sa saisie passe comme avant (D-071). Essai commun : ``tests/seen.py``.
"""

from collections.abc import Iterable, Mapping

from django import forms
from django.core.exceptions import ValidationError
from django.core.files import File
from django.db.models import Model
from django.shortcuts import get_object_or_404
from django.utils.crypto import salted_hmac
from django.utils.html import format_html, format_html_join
from django.utils.safestring import SafeData, SafeString

LATEST = "Ouvrir la dernière version"


class Reopen(SafeString):
    """Phrase d'un refus qui finit par le lien « Ouvrir la dernière version ». Elle n'a aucune
    valeur à insérer : ``%`` (les messages d'erreur de Django) la rend telle quelle, lien gardé."""

    def __mod__(self, values):
        return self


def reopen(text: str) -> Reopen:
    """Après un refus, une page rechargée renverrait l'envoi : la phrase finit par un lien qui
    rouvre la page, dans sa dernière version (liste C2 : R26-7, R27-5 ; D-665)."""
    return Reopen(format_html('{} <a href="">{}</a>', text, LATEST))


def sentences(messages) -> str:
    """Les phrases d'un refus bout à bout. Avec un lien (« Ouvrir la dernière version »), elles
    restent du HTML sûr, les autres échappées ; sans lien, du texte simple, échappé à
    l'affichage."""
    messages = list(messages)
    if not any(isinstance(message, SafeData) for message in messages):
        return " ".join(str(message) for message in messages)
    return format_html_join(" ", "{}", ((message,) for message in messages))


STALE = (
    "Cette page a changé depuis que vous l'avez ouverte{}. Rien n'est enregistré, pour ne pas "
    "effacer la correction de quelqu'un d'autre. <a href=\"{}\">{}</a>"
)


def locked(request, queryset, **lookup):
    """La fiche à modifier ; pour un envoi, verrouillée jusqu'à la fin de la requête
    (``ATOMIC_REQUESTS``) : un second envoi au même instant attend le premier, puis se compare à ce
    qu'il a enregistré."""
    if request.method == "POST":
        queryset = queryset.select_for_update(of=("self",))
    return get_object_or_404(queryset, **lookup)


def locked_row(request, model):
    """Un réglage de l'entreprise : sa seule ligne (pk = 1), verrouillée pour un envoi comme par
    ``locked`` ; une ligne neuve, pas enregistrée, tant que personne ne l'a réglé."""
    rows = model.objects.filter(pk=1)
    if request.method == "POST":
        rows = rows.select_for_update()
    return rows.first() or model(pk=1)


def _plain(value) -> str:
    """Une valeur enregistrée, toujours écrite pareil : à l'ouverture et à l'envoi."""
    if value is None:
        return ""
    if isinstance(value, Model):
        return str(value.pk)
    if isinstance(value, File):
        return value.name or ""
    if isinstance(value, Mapping):
        value = [f"{key}={_plain(item)}" for key, item in value.items()]
    if isinstance(value, Iterable) and not isinstance(value, str | bytes):
        return "\n".join(sorted(_plain(item) for item in value))
    return str(value)


def _mark(name: str, value) -> str:
    """Empreinte à clé : le code de la page ne laisse pas deviner une valeur."""
    text = f"{name}\n{_plain(value)}"
    return salted_hmac("apps.core.seen", text, algorithm="sha256").hexdigest()[:12]


class SeenField(forms.CharField):
    """Le champ caché des empreintes ; il n'est jamais une modification de la fiche."""

    widget = forms.HiddenInput

    def __init__(self):
        super().__init__(required=False)

    def has_changed(self, initial, data) -> bool:
        return False


class SeenMixin:
    """À gauche du formulaire (``class … (SeenMixin, forms.Form)``) d'une fiche déjà enregistrée.

    ``not_seen`` : champs dont la valeur de départ n'est pas enregistrée (un jour proposé d'après la
    date), que l'horloge changerait. ``latest_url`` : adresse de la page à rouvrir, quand le
    formulaire ne s'envoie pas à la sienne."""

    not_seen: tuple[str, ...] = ()
    latest_url = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["seen"] = SeenField()
        # Lu à l'affichage seulement : les champs que la classe ajoute après nous y sont.
        self.initial = {**self.initial, "seen": self._written}

    def _marks(self) -> dict[str, str]:
        return {
            name: _mark(name, self.get_initial_for_field(field, name))
            for name, field in self.fields.items()
            if name != "seen" and name not in self.not_seen
        }

    def _written(self) -> str:
        return " ".join(f"{name}:{mark}" for name, mark in self._marks().items())

    def _lost(self) -> list[str]:
        """Champs enregistrés autrement depuis l'ouverture, que cet envoi remplacerait."""
        parts = (self.data.get(self.add_prefix("seen")) or "").split()
        opened = dict(part.split(":", 1) for part in parts if ":" in part)
        return [
            name
            for name, mark in self._marks().items()
            if name in self.changed_data and opened.get(name, mark) != mark
        ]

    def clean(self):
        cleaned = super().clean()
        if lost := self._lost():
            labels = [str(self.fields[name].label) for name in lost if self.fields[name].label]
            names = f" ({', '.join(labels)})" if labels else ""
            raise ValidationError(format_html(STALE, names, self.latest_url, LATEST), code="stale")
        return cleaned
