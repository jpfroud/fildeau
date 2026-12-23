"""Chantiers fictifs pour les tests (spec 011) : noms, rues, références et montants inventés.

Le montant et la référence du devis sont des valeurs distinctives : les tests de fuite les
cherchent dans chaque page servie au terrain (D-221, TM-025).
"""

from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.worksites import files, services
from tests import factories
from tests import files as test_files

QUOTE_AMOUNT = Decimal("48763.20")
# Toutes les écritures possibles du montant dans une page (séparateurs suisses compris).
QUOTE_AMOUNT_TEXTS = ("48763", "48 763", "48'763", "48’763", "48 763", "48 763")
QUOTE_REFERENCE = "DEV-ESSAI-4271"
CLIENT = "Régie Chantier Essai SA"
STREET = "Chemin des Essais"
CITY = "Testville"
# Lot L5 : ce que seules les cartes du bureau écrivent sur la fiche, jamais au terrain (D-221).
OFFICE_MARKERS = (
    'id="suivi-financier"',
    'id="ws-hours-title"',
    'id="ws-people-title"',
    'id="ws-history-title"',
    "ws-key-facts",
    "Reste à facturer",
    "Client et équipe",
    "Rentabilité",
    "Sans le matériel",
)


def today() -> date:
    return timezone.localdate()


def workday(after: int = 0) -> date:
    """Premier jour de semaine (lundi à vendredi) dès aujourd'hui + ``after`` jours : sans
    calendrier de l'entreprise, ce sont les jours qu'une étape occupe (D-271)."""
    day = today() + timedelta(days=after)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def worksite(actor, *, name="Villa des Essais", team=(), manager=None, **details):
    details.setdefault("quote_reference", QUOTE_REFERENCE)
    details.setdefault("quote_amount", QUOTE_AMOUNT)
    return services.create_worksite(
        actor=actor,
        name=name,
        requester=factories.requester(name=CLIENT),
        building=factories.building(street=STREET, city=CITY),
        team=team,
        manager=manager,
        **details,
    )


def step(site, actor, *, label="Gros œuvre", start=None, end=None, team=()):
    start = start or today()
    return services.add_step(
        site, actor=actor, label=label, start_date=start, end_date=end or start, team=team
    )


def finish(step_, actor):
    return services.finish_step(step_, actor=actor, without_photo=True)


def photo(site, actor, *, step_=None, name="chantier.png"):
    """Une photo enregistrée par la chaîne réelle (contrôle, réduction, fichier)."""
    uploaded = test_files.image(name=name, size=(32, 24))
    return files.add_photos(site, files.reduce_all([uploaded]), actor=actor, step=step_)[0]
