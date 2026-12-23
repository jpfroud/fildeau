"""Texte de la tuile d'un champ de fichier (D-367) : « photo » pour un champ qui n'accepte que des
images, « image » quand le formulaire le demande (le logo des paramètres), sinon « fichier »."""

from django import forms

from apps.core.site_settings import SiteSettingsForm
from apps.core.templatetags.core_forms import file_noun


class Sample(forms.Form):
    photos = forms.FileField(widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png"}))
    plan = forms.FileField(widget=forms.FileInput(attrs={"accept": "application/pdf,image/png"}))
    anything = forms.FileField()


def test_the_noun_follows_what_the_field_accepts():
    form = Sample()
    assert file_noun(form["photos"]) == "photo"
    assert file_noun(form["plan"]) == "fichier"
    assert file_noun(form["anything"]) == "fichier"


def test_the_logo_tile_speaks_of_an_image():
    html = str(SiteSettingsForm()["logo"].as_field_group())
    assert 'data-file-status="image"' in html
    assert "Aucune image choisie" in html
    assert "photo" not in html


def test_a_photo_tile_speaks_of_photos():
    html = str(Sample()["photos"].as_field_group())
    assert 'data-file-status="photo"' in html and "Aucune photo choisie" in html
