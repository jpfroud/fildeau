"""Aides des tests des tableaux (lot F15) : données fictives, lecture des fichiers exportés et
recherche des fuites vers le Bureau.

Noms fictifs seulement (« Exemple Sanitaire SA », « Sacha Exemple », « Noé Rivière »,
« Camille Exemple »). Les montants de rentabilité et le coût horaire sont des valeurs choisies
pour ne paraître nulle part ailleurs : les tests de fuite les cherchent sous toutes leurs
écritures suisses, dans les pages et dans les fichiers.
"""

import csv
import io
from datetime import datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.utils import timezone
from openpyxl import load_workbook

from apps.interventions.models import Attachment, AttachmentKind
from apps.worksites import services as worksite_services
from apps.worksites.hours import WorksiteHours
from apps.worksites.models import Deposit, ExtraWork, ExtraWorkState, LabourCost, Step, Worksite
from tests import pages
from tests.worksites import make as worksite_make
from tests.worksites.test_finance_access import amount_texts

# Ce que le Bureau ne reçoit jamais (FR-004, SC-005, TM-085) : le mot, quelle que soit sa casse.
PROFIT_WORDS = ("Rentabilité", "Coût horaire")


def office_forbidden(*amounts: Decimal) -> tuple[str, ...]:
    """Mots et montants de la rentabilité (coût horaire, rentabilités) qu'aucune page ni aucun
    fichier du Bureau ne contient, dans toutes les écritures suisses."""
    return (*PROFIT_WORDS, *(text for amount in amounts for text in amount_texts(amount)))


def assert_no_office_leak(content: str, amounts, where) -> None:
    pages.assert_absent(content, office_forbidden(*amounts), where)
    pages.assert_absent(content, [word.lower() for word in PROFIT_WORDS], where, ignore_case=True)


def sheet_rows(data: bytes) -> list[tuple]:
    """Lignes de la première feuille d'un fichier .xlsx, valeurs telles que le tableur les lit."""
    book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        return [tuple(row) for row in book.worksheets[0].iter_rows(values_only=True)]
    finally:
        book.close()


def csv_rows(data: bytes) -> list[list[str]]:
    """Lignes d'un fichier CSV exporté (UTF-8 avec marque, séparateur « ; »)."""
    text = data.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text), delimiter=";"))


def file_text(rows) -> str:
    """Toutes les cellules d'un fichier, à la suite, pour y chercher un mot ou un montant."""
    return "\n".join("\t".join("" if cell is None else str(cell) for cell in row) for row in rows)


# Chantiers fictifs du tableau « Chantiers » (US1) ---------------------------------------------

PROFIT_RATE = Decimal("87.40")  # coût horaire choisi pour ne paraître nulle part ailleurs


class FixedHours:
    """Registre des heures d'essai (lot F6) : les minutes choisies pour chaque chantier."""

    def __init__(self, minutes: dict[int, int]):
        self.minutes = minutes

    def of(self, worksite, now):
        return self.many([worksite], now).get(worksite.pk)

    def many(self, worksites, now):
        return {
            site.pk: WorksiteHours("", minutes=self.minutes[site.pk])
            for site in worksites
            if site.pk in self.minutes
        }


def dated_step(site, actor, *, start, end, done=False, label="Gros œuvre", team=()):
    """Étape posée par le service puis placée aux dates voulues (passées comprises)."""
    found = worksite_make.step(site, actor, label=label, team=team)
    Step.objects.filter(pk=found.pk).update(start_date=start, end_date=end)
    found.refresh_from_db()
    if done:
        Step.objects.filter(pk=found.pk).update(done_at=timezone.now(), done_by=actor)
    return found


def deposit(site, actor, amount: str, *, removed=False):
    values = {"removed_at": timezone.now(), "removed_by": actor} if removed else {}
    day = worksite_make.today()
    return Deposit.objects.create(
        worksite=site, amount=Decimal(amount), date=day, created_by=actor, **values
    )


def extra_work(site, actor, state, *, removed=False):
    values = {"removed_at": timezone.now(), "removed_by": actor} if removed else {}
    if state != ExtraWorkState.TO_CLASSIFY:
        values |= {"classified_at": timezone.now(), "classified_by": actor}
    return ExtraWork.objects.create(
        worksite=site, text="Travail d'essai", author=actor, state=state, **values
    )


def invoiced(site, actor, reference="FAC-ESSAI-1"):
    Worksite.objects.filter(pk=site.pk).update(
        invoice_reference=reference, invoiced_at=timezone.now(), invoiced_by=actor
    )
    site.refresh_from_db()
    return site


def hourly_rate(actor, rate: Decimal = PROFIT_RATE) -> None:
    LabourCost.objects.update_or_create(pk=1, defaults={"hourly_rate": rate, "updated_by": actor})


def table_sites(bureau, manager, other_manager) -> SimpleNamespace:
    """Six chantiers fictifs (spec §US1) : en cours, en retard, terminé avec un reste à facturer,
    facturé, annulé et sans devis. Aujourd'hui : le jour réel, à Zurich."""
    today = worksite_make.today()
    days = timedelta

    running = worksite_make.worksite(bureau, name="Villa Exemple", manager=manager)
    Worksite.objects.filter(pk=running.pk).update(hours_budget=40)
    dated_step(running, bureau, start=today - days(7), end=today - days(3), done=True)
    dated_step(running, bureau, label="Finitions", start=today, end=today + days(7))
    deposit(running, bureau, "6000.00")
    deposit(running, bureau, "4000.00")
    deposit(running, bureau, "999.95", removed=True)
    for state in (ExtraWorkState.BILLABLE, ExtraWorkState.BILLABLE, ExtraWorkState.TO_CLASSIFY):
        extra_work(running, bureau, state)
    extra_work(running, bureau, ExtraWorkState.NOT_BILLABLE)
    extra_work(running, bureau, ExtraWorkState.BILLABLE, removed=True)

    late = worksite_make.worksite(bureau, name="Atelier Exemple", manager=other_manager)
    dated_step(late, bureau, start=today - days(10), end=today - days(3))

    finished = worksite_make.worksite(
        bureau, name="Maison Rivière", quote_amount=Decimal("20000.00")
    )
    dated_step(finished, bureau, start=today - days(20), end=today - days(15), done=True)
    deposit(finished, bureau, "5000.00")

    billed = worksite_make.worksite(bureau, name="Immeuble Camille")
    dated_step(billed, bureau, start=today - days(30), end=today - days(25), done=True)
    invoiced(billed, bureau)

    cancelled = worksite_make.worksite(bureau, name="Projet Abandonné")
    dated_step(cancelled, bureau, start=today + days(3), end=today + days(9))
    worksite_services.cancel(cancelled, actor=bureau)

    no_quote = worksite_make.worksite(bureau, name="Garage Sacha", quote_amount=None)
    found = SimpleNamespace(
        today=today,
        running=running,
        late=late,
        finished=finished,
        billed=billed,
        cancelled=cancelled,
        no_quote=no_quote,
    )
    for name in ("running", "late", "finished", "billed", "cancelled", "no_quote"):
        getattr(found, name).refresh_from_db()
    return found


# Minutes des heures d'essai de ces chantiers (le chantier sans devis n'en a pas : « Heures pas
# disponibles ») et rentabilités attendues pour la Direction au coût horaire de PROFIT_RATE.
SITE_MINUTES = {"running": 1530, "late": 600, "finished": 2400, "billed": 480, "cancelled": 120}
RUNNING_PROFIT = Decimal("46534.50")  # 48 763,20 − 1 530 min × 87,40 ÷ 60 (2 228,70)
FINISHED_PROFIT = Decimal("16504.00")  # 20 000,00 − 2 400 min × 87,40 ÷ 60 (3 496,00)
BILLED_PROFIT = Decimal("48064.00")  # 48 763,20 − 480 min × 87,40 ÷ 60 (699,20)


# Interventions fictives du tableau « Sans bon reçu » (US2) ------------------------------------


def work_order(intervention, actor, *, removed=False):
    """Pièce jointe « Bon de travail » enregistrée en base (aucun fichier lu par le tableau)."""
    values = {"removed_at": timezone.now(), "removed_by": actor} if removed else {}
    return Attachment.objects.create(
        intervention=intervention,
        file="interventions/bon-essai.pdf",
        original_name="bon.pdf",
        content_type="application/pdf",
        size=10,
        sha256="0" * 64,
        kind=AttachmentKind.BON,
        visible_to_field=True,
        uploaded_by=actor,
        **values,
    )


def created_days_ago(intervention, days: int, hour: int = 9):
    """Demande reçue il y a ``days`` jours, à l'heure dite à Zurich."""
    day = worksite_make.today() - timedelta(days=days)
    moment = timezone.make_aware(datetime.combine(day, time(hour)))
    type(intervention).objects.filter(pk=intervention.pk).update(created_at=moment)
    intervention.refresh_from_db()
    return intervention


# Heures fictives du tableau « Heures par mois » (US3, fixture ``team_hours``) ------------------

HOURS_NOW = timezone.make_aware(datetime(2026, 12, 21, 8))  # lundi 21.12.2026, 8 h à Zurich
FULL_NOVEMBER = 21 * 8 * 60  # 21 jours de semaine de 8 h en novembre 2026, sans jour férié
