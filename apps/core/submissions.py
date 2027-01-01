"""Un formulaire n'est enregistré qu'une fois (D-040, D-562).

Le jeton d'envoi des formulaires d'une intervention, pour les autres formulaires qui ajoutent
quelque chose : la page en porte un neuf à chaque affichage (``OnceForm``), et ``recorded_once``
l'écrit dans la transaction de la saisie. Renvoyé après une réponse perdue, ou parti deux fois
d'un double appui, le formulaire est reconnu et n'ajoute rien de plus : la clé unique du jeton
tranche, même pour deux envois au même instant. Une saisie refusée rend son jeton : la personne
corrige, puis renvoie la même page.

    try:
        with recorded_once(request, form):
            service(...)
    except AlreadyRecordedError:
        messages.info(request, ALREADY)  # puis la même destination qu'un envoi réussi
    except ValidationError as error:
        form.add_error(None, error)
"""

import uuid
from contextlib import contextmanager
from datetime import timedelta

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.seen import reopen

from .models import FormSubmission

# Un jeton sert à reconnaître un renvoi : bien plus long que la vie d'une page ouverte (D-908).
KEPT = timedelta(days=90)
ARRIVED = "Déjà enregistré : votre premier envoi était bien arrivé."


def already(what: str) -> str:
    """Message d'un renvoi. Son contenu n'est pas comparé au premier : la personne qui l'avait
    changé sait que ce changement n'est pas enregistré, et ``what`` lui dit quoi faire."""
    return f"{ARRIVED} Si vous avez changé quelque chose depuis, {what}."


ALREADY = already("vérifiez ici et ajoutez ce qui manque")  # la page montre ce qui est enregistré
USED_ELSEWHERE = reopen(
    "Ce formulaire a déjà servi pour un autre envoi : recommencez depuis sa dernière version."
)


class AlreadyRecordedError(Exception):
    """Ce formulaire est déjà enregistré : rien de plus n'est écrit."""


class OnceForm(forms.Form):
    """Formulaire à jeton d'envoi, neuf à chaque affichage ; son gabarit affiche ``form.token``.

    Une page ouverte avant la mise à jour n'a pas de jeton : sa saisie passe comme avant (D-071).
    """

    token = forms.UUIDField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            # Une copie : Django garde le dictionnaire reçu, et le jeton écrit dans une constante
            # partagée resservirait à toutes les pages suivantes.
            self.initial = {"token": uuid.uuid4(), **self.initial}


@contextmanager
def recorded_once(request, form):
    """Enregistre la saisie de ``form`` (valide) et son jeton ensemble, ou rien.

    ``AlreadyRecordedError`` si cette personne a déjà enregistré ce formulaire à cette adresse ;
    ``ValidationError`` si le jeton vient d'un autre formulaire ou d'une autre personne. Deux
    envois au même instant : le second attend la fin du premier avant de savoir.
    """
    token = form.cleaned_data["token"]
    with transaction.atomic():
        if token is not None:
            sent, first = FormSubmission.objects.get_or_create(
                token=token, defaults={"actor": request.user, "path": request.path}
            )
            if not first:
                if (sent.actor_id, sent.path) != (request.user.pk, request.path):
                    raise ValidationError(USED_ELSEWHERE)
                raise AlreadyRecordedError
        yield


def forget_old(model) -> int:
    """Purge de nuit : jetons d'envoi de ``model`` reçus il y a plus de 90 jours ; les saisies
    qu'ils accompagnaient restent."""
    return model.objects.filter(created_at__lt=timezone.now() - KEPT).delete()[0]
