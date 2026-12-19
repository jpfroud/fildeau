"""Liens dans le texte d'un message (FR-010, research.md R6, TM-037) : rien d'autre qu'une
adresse ``http(s)`` ou ``www.`` ne devient du code."""

import pytest

from apps.chat.text import linkify

LINK = '<a href="{href}" rel="noopener noreferrer" target="_blank">{label}</a>'


def link(href, label=None):
    return LINK.format(href=href, label=label or href)


def test_plain_text_is_escaped():
    assert linkify("<b>gras</b> & « guillemets » \"doubles\" 'simples'") == (
        "&lt;b&gt;gras&lt;/b&gt; &amp; « guillemets » &quot;doubles&quot; &#x27;simples&#x27;"
    )


def test_a_script_stays_text():
    assert linkify("<script>alert(1)</script>") == "&lt;script&gt;alert(1)&lt;/script&gt;"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("https://exemple.ch/plan.pdf", link("https://exemple.ch/plan.pdf")),
        ("http://exemple.ch", link("http://exemple.ch")),
        ("HTTPS://EXEMPLE.CH", link("HTTPS://EXEMPLE.CH")),
        ("www.exemple.ch", link("https://www.exemple.ch", "www.exemple.ch")),
        (
            "Voir www.exemple.ch.",
            "Voir " + link("https://www.exemple.ch", "www.exemple.ch") + ".",
        ),
        (
            "Le plan (https://exemple.ch/a) est prêt !",
            "Le plan (" + link("https://exemple.ch/a") + ") est prêt !",
        ),
        (
            "https://exemple.ch/wiki/Robinet_(eau)",
            link("https://exemple.ch/wiki/Robinet_(eau)"),
        ),
        (
            "Adresse : https://exemple.ch/?a=1&b=2, merci",
            "Adresse : " + link("https://exemple.ch/?a=1&amp;b=2") + ", merci",
        ),
    ],
)
def test_web_addresses_become_links(text, expected):
    assert linkify(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "javascript:alert(1)",
        "JaVaScRiPt:alert(document.cookie)",
        "data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==",
        "vbscript:msgbox(1)",
        "ftp://exemple.ch/fichier",
        "mailto:bureau@exemple.ch",
        "https://",
        "https://.",
        "www.",
        "www..",
        "www.!?",
        "bureau@www.exemple.ch",
        "awww.exemple.ch",
    ],
)
def test_other_schemes_and_fragments_stay_text(text):
    assert "<a" not in linkify(text)


def test_a_quote_ends_the_address_and_is_escaped():
    result = linkify('https://exemple.ch/"onmouseover="alert(1)')
    assert result == link("https://exemple.ch/") + "&quot;onmouseover=&quot;alert(1)"


def test_an_angle_bracket_ends_the_address():
    result = linkify("https://exemple.ch/<script>alert(1)</script>")
    assert result == (link("https://exemple.ch/") + "&lt;script&gt;alert(1)&lt;/script&gt;")


def test_a_single_quote_inside_an_address_cannot_leave_the_attribute():
    result = linkify("https://exemple.ch/l'eau")
    assert result == link("https://exemple.ch/l&#x27;eau")


def test_line_breaks_and_several_links_are_kept():
    text = "Ligne 1 https://a.ch\nLigne 2 www.b.ch\n\nFin"
    assert linkify(text) == (
        "Ligne 1 "
        + link("https://a.ch")
        + "\nLigne 2 "
        + link("https://www.b.ch", "www.b.ch")
        + "\n\nFin"
    )
