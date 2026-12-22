"""Choix groupés refusés (constat 2 des captures iPhone du 22.12.2026, D-609).

« Corrigez les éléments signalés » : au téléphone, le message d'un choix rond venait après les
choix, derrière le menu du bas. Il vient maintenant juste sous le titre du groupe, avant les
choix, et il est relié au groupe pour un lecteur d'écran. Un seul gabarit pour toute
l'application : django/forms/field.html.
"""

from django import forms


class Sample(forms.Form):
    kind = forms.ChoiceField(
        label="Sorte",
        help_text="Une seule sorte.",
        choices=[("a", "Contrat"), ("b", "Certificat")],
        widget=forms.RadioSelect,
    )
    days = forms.MultipleChoiceField(
        label="Jours", choices=[("0", "Lundi")], widget=forms.CheckboxSelectMultiple
    )


def _group(form: forms.Form, name: str) -> tuple[str, str]:
    """La balise du groupe, puis tout le groupe."""
    page = str(form[name].as_field_group())
    return page[: page.index(">")], page


def test_a_refused_choice_is_told_under_the_title_before_the_choices():
    group, page = _group(Sample({}), "kind")
    order = [
        "<legend>Sorte</legend>",
        'id="id_kind_error"',
        'id="id_kind_helptext"',
        'type="radio"',
    ]
    found = [page.index(marker) for marker in order]
    assert found == sorted(found)
    # « Sorte, choix invalide, Ce champ est obligatoire. » : un <fieldset> seul ne sait pas dire
    # « invalide » ; un groupe de choix ronds, si.
    assert 'role="radiogroup"' in group and 'aria-invalid="true"' in group
    assert 'aria-describedby="id_kind_helptext id_kind_error"' in group


def test_a_group_of_boxes_says_it_on_each_box():
    group, page = _group(Sample({}), "days")
    assert page.index("<legend>") < page.index('id="id_days_error"') < page.index('type="checkbox"')
    assert "radiogroup" not in group and "aria-invalid" not in group
    assert 'aria-describedby="id_days_error"' in group
    assert page.count('aria-invalid="true"') == page.count('type="checkbox"') == 1


def test_a_group_without_error_stays_a_plain_group():
    group, page = _group(Sample(), "kind")
    assert group == '<fieldset aria-describedby="id_kind_helptext"'
    assert "errorlist" not in page and "aria-invalid" not in page
