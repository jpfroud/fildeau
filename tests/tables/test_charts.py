"""Graphiques des statistiques (US5, research.md R6, D-347 ; FR-016, SC-006) : la plus grande
valeur remplit le graphique (F14), axe zéro, négatifs de l'autre côté de l'axe, valeurs
écrites ; SVG accessible sans attribut ``style`` ; tableau des chiffres qui reprend toutes les
valeurs."""

import re
from decimal import Decimal

import pytest
from django.template.loader import render_to_string

from apps.tables import charts
from apps.tables.columns import money_text


@pytest.mark.parametrize(("value", "scale"), [(0, 1), (0.3, 0.3), (7, 7), (328, 328)])
def test_the_largest_value_is_the_scale(value, scale):
    assert charts.scale_of(value) == pytest.approx(scale)


def _months():
    return charts.columns(
        "essai-mois",
        "Interventions par mois",
        "Barres par mois.",
        ["oct. 26", "nov. 26"],
        [charts.Series("Demandées", (5, 8)), charts.Series("Terminées", (0, None))],
    )


def test_columns_are_drawn_to_scale_from_the_zero_axis():
    chart = _months()
    first, second, third, fourth = chart.bars
    zero_y = chart.zero[1]
    assert (first.text, third.text) == ("5", "8")  # échelle 8 : la plus haute remplit tout
    assert third.y == pytest.approx(22)  # haut de la zone de dessin (F14)
    assert first.y + first.height == third.y + third.height == pytest.approx(zero_y)
    assert third.height / first.height == pytest.approx(8 / 5)
    # Relecture du 22.12.2026 : rien d'écrit au-dessus d'une barre vide, zéro ou sans valeur.
    assert (second.hatched, second.height, second.text) == (True, 0, "")
    assert (fourth.height, fourth.text) == (0, "")
    assert chart.legend == (("Demandées", False), ("Terminées", True))
    assert [bar.text for bar in chart.phone.bars] == ["5", "", "8", ""]  # et au téléphone


def test_a_measured_zero_keeps_a_short_bar_without_a_number():
    """Relecture du 22.12.2026 : un délai « le jour même » (zéro mesuré) garde une barre très
    courte, sans chiffre, pour ne pas le confondre avec un mois sans intervention."""
    delays = charts.Series("Délai", (Decimal("0"), None, Decimal("2.5")), str, zero_is_value=True)
    chart = charts.columns("essai-delais", "Délais par mois", "Barres.", ["a", "b", "c"], [delays])
    same_day, nothing, measured = chart.bars
    assert (same_day.height, same_day.text) == (charts.STUB, "")
    assert (nothing.height, nothing.text) == (0, "")
    assert measured.text == "2.5" and measured.height > charts.STUB
    same_day, nothing, measured = chart.phone.bars
    assert (same_day.width, same_day.text) == (charts.STUB, "")
    assert (nothing.width, nothing.text) == (0, "")


def test_a_negative_value_starts_on_the_other_side_of_the_axis():
    chart = charts.rows(
        "essai-chantiers",
        "Rentabilité",
        "Une barre par chantier.",
        ["CH-1 · Villa", "CH-2 · Atelier"],
        charts.Series("Rentabilité", (Decimal("3000"), Decimal("-1200.50")), money_text),
    )
    gain, loss = chart.bars
    zero_x = chart.zero[0]
    assert gain.x == pytest.approx(zero_x) and not gain.negative
    assert loss.x + loss.width == pytest.approx(zero_x, abs=0.2) and loss.negative  # au dixième
    assert loss.text.startswith("CHF -1") and loss.text_x > zero_x  # signe écrit, lisible
    assert gain.width / loss.width == pytest.approx(3000 / 1200.5, rel=0.01)  # valeurs exactes
    assert gain.x + gain.width == pytest.approx(640 - 100, abs=0.2)  # jusqu'aux chiffres (F14)


def test_the_svg_is_accessible_without_style_and_the_table_repeats_every_value():
    chart = _months()
    figures = charts.Figures(
        "Interventions par mois", ("Mois", "Demandées", "Terminées"), (("Octobre 2026", "5", "0"),)
    )
    html = render_to_string("tables/_chart.html", {"chart": chart, "figures": figures})
    svg = html[html.index("<svg") : html.index("</svg>")]
    assert 'role="img"' in svg
    assert re.search(r'<svg [^>]*><title id="essai-mois-titre">[^<]+</title><desc id=', svg)
    assert 'aria-labelledby="essai-mois-titre essai-mois-desc"' in svg
    assert html.count('id="essai-mois-titre"') == html.count('id="essai-mois-desc"') == 1
    assert '<pattern id="essai-mois-hachures"' in svg
    assert 'fill="url(#essai-mois-hachures)"' in svg
    assert " style=" not in html and "<style" not in html
    assert re.search(r'x="\d+\.\d"', svg) and not re.search(r'x="\d+,\d"', svg)  # pas de virgule
    for bar in chart.bars:
        assert f">{bar.text}</text>" in svg
    for value in ("Octobre 2026", "5", "0"):
        assert f">{value}</t" in html.split("<table", 1)[1]


def _texts_fit(chart):
    """Aucune valeur ni libellé ne sort du graphique ni ne touche une barre : estimation large
    d'un caractère (``PHONE_CHAR``), valeurs alignées sur le bord droit."""
    for bar in chart.bars:
        assert bar.anchor == "end" and bar.text_x <= chart.width
        assert (
            bar.x >= 0 and bar.x + bar.width + 4 <= bar.text_x - len(bar.text) * charts.PHONE_CHAR
        )
    for tick in chart.ticks:
        assert tick.x + len(tick.text) * charts.PHONE_CHAR <= chart.width + charts.PHONE_CHAR
        assert tick.x > chart.zero[0]  # le libellé ne croise jamais l'axe zéro


def test_each_chart_has_a_phone_variant_with_one_row_per_label():
    """R-15 (vrai Safari d'iPhone : textes à 6 px) : variante de 320 de large, une ligne de texte
    puis une barre par série et par libellé, les mêmes valeurs écrites."""
    chart = _months()
    phone = chart.phone
    assert (phone.uid, phone.width) == ("essai-mois-tel", charts.PHONE_WIDTH)
    assert [bar.text for bar in phone.bars] == [bar.text for bar in chart.bars]
    assert [tick.text for tick in phone.ticks] == ["oct. 26", "nov. 26"]
    assert phone.legend == chart.legend and phone.phone is None
    first, second, third, _fourth = phone.bars
    assert third.y > second.y > first.y and second.hatched
    assert third.width / first.width == pytest.approx(8 / 5, rel=0.01)  # au dixième
    _texts_fit(phone)


def test_the_phone_variant_keeps_losses_and_long_names_inside():
    names = ["Rénovation complète de la salle de bain · CH-1", "Atelier · CH-2"]
    series = charts.Series("Rentabilité", (Decimal("16504"), Decimal("-1200.50")), money_text)
    phone = charts.rows("essai-chantiers", "Rentabilité", "Une barre.", names, series).phone
    gain, loss = phone.bars
    zero_x = phone.zero[0]
    assert gain.x == pytest.approx(zero_x) and loss.x + loss.width == pytest.approx(zero_x, abs=0.2)
    assert phone.ticks[0].text.endswith("…") and phone.ticks[1].text == names[1]
    _texts_fit(phone)


def test_the_chart_html_has_both_drawings_and_the_figures_fold():
    chart = _months()
    figures = charts.Figures(
        "Interventions par mois", ("Mois", "Demandées"), (("Octobre 2026", "5"),)
    )
    html = render_to_string("tables/_chart.html", {"chart": chart, "figures": figures})
    assert html.count('<svg class="tbl-chart-svg"') == 2
    assert html.count('id="essai-mois-titre"') == html.count('id="essai-mois-tel-titre"') == 1
    assert '<pattern id="essai-mois-tel-hachures"' in html
    fold = html.split('<details class="tbl-figures-fold">', 1)[1]
    assert fold.startswith('\n  <summary class="button secondary">Voir les chiffres</summary>')
    assert "<table" in fold
