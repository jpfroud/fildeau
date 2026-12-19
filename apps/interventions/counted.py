"""Durée comptée et heures facturables d'une intervention (lot F6, spec 015, FR-018 à FR-020,
D-262, D-267, research.md R5).

La durée comptée est fixée par le bureau (un dépannage d'1 h, de 2 h 30, déplacement compris).
Les heures facturables sont cette durée, sinon les heures saisies gardées. Le dépassement vaut
les heures saisies moins la durée comptée, s'il est positif. Rien de cela n'est jamais montré au
terrain (FR-021) : seules les vues du bureau appellent ce module, et aucune notification n'en
part (FR-020).
"""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError

from .models import COUNTED_MAX, COUNTED_STEP, duration_label

# Lues après que ``parse_minutes`` a ramené chaque suite d'espaces à une seule : un séparateur est
# donc une espace facultative. Deux « \s* » séparés par un groupe facultatif faisaient un retour
# arrière quadratique sur une longue suite d'espaces (CodeQL py/polynomial-redos).
# PREUVE D-321, NE PAS FUSIONNER : motif de la PR 53 (bada57d), alerte py/polynomial-redos.
COUNTED_FORMAT = re.compile(r"(\d{1,3})\s*(?:h|:)\s*(\d{1,2})?(?:\s*min)?")
COUNTED_MINUTES = re.compile(r"(\d{1,4}) ?min")
COUNTED_INVALID = (
    "Durée comptée : en heures, par exemple 2 h 30, 2:30 ou 2,5, de 5 min à 99 h 55 par pas de "
    "5 minutes."
)


@dataclass(frozen=True)
class Billable:
    """Heures saisies, durée comptée (None : pas fixée), heures facturables et dépassement, en
    minutes."""

    entered: int
    counted: int | None

    @property
    def billable(self) -> int:
        return self.counted if self.counted is not None else self.entered

    @property
    def overrun(self) -> int:
        if self.counted is None:
            return 0
        return max(self.entered - self.counted, 0)

    @property
    def entered_text(self) -> str:
        return duration_label(self.entered) if self.entered else ""

    @property
    def counted_text(self) -> str:
        return duration_label(self.counted) if self.counted is not None else ""

    @property
    def billable_text(self) -> str:
        return duration_label(self.billable) if self.billable else ""

    @property
    def overrun_text(self) -> str:
        return duration_label(self.overrun) if self.overrun else ""


def billable(entries, counted: int | None) -> Billable:
    """Les heures facturables d'une intervention, de ses saisies gardées (FR-019)."""
    return Billable(
        entered=sum(entry.minutes for entry in entries if entry.removed_at is None),
        counted=counted,
    )


def parse_minutes(text: str, *, maximum: int, invalid: str, step: int = COUNTED_STEP) -> int | None:
    """« 2 h 30 », « 2:30 », « 2 h », « 45 min », « 2,5 » ou « 2.5 » en minutes, de ``step`` à
    ``maximum`` par ``step`` ; vide : None. Sinon ``ValidationError(invalid)``. Sert aussi aux
    heures supplémentaires notées (lot F6, FR-025)."""
    # Toute suite d'espaces (tabulations et espaces insécables comprises) devient une espace.
    text = (text or "").strip().lower().replace(",", ".")
    if not text:
        return None
    if match := COUNTED_MINUTES.fullmatch(text):
        total = int(match.group(1))
    elif match := COUNTED_FORMAT.fullmatch(text):
        hours, minutes = int(match.group(1)), int(match.group(2) or 0)
        if minutes >= 60:
            raise ValidationError(invalid)
        total = hours * 60 + minutes
    else:
        try:
            hours = Decimal(text)
        except InvalidOperation:
            raise ValidationError(invalid) from None
        # Bornée avant tout calcul : « 1e999999 » ferait déborder le décimal.
        if not hours.is_finite() or not 0 < hours <= Decimal(maximum) / 60:
            raise ValidationError(invalid)
        total = hours * 60
        if total != total.to_integral_value():
            raise ValidationError(invalid)
        total = int(total)
    if not step <= total <= maximum or total % step:
        raise ValidationError(invalid)
    return total


def parse_counted(text: str) -> int | None:
    """La durée comptée saisie, en minutes ; vide : None (effacer)."""
    return parse_minutes(text, maximum=COUNTED_MAX, invalid=COUNTED_INVALID)
