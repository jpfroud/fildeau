"""Façons d'écrire les choses, à un seul endroit du code (relecture de l'iPhone, lot L1).

Un numéro de téléphone écrit dans une page est toujours un vrai lien « tel: » (D-378) : la page
dit à l'iPhone de ne rien deviner (``format-detection``), sinon il prenait « 2026-0145 » pour un
numéro à appeler. Une adresse e-mail est un lien « mailto: », coupé au besoin avant « @ »
(D-420).

Un montant s'écrit à la suisse, à l'écran comme dans les champs : « CHF 21'500.00 », apostrophe
entre les milliers et point avant les centimes (D-391). Django l'échappe en « &#x27; » dans le
HTML, que le navigateur montre comme une apostrophe : aucun texte n'est marqué sûr ici.

Une date s'écrit sous deux formes : courte « 21.12.2026 », longue « lundi 21.12.2026 » ; un
moment « 21.12.2026 à 14:32 » ; une période « du 09.12.2026 au 11.12.2026 » (« le 09.12.2026 »
pour un seul jour). En début de ligne, le gabarit met la majuscule (« |capfirst ») (D-393). Un seul
endroit écrit le mois en lettres : sous le titre du tableau de bord et des accueils, « Mardi
17 novembre 2026 » (« |full_day ») (D-604).

« de » s'élide devant un nom qui commence par une voyelle : « Heures d'Alix », « Heures de Tom »
(B-F2, D-394).

Une durée (« 1 h 30 ») et la ponctuation double d'un texte composé par le serveur ne se coupent
pas en fin de ligne (D-425) ; dans un titre, nos numéros non plus (D-408). Le « · » entre deux
informations ne reste jamais seul au bout d'une ligne (« {% dot %} », D-407).

La taille d'un fichier s'écrit « 340 Ko » ou « 2,4 Mo », jamais « Kio », « Mio » ni « 0 Mo »
(« |file_size », D-697). Son nom reste sur une ligne, jamais coupé à un trait d'union : trop
long, il perd son milieu (« {% file_name %} », R40-5).
"""

import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from urllib.parse import quote

from django import template
from django.utils.html import format_html, format_html_join

register = template.Library()

CENT = Decimal("0.01")

# « +41 (0)22 … » : le zéro entre parenthèses ne se compose pas depuis l'étranger.
_INTERNATIONAL_ZERO = re.compile(r"^(\+\d{1,3})\s*\(0\)")


@register.filter
def tel_href(number) -> str:
    """Adresse « tel: » d'un numéro écrit à la main (chiffres, espaces et « + ( ) - . ») :
    les chiffres et le « + » de tête seulement ; vide s'il n'y a aucun chiffre."""
    text = _INTERNATIONAL_ZERO.sub(r"\1", str(number or "").strip())
    digits = re.sub(r"\D", "", text)
    if not digits:
        return ""
    return f"tel:{'+' if text.startswith('+') else ''}{digits}"


@register.filter
def phone_link(number) -> str:
    """Le numéro tel qu'il est écrit, en lien « tel: » ; vide sans numéro (``|default`` ensuite)."""
    href = tel_href(number)
    if not href:
        return ""
    return format_html('<a class="tel" href="{}">{}</a>', href, str(number).strip())


@register.filter
def mail_link(address) -> str:
    """L'adresse e-mail en lien « mailto: » ; trop longue pour sa ligne, elle se coupe avant « @ »
    plutôt qu'au milieu d'un mot (D-420). Vide sans adresse (``|default`` ensuite)."""
    text = str(address or "").strip()
    name, at, host = text.rpartition("@")
    if not at:
        return ""
    return format_html('<a href="mailto:{}">{}<wbr>@{}</a>', quote(text, safe="@"), name, host)


def swiss_amount(value) -> str:
    """« 21'500.00 », « 68.00 », « -1'200.50 » : arrondi au centime, sans « CHF »."""
    amount = Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)
    text = f"{abs(amount):,.2f}".replace(",", "'")
    return f"-{text}" if amount < 0 else text


def chf_text(value) -> str:
    """« CHF 21'500.00 » : la seule écriture d'un montant en francs (D-391)."""
    return f"CHF {swiss_amount(value)}"


@register.filter
def chf(value) -> str:
    """« CHF 21'500.00 » à l'écran ; vide sans montant (``|default`` ensuite)."""
    if value is None or value == "":
        return ""
    try:
        return chf_text(value)
    except InvalidOperation, TypeError, ValueError:
        return ""


VOWELS = "aàâäeéèêëiîïoôöuùûüyÿœæ"


@register.filter
def de(name) -> str:
    """« de Tom Terrain », « d'Alix Arve » : le nom reste du texte, échappé par le gabarit."""
    text = str(name)
    return f"d'{text}" if text[:1].lower() in VOWELS else f"de {text}"


@register.filter
def keep_number(street) -> str:
    """« Rue de l'Exemple 12 » : le numéro reste avec le mot d'avant (espace insécable), jamais
    seul au début d'une ligne (I-21, D-520). Le texte reste échappé par le gabarit."""
    text = str(street)
    head, space, last = text.rpartition(" ")
    if not space or not head.strip() or not last[:1].isdigit():
        return text
    return f"{head}\u00a0{last}"


# Espaces insécables (D-425, D-826), les mêmes règles que ``core/static/core/spacing.js`` pour les
# pages : ``tests/e2e/test_spacing.py`` compare les deux.
_UNBROKEN = re.compile(
    r"(?<=\d) (?=(?:h|min|Ko|Mo|Go|mm|cm|km|kg|m)(?![a-zà-ÿ²³0-9])|%)"  # « 7 h », « 20 Mo »
    r"|(?<=\d h) (?=\d\d(?!\d))"  # « 7 h 35 »
    r"|(?<!\s) (?=[:;?!»])|(?<=«) (?=\S)"  # ponctuation double, « guillemets »
    r"|(?<=\d) (?=– \d)|(?<=\d –) (?=\d)"  # « 10:00 – 15:30 »
    r"|(?<=\b[Éé]tage) (?=-?\d)"  # « étage 1 »
    r"|(?:(?<=\b[DdAa]u)|(?<=\b[Ll]e)) (?=\d\d\.\d\d)"  # « du 02.12.2026 »
    r"|(?<=\b\d{4}) (?=[A-ZÀ-Ý][a-zà-ÿ])"  # « 1200 Genève »
    r"|(?<=CHF) (?=-?\d)"
)


@register.filter
def unbroken(text) -> str:
    """Le même texte, sans coupure au milieu d'une durée, d'une plage, d'un nombre et de son unité,
    ni avant « : » (D-425, D-826). Toutes les pages le font aussi au chargement ; ce filtre sert au
    PDF et aux textes qui doivent l'avoir sans script. À l'écran et au PDF
    seulement : les exports et le journal gardent leurs espaces ordinaires."""
    return _UNBROKEN.sub("\u00a0", str(text or ""))


# Nos numéros : « 2026-0145 » (intervention) et « CH-2026-001 » (chantier).
_NUMBER = re.compile(r"\b((?:CH-)?\d{4}-\d{3,5})\b")


@register.filter
def whole_numbers(text) -> str:
    """Un titre dont les numéros passent entiers à la ligne : « Modifier l'intervention » puis
    « 2026-0145 », jamais « 2026- » puis « 0145 » (D-408). À mettre dans un seul ``<span>`` avec
    le reste du titre : un titre à icône range ses enfants côte à côte."""
    pieces = enumerate(_NUMBER.split(str(text or "")))
    return format_html_join(
        "",
        "{}",
        (
            (format_html('<span class="nobr">{}</span>', piece) if rank % 2 else piece,)
            for rank, piece in pieces
        ),
    )


@register.filter
def file_size(size) -> str:
    """« 340 Ko », « 2,4 Mo », « 40 Mo » : la taille d'un fichier (D-697), comptée comme les limites
    des envois (un Ko vaut 1024 octets), au moins « 1 Ko » ; vide sans taille. ``upload.js`` écrit
    de même les fichiers choisis."""
    if size is None or size == "":
        return ""
    kilobytes = (Decimal(size) / 1024).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    if kilobytes < 1000:
        return f"{max(kilobytes, 1)}\u00a0Ko"
    megabytes = (Decimal(size) / 1024**2).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{str(megabytes).removesuffix('.0').replace('.', ',')}\u00a0Mo"


# Fin d'un nom de fichier toujours lisible : quelques lettres et l'extension (R40-5), comme chat.js.
NAME_END = 8


@register.simple_tag
def file_name(name) -> str:
    """Nom d'un fichier sur une seule ligne, coupé au milieu s'il est trop long pour la place : le
    début et la fin (« Plan des colonnes…ce C.pdf ») se lisent ; le nom entier au survol et pour un
    lecteur d'écran. Un accent écrit à part (fichiers d'un Mac) reste avec sa lettre."""
    text = unicodedata.normalize("NFC", str(name or ""))
    cut = max(0, len(text) - NAME_END)
    return format_html(
        '<span class="file-name" title="{0}"><span class="visually-hidden">{0}</span>'
        '<span class="file-name-start" aria-hidden="true">{1}</span>'
        '<span class="file-name-end" aria-hidden="true">{2}</span></span>',
        text,
        text[:cut],
        text[cut:],
    )


@register.simple_tag
def dot() -> str:
    """« · » entre deux informations d'une même ligne : ``{{ rue }}{% dot %}{{ étage }}``, sans
    espace autour. Le point est dessiné sur une espace (site.css) : quand la ligne se coupe là,
    l'espace disparaît et le point avec elle, jamais seul en fin ni en début de ligne (I-20,
    D-407)."""
    return format_html('<span class="{}"> </span>', "dot")


@register.filter
def dotted(text) -> str:
    """Le même séparateur dans un texte composé par le serveur : « Férié · Noël » (D-407)."""
    parts = ((part,) for part in str(text or "").split(" · "))
    return format_html_join(dot(), "{}", parts)


# Dates (D-393) ------------------------------------------------------------------------------------

WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MONTHS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)


def long_date(day, year: bool = True) -> str:
    """« lundi 14.12.2026 » : jour de la semaine en français, quelle que soit la langue active ;
    sans l'année, « lundi 14.12 »."""
    name = WEEKDAYS[day.weekday()]
    return f"{name} {day:%d.%m.%Y}" if year else f"{name} {day:%d.%m}"


def period_text(start, end) -> str:
    """« du 09.12.2026 au 11.12.2026 » ; un seul jour : « le 09.12.2026 »."""
    if start == end:
        return f"le {start:%d.%m.%Y}"
    return f"du {start:%d.%m.%Y} au {end:%d.%m.%Y}"


@register.filter
def long_day(day) -> str:
    """``{{ jour|long_day|capfirst }}`` : « Lundi 14.12.2026 » ; vide sans jour."""
    return long_date(day) if day else ""


@register.filter
def full_day(day) -> str:
    """``{{ today|full_day|capfirst }}`` : « Mardi 17 novembre 2026 », « Mardi 1er décembre 2026 » ;
    vide sans jour. Seulement sous le titre du tableau de bord et des accueils, comme s1-07 et
    s1-13 (D-604) ; partout ailleurs, ``long_day``."""
    if not day:
        return ""
    number = "1er" if day.day == 1 else day.day
    return f"{WEEKDAYS[day.weekday()]} {number} {MONTHS[day.month - 1]} {day.year}"


@register.filter
def period(start, end) -> str:
    """``{{ debut|period:fin|capfirst }}`` : « Du 09.12.2026 au 11.12.2026 » ; vide sans début."""
    if not start:
        return ""
    return period_text(start, end or start)


@register.filter
def short_period(start, end) -> str:
    """``{{ debut|short_period:fin|capfirst }}`` : « 16.11 – 24.11 », ou « Mardi 17.11 » pour un
    seul jour ; sur une carte du téléphone, à la place des heures (s1-07, D-457). La période
    entière (``period``) reste écrite à côté pour les lecteurs d'écran."""
    if not start:
        return ""
    if not end or start == end:
        return f"{WEEKDAYS[start.weekday()]} {start:%d.%m}"
    return f"{start:%d.%m} – {end:%d.%m}"
