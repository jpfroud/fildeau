"""Une durée en deux petits champs à chiffres, « h » et « min » (R-96, D-545), la même partout :
heures d'une intervention, heures supplémentaires et durée comptée. Données fictives."""

import re

import pytest
from django import forms
from django.core.exceptions import ValidationError

from apps.core.durations import MINUTES_RANGE, WHOLE_HOURS, DurationField
from apps.interventions.counted import COUNTED_INVALID, parse_minutes
from apps.interventions.forms_billing import CountedForm
from apps.interventions.forms_field import HoursForm
from apps.timesheets.forms import OvertimeForm


class Sample(forms.Form):
    length = DurationField(label="Durée", help_text="De 5 min à 12 h.")

    def clean_length(self):
        return parse_minutes(self.cleaned_data["length"], maximum=720, invalid="Durée fausse.")


def _inputs(form, name="length") -> dict[str, str]:
    return {
        re.search(r'name="([^"]+)"', tag).group(1): tag
        for tag in re.findall(r"<input[^>]*>", str(form[name].as_field_group()))
    }


@pytest.mark.parametrize("form", [HoursForm, OvertimeForm, CountedForm], ids=lambda f: f.__name__)
def test_every_typed_duration_is_the_same_field(form):
    name = "counted" if form is CountedForm else "duration"
    assert isinstance(form.base_fields[name], DurationField)
    shown = str(form()[name].as_field_group())
    assert [f"{name}_h", f"{name}_min"] == re.findall(r'name="([^"]+)"', shown)
    # Rien qu'un clavier à chiffres ne sache écrire.
    assert "1:30" not in shown and "1 h 30" not in shown


def test_two_number_boxes_with_their_unit():
    form = Sample(initial={"length": 90})
    boxes = _inputs(form)
    assert list(boxes) == ["length_h", "length_min"]
    # « 1,5 » s'écrit dans les heures : le clavier de l'iPhone y garde la virgule.
    assert 'inputmode="decimal"' in boxes["length_h"] and 'value="1"' in boxes["length_h"]
    assert 'inputmode="numeric"' in boxes["length_min"] and 'value="30"' in boxes["length_min"]
    shown = str(form["length"].as_field_group())
    # Le libellé mène à la première case ; la seconde se lit seule aux lecteurs d'écran.
    assert '<label for="id_length_0">Durée</label>' in shown
    assert 'aria-label="Durée, minutes"' in boxes["length_min"]
    for box in boxes.values():
        assert 'aria-describedby="id_length_helptext"' in box
        assert "required" not in box  # l'une des deux peut rester vide


@pytest.mark.parametrize(
    ("minutes", "hours_box", "minutes_box"), [(45, "0", "45"), (60, "1", "00"), (605, "10", "05")]
)
def test_a_known_duration_fills_both_boxes(minutes, hours_box, minutes_box):
    boxes = _inputs(Sample(initial={"length": minutes}))
    assert f'value="{hours_box}"' in boxes["length_h"]
    assert f'value="{minutes_box}"' in boxes["length_min"]


@pytest.mark.parametrize(
    ("hours", "minutes", "total"),
    [
        ("1", "30", 90),
        ("1", "5", 65),
        ("2", "", 120),
        ("", "20", 20),
        ("0", "20", 20),
        ("", "90", 90),
        ("1,5", "", 90),
        ("1.5", "", 90),
        ("0,33", "", 20),
        # Écrit d'un trait au clavier de l'ordinateur, comme dans l'ancien champ.
        ("1 h 30", "", 90),
        ("1:30", "", 90),
        (" 1 ", " 30 ", 90),
    ],
)
def test_what_is_typed_becomes_minutes(hours, minutes, total):
    form = Sample({"length_h": hours, "length_min": minutes})
    assert form.is_valid(), form.errors
    assert form.cleaned_data["length"] == total


@pytest.mark.parametrize("text", ["1 h 30", "1:30", "1,5", "90 min"])
def test_a_page_opened_before_the_update_still_works(text):
    """Un seul champ, le nom d'avant (D-071)."""
    form = Sample({"length": text})
    assert form.is_valid(), form.errors
    assert form.cleaned_data["length"] == 90


@pytest.mark.parametrize(
    ("hours", "minutes", "error"),
    [
        ("1", "75", MINUTES_RANGE),
        ("1", "9" * 6000, MINUTES_RANGE),
        ("1,5", "30", WHOLE_HOURS),
        ("deux", "30", WHOLE_HOURS),
        ("deux", "", "Durée fausse."),
        ("", "vingt", "Durée fausse."),
        ("1", "vingt", "Durée fausse."),
        ("0", "0", "Durée fausse."),
        ("13", "", "Durée fausse."),
        ("1", "7", "Durée fausse."),
        ("²", "30", "Durée fausse."),
        ("1", "²", "Durée fausse."),
        ("1", "①", "Durée fausse."),
        ("\x00", "30", WHOLE_HOURS),
    ],
)
def test_a_wrong_duration_is_refused_and_kept_as_typed(hours, minutes, error):
    form = Sample({"length_h": hours, "length_min": minutes})
    assert form.errors["length"] == [error]
    boxes = _inputs(form)
    assert f'value="{hours}"' in boxes["length_h"] or not hours
    assert f'value="{minutes}"' in boxes["length_min"] or not minutes
    for box in boxes.values():
        assert 'aria-invalid="true"' in box and "id_length_error" in box


def test_nothing_typed_is_asked_for_or_left_empty():
    assert Sample({"length_h": "", "length_min": " "}).has_error("length", "required")
    assert Sample({}).has_error("length", "required")
    form = CountedForm({"version": "1", "counted_h": "", "counted_min": ""})
    assert form.is_valid() and form.cleaned_data["counted"] is None


def test_decimal_hours_go_to_the_nearest_minute():
    """« 0,33 » était refusé pour les heures supplémentaires, accepté pour une intervention."""
    assert parse_minutes("1,33", maximum=720, invalid="non") == 80
    with pytest.raises(ValidationError):
        parse_minutes("2,52", maximum=720, invalid="non")  # 2 h 31 : pas un pas de 5 minutes
    with pytest.raises(ValidationError) as caught:
        parse_minutes("2:60", maximum=5995, invalid=COUNTED_INVALID)
    assert caught.value.messages == [MINUTES_RANGE]
