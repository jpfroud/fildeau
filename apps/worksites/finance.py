"""Suivi financier d'un chantier (spec 020, D-332 à D-334, D-338, research.md R4).

Calculs purs, en ``Decimal`` et jamais en flottant, arrondis au plus proche, la moitié vers le
haut (``ROUND_HALF_UP``) :

- reste à facturer sur le devis = devis − acomptes, jamais négatif ; au-delà, l'excédent
  s'écrit à part ; sans devis, rien à calculer ;
- main-d'œuvre = minutes × coût horaire ÷ 60, au centime ; rentabilité = devis − main-d'œuvre ;
  part du devis au dixième (aucune pour un devis à 0) ; il manque une valeur : rien de calculé ;
- budget consommé en pour cent entier ; dépassement en minutes.

Les montants s'écrivent « CHF 12'000.00 » (``chf``, D-391), à l'écran comme dans le journal
(revue technique, R3).
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from functools import cached_property

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from apps.core.audit import record
from apps.core.models import AuditEntry
from apps.core.templatetags.texts import chf_text
from apps.interventions.models import duration_label

from . import extras
from .models import Deposit, ExtraWork, ExtraWorkState, LabourCost, Photo, Worksite

TO_CLASSIFY = ExtraWorkState.TO_CLASSIFY

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
TENTH = Decimal("0.1")
UNIT = Decimal("1")
# Ce qui manque pour la rentabilité (D-334), dans l'ordre où la carte l'écrit.
MISSING_QUOTE = "le montant du devis"
MISSING_HOURS = "les heures du chantier"
MISSING_RATE = "le coût horaire moyen"
# Réserve de « Tableaux » (décision 20 du plan du bureau, lot L5, C-B2) : sous le tableau
# « Chantiers » et sous le graphique des statistiques, la même phrase.
PROFIT_RESERVE = (
    "Rentabilité : devis moins la main-d'œuvre, sans le matériel ni les travaux "
    "supplémentaires ; seuls les chantiers terminés ou facturés ont un chiffre."
)


def chf(amount: Decimal) -> str:
    """« CHF 12'000.00 » : la même écriture partout (D-391, ``core.templatetags.texts``)."""
    return chf_text(amount)


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Balance:
    """Devis, total des acomptes, reste à facturer (``None`` sans devis) et excédent."""

    quote: Decimal | None
    deposits: Decimal
    remaining: Decimal | None
    excess: Decimal


@dataclass(frozen=True)
class Invoice:
    """Facture d'un chantier facturé (relecture iOS du groupe 2, R-1, D-536) : sa référence et
    le jour où elle a été notée, écrits à la place du reste à facturer."""

    reference: str
    day: date


def invoice_of(worksite) -> Invoice | None:
    """La facture du chantier, ou ``None`` tant qu'il n'est pas facturé."""
    if not worksite.is_invoiced or worksite.invoiced_at is None:
        return None
    return Invoice(worksite.invoice_reference, timezone.localdate(worksite.invoiced_at))


def balance(quote: Decimal | None, amounts: Iterable[Decimal]) -> Balance:
    """Reste à facturer sur le devis : jamais négatif, l'excédent des acomptes à part."""
    total = _cents(sum(amounts, ZERO))
    if quote is None:
        return Balance(quote=None, deposits=total, remaining=None, excess=ZERO)
    rest = _cents(quote - total)
    return Balance(
        quote=quote,
        deposits=total,
        remaining=max(rest, ZERO),
        excess=max(-rest, ZERO),
    )


def labour(minutes: int, rate: Decimal) -> Decimal:
    """Coût de la main-d'œuvre : minutes × coût horaire ÷ 60, au centime (la moitié monte)."""
    return _cents(Decimal(minutes) * rate / 60)


@dataclass(frozen=True)
class Profit:
    """Rentabilité d'un chantier (D-334) ; ``missing`` : ce qui manque pour la calculer."""

    labour: Decimal | None = None
    amount: Decimal | None = None
    share: Decimal | None = None  # pour cent du devis, au dixième ; aucune pour un devis à 0
    missing: tuple[str, ...] = ()

    @property
    def loss(self) -> bool:
        return self.amount is not None and self.amount < 0

    @property
    def lost(self) -> Decimal | None:
        """Montant de la perte, positif, pour « Perte de CHF … » (FR-018)."""
        return -self.amount if self.loss else None


def profitability(quote: Decimal | None, minutes: int | None, rate: Decimal | None) -> Profit:
    """Devis moins heures × coût horaire ; une valeur manque : ce qui manque, sans chiffre."""
    missing = tuple(
        text
        for text, value in (
            (MISSING_QUOTE, quote),
            (MISSING_HOURS, minutes),
            (MISSING_RATE, rate),
        )
        if value is None
    )
    if missing:
        return Profit(missing=missing)
    cost = labour(minutes, rate)
    amount = _cents(quote - cost)
    share = None
    if quote != 0:
        share = (amount / quote * 100).quantize(TENTH, rounding=ROUND_HALF_UP)
    return Profit(labour=cost, amount=amount, share=share)


@dataclass(frozen=True)
class BudgetUse:
    """Budget d'heures comparé aux heures du chantier (D-333)."""

    hours: int
    minutes: int
    percent: int
    over_minutes: int

    @property
    def over(self) -> bool:
        return self.over_minutes > 0


def budget_use(minutes: int | None, hours: int | None) -> BudgetUse | None:
    """Part consommée en pour cent entier (la moitié monte) et dépassement ; rien sans budget
    ou sans les heures du chantier."""
    if hours is None or minutes is None:
        return None
    planned = hours * 60
    percent = int((Decimal(minutes) * 100 / planned).quantize(UNIT, rounding=ROUND_HALF_UP))
    return BudgetUse(
        hours=hours, minutes=minutes, percent=percent, over_minutes=max(0, minutes - planned)
    )


def hours_label(minutes: int) -> str:
    """« 96 h 30 », « 45 min » ou « 0 h » (même écriture que les heures du lot F6)."""
    return duration_label(minutes) if minutes else "0 h"


# Récapitulatif (US3, D-331) -----------------------------------------------------------------

RECAP_LATER = (
    "Le récapitulatif se fait à la fin du chantier : toutes ses étapes doivent être terminées."
)


def works_label(count: int) -> str:
    return "travail supplémentaire" if count == 1 else "travaux supplémentaires"


def works_left(billable: int, to_classify: int) -> str:
    """« 1 travail supplémentaire à facturer · 2 à décider » ; vide sans travail. « À décider »
    dit l'état « À classer » dans « À facturer » (mots de la relecture du bureau, G9, D-443)."""
    parts = []
    if billable:
        parts.append(f"{billable} {works_label(billable)} à facturer")
    if to_classify:
        named = "" if parts else f" {works_label(to_classify)}"
        parts.append(f"{to_classify}{named} à décider")
    return " · ".join(parts)


@dataclass(frozen=True)
class RecapPhoto:
    name: str
    url: str
    thumb_url: str


@dataclass(frozen=True)
class RecapWork:
    text: str
    author: str
    at: datetime
    step_label: str
    note: str  # « Noté après la facture »
    photos: tuple


@dataclass(frozen=True)
class DepositLine:
    """Un acompte écrit comme à l'écran : « CHF 3'000.00 du 05.12.2026, réf. … »."""

    pk: int
    amount: Decimal
    day: date
    reference: str
    remove_url: str = ""  # carte du bureau seulement

    @property
    def amount_text(self) -> str:
        return chf(self.amount)


# Acomptes (US4, D-332) ----------------------------------------------------------------------

DEPOSIT_CANCELLED = "Ce chantier est annulé : réactivez-le d'abord."
DEPOSIT_INVOICED = (
    "Ce chantier est facturé : ses acomptes ne changent plus. Effacez d'abord la référence de "
    "facture pour en ajouter ou en retirer, puis saisissez-la de nouveau."
)
DEPOSIT_GONE = "Cet acompte a déjà été retiré."


def deposit_text(amount: Decimal, day: date, reference: str) -> str:
    """« CHF 3'000.00 du 05.12.2026, réf. AC-1 » : au journal comme à l'écran (R3)."""
    text = f"{chf(amount)} du {day:%d.%m.%Y}"
    return f"{text}, réf. {reference}" if reference else text


def _check_open(current: Worksite) -> None:
    """Chantier déjà verrouillé (R8) : ses acomptes changent s'il n'est ni annulé ni facturé."""
    if current.is_cancelled:
        raise ValidationError(DEPOSIT_CANCELLED)
    if current.is_invoiced:
        raise ValidationError(DEPOSIT_INVOICED)


@transaction.atomic
def add_deposit(worksite: Worksite, *, actor, amount: Decimal, day: date, reference: str = ""):
    """Acompte du bureau (FR-012) ; deux envois font deux acomptes, chacun retirable (R8)."""
    current = Worksite.objects.select_for_update().get(pk=worksite.pk)
    _check_open(current)
    deposit = Deposit.objects.create(
        worksite=current, amount=amount, date=day, reference=reference, created_by=actor
    )
    record(
        "worksite.deposit_add",
        actor=actor,
        object_type="worksite",
        object_id=current.pk,
        field=f"deposit:{deposit.pk}",
        new_value=deposit_text(amount, day, reference),
    )
    return deposit


def _paid_amounts(worksite) -> list[Decimal]:
    found = Deposit.objects.filter(worksite=worksite, removed_at__isnull=True)
    return list(found.values_list("amount", flat=True))


def paid(worksite) -> Decimal:
    """Ce qui est déjà versé : la somme des acomptes gardés."""
    return sum(_paid_amounts(worksite), Decimal(0))


def deposit_context(worksite) -> list[str]:
    """À côté d'un nouvel acompte (lot L5, C-G17 ; à droite du formulaire dès 1024 px, décision
    14), bureau seulement, une ligne chacun : « Devis CHF 38'400.00 », « Déjà versé
    CHF 10'000.00 », « Reste CHF 28'400.00 ». Dépasser le devis reste permis (D-332) :
    l'excédent est écrit à la place du reste."""
    found = balance(worksite.quote_amount, _paid_amounts(worksite))

    def whole(amount: Decimal) -> str:  # « CHF » jamais séparé de son nombre à la ligne
        return chf(amount).replace(" ", "\xa0", 1)

    paid = f"Déjà versé {whole(found.deposits)}"
    if found.quote is None:
        return ["Devis à saisir", paid]
    if found.excess:
        return [f"Devis {whole(found.quote)}", paid, f"{whole(found.excess)} de plus que le devis"]
    return [f"Devis {whole(found.quote)}", paid, f"Reste {whole(found.remaining)}"]


@transaction.atomic
def remove_deposit(deposit: Deposit, *, actor) -> bool:
    """Retrait doux (FR-013) : l'acompte sort des totaux et reste au journal ; déjà retiré :
    rien ne change."""
    current = Worksite.objects.select_for_update().get(pk=deposit.worksite_id)
    locked = Deposit.objects.select_for_update().get(pk=deposit.pk)
    if locked.removed_at is not None:
        return False
    _check_open(current)
    locked.removed_at, locked.removed_by = timezone.now(), actor
    locked.save(update_fields=["removed_at", "removed_by"])
    record(
        "worksite.deposit_remove",
        actor=actor,
        object_type="worksite",
        object_id=current.pk,
        field=f"deposit:{locked.pk}",
        old_value=deposit_text(locked.amount, locked.date, locked.reference),
    )
    return True


def deposit_lines(worksite, *, removable: bool = False) -> list[DepositLine]:
    """Acomptes non retirés, par date puis par saisie (une requête)."""
    deposits = Deposit.objects.filter(worksite=worksite, removed_at__isnull=True).order_by(
        "date", "created_at", "pk"
    )
    return [
        DepositLine(
            pk=deposit.pk,
            amount=deposit.amount,
            day=deposit.date,
            reference=deposit.reference,
            remove_url=reverse("worksites:deposit_remove", args=[worksite.number, deposit.pk])
            if removable
            else "",
        )
        for deposit in deposits
    ]


@dataclass(frozen=True)
class Recap:
    """Contenu du récapitulatif (FR-008) : travaux groupés par état, du plus ancien au plus
    récent, avec leurs photos ; acomptes, total et reste à facturer. Jamais la rentabilité.
    ``included`` : ceux que la facture d'un chantier facturé comprend (D-673)."""

    included: tuple
    billable: tuple
    not_billable: tuple
    to_classify: tuple
    deposits: tuple
    balance: Balance
    invoice: Invoice | None = None


def recap(worksite) -> Recap:
    """Récapitulatif d'un chantier, en trois requêtes quel que soit le nombre de travaux et
    d'acomptes (travaux, leurs photos, acomptes)."""
    number = worksite.number
    works = list(
        ExtraWork.objects.filter(worksite=worksite, removed_at__isnull=True)
        .select_related("author", "step")
        .order_by("created_at", "pk")
    )
    photos: dict[int, list] = {}
    for photo in Photo.objects.filter(
        worksite=worksite, removed_at__isnull=True, extra_work__in=[work.pk for work in works]
    ).order_by("uploaded_at", "pk"):
        photos.setdefault(photo.extra_work_id, []).append(
            RecapPhoto(
                name=photo.original_name,
                url=reverse("worksites:photo", args=[number, photo.pk]),
                thumb_url=reverse("worksites:photo_thumb", args=[number, photo.pk]),
            )
        )
    grouped: dict[str, list] = {state: [] for state in (*ExtraWorkState.values, extras.INCLUDED)}
    for work in works:
        grouped[extras.reading(worksite, work)].append(
            RecapWork(
                text=work.text,
                author=work.author.display_name,
                at=timezone.localtime(work.created_at),
                step_label=work.step.label if work.step else "",
                note=extras.note(worksite, work),
                photos=tuple(photos.get(work.pk, ())),
            )
        )
    deposits = deposit_lines(worksite)
    return Recap(
        included=tuple(grouped[extras.INCLUDED]),
        billable=tuple(grouped[ExtraWorkState.BILLABLE]),
        not_billable=tuple(grouped[ExtraWorkState.NOT_BILLABLE]),
        to_classify=tuple(grouped[ExtraWorkState.TO_CLASSIFY]),
        deposits=tuple(deposits),
        balance=balance(worksite.quote_amount, (line.amount for line in deposits)),
        invoice=invoice_of(worksite),
    )


# « À facturer » (US3, D-331 ; revue technique, constats 2.3 et 4.1) ---------------------------


@dataclass(frozen=True)
class InvoiceLine:
    """Un chantier terminé de « À facturer » : sa carte, ses nombres de travaux, son lien."""

    card: object
    billable: int
    to_classify: int
    recap_url: str

    @property
    def extras_text(self) -> str:
        return works_left(self.billable, self.to_classify)


@dataclass(frozen=True)
class AfterInvoice:
    """Un chantier facturé qui a des travaux que sa facture ne comprend pas (D-673) : « À
    décider », ou « À facturer » en plus d'elle."""

    number: str
    name: str
    billable: int = 0
    to_classify: int = 0

    @property
    def url(self) -> str:
        return reverse("worksites:detail", args=[self.number])

    @property
    def text(self) -> str:
        return works_left(self.billable, self.to_classify)


@dataclass(frozen=True)
class ToDecide:
    """Un chantier pas encore terminé dont des travaux attendent la décision du bureau (D-805)."""

    number: str
    name: str
    count: int

    @property
    def url(self) -> str:
        """La fiche, à la liste des travaux, où le bureau les classe."""
        return f"{reverse('worksites:detail', args=[self.number])}#ws-extras-title"

    @property
    def text(self) -> str:
        return works_left(0, self.count)


class InvoiceLines:
    """Lignes de « À facturer », lues au rendu de la boîte seulement (constat 4.1) : le
    tableau de bord reçoit la boîte sans l'afficher et ne fait donc aucune requête pour elle.
    Une seule requête groupée : les nombres de travaux des chantiers terminés, ceux des
    chantiers facturés que la facture ne comprend pas (D-673), et ceux que le bureau doit encore
    classer sur les autres (R35-1, D-805)."""

    def __init__(self, finished):
        self._finished = list(finished)  # (pk, carte) des chantiers terminés

    @cached_property
    def _counts(self) -> list[dict]:
        ids = [pk for pk, _card in self._finished]
        pending = Q(worksite_id__in=ids, state__in=[ExtraWorkState.BILLABLE, TO_CLASSIFY])
        pending |= Q(worksite__cancelled_at__isnull=True, state=TO_CLASSIFY)
        late = Q(worksite__cancelled_at__isnull=True) & ~Q(worksite__invoice_reference="")
        late &= Q(state=TO_CLASSIFY) | Q(state=ExtraWorkState.BILLABLE, after_invoice=True)
        return list(
            ExtraWork.objects.filter(removed_at__isnull=True)
            .filter(pending | late)
            .values(
                "worksite_id",
                "worksite__number",
                "worksite__name",
                "worksite__invoice_reference",
                "state",
            )
            .annotate(count=Count("pk"))
            .order_by("worksite__number", "state")
        )

    @cached_property
    def rows(self) -> list[InvoiceLine]:
        found: dict[int, dict[str, int]] = {}
        for item in self._counts:
            if not item["worksite__invoice_reference"]:
                found.setdefault(item["worksite_id"], {})[item["state"]] = item["count"]
        return [
            InvoiceLine(
                card=card,
                billable=found.get(pk, {}).get(ExtraWorkState.BILLABLE, 0),
                to_classify=found.get(pk, {}).get(TO_CLASSIFY, 0),
                recap_url=reverse("worksites:recap", args=[card.number]),
            )
            for pk, card in self._finished
        ]

    @cached_property
    def to_decide(self) -> list[ToDecide]:
        """Un chantier terminé ou facturé le dit déjà sur sa ligne : jamais deux fois."""
        finished = {pk for pk, _card in self._finished}
        return [
            ToDecide(item["worksite__number"], item["worksite__name"], item["count"])
            for item in self._counts
            if item["state"] == TO_CLASSIFY
            and not item["worksite__invoice_reference"]
            and item["worksite_id"] not in finished
        ]

    @property
    def to_decide_count(self) -> int:
        return sum(site.count for site in self.to_decide)

    @cached_property
    def after_invoice(self) -> list[AfterInvoice]:
        found: dict[tuple[str, str], dict[str, int]] = {}
        for item in self._counts:
            if item["worksite__invoice_reference"]:
                site = (item["worksite__number"], item["worksite__name"])
                found.setdefault(site, {})[item["state"]] = item["count"]
        return [AfterInvoice(number, name, **count) for (number, name), count in found.items()]


# Carte « Suivi financier » (US4 à US6 ; D-332 à D-334, D-337, D-338) --------------------------

CARD_FROZEN = {
    "cancelled": "Chantier annulé : ses acomptes ne changent plus.",
    "invoiced": "Chantier facturé : ses acomptes ne changent plus.",
}


def current_rate() -> Decimal | None:
    """Coût horaire moyen réglé par la Direction, ou ``None`` s'il ne l'est pas encore."""
    found = LabourCost.objects.filter(pk=1).first()
    return found.hourly_rate if found else None


RATE_JOURNAL = {"object_type": "labour_cost", "object_id": "1"}  # lu par « Coût horaire » seul


def rate_text(rate: Decimal) -> str:
    """« CHF 65.00 de l'heure », au journal comme à l'écran."""
    return f"{chf(rate)} de l'heure"


@transaction.atomic
def set_rate(rate: Decimal, *, actor) -> bool:
    """Coût horaire moyen (FR-017, D-334) ; ``True`` s'il a changé. Premier réglage par
    ``get_or_create`` (deux premiers réglages en même temps : l'un crée, l'autre lit la ligne
    puis la change), les suivants sous verrou avant de lire l'ancien montant (revue, constat
    1.3) ; journal seulement d'un changement, le premier compris, avec un ancien montant vide."""
    found, created = LabourCost.objects.get_or_create(
        pk=1, defaults={"hourly_rate": rate, "updated_by": actor}
    )
    old = ""
    if not created:
        found = LabourCost.objects.select_for_update().get(pk=1)
        if found.hourly_rate == rate:
            return False
        old = rate_text(found.hourly_rate)
        found.hourly_rate, found.updated_by, found.updated_at = rate, actor, timezone.now()
        found.save(update_fields=["hourly_rate", "updated_by", "updated_at"])
    record(
        "labour_cost.update",
        actor=actor,
        field="hourly_rate",
        old_value=old,
        new_value=rate_text(rate),
        **RATE_JOURNAL,
    )
    return True


def rate_changes():
    """Changements du coût horaire, du plus récent au plus ancien (page « Coût horaire »)."""
    return (
        AuditEntry.objects.filter(action="labour_cost.update", **RATE_JOURNAL)
        .select_related("actor")
        .order_by("-at", "-id")
    )


@dataclass(frozen=True)
class BudgetLine:
    """Budget d'heures comparé aux heures du chantier (D-333) ; ``use`` vaut ``None`` quand
    les heures ne sont pas disponibles : aucune comparaison."""

    hours: int
    use: BudgetUse | None

    @property
    def planned(self) -> str:
        return f"{self.hours} h"

    @property
    def done(self) -> str:
        return hours_label(self.use.minutes) if self.use else ""

    @property
    def over(self) -> str:
        return duration_label(self.use.over_minutes) if self.use and self.use.over else ""


def budget_line(worksite, hours) -> BudgetLine | None:
    """Le budget d'un chantier face à ses heures (``WorksiteHours`` ou ``None``) ; rien sans
    budget."""
    planned = worksite.hours_budget
    if planned is None:
        return None
    return BudgetLine(planned, budget_use(getattr(hours, "minutes", None), planned))


def hours_line(hours, budget: BudgetLine | None) -> str:
    """« 45 h 21 sur 120 h (38 %) », ou « 45 h 21 » sans budget (lot L5, C-G16) : la même ligne sur
    la fiche et au récapitulatif ; vide sans l'app des heures."""
    if budget is not None and budget.use is not None:
        return f"{budget.done} sur {budget.planned} ({budget.use.percent} %)"
    return hours.total if hours else ""


@dataclass(frozen=True)
class FinanceCard:
    """Contenu de la carte, construit côté serveur. ``profit`` et ``rate`` n'existent que pour
    la Direction : pour le Bureau, ils valent ``None`` et rien du coût horaire n'est lu."""

    quote: Decimal | None
    deposits: tuple
    balance: Balance
    to_classify: int
    billable: int
    included: int  # la facture les comprend (D-673)
    add_url: str
    frozen: str
    recap_url: str
    budget: BudgetLine | None
    hours_missing: bool
    profit: Profit | None = None
    rate: Decimal | None = None
    minutes: int | None = None
    rate_url: str = ""
    # Décision 20 du plan du bureau (lot L5, C-B2) : tant que le chantier n'est pas terminé,
    # « Rentabilité à ce jour » avec la réserve avant le montant, sans le pourcentage.
    finished: bool = False
    progress: int = 0
    invoice: Invoice | None = None

    @property
    def profit_reserve(self) -> str:
        """Réserve écrite avant le montant de la rentabilité."""
        if self.finished:
            return "Chantier terminé. Sans le matériel."
        return f"Chantier à {self.progress} %. Sans le matériel ni les heures à venir."

    @property
    def labour_hours(self) -> str:
        return hours_label(self.minutes) if self.minutes is not None else ""

    @property
    def billable_text(self) -> str:
        """« 2 travaux supplémentaires à facturer » en plus du devis, ou de la facture d'un
        chantier facturé, sans prix (FR-014)."""
        return works_left(self.billable, 0)

    @property
    def included_text(self) -> str:
        """« 2 travaux supplémentaires compris dans la facture RE-2027-0031 » (D-673)."""
        return f"{self.included} {works_label(self.included)} compris dans la facture"

    @property
    def missing_text(self) -> str:
        """Ce qui manque pour la rentabilité, sauf les heures, dites à part (D-337)."""
        parts = [text for text in self.profit.missing if text != MISSING_HOURS]
        return " et ".join(parts)

    @property
    def rate_missing(self) -> bool:
        return self.profit is not None and MISSING_RATE in self.profit.missing


def card(
    worksite, *, works, hours, finished: bool, direction: bool, progress: int = 0
) -> FinanceCard:
    """Carte d'un chantier pour le bureau. ``works`` : ses travaux déjà lus par la fiche (aucune
    requête de plus) ; ``hours`` : le relevé du lot F6 (``WorksiteHours`` ou ``None``).
    Requêtes : les acomptes, et le coût horaire pour la Direction seulement (TM-081)."""
    current = [work for work in works if work.removed_at is None]
    count = Counter(extras.reading(worksite, work) for work in current)
    frozen = ""
    if worksite.is_cancelled:
        frozen = CARD_FROZEN["cancelled"]
    elif worksite.is_invoiced:
        frozen = CARD_FROZEN["invoiced"]
    deposits = deposit_lines(worksite, removable=not frozen)
    minutes = getattr(hours, "minutes", None)
    budget = budget_line(worksite, hours)
    extra = {}
    if direction:
        rate = current_rate()
        extra = {
            "profit": profitability(worksite.quote_amount, minutes, rate),
            "rate": rate,
            "minutes": minutes,
            "rate_url": reverse("hourly_cost:settings"),
        }
    number = worksite.number
    return FinanceCard(
        quote=worksite.quote_amount,
        deposits=tuple(deposits),
        balance=balance(worksite.quote_amount, (line.amount for line in deposits)),
        to_classify=count[TO_CLASSIFY],
        billable=count[ExtraWorkState.BILLABLE],
        included=count[extras.INCLUDED],
        add_url="" if frozen else reverse("worksites:deposit_add", args=[number]),
        frozen=frozen,
        recap_url=reverse("worksites:recap", args=[number]) if finished else "",
        budget=budget,
        hours_missing=minutes is None,
        finished=finished,
        progress=progress,
        invoice=invoice_of(worksite),
        **extra,
    )
