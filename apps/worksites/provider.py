"""Fournisseur des chantiers pour le planning, l'accueil et le tableau de bord (D-225).

Inscrit au démarrage dans ``apps.interventions.sites`` (``WorksitesConfig.ready``). Rien ici
ne porte un prix, une facture ou un client : ce qui va au terrain (``SiteSpan``,
``FieldSites``) ne nomme que le chantier, l'étape et la rue (D-221).

Nombre de requêtes, quel que soit le nombre d'étapes : ``spans`` deux (étapes de la période
avec leurs intervenants, par la table des équipes ; étapes actives de ces chantiers, pour le
rang et les segments) ; ``field`` deux de même (étapes à venir et en retard ensemble) ;
``office`` une, plus trois pour les échéances quand les blocs sont demandés (étapes, offres à
rendre de la spécification 025, entretiens en retard) ; la boîte « À facturer » en lit une de plus,
seulement quand elle est rendue (lot F7, ``finance.InvoiceLines``).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from django.db.models import Count, Q, Window
from django.urls import reverse

from apps.interventions import meetings, overdue
from apps.interventions.appointments import StepMoment
from apps.interventions.extensions import MORE_ROWS, Box
from apps.interventions.models import Intervention
from apps.interventions.sites import AHEAD, FieldSites, OfficeSites, SiteSpan

from . import finance, sheets, states
from .models import Step, Worksite, step_last_day

# Lignes des blocs du tableau de bord (FR-051, FR-052) ; trois échéances, comme s1-13, pour que
# la colonne de droite tienne à côté du planning sur 1280 × 720 (D-207, D-138).
DEADLINE_ROWS = 3
RUNNING_ROWS = 3
# Au plus douze échéances envoyées au tableau de bord : « core/dash_fill.js » en montre autant que
# la colonne de droite a de place, puis « et n autres » (recette R23-7, D-829).
DEADLINES_READ = 12
# Gabarits des blocs, inclus par les pages du planning (``Box``).
DEADLINES_BOX = "worksites/_deadlines_box.html"
RUNNING_BOX = "worksites/_running_box.html"
INVOICE_BOX = "worksites/_to_invoice_box.html"

Team = Step.team.through


def _active_steps(worksite_ids) -> dict[int, list]:
    """Étapes actives de ces chantiers, en une requête : rang et segments de chacune."""
    found: dict[int, list] = {}
    if not worksite_ids:
        return found
    steps = Step.objects.filter(worksite_id__in=worksite_ids, removed_at__isnull=True).only(
        "pk", "worksite_id", "start_date", "end_date", "done_at", "removed_at"
    )
    for step in steps:
        found.setdefault(step.worksite_id, []).append(step)
    return found


def _spans(links, today: date) -> list[SiteSpan]:
    """Une ``SiteSpan`` par lien étape–intervenant (``links`` : lignes de la table des équipes
    avec l'étape, son chantier et sa rue)."""
    links = list(links)
    siblings = _active_steps({link.step.worksite_id for link in links})
    ranks = {}
    marks = {}
    for worksite_id, steps in siblings.items():
        ranks.update(states.positions(steps))
        marks[worksite_id] = states.segments(steps, today)
    spans = []
    for link in links:
        step = link.step
        worksite = step.worksite
        position, total = ranks.get(step.pk, (1, 1))
        state = states.step_state(
            done=step.done_at is not None,
            start_date=step.start_date,
            end_date=step.end_date,
            today=today,
        )
        spans.append(
            SiteSpan(
                key=step.pk,
                worker_id=link.user_id,
                start=step.start_date,
                # Terminée avant sa date : les jours suivants sont libres (R33-10, D-672).
                end=step.last_day,
                worksite=worksite.name,
                step=step.label,
                number=worksite.number,
                place=f"{worksite.building.street_line}, {worksite.building.city}",
                url=reverse("worksites:detail", args=[worksite.number]),
                position=position,
                total=total,
                segments=marks.get(worksite.pk, ()),
                late=state == states.LATE,
                done=step.done_at is not None,
                moment=StepMoment.of(step),
                worker=link.user,
            )
        )
    return spans


def _links():
    """Étapes actives des chantiers non annulés, avec leurs intervenants (table des équipes)."""
    return (
        Team.objects.filter(
            step__removed_at__isnull=True, step__worksite__cancelled_at__isnull=True
        )
        # L'entreprise d'un sous-traitant vient avec son compte (planning, lot F11, R8).
        .select_related("step__worksite__building", "user__company")
        .order_by("step__start_date", "step__end_date", "step_id", "user_id")
    )


class Provider:
    """Le fournisseur inscrit : mêmes méthodes que ``sites.EmptyProvider``."""

    def spans(self, start: date, end: date, *, worker=None, today: date) -> list[SiteSpan]:
        """Étapes qui touchent la période, sur la ligne de chaque intervenant de leur équipe
        (de ``worker`` seulement s'il est donné) ; les jours qu'elles occupent vraiment se
        calculent au planning (D-271)."""
        # Jusqu'à son dernier jour qui compte : terminée plus tôt, elle libère la suite (R33-10).
        links = (
            _links()
            .alias(counted_until=step_last_day("step__"))
            .filter(step__start_date__lte=end, counted_until__gte=start)
        )
        if worker is not None:
            links = links.filter(user=worker)
        return _spans(links, today)

    def office(self, today: date, *, boxes: bool = True) -> OfficeSites:
        """Compteurs « Chantiers en cours » et « À facturer » ; blocs « Échéances chantiers »,
        « Chantiers en cours (n) » et « Chantiers terminés (n) » si ``boxes``."""
        pending = Worksite.objects.filter(cancelled_at__isnull=True, invoice_reference="")
        rows = list(sheets.rows(pending, today) if boxes else pending.with_progress(today))
        running, finished, late = [], [], 0
        for row in rows:
            summary = states.summary(row, today)
            late += summary.late
            if summary.state == states.RUNNING:
                running.append(row)
            elif summary.state == states.FINISHED:
                finished.append(row)
        list_url = reverse("worksites:list")
        deadlines_url = reverse("worksites:deadlines")
        found = OfficeSites(
            running=len(running),
            running_url=f"{list_url}?etat=en-cours",
            to_invoice=len(finished),
            late=late,
            deadlines_url=deadlines_url,
        )
        if not boxes:
            return found
        lines = deadlines(today)
        return replace(
            found,
            deadlines_box=Box(
                DEADLINES_BOX,
                {
                    "lines": lines[:DEADLINES_READ],
                    "total": len(lines),
                    "list_url": deadlines_url,
                    "shown": DEADLINE_ROWS,
                    "tall": DEADLINE_ROWS + MORE_ROWS,
                },
            ),
            running_box=Box(
                RUNNING_BOX,
                {
                    "cards": _running_cards(running, today),
                    "shown": RUNNING_ROWS,
                    "count": len(running),
                    "list_url": found.running_url,
                },
            ),
            invoice_box=_invoice_box(finished, today),
        )

    def field(self, user, today: date) -> FieldSites:
        """Ses étapes d'aujourd'hui à ``AHEAD`` et ses étapes en retard (équipes dont il fait
        partie, D-272), lues ensemble : deux requêtes, quel que soit leur nombre."""
        # Terminée avant sa date, une étape ne tient plus les jours suivants (R33-10, D-672).
        ahead = Q(step__start_date__lte=today + AHEAD, counted_until__gte=today)
        late = Q(step__done_at__isnull=True, step__end_date__lt=today)
        links = _links().alias(counted_until=step_last_day("step__"))
        found = _spans(links.filter(ahead | late, user=user), today)
        overdue = sorted(
            (span for span in found if span.end < today),
            key=lambda span: (span.end, span.start, span.key),
        )
        return FieldSites(
            list_url=reverse("worksites:list"),
            ahead=tuple(span for span in found if span.end >= today),
            late=tuple(overdue),
        )


PROVIDER = Provider()


def _invoice_box(finished, today: date) -> Box:
    """« Chantiers terminés (n) » de « À facturer » : les cartes tout de suite, les nombres
    de travaux supplémentaires au rendu de la boîte seulement (lot F7, constat 4.1)."""
    cards = [(row.pk, sheets.card(row, today, office=True)) for row in finished]
    return Box(
        INVOICE_BOX,
        {"cards": [card for _pk, card in cards], "lines": finance.InvoiceLines(cards)},
    )


def _running_cards(running, today: date) -> list[sheets.Card]:
    """Trois chantiers en cours, ceux dont la fin prévue est la plus proche (FR-052), et deux de
    plus pour un écran assez haut (décision 30) : le gabarit marque ceux après ``RUNNING_ROWS``."""
    cards = [sheets.card(row, today, office=True) for row in running]
    cards.sort(key=lambda card: (card.last_day or today, card.number))
    return cards[: RUNNING_ROWS + MORE_ROWS]


def _late_visits(today: date) -> Intervention | None:
    """La visite d'entretien en retard depuis le plus longtemps, avec leur nombre (``total``)."""
    late = Intervention.objects.filter(overdue.late_visit(today))
    return late.annotate(total=Window(Count("pk"))).order_by("due_date", "pk").first()


class Deadline:
    """Une ligne de « Échéances chantiers » : chantier, étape, date de fin, retard ; ou une offre
    à rendre (spécification 025, R8) : son titre, sa date et sa fiche ; ou les entretiens en
    retard (``visits``, D-780)."""

    offer = False
    visits = False
    title = ""

    def __init__(self, step: Step | None, today: date):
        if step is None:
            return
        self.number = step.worksite.number
        self.worksite = step.worksite.name
        self.step = step.label
        self.end = step.end_date
        self.late = step.end_date < today
        self.url = reverse("worksites:detail", args=[self.number])

    @classmethod
    def of_offer(cls, meeting, today: date) -> Deadline:
        line = cls(None, today)
        line.offer = True
        line.number = ""
        line.title = meeting.title
        line.end = meeting.start_date
        line.late = meeting.start_date < today
        line.url = reverse("planning:meeting", args=[meeting.pk])
        return line

    @classmethod
    def of_visits(cls, oldest: Intervention, today: date) -> Deadline:
        """Une visite en retard : sa fiche ; plusieurs : « À planifier », où elles sont en tête."""
        line = cls(None, today)
        line.visits, line.number, line.late = True, "", True
        line.end = oldest.due_date
        if oldest.total == 1:
            line.title = f"Entretien – {oldest.title}"
            line.url = reverse("interventions:detail", args=[oldest.number])
        else:
            line.title = f"{oldest.total} entretiens à planifier"
            line.url = reverse("interventions:list")
        return line


def deadlines(today: date) -> list[Deadline]:
    """Toutes les étapes à finir des chantiers ni annulés ni facturés, offres à rendre ni rendues ni
    retirées (spécification 025, FR-012) et entretiens en retard, sur une seule ligne (R08-10,
    D-780) : en retard d'abord (leur date est passée), puis par date ; une étape avant une offre
    du même jour. Le tableau de bord en montre les premières, la page « Échéances » toutes (recette
    R26-3, D-829)."""
    steps = (
        Step.objects.filter(
            removed_at__isnull=True,
            done_at__isnull=True,
            worksite__cancelled_at__isnull=True,
            worksite__invoice_reference="",
        )
        .select_related("worksite")
        .order_by("end_date", "start_date", "pk")
    )
    lines = [Deadline(step, today) for step in steps]
    offers = meetings.open_offers()
    lines += [Deadline.of_offer(offer, today) for offer in offers]
    if late := _late_visits(today):
        lines.append(Deadline.of_visits(late, today))
    lines.sort(key=lambda line: (line.end, line.offer))
    return lines
