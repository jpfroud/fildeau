"""Phrases types (F1, US3, D-196) : pages de la Direction, onglet de « Paramètres ».

Direction seulement (``direction``) : le bureau et le technicien reçoivent 403. Chaque envoi
revient à la liste ; une erreur s'affiche dans la page (ajout) ou en message (réactivation).
"""

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from apps.core.policies import access_policy
from apps.core.seen import SeenMixin

from . import phrases
from .models import MAX_PHRASE, StockPhrase

direction = access_policy("direction")


class PhraseForm(forms.Form):
    text = forms.CharField(
        label="Phrase",
        strip=False,
        widget=forms.TextInput(attrs={"maxlength": MAX_PHRASE}),
        help_text=f"{MAX_PHRASE} caractères au plus, par exemple « Joint remplacé, essai "
        "d'étanchéité concluant. »",
        error_messages={"required": phrases.EMPTY},
    )

    def clean_text(self) -> str:
        return phrases.clean_text(self.cleaned_data.get("text"))


class PhraseUpdateForm(SeenMixin, PhraseForm):
    """Une phrase déjà enregistrée : la correction d'une autre personne ne s'efface pas (D-717)."""


@direction
@require_http_methods(["GET", "POST"])
def phrase_list(request):
    form = PhraseForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            phrases.create(form.cleaned_data["text"], actor=request.user)
        except ValidationError as error:
            form.add_error("text", error)
        else:
            messages.success(request, "Phrase ajoutée.")
            return redirect("phrases:list")
    found = list(StockPhrase.objects.all())
    return render(
        request,
        "interventions/phrases/list.html",
        {
            "form": form,
            "phrases": found,
            "active_count": sum(phrase.active for phrase in found),
            "max_active": phrases.MAX_ACTIVE,
        },
    )


@direction
@require_http_methods(["GET", "POST"])
def phrase_update(request, pk):
    if request.method == "POST":
        # Le verrou de la liste, comme chaque changement : un second envoi au même instant attend le
        # premier, puis se compare à ce qu'il a écrit (D-661).
        phrases.lock()
    phrase = get_object_or_404(StockPhrase, pk=pk)
    form = PhraseUpdateForm(request.POST or None, initial={"text": phrase.text})
    if request.method == "POST" and form.is_valid():
        if phrases.update(phrase.pk, form.cleaned_data["text"], actor=request.user):
            messages.success(request, "Phrase modifiée.")
        else:
            messages.info(request, "Aucune modification.")
        return redirect("phrases:list")
    return render(request, "interventions/phrases/update.html", {"form": form, "phrase": phrase})


@direction
@require_POST
def phrase_move(request, pk):
    phrase = get_object_or_404(StockPhrase, pk=pk)
    wanted = request.POST.get("direction")
    if wanted in (phrases.UP, phrases.DOWN):
        phrases.move(phrase.pk, wanted, actor=request.user)
    # Revient à la phrase déplacée : dans une longue liste, la flèche suivante reste sous le doigt.
    return redirect(f"{reverse('phrases:list')}#phrase-{phrase.pk}")


@direction
@require_POST
def phrase_deactivate(request, pk):
    phrase = get_object_or_404(StockPhrase, pk=pk)
    if phrases.set_active(phrase.pk, False, actor=request.user):
        messages.success(request, "Phrase désactivée : elle n'est plus proposée.")
    return redirect("phrases:list")


@direction
@require_POST
def phrase_reactivate(request, pk):
    phrase = get_object_or_404(StockPhrase, pk=pk)
    try:
        if phrases.set_active(phrase.pk, True, actor=request.user):
            messages.success(request, "Phrase réactivée.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("phrases:list")
