"""Tableau « Chantiers » (US1, FR-003, FR-004, data-model.md « Tableau Chantiers »).

Mêmes règles et mêmes chiffres que la fiche du chantier (lots F5 et F7) : état, avancement et
échéance de ``states`` ; devis, acomptes gardés et reste à facturer de ``finance.balance`` ;
budget d'heures et heures du registre du lot F6 (lecture groupée ``hours.many``) ; travaux
supplémentaires classés « À facturer ». Un chantier facturé n'a plus de reste à facturer
(spec, cas limites). La rentabilité (``finance.profitability``) n'est calculée que pour la
Direction : pour le Bureau, ni le coût horaire ni la rentabilité ne sont lus (TM-085). Elle
n'est montrée que pour un chantier terminé ou facturé, sinon « — », comme les statistiques ;
une perte s'écrit « Perte de CHF … » (décision 20 du plan bureau, D-430).
Requêtes en nombre fixe, quel que soit le nombre de chantiers (tests/tables/test_queries.py).
"""

from datetime import date
from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Count, Sum
from django.urls import reverse
from django.utils import timezone

from apps.interventions import planning
from apps.worksites import finance, hours, states
from apps.worksites.access import worksites_visible_to
from apps.worksites.forms import search_filter
from apps.worksites.models import Deposit, ExtraWork, ExtraWorkState, Worksite
from apps.worksites.sheets import STATE_TONES, place_of

from ..columns import Column, Link, Note, Pill, Table, steps_text
from ..forms import FilterForm, choice

# Décision 20 du plan bureau (D-430) : le chiffre attend la fin du chantier ; la réserve de la
# fiche, sous le tableau et sous le graphique des statistiques.
PROFIT_STATES = (states.FINISHED, states.INVOICED)
PROFIT_NOTE = (
    "Rentabilité : montrée quand le chantier est terminé ou facturé ; devis moins les heures au "
    "coût horaire moyen, sans le matériel ni les travaux supplémentaires."
)

NOUN = ("chantier", "chantiers")
TABLE = Table(
    slug="chantiers",
    title="Chantiers",
    columns=(
        # Le nom d'abord (G8, défaut G10) : c'est par lui qu'on reconnaît un chantier, et la
        # première colonne reste en vue quand le tableau défile de côté.
        Column("name", "Nom", "link", wide=True),
        Column("number", "Numéro", "link", nowrap=True),
        Column("client", "Client"),
        Column("place", "Lieu", wide=True),
        Column("manager", "Responsable"),
        Column("state", "État"),
        Column("progress", "Avancement"),
        Column("due", "Échéance", "date"),
        Column("late", "Retard", "days", tone="late"),
        Column("quote", "Devis", "money"),
        Column("deposits", "Acomptes", "money"),
        Column("remaining", "Reste à facturer", "money"),
        Column("budget", "Budget d'heures", "minutes"),
        Column("hours", "Heures du chantier", "minutes"),
        Column("works", "Travaux à facturer", "int"),
        Column("profit", "Rentabilité", "profit", roles="direction", note=PROFIT_NOTE),
    ),
    sort="number",
    empty="Aucun chantier ne correspond à ces filtres.",
    nothing="Aucun chantier pour l'instant.",
)
HOURS_MISSING = Note("Heures pas disponibles")
ZERO = Decimal("0.00")
# Par défaut tous les chantiers sauf les annulés (spec, cas limites) ; puis les filtres de la
# liste des chantiers (lot F5).
NOT_CANCELLED = frozenset(states.STATES) - {states.CANCELLED}
STATES = [
    ("", "Tous sauf les annulés"),
    *((name, label) for name, (label, _states) in states.FILTERS.items()),
]


class Filters(FilterForm):
    search_help = "Numéro, nom, client ou lieu."
    etat = choice("État", STATES)
    responsable = choice("Responsable", [("", "Tous")])
    retard = forms.BooleanField(label="En retard", required=False)
    reste = forms.BooleanField(label="Reste à facturer", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        managers = get_user_model().objects.filter(
            pk__in=Worksite.objects.filter(manager__isnull=False).values("manager_id")
        )
        managers = sorted(managers, key=planning.name_order)
        self.fields["responsable"].choices = [
            ("", "Tous"),
            *((str(user.pk), user.display_name) for user in managers),
        ]


def _profit(worksite, state: str, minutes: int | None, rate: Decimal | None):
    """Rentabilité (D-334) d'un chantier terminé ou facturé, sinon rien (« — ») ; une valeur
    manque : ce qui manque, à la place du montant."""
    if state not in PROFIT_STATES:
        return None
    found = finance.profitability(worksite.quote_amount, minutes, rate)
    if found.amount is None:
        return Note(f"Il manque {', '.join(found.missing)}")
    return found.amount


def rows(user, filters: dict, today: date) -> list[dict]:
    """Chantiers que ce compte du bureau voit, filtrés ; une ligne par chantier."""
    queryset = worksites_visible_to(user).select_related("requester", "building", "manager")
    if filters["responsable"]:
        queryset = queryset.filter(manager_id=filters["responsable"])
    if filters["q"]:
        queryset = queryset.filter(search_filter(filters["q"], with_client=True))
    wanted = states.FILTERS[filters["etat"]][1] if filters["etat"] else NOT_CANCELLED
    found = []
    for worksite in queryset.with_progress(today):
        summary = states.summary(worksite, today)
        if summary.state in wanted and (summary.late or not filters["retard"]):
            found.append((worksite, summary))
    if not found:
        return []
    ids = [worksite.pk for worksite, _summary in found]
    deposits = dict(
        Deposit.objects.filter(worksite_id__in=ids, removed_at__isnull=True)
        .values("worksite_id")
        .annotate(total=Sum("amount"))
        .values_list("worksite_id", "total")
    )
    works = dict(
        ExtraWork.objects.filter(
            worksite_id__in=ids, removed_at__isnull=True, state=ExtraWorkState.BILLABLE
        )
        .values("worksite_id")
        .annotate(count=Count("pk"))
        .values_list("worksite_id", "count")
    )
    recorded = hours.many([worksite for worksite, _summary in found], timezone.now())
    direction = user.allows("direction")
    rate = finance.current_rate() if direction else None
    lines = []
    for worksite, summary in found:
        money = finance.balance(worksite.quote_amount, [deposits.get(worksite.pk, ZERO)])
        remaining = None if summary.state == states.INVOICED else money.remaining
        if filters["reste"] and not remaining:
            continue
        minutes = getattr(recorded.get(worksite.pk), "minutes", None)
        url = reverse("worksites:detail", args=[worksite.number])
        line = {
            "number": Link(worksite.number, url),
            "name": Link(worksite.name, url),
            "client": worksite.requester.name,
            "place": place_of(worksite.building),
            "manager": worksite.manager.display_name if worksite.manager else "",
            "state": Pill(
                summary.office_label, "late" if summary.late else STATE_TONES[summary.state]
            ),
            "progress": steps_text(summary.steps_done, summary.steps_total),
            "due": summary.next_end if summary.is_active else None,
            "late": (today - summary.next_end).days if summary.late else None,
            "quote": worksite.quote_amount,
            "deposits": money.deposits,
            "remaining": remaining,
            "budget": None if worksite.hours_budget is None else worksite.hours_budget * 60,
            "hours": HOURS_MISSING if minutes is None else minutes,
            "works": works.get(worksite.pk, 0),
        }
        if direction:
            line["profit"] = _profit(worksite, summary.state, minutes, rate)
        lines.append(line)
    return lines


def anything(user, today: date) -> bool:
    """Un chantier que ce compte voit, quels que soient les filtres."""
    return worksites_visible_to(user).exists()
