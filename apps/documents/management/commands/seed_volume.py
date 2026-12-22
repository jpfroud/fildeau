"""Données fictives de taille réelle pour mesurer la recherche et la liste réunie (lot F8, T042 ;
research.md R9, D-288, SC-001).

Dix ans d'activité inventée d'une petite entreprise : une trentaine de comptes (les anciens
employés sont désactivés), le répertoire (demandeurs, immeubles, lieux, personnes et occupants),
25 000 interventions aux statuts de leur âge avec leurs affectations et 75 000 pièces jointes
(surtout des bons et des photos du terrain), 500 chantiers (étapes, équipes, plans et documents,
photos) et 5 000 documents de la rubrique (visibilités mêlées, certains « contient des prix »,
certains retirés). ``--scale`` multiplie chaque nombre (au moins une ligne par sorte) ;
``--seed`` rend le tirage reproductible.

Des lignes seulement, insérées par lots (``bulk_create``) dans une seule transaction : aucun
fichier n'est écrit, les champs de fichier portent des chemins inventés de la forme réelle.
Noms, rues, localités et libellés viennent des listes de ce module : aucune personne, entreprise
ni localité réelle. ``bulk_create`` n'appelle pas ``save()`` : les clés normalisées du
répertoire sont calculées ici par ``directory.normalize``, comme ``save()`` le fait ; les
comptes, peu nombreux, passent par ``save()`` (leur fiche d'employé naît avec eux). Les
compteurs des numéros (interventions, chantiers) finissent au dernier numéro donné.

Refusé sur un environnement qui contient des données réelles (``refuse_if_protected``), comme
``seed_demo`` ; refusé aussi sur une base qui a déjà des interventions, des chantiers ou des
documents : la mesure se fait sur une base neuve, créée pour elle, jamais sur le dev partagé.
"""

import itertools
import math
import random
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from datetime import time as clock
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.core.guards import refuse_if_protected
from apps.core.office_files import CONTENT_TYPES, JPEG, PNG, WEBP
from apps.core.uploads import PDF
from apps.core.video import MOV, MP4
from apps.directory import normalize
from apps.directory.models import (
    COMMON_PLACES,
    Building,
    Location,
    LocationKind,
    Occupancy,
    Person,
    Requester,
    RequesterKind,
)
from apps.interventions.appointments import AppointmentSlot
from apps.interventions.models import (
    IN_PLANNING,
    Assignment,
    Attachment,
    AttachmentKind,
    ContactRole,
    ContinueAccess,
    ContinueReason,
    Intervention,
    InterventionCounter,
    PhotoLabel,
    Priority,
    Status,
)
from apps.worksites.models import Document as WorksiteDocument
from apps.worksites.models import DocumentKind as WorksiteKind
from apps.worksites.models import Photo as WorksitePhoto
from apps.worksites.models import Step, Worksite, WorksiteCounter

from ...files import FOLDER
from ...models import Document, Target

DEFAULT_SEED = 288  # D-288
MAX_SCALE = 20
YEARS = 10
BATCH = 1000
NOT_FRESH = (
    "La base contient déjà des interventions, des chantiers ou des documents : seed_volume se "
    "lance sur une base neuve, créée pour la mesure."
)

# Comptes par rôle à l'échelle 1 : en dix ans, une entreprise de six à dix personnes en a eu une
# trentaine ; seuls les premiers de chaque rôle sont encore actifs.
ACCOUNTS = {Role.DIRECTION: 2, Role.BUREAU: 6, Role.TECHNICIEN: 22}
ACTIVE_SHARE = {Role.DIRECTION: 1.0, Role.BUREAU: 0.5, Role.TECHNICIEN: 0.3}
# Lignes de chaque sorte à l'échelle 1 (research.md R9, spec.md « Données de taille réelle »).
COUNTS = {
    "requesters": 600,
    "buildings": 3_000,
    "locations": 9_000,
    "persons": 12_000,
    "interventions": 25_000,
    "attachments": 75_000,
    "worksites": 500,
    "worksite_documents": 2_000,
    "worksite_photos": 10_000,
    "documents": 5_000,
}
# Ordre de la ligne RESULT.
SUMMARY = (
    "accounts",
    "requesters",
    "buildings",
    "locations",
    "persons",
    "occupancies",
    "interventions",
    "assignments",
    "attachments",
    "worksites",
    "steps",
    "worksite_documents",
    "worksite_photos",
    "documents",
)

# Listes fictives ---------------------------------------------------------------------------

FIRST_NAMES = (
    "Alix", "Basile", "Céleste", "Dorian", "Elsa", "Félix", "Gaëlle", "Hugo", "Inès", "Jules",
    "Katia", "Léon", "Maëlle", "Noé", "Olivia", "Pascal", "Quentin", "Rose", "Sacha", "Théo",
    "Ursule", "Valentin", "Wanda", "Xavier", "Yaël", "Zoé", "Amandine", "Bruno", "Coralie",
    "Damien", "Estelle", "Fabien", "Gisèle", "Hector", "Iris", "Joël", "Laure", "Marius",
    "Nadia", "Oscar", "Pauline", "Rémi", "Solène", "Timothée", "Victor", "Agathe", "Baptiste",
    "Clémence", "Denis", "Éloïse", "Florian", "Garance", "Hélène", "Ivan", "Josiane", "Lucien",
    "Mireille", "Nathan", "Odile", "Philippe",
)  # fmt: skip
# Noms inventés, tirés des objets de la maison et de l'eau (comme « Lou Lavabo » des tests).
SURNAMES = (
    "Robinet", "Lavabo", "Siphon", "Clapet", "Vanne", "Tuyau", "Joint", "Mitigeur", "Raccord",
    "Coude", "Manchon", "Purgeur", "Bouchon", "Colonne", "Évier", "Baignoire", "Douchette",
    "Flotteur", "Bonde", "Collier", "Écrou", "Filasse", "Soudure", "Brasure", "Chaudière",
    "Radiateur", "Thermostat", "Brûleur", "Ventouse", "Compteur", "Réducteur", "Détendeur",
    "Clapotis", "Ruisseau", "Fontaine", "Bassin", "Cascade", "Rigole", "Gouttière", "Chéneau",
    "Lucarne", "Verrou", "Loquet", "Charnière", "Poignée", "Volet", "Plinthe", "Carrelage",
    "Faïence", "Mortier", "Truelle", "Équerre", "Établi", "Niveau", "Cheville", "Tenaille",
    "Pinceau", "Rabot", "Marteau", "Burin",
)  # fmt: skip
CITIES = (
    ("1000", "Exempleville"),
    ("1010", "Fictiville"),
    ("1020", "Démoville"),
    ("1030", "Modèle-sur-Lac"),
    ("1040", "Essai-le-Bourg"),
    ("1050", "Prototype-les-Bains"),
    ("1060", "Maquette-Dessus"),
    ("1070", "Gabarit-la-Ville"),
    ("1080", "Brouillon-le-Haut"),
    ("1090", "Ébauche-sur-Rive"),
)
STREET_TYPES = (
    "Rue", "Avenue", "Chemin", "Route", "Place", "Impasse", "Sentier", "Boulevard", "Quai",
    "Allée", "Ruelle", "Passage", "Promenade",
)  # fmt: skip
STREET_NAMES = (
    "de l'Exemple", "des Démos", "du Modèle", "des Essais", "du Prototype", "des Maquettes",
    "des Gabarits", "des Ébauches", "de l'Échantillon", "du Spécimen", "des Esquisses",
    "du Brouillon", "des Croquis", "de la Répétition", "du Canevas", "de la Trame",
    "des Tilleuls", "du Verger", "des Glycines", "du Préau", "des Essences", "des Érables",
    "du Moulin", "de la Fontaine", "des Vergers", "du Coteau", "de la Source", "des Champs",
    "du Pressoir", "des Saules", "de la Clairière", "des Noisetiers", "du Belvédère",
    "des Pinsons", "de la Colline",
)  # fmt: skip
FLOORS = ("Rez", "1er", "2e", "3e", "4e", "5e", "6e", "7e", "8e")
AGENCY_WORDS = ("Régie", "Gérance", "Immobilière", "Agence immobilière")
FIRM_NAMES = (
    "du Lac Fictif", "des Tilleuls", "Exemplia", "Fictivia", "Démona", "du Préau",
    "des Glycines", "Modèle et Fils", "des Essais", "du Prototype", "Maquettis", "du Gabarit",
    "des Ébauches", "Canevas", "de la Trame", "Esquisse", "du Coteau", "des Saules",
    "du Belvédère", "du Pressoir",
)  # fmt: skip
ADMINISTRATIONS = (
    "Commune",
    "Service des bâtiments",
    "Administration communale",
    "Service des eaux",
    "École primaire",
)
# Sortes des demandeurs dans l'ordre de leur création : un quart de régies (la première en est
# une), un quart de propriétaires, presque la moitié de particuliers, quelques administrations.
REQUESTER_PATTERN = (
    (RequesterKind.REGIE,) * 5
    + (RequesterKind.PROPRIETAIRE,) * 5
    + (RequesterKind.PARTICULIER,) * 9
    + (RequesterKind.ADMINISTRATION,)
)
REQUESTER_KINDS = (
    RequesterKind.REGIE,
    RequesterKind.PROPRIETAIRE,
    RequesterKind.PARTICULIER,
    RequesterKind.ADMINISTRATION,
)

# Interventions : (objet, première phrase de la description).
PROBLEMS = (
    ("Fuite sous l'évier", "Fuite d'eau sous l'évier de la cuisine."),
    ("Chasse d'eau qui coule", "La chasse d'eau coule en continu."),
    ("Plus d'eau chaude", "Plus d'eau chaude depuis ce matin."),
    ("WC bouchés", "Les WC sont bouchés, risque de débordement."),
    ("Robinet qui goutte", "Le robinet de la salle de bains goutte."),
    ("Radiateur froid", "Le radiateur du séjour reste froid."),
    ("Chaudière en panne", "La chaudière affiche un code d'erreur."),
    ("Pression d'eau faible", "Pression d'eau très faible à tous les robinets."),
    ("Odeur d'égout", "Forte odeur d'égout dans la salle de bains."),
    ("Douche qui s'écoule mal", "La douche s'écoule très lentement."),
    ("Joint de baignoire à refaire", "Le joint de la baignoire est noirci et fissuré."),
    ("Chauffe-eau qui fuit", "Le chauffe-eau fuit par le bas."),
    ("Bruit dans les conduites", "Bruit de coups de bélier dans les conduites."),
    ("Tache d'humidité au plafond", "Tache d'humidité au plafond de la cuisine."),
    ("Vanne d'arrêt grippée", "La vanne d'arrêt ne se ferme plus."),
    ("Contrôle annuel du chauffage", "Contrôle annuel de l'installation de chauffage."),
    ("Radiateurs qui chauffent mal", "Les radiateurs des étages supérieurs chauffent mal."),
    ("Mitigeur bloqué", "Le mitigeur de la cuisine est bloqué."),
    ("Siphon de lavabo fissuré", "Le siphon du lavabo est fissuré."),
    ("Compteur d'eau à changer", "Remplacement du compteur d'eau demandé par la régie."),
    ("Eau brunâtre au robinet", "Eau brunâtre au premier tirage du matin."),
    ("Infiltration à la cave", "Infiltration d'eau à la cave après les pluies."),
    ("Lave-linge commun en panne", "Le lave-linge commun ne vidange plus."),
    ("Gouttière qui déborde", "La gouttière déborde sur la façade."),
)
CONTEXT = (
    "Locataire joignable dès huit heures.",
    "Clé disponible chez le concierge.",
    "Merci d'appeler avant de passer.",
    "Accès par l'entrée arrière.",
    "Le locataire est absent le mercredi.",
    "Urgent selon la régie.",
    "Prévoir une échelle.",
    "Code d'entrée transmis par téléphone.",
    "Chien dans l'appartement.",
    "Intervention à coordonner avec le concierge.",
    "Problème déjà signalé l'an dernier.",
    "Pièce probablement à commander.",
)
REPORTS = (
    "Joint remplacé, plus de fuite.",
    "Siphon démonté et nettoyé.",
    "Pression contrôlée : conforme.",
    "Pièce commandée, retour à prévoir.",
    "Mécanisme de chasse remplacé.",
    "Chaudière redémarrée, brûleur nettoyé.",
    "Radiateurs purgés et pression rétablie.",
    "Cartouche du mitigeur remplacée.",
    "Conduite débouchée au furet.",
    "Vanne d'arrêt changée.",
    "Essai d'étanchéité concluant.",
    "Chauffe-eau détartré, anode changée.",
)
NOT_BILLABLE = (
    "Garantie : aucun frais.",
    "Geste commercial.",
    "Défaut couvert par l'installateur.",
    "Déplacement sans intervention.",
)
CANCELLED = (
    "Annulée par le demandeur.",
    "Problème résolu par le locataire.",
    "Doublon d'une autre demande.",
    "Le locataire a refusé l'accès.",
)
CONTINUE_REASONS = {
    ContinueReason.PIECE_MANQUANTE: ("Cartouche à commander.", "Raccord spécial en commande."),
    ContinueReason.ACCES_IMPOSSIBLE: ("Personne sur place.", "Clé introuvable chez le concierge."),
    ContinueReason.AUTRE: (
        "Travaux à coordonner avec le carreleur.",
        "Accord de la régie attendu.",
    ),
}
# Statuts selon l'âge de la demande (jours) : les récentes sont à planifier ou en cours, les
# anciennes presque toutes facturées ou closes.
STATUS_BY_AGE = (
    (
        30,
        (
            Status.A_PLANIFIER,
            Status.PLANIFIEE,
            Status.EN_COURS,
            Status.TERMINEE,
            Status.A_POURSUIVRE,
            Status.ANNULEE,
            Status.FACTUREE,
        ),
        (25, 30, 8, 22, 8, 4, 3),
    ),
    (
        120,
        (
            Status.PLANIFIEE,
            Status.TERMINEE,
            Status.A_POURSUIVRE,
            Status.FACTUREE,
            Status.NON_FACTURABLE,
            Status.ANNULEE,
        ),
        (4, 20, 8, 56, 6, 6),
    ),
    (
        None,
        (
            Status.TERMINEE,
            Status.A_POURSUIVRE,
            Status.FACTUREE,
            Status.NON_FACTURABLE,
            Status.ANNULEE,
        ),
        (2, 1, 80, 9, 8),
    ),
)
# Le rendez-vous a eu lieu : photos du terrain et compte rendu possibles.
VISITED = (
    Status.EN_COURS,
    Status.TERMINEE,
    Status.A_POURSUIVRE,
    Status.FACTUREE,
    Status.NON_FACTURABLE,
)
REPORTED = (Status.TERMINEE, Status.A_POURSUIVRE, Status.FACTUREE)
SLOTS = (
    AppointmentSlot.MATIN,
    AppointmentSlot.APRES_MIDI,
    AppointmentSlot.JOURNEE,
    AppointmentSlot.HEURE,
)
SLOT_WEIGHTS = (35, 30, 15, 20)

# Pièces jointes, chantiers et documents de la rubrique.
PHOTO_LABELS = ("", "", PhotoLabel.AVANT, PhotoLabel.PENDANT, PhotoLabel.APRES)
ATTACHMENT_PAPERS = (
    "Devis",
    "Facture fournisseur",
    "Notice de montage",
    "Attestation de garantie",
    "Rapport de contrôle",
    "Schéma d'installation",
    "Offre",
    "Bon de livraison",
    "Fiche technique",
    "Courrier de la régie",
)
SITE_KINDS = (
    "Villa", "Résidence", "Immeuble", "Maison", "Chalet", "Bâtiment", "Domaine", "Centre",
    "École", "Halle", "Ferme", "Atelier",
)  # fmt: skip
SITE_PLACES = (
    "des Tilleuls", "du Préau", "les Glycines", "du Verger", "des Essences", "des Érables",
    "du Moulin", "des Exemples", "du Modèle", "des Essais", "du Prototype", "des Maquettes",
    "du Gabarit", "des Ébauches", "de l'Échantillon", "des Esquisses", "du Canevas",
    "de la Trame", "des Croquis", "du Brouillon", "des Saules", "du Belvédère",
)  # fmt: skip
SITE_WORKS = (
    "rénovation sanitaire", "colonnes montantes", "chaufferie", "salles de bains",
    "chauffage au sol", "conduites d'eau", "pompe à chaleur", "réseau d'eau chaude",
    "buanderie", "cuisine",
)  # fmt: skip
STEP_LABELS = (
    "Dépose des anciens appareils",
    "Colonnes et attentes",
    "Pose des appareils et finitions",
    "Démontage des colonnes",
    "Raccordements des étages",
    "Mise en service",
    "Chaufferie : dépose",
    "Chaufferie : nouvelle chaudière",
    "Distribution des étages",
    "Réglages et essais",
    "Salle de bains : dépose",
    "Salle de bains : pose",
    "Chauffe-eau : dépose",
    "Chauffe-eau : pose et essais",
    "Tranchées et fouilles",
    "Isolation des conduites",
    "Contrôle d'étanchéité",
    "Nettoyage et réception",
)
SITE_PLANS = (
    "Plan des étages",
    "Plan de situation",
    "Schéma de principe",
    "Coupe technique",
    "Plan de la chaufferie",
    "Plan des colonnes",
    "Schéma hydraulique",
    "Plan sanitaire",
)
# (libellé, contient des prix)
SITE_PAPERS = (
    ("Rapport de contrôle", False),
    ("Fiche technique", False),
    ("PV de réception", False),
    ("Notice d'entretien", False),
    ("Planning des travaux", False),
    ("Attestation de conformité", False),
    ("Devis signé", True),
    ("Bon de commande", True),
    ("Facture fournisseur", True),
    ("Avenant au devis", True),
    ("Offre complémentaire", True),
)
PAPER, PLAN, IMAGE, VIDEO = "papier", "plan", "image", "vidéo"
TARGETS = (Target.COMPANY, Target.BUILDING, Target.LOCATION, Target.INTERVENTION)
TARGET_WEIGHTS = (15, 35, 20, 30)
# Documents de la rubrique par rattachement : (libellé, nature du fichier, contient des prix).
LIBRARY = {
    Target.COMPANY: (
        ("Contrat d'assurance responsabilité civile", PAPER, False),
        ("Procédure de sécurité sur chantier", PAPER, False),
        ("Certificat de formation", PAPER, False),
        ("Conditions générales", PAPER, False),
        ("Tarifs horaires", PAPER, True),
        ("Liste de prix fournisseur", PAPER, True),
        ("Plan d'évacuation de l'atelier", PLAN, False),
        ("Fiche de données de sécurité", PAPER, False),
        ("Vidéo de formation", VIDEO, False),
        ("Photo du véhicule", IMAGE, False),
    ),
    Target.BUILDING: (
        ("Plan des étages", PLAN, False),
        ("Schéma des colonnes", PLAN, False),
        ("Contrat d'entretien chaudière", PAPER, True),
        ("Rapport de contrôle annuel", PAPER, False),
        ("Photo de la chaufferie", IMAGE, False),
        ("Accès et clés", PAPER, False),
        ("Plan de la buanderie", PLAN, False),
        ("Offre de remplacement", PAPER, True),
        ("Vidéo de la chaufferie", VIDEO, False),
    ),
    Target.LOCATION: (
        ("Photo du compteur", IMAGE, False),
        ("Plan de la cuisine", PLAN, False),
        ("Inventaire sanitaire", PAPER, False),
        ("Vidéo de la fuite", VIDEO, False),
        ("Photo de la salle de bains", IMAGE, False),
        ("Relevé du compteur", PAPER, False),
    ),
    Target.INTERVENTION: (
        ("Devis", PAPER, True),
        ("Facture fournisseur", PAPER, True),
        ("Photo avant travaux", IMAGE, False),
        ("Vidéo du problème", VIDEO, False),
        ("Rapport de fin de travaux", PAPER, False),
        ("Attestation", PAPER, False),
        ("Schéma du raccordement", PLAN, False),
        ("Photo après travaux", IMAGE, False),
    ),
}
# Tailles plausibles (octets), sous les limites de chaque type (20 Mo, 50 Mo pour une vidéo).
SIZES = {
    PDF: (40_000, 3_000_000),
    JPEG: (150_000, 1_500_000),
    PNG: (80_000, 4_000_000),
    WEBP: (60_000, 1_500_000),
    MP4: (2_000_000, 48_000_000),
    MOV: (2_000_000, 48_000_000),
}


def scaled(count: int, scale: float) -> int:
    """Nombre de lignes d'une sorte à cette échelle : au moins une."""
    return max(1, round(count * scale))


def _insert(model, objects) -> int:
    """Insère par lots de ``BATCH`` ; les objets d'une liste reçoivent leur clé (PostgreSQL)."""
    batch, count = [], 0
    for item in objects:
        batch.append(item)
        if len(batch) == BATCH:
            model.objects.bulk_create(batch)
            count += len(batch)
            batch = []
    if batch:
        model.objects.bulk_create(batch)
        count += len(batch)
    return count


def _weekday(day: date, *, back: bool = False) -> date:
    """Le jour même s'il est de semaine, sinon le lundi suivant (ou le vendredi d'avant)."""
    while day.weekday() >= 5:
        day += timedelta(days=-1 if back else 1)
    return day


def _slug(text: str) -> str:
    """« Plan des étages » → « plan-des-etages » (nom de fichier)."""
    return normalize.text(text).replace(" ", "-")


def _of(city: str) -> str:
    """« de Fictiville », « d'Exempleville »."""
    first = normalize.text(city)[:1]
    return f"d'{city}" if first and first in "aeiouy" else f"de {city}"


def _floor(index: int) -> str:
    return FLOORS[index] if index < len(FLOORS) else f"{index}e"


def _fresh(make, taken: set[str], tries: int = 20) -> str:
    """Un nom pas encore donné si possible ; après quelques essais, un homonyme (il y en a)."""
    name = make()
    for _ in range(tries):
        if name not in taken:
            break
        name = make()
    taken.add(name)
    return name


def _unique(name: str, taken: set[str]) -> str:
    """Identifiant de compte libre : « alix.robinet », sinon « alix.robinet2 »…"""
    candidate, number = name, 1
    while candidate in taken:
        number += 1
        candidate = f"{name}{number}"
    taken.add(candidate)
    return candidate


@dataclass(frozen=True, slots=True)
class Work:
    """Ce que les pièces jointes et les documents retiennent d'une intervention."""

    pk: int
    number: str
    created_at: datetime
    visit: date | None


@dataclass(slots=True)
class Site:
    """Un chantier préparé : sa ligne, son équipe par défaut et ses étapes."""

    row: Worksite
    team: list[int]
    steps: list[Step]


class Volume:
    """Le tirage : chaque sorte de lignes, dans l'ordre de leurs dépendances."""

    def __init__(self, *, scale: float, seed: int, now: datetime):
        # Tirage reproductible de données fictives, sans aucun usage de sécurité.
        self.rng = random.Random(seed)  # noqa: S311  # nosec B311
        self.scale = scale
        self.now = now
        self.today = timezone.localdate(now)
        self.first_day = self.today - timedelta(days=round(365.25 * YEARS))
        self.span = (self.today - self.first_day).days
        self.counts: dict[str, int] = {}
        self.invoice_number = 0

    def load(self) -> dict[str, int]:
        self.accounts()
        self.requesters()
        self.buildings()
        self.locations()
        self.persons()
        self.occupancies()
        self.interventions()
        self.attachments()
        self.worksites()
        self.worksite_photos()
        self.worksite_documents()
        self.documents()
        return {kind: self.counts[kind] for kind in SUMMARY}

    # Outils du tirage ----------------------------------------------------------------------

    def size(self, kind: str) -> int:
        return scaled(COUNTS[kind], self.scale)

    def chance(self, share: float) -> bool:
        return self.rng.random() < share

    def day(self) -> date:
        """Un jour de semaine des dix ans ; l'activité grandit un peu avec les années."""
        offset = int(self.span * self.rng.random() ** 0.85)
        return _weekday(self.first_day + timedelta(days=offset), back=True)

    def at(self, day: date, first_hour: int = 7, last_hour: int = 17) -> datetime:
        """Un moment des heures de travail de ce jour, à Zurich ; jamais après maintenant."""
        hour = clock(self.rng.randint(first_hour, last_hour), self.rng.randrange(60))
        return min(timezone.make_aware(datetime.combine(day, hour)), self.now)

    def after(self, moment: datetime, minutes: int) -> datetime:
        """Un moment dans les ``minutes`` qui suivent ``moment`` ; jamais après maintenant."""
        later = moment + timedelta(minutes=self.rng.randint(1, minutes))
        return min(later, max(moment, self.now))

    def path(self, folder: str, moment: datetime, content_type: str) -> str:
        """Chemin de la forme des fichiers enregistrés (dossier, année, nom aléatoire, extension
        du type) ; aucun fichier n'est écrit."""
        extension = CONTENT_TYPES[content_type].extensions[0]
        year = timezone.localtime(moment).year
        return f"{folder}/{year}/{self.rng.getrandbits(128):032x}{extension}"

    def digest(self) -> str:
        return f"{self.rng.getrandbits(256):064x}"

    def file_size(self, content_type: str) -> int:
        return self.rng.randint(*SIZES[content_type])

    def removal(self, moment: datetime, share: float) -> dict:
        """Retrait doux d'une part des lignes : la date et l'auteur ensemble, après l'ajout."""
        if not self.chance(share):
            return {}
        return {
            "removed_at": self.after(moment, 10 * 24 * 60),
            "removed_by_id": self.rng.choice(self.office),
        }

    def surname(self) -> str:
        if self.chance(0.25):
            first, second = self.rng.sample(SURNAMES, 2)
            return f"{first}-{second}"
        return self.rng.choice(SURNAMES)

    def person_name(self) -> str:
        return f"{self.rng.choice(FIRST_NAMES)} {self.surname()}"

    def photo_name(self, moment: datetime) -> str:
        roll = self.rng.random()
        if roll < 0.6:
            return f"IMG_{self.rng.randint(1, 9999):04d}.jpg"
        if roll < 0.75:
            return f"photo-{self.rng.randint(1, 12)}.jpg"
        return f"{timezone.localtime(moment):%Y%m%d_%H%M%S}.jpg"

    # Comptes et répertoire -----------------------------------------------------------------

    def accounts(self) -> None:
        """Comptes sans mot de passe utilisable, enregistrés un à un (``save()`` normalise
        l'identifiant et crée la fiche d'employé)."""
        taken = set(User.objects.values_list("username", flat=True))
        self.office: list[int] = []
        self.workers: list[int] = []
        for role, base in ACCOUNTS.items():
            count = scaled(base, self.scale)
            active = max(1, round(count * ACTIVE_SHARE[role]))
            for index in range(count):
                first, last = self.rng.choice(FIRST_NAMES), self.surname()
                joined = self.first_day + timedelta(days=self.rng.randrange(self.span // 2 + 1))
                user = User(
                    username=_unique(f"{_slug(first)}.{_slug(last)}", taken),
                    role=role,
                    first_name=first,
                    last_name=last,
                    is_active=index < active,
                    is_field_worker=role == Role.TECHNICIEN,
                    date_joined=self.at(joined),
                )
                user.set_unusable_password()
                user.save()
                (self.workers if role == Role.TECHNICIEN else self.office).append(user.pk)
        self.counts["accounts"] = len(self.office) + len(self.workers)

    def requester_name(self, kind: str) -> str:
        rng = self.rng
        if kind == RequesterKind.REGIE:
            parts = (
                rng.choice(AGENCY_WORDS),
                rng.choice(FIRM_NAMES),
                rng.choice(("SA", "Sàrl", "")),
            )
            return " ".join(part for part in parts if part)
        if kind == RequesterKind.PROPRIETAIRE:
            return rng.choice(
                (
                    f"PPE {rng.choice(SITE_PLACES)}",
                    f"Hoirie {self.surname()}",
                    f"SI {rng.choice(FIRM_NAMES)} SA",
                    self.person_name(),
                )
            )
        if kind == RequesterKind.PARTICULIER:
            return f"Famille {self.surname()}" if self.chance(0.3) else self.person_name()
        return f"{rng.choice(ADMINISTRATIONS)} {_of(rng.choice(CITIES)[1])}"

    def requesters(self) -> None:
        names: set[str] = set()
        rows = []
        for index in range(self.size("requesters")):
            kind = REQUESTER_PATTERN[index % len(REQUESTER_PATTERN)]
            name = _fresh(lambda kind=kind: self.requester_name(kind), names)
            rows.append(Requester(kind=kind, name=name, name_key=normalize.name_key(name)))
        _insert(Requester, rows)
        self.requester_ids = [row.pk for row in rows]
        self.requester_kind = {row.pk: row.kind for row in rows}
        self.requesters_of = {kind: [] for kind in REQUESTER_KINDS}
        for row in rows:
            self.requesters_of[row.kind].append(row.pk)
        self.counts["requesters"] = len(rows)

    def buildings(self) -> None:
        """Immeubles d'adresses distinctes (clé normalisée unique, même sur une base qui en a
        déjà) ; sept sur dix gérés par une régie."""
        total = self.size("buildings")
        taken = set(Building.objects.values_list("normalized_key", flat=True))
        agencies = self.requesters_of[RequesterKind.REGIE]
        highest = max(60, total // 50)  # assez de numéros pour toutes les adresses
        rows = []
        while len(rows) < total:
            street = f"{self.rng.choice(STREET_TYPES)} {self.rng.choice(STREET_NAMES)}"
            number = f"{self.rng.randint(1, highest)}{'a' if self.chance(0.04) else ''}"
            postal_code, city = self.rng.choice(CITIES)
            key = normalize.building_key(street, number, postal_code, city)
            if key in taken:
                continue
            taken.add(key)
            agency = self.rng.choice(agencies) if agencies and self.chance(0.7) else None
            rows.append(
                Building(
                    street=street,
                    number=number,
                    postal_code=postal_code,
                    city=city,
                    normalized_key=key,
                    managing_agency_id=agency,
                )
            )
        _insert(Building, rows)
        self.building_ids = [row.pk for row in rows]
        self.agency_of = {row.pk: row.managing_agency_id for row in rows}
        self.counts["buildings"] = len(rows)

    @staticmethod
    def place(building: int, kind: str, floor: str, designation: str) -> Location:
        return Location(
            building_id=building,
            kind=kind,
            floor=floor,
            designation=designation,
            floor_key=normalize.floor_key(floor),
            designation_key=normalize.designation_key(designation),
        )

    def places(self, building: int, count: int) -> list[Location]:
        """Les lieux d'un immeuble : une maison seule, ou des logements par étage et une partie
        commune pour quatre lieux ; chacun distinct (contrainte d'unicité)."""
        if count == 1:
            return [self.place(building, LocationKind.LOGEMENT, "", "Maison")]
        commons = min(len(COMMON_PLACES), count // 4)
        rows = [
            self.place(building, LocationKind.PARTIE_COMMUNE, "", common)
            for common in self.rng.sample(COMMON_PLACES, commons)
        ]
        per_floor = self.rng.choice((2, 3, 4))
        for index in range(count - commons):
            floor = index // per_floor
            designation = f"App. {floor}{index % per_floor + 1}"
            rows.append(self.place(building, LocationKind.LOGEMENT, _floor(floor), designation))
        return rows

    def locations(self) -> None:
        total = self.size("locations")
        shares = [0] * len(self.building_ids)
        for index in range(total):
            shares[index if index < len(shares) else self.rng.randrange(len(shares))] += 1
        rows = []
        for building, count in zip(self.building_ids, shares, strict=True):
            if count:
                rows += self.places(building, count)
        _insert(Location, rows)
        self.location_ids = [row.pk for row in rows]
        self.location_building = {row.pk: row.building_id for row in rows}
        self.homes = [row.pk for row in rows if row.kind == LocationKind.LOGEMENT]
        self.counts["locations"] = len(rows)

    def persons(self) -> None:
        rows = []
        for _ in range(self.size("persons")):
            name = self.person_name()
            rows.append(Person(name=name, name_key=normalize.name_key(name)))
        _insert(Person, rows)
        self.person_ids = [row.pk for row in rows]
        self.counts["persons"] = len(rows)

    def occupancies(self) -> None:
        """Occupant actuel de huit logements sur dix, ancien occupant d'un sur trois : au plus
        une occupation en cours par logement, la précédente finie avant (contraintes)."""
        homes, people = list(self.homes), list(self.person_ids)
        self.rng.shuffle(homes)
        self.rng.shuffle(people)
        persons = itertools.cycle(people)
        self.occupant_of: dict[int, int] = {}
        rows = []
        latest_start = self.today - timedelta(days=self.span * 4 // 10)
        for home in homes:
            moved_in = None
            if self.chance(0.3):
                start = self.first_day + timedelta(
                    days=self.rng.randrange(max(1, (latest_start - self.first_day).days))
                )
                end = start + timedelta(days=self.rng.randint(365, 5 * 365))
                end = max(start, min(end, self.today - timedelta(days=60)))
                rows.append(
                    Occupancy(
                        location_id=home, person_id=next(persons), start_date=start, end_date=end
                    )
                )
                moved_in = end + timedelta(days=self.rng.randint(1, 60))
            if self.chance(0.8):
                start = moved_in or self.first_day + timedelta(days=self.rng.randrange(self.span))
                person = next(persons)
                rows.append(Occupancy(location_id=home, person_id=person, start_date=start))
                self.occupant_of[home] = person
        self.counts["occupancies"] = _insert(Occupancy, rows)

    # Interventions -------------------------------------------------------------------------

    def numbering(self, counter, moments: list[datetime], pattern: str) -> list:
        """Numéros dans l'ordre des dates, suite propre à chaque année (à Zurich), après le
        dernier déjà donné ; le compteur de l'année finit au dernier, pour la suite."""
        last = dict(counter.objects.values_list("year", "last_number"))
        given, years = [], set()
        for moment in moments:
            year = timezone.localtime(moment).year
            last[year] = last.get(year, 0) + 1
            years.add(year)
            given.append((pattern.format(year=year, number=last[year]), moment))
        for year in sorted(years):
            counter.objects.update_or_create(year=year, defaults={"last_number": last[year]})
        return given

    def interventions(self) -> None:
        total = self.size("interventions")
        moments = sorted(self.at(self.day()) for _ in range(total))
        numbered = self.numbering(InterventionCounter, moments, "{year}-{number:04d}")
        self.works: list[Work] = []
        assignments = []
        for start in range(0, total, BATCH):
            batch = [self.intervention(*item) for item in numbered[start : start + BATCH]]
            Intervention.objects.bulk_create(batch)
            for item in batch:
                visit = item.appointment_start_date if item.status in VISITED else None
                self.works.append(Work(item.pk, item.number, item.created_at, visit))
                if item.status in IN_PLANNING:
                    assignments += self.assignments(item)
        self.counts["interventions"] = total
        self.counts["assignments"] = _insert(Assignment, assignments)

    def status(self, age: int) -> str:
        """Statut tiré selon l'âge ; la dernière ligne de ``STATUS_BY_AGE`` n'a pas de limite."""
        statuses, weights = next(
            (statuses, weights)
            for limit, statuses, weights in STATUS_BY_AGE
            if limit is None or age <= limit
        )
        return self.rng.choices(statuses, weights=weights)[0]

    def requester_for(self, building: int) -> int:
        """La régie de l'immeuble le plus souvent, sinon un demandeur de n'importe quelle sorte."""
        agency = self.agency_of.get(building)
        if agency and self.chance(0.65):
            return agency
        kind = self.rng.choices(REQUESTER_KINDS, weights=(40, 25, 30, 5))[0]
        return self.rng.choice(self.requesters_of[kind] or self.requester_ids)

    def intervention(self, number: str, created: datetime) -> Intervention:
        rng = self.rng
        day = timezone.localdate(created)
        location = rng.choice(self.location_ids)
        requester = self.requester_for(self.location_building[location])
        subject, problem = rng.choice(PROBLEMS)
        context = rng.sample(CONTEXT, int(self.chance(0.6)) + int(self.chance(0.25)))
        item = Intervention(
            number=number,
            requester_id=requester,
            location_id=location,
            subject=subject if self.chance(0.95) else "",
            description=" ".join([problem, *context]),
            priority=Priority.URGENT if self.chance(0.08) else Priority.NORMAL,
            status=self.status((self.today - day).days),
            created_by_id=rng.choice(self.office),
            created_at=created,
            version=rng.randint(1, 6),
        )
        if self.requester_kind[requester] == RequesterKind.REGIE and self.chance(0.75):
            item.work_order_ref = f"BT-{rng.randint(100_000, 999_999)}"
        if self.chance(0.08):
            owners = self.requesters_of[RequesterKind.PROPRIETAIRE] or self.requester_ids
            recipient = rng.choice(owners)
            item.invoice_recipient_id = recipient if recipient != requester else None
        self.contact(item, location)
        self.appointment(item, day)
        self.outcome(item, day)
        return item

    def contact(self, item: Intervention, location: int) -> None:
        """Contact sur place d'une demande sur trois : l'occupant, sinon le concierge ou un
        autre ; un rôle exactement avec un contact."""
        if not self.chance(0.35):
            return
        occupant = self.occupant_of.get(location)
        if occupant and self.chance(0.7):
            item.onsite_contact_id, item.onsite_contact_role = occupant, ContactRole.OCCUPANT
        else:
            item.onsite_contact_id = self.rng.choice(self.person_ids)
            item.onsite_contact_role = self.rng.choice((ContactRole.CONCIERGE, ContactRole.AUTRE))

    def appointment(self, item: Intervention, day: date) -> None:
        """Rendez-vous complet ou rien (contraintes) : à venir pour une demande planifiée, passé
        pour une demande visitée ; des heures précises seulement pour ce créneau."""
        rng, status = self.rng, item.status
        if status == Status.A_PLANIFIER or (status == Status.ANNULEE and self.chance(0.5)):
            return
        if status == Status.PLANIFIEE:
            soonest = max(
                day + timedelta(days=rng.randint(1, 14)),
                self.today + timedelta(days=rng.randint(0, 14)),
            )
            start = _weekday(soonest)
        else:
            start = _weekday(day + timedelta(days=rng.randint(0, 10)))
            if status in VISITED and start > self.today:
                start = max(day, _weekday(self.today, back=True))
        end = start if self.chance(0.8) else start + timedelta(days=rng.randint(1, 3))
        if status in VISITED and status != Status.EN_COURS:
            end = min(end, max(start, self.today))
        item.appointment_start_date, item.appointment_end_date = start, end
        item.appointment_slot = rng.choices(SLOTS, weights=SLOT_WEIGHTS)[0]
        if item.appointment_slot == AppointmentSlot.HEURE:
            hour, minute = rng.randint(7, 15), rng.choice((0, 15, 30, 45))
            item.start_time = clock(hour, minute)
            item.end_time = clock(hour + rng.randint(1, 3), minute)

    def outcome(self, item: Intervention, day: date) -> None:
        """Compte rendu, motif de « À poursuivre », référence de facture ou motif de clôture :
        chacun exactement avec son statut (contraintes de la base)."""
        rng, status = self.rng, item.status
        reported = (
            status in REPORTED
            or (status == Status.NON_FACTURABLE and self.chance(0.8))
            or (status == Status.EN_COURS and self.chance(0.3))
        )
        if reported:
            item.report = "\n".join(rng.sample(REPORTS, rng.randint(1, 2)))
            done = min(item.appointment_end_date or day, self.today)
            item.report_updated_at = max(self.at(done, 15, 18), item.created_at)
            item.report_updated_by_id = rng.choice(self.workers)
        if status == Status.A_POURSUIVRE:
            kind = rng.choice(ContinueReason.values)
            item.continue_reason_kind = kind
            if kind == ContinueReason.ACCES_IMPOSSIBLE and self.chance(0.8):
                item.continue_access = rng.choice(ContinueAccess.values)
            if kind == ContinueReason.AUTRE or self.chance(0.7):
                item.continue_reason = rng.choice(CONTINUE_REASONS[kind])
        elif status == Status.FACTUREE:
            self.invoice_number += 1
            item.invoice_ref = f"RE-{self.invoice_number:05d}"
        elif status == Status.NON_FACTURABLE:
            item.closing_reason = rng.choice(NOT_BILLABLE)
        elif status == Status.ANNULEE:
            item.closing_reason = rng.choice(CANCELLED)

    def assignments(self, item: Intervention) -> list[Assignment]:
        """Un intervenant, parfois deux, pour chaque intervention du planning."""
        count = 2 if len(self.workers) > 1 and self.chance(0.2) else 1
        started = None
        if item.status == Status.EN_COURS:
            started = max(self.at(item.appointment_start_date, 7, 10), item.created_at)
        return [
            Assignment(
                intervention_id=item.pk,
                worker_id=worker,
                assigned_by_id=self.rng.choice(self.office),
                assigned_at=self.after(item.created_at, 48 * 60),
                started_at=started,
            )
            for worker in self.rng.sample(self.workers, count)
        ]

    def attachments(self) -> None:
        """Trois pièces jointes par intervention en moyenne : 30 % de bons, 60 % de photos du
        terrain (interventions visitées), 10 % de documents."""
        total = self.size("attachments")
        bons, photos = round(total * 0.3), round(total * 0.6)
        papers = max(0, total - bons - photos)
        order = list(self.works)
        self.rng.shuffle(order)
        visited = [work for work in self.works if work.visit is not None] or self.works

        def rows():
            for index in range(bons):
                yield self.attachment(order[index % len(order)], AttachmentKind.BON)
            for _ in range(photos):
                yield self.attachment(self.rng.choice(visited), AttachmentKind.PHOTO)
            for _ in range(papers):
                yield self.attachment(self.rng.choice(self.works), AttachmentKind.DOCUMENT)

        self.counts["attachments"] = _insert(Attachment, rows())

    def attachment(self, work: Work, kind: str) -> Attachment:
        rng = self.rng
        if kind == AttachmentKind.BON:
            uploaded = self.after(work.created_at, 120)
            content_type = PDF if self.chance(0.8) else JPEG
            if content_type == PDF:
                local = timezone.localtime(uploaded)
                name = rng.choice(
                    (
                        f"Bon de travail {work.number}.pdf",
                        f"BT_{work.number}.pdf",
                        f"scan_{local:%Y%m%d_%H%M%S}.pdf",
                    )
                )
            else:
                name = f"IMG_{rng.randint(1, 9999):04d}.jpg"
            visible = self.chance(0.2)  # réservé au bureau par défaut (D-020)
        elif kind == AttachmentKind.PHOTO:
            if work.visit is not None:
                uploaded = max(self.at(work.visit, 8, 17), work.created_at)
            else:
                uploaded = self.after(work.created_at, 600)
            content_type, name, visible = JPEG, self.photo_name(uploaded), True
        else:
            day = timezone.localdate(work.created_at) + timedelta(days=rng.randint(0, 20))
            uploaded = max(self.at(min(day, self.today)), work.created_at)
            content_type = rng.choices((PDF, PNG, JPEG), weights=(85, 10, 5))[0]
            if content_type == PDF:
                paper = rng.choice(ATTACHMENT_PAPERS)
                name = (
                    f"{paper} {rng.randint(100, 9999)}.pdf" if self.chance(0.5) else f"{paper}.pdf"
                )
            elif content_type == PNG:
                name = f"capture-{rng.randint(1, 99)}.png"
            else:
                name = f"IMG_{rng.randint(1, 9999):04d}.jpg"
            visible = self.chance(0.85)
        return Attachment(
            intervention_id=work.pk,
            file=self.path("pieces-jointes", uploaded, content_type),
            original_name=name,
            content_type=content_type,
            size=self.file_size(content_type),
            sha256=self.digest(),
            kind=kind,
            visible_to_field=visible,
            uploaded_by_id=rng.choice(
                self.workers if kind == AttachmentKind.PHOTO else self.office
            ),
            uploaded_at=uploaded,
            # Une étiquette seulement pour une photo (règle du service, D-197).
            label=rng.choice(PHOTO_LABELS) if kind == AttachmentKind.PHOTO else "",
            **self.removal(uploaded, 0.02),
        )

    # Chantiers -----------------------------------------------------------------------------

    def worksites(self) -> None:
        total = self.size("worksites")
        moments = sorted(self.at(self.day()) for _ in range(total))
        numbered = self.numbering(WorksiteCounter, moments, "CH-{year}-{number:03d}")
        self.sites = [self.site(number, created) for number, created in numbered]
        _insert(Worksite, [site.row for site in self.sites])
        teams, steps = [], []
        for site in self.sites:
            teams += [
                Worksite.team.through(worksite_id=site.row.pk, user_id=user) for user in site.team
            ]
            for step in site.steps:
                step.worksite_id = site.row.pk
                steps.append(step)
        _insert(Worksite.team.through, teams)
        _insert(Step, steps)
        step_teams = []
        for site in self.sites:
            for step in site.steps:
                members = self.rng.sample(site.team, self.rng.randint(1, len(site.team)))
                step_teams += [Step.team.through(step_id=step.pk, user_id=user) for user in members]
        _insert(Step.team.through, step_teams)
        self.counts["worksites"], self.counts["steps"] = total, len(steps)

    def site(self, number: str, created: datetime) -> Site:
        """Un chantier et ses étapes ; annulé avant de commencer (aucune étape terminée, jamais
        de facture) ou facturé une fois toutes ses étapes terminées (règles des services)."""
        rng = self.rng
        team = rng.sample(self.workers, rng.randint(1, min(3, len(self.workers))))
        kind = rng.choices(REQUESTER_KINDS, weights=(45, 15, 35, 5))[0]
        name = f"{rng.choice(SITE_KINDS)} {rng.choice(SITE_PLACES)}"
        if self.chance(0.5):
            name = f"{name} – {rng.choice(SITE_WORKS)}"
        row = Worksite(
            number=number,
            name=name,
            requester_id=rng.choice(self.requesters_of[kind] or self.requester_ids),
            building_id=rng.choice(self.building_ids),
            quote_reference=f"DEV-{number.removeprefix('CH-')}",
            quote_amount=Decimal(rng.randrange(500_000, 25_000_000)) / 100,
            manager_id=rng.choice(team) if self.chance(0.6) else None,
            created_at=created,
            created_by_id=rng.choice(self.office),
        )
        steps = self.steps(created, team)
        if self.chance(0.04):
            row.cancelled_at = self.after(created, 60 * 24 * 60)
            row.cancelled_by_id = rng.choice(self.office)
            for step in steps:
                step.done_at, step.done_by_id = None, None
            return Site(row, team, steps)
        active = [step for step in steps if step.removed_at is None]
        if active and all(step.done_at for step in active) and self.chance(0.85):
            last = max(step.end_date for step in active)
            self.invoice_number += 1
            row.invoice_reference = f"RE-{self.invoice_number:05d}"
            row.invoiced_at = max(
                self.at(min(last + timedelta(days=rng.randint(3, 30)), self.today)), created
            )
            row.invoiced_by_id = rng.choice(self.office)
        return Site(row, team, steps)

    def steps(self, created: datetime, team: list[int]) -> list[Step]:
        """Étapes datées à la suite ; terminées une fois passées, sauf quelques retards récents ;
        quelques-unes retirées, jamais une terminée (contrainte)."""
        rng = self.rng
        day = timezone.localdate(created)
        recent = (self.today - day).days < 365
        start = _weekday(day + timedelta(days=rng.randint(7, 45)))
        steps = []
        for label in rng.sample(STEP_LABELS, rng.choice((2, 3, 4, 4, 5, 6))):
            end = _weekday(start + timedelta(days=rng.randint(0, 9)))
            step = Step(
                label=label,
                start_date=start,
                end_date=end,
                created_at=self.after(created, 7 * 24 * 60),
            )
            if end < self.today and not (recent and self.chance(0.1)):
                step.done_at = max(self.at(end, 16, 18), step.created_at)
                step.done_by_id = rng.choice(team)
            elif self.chance(0.03):
                step.removed_at = self.after(step.created_at, 30 * 24 * 60)
                step.removed_by_id = rng.choice(self.office)
            steps.append(step)
            start = _weekday(end + timedelta(days=rng.randint(1, 4)))
        return steps

    def worksite_photos(self) -> None:
        """Photos des étapes commencées (et quelques-unes du chantier seul) ; la première photo
        non retirée de chaque chantier devient sa photo (couverture)."""
        started = [
            (site, [s for s in site.steps if s.removed_at is None and s.start_date <= self.today])
            for site in self.sites
            if site.row.cancelled_at is None
        ]
        spots = [(site, steps) for site, steps in started if steps] or [
            (site, []) for site in self.sites
        ]
        photos = [
            self.site_photo(*self.rng.choice(spots)) for _ in range(self.size("worksite_photos"))
        ]
        _insert(WorksitePhoto, photos)
        covers: dict[int, int] = {}
        for photo in photos:
            if photo.removed_at is None:
                covers.setdefault(photo.worksite_id, photo.pk)
        covered = [site.row for site in self.sites if site.row.pk in covers]
        for row in covered:
            row.cover_id = covers[row.pk]
        Worksite.objects.bulk_update(covered, ["cover"], batch_size=BATCH)
        self.counts["worksite_photos"] = len(photos)

    def site_photo(self, site: Site, steps: list[Step]) -> WorksitePhoto:
        rng = self.rng
        step = rng.choice(steps) if steps and self.chance(0.85) else None
        name = ""
        if step is not None:
            last = min(step.end_date, self.today)
            day = step.start_date + timedelta(days=rng.randint(0, (last - step.start_date).days))
            if self.chance(0.3):
                name = f"etape-{site.steps.index(step) + 1}-{rng.randint(1, 9)}.jpg"
        else:
            first = timezone.localdate(site.row.created_at)
            day = min(first + timedelta(days=rng.randint(0, 120)), self.today)
        uploaded = max(self.at(day, 8, 17), site.row.created_at)
        return WorksitePhoto(
            worksite_id=site.row.pk,
            step_id=step.pk if step is not None else None,
            file=self.path("chantiers/photos", uploaded, JPEG),
            original_name=name or self.photo_name(uploaded),
            size=self.file_size(JPEG),
            uploaded_at=uploaded,
            uploaded_by_id=rng.choice(site.team),
            **self.removal(uploaded, 0.02),
        )

    def worksite_documents(self) -> None:
        """Plans et documents : au moins un par chantier, puis au hasard."""
        rows = []
        for index in range(self.size("worksite_documents")):
            site = self.sites[index] if index < len(self.sites) else self.rng.choice(self.sites)
            rows.append(self.site_document(site))
        self.counts["worksite_documents"] = _insert(WorksiteDocument, rows)

    def site_document(self, site: Site) -> WorksiteDocument:
        rng = self.rng
        is_plan = self.chance(0.55)
        label, prices = (rng.choice(SITE_PLANS), False) if is_plan else rng.choice(SITE_PAPERS)
        content_type = rng.choices((PDF, JPEG, PNG), weights=(90, 5, 5))[0]
        extension = CONTENT_TYPES[content_type].extensions[0]
        if self.chance(0.7):
            name = f"{_slug(label)}{extension}"
        else:
            name = f"scan_{rng.randint(1, 9999):04d}{extension}"
        day = timezone.localdate(site.row.created_at) + timedelta(days=rng.randint(0, 60))
        uploaded = max(self.at(min(day, self.today)), site.row.created_at)
        return WorksiteDocument(
            worksite_id=site.row.pk,
            kind=WorksiteKind.PLAN if is_plan else WorksiteKind.DOCUMENT,
            label=label if self.chance(0.9) else "",
            file=self.path("chantiers/documents", uploaded, content_type),
            original_name=name,
            content_type=content_type,
            size=self.file_size(content_type),
            # Un document à prix n'est jamais montré à l'équipe (contrainte de la base).
            has_prices=prices,
            team_visible=not prices and self.chance(0.9 if is_plan else 0.5),
            uploaded_at=uploaded,
            uploaded_by_id=rng.choice(self.office),
            **self.removal(uploaded, 0.03),
        )

    # Documents de la rubrique --------------------------------------------------------------

    def documents(self) -> None:
        rows = [self.document() for _ in range(self.size("documents"))]
        self.counts["documents"] = _insert(Document, rows)

    def document(self) -> Document:
        """Un document rattaché à l'entreprise, un immeuble, un lieu ou une intervention (au plus
        un rattachement) ; « bureau seulement » le plus souvent, jamais montré avec des prix."""
        rng = self.rng
        target = rng.choices(TARGETS, weights=TARGET_WEIGHTS)[0]
        base, nature, prices = rng.choice(LIBRARY[target])
        attached = {}
        if target == Target.INTERVENTION:
            work = rng.choice(self.works)
            attached["intervention_id"] = work.pk
            day = timezone.localdate(work.created_at) + timedelta(days=rng.randint(0, 30))
            uploaded = max(self.at(min(day, self.today)), work.created_at)
        else:
            if target == Target.BUILDING:
                attached["building_id"] = rng.choice(self.building_ids)
            elif target == Target.LOCATION:
                attached["location_id"] = rng.choice(self.location_ids)
            uploaded = self.at(self.day())
        content_type = self.library_type(nature)
        roll = rng.random()
        if roll < 0.55:
            label = base
        elif roll < 0.85:
            label = f"{base} {timezone.localtime(uploaded).year}"
        else:
            label = ""  # le nom du fichier sert de titre
        return Document(
            file=self.path(FOLDER, uploaded, content_type),
            original_name=self.library_name(base, nature, content_type, uploaded),
            content_type=content_type,
            size=self.file_size(content_type),
            sha256=self.digest(),
            label=label,
            is_plan=nature == PLAN,
            team_visible=not prices and self.chance(0.35),
            has_prices=prices,
            uploaded_by_id=rng.choice(self.office),
            uploaded_at=uploaded,
            **attached,
            **self.removal(uploaded, 0.04),
        )

    def library_type(self, nature: str) -> str:
        """Type du fichier selon sa nature ; un plan est un PDF ou une image, jamais une vidéo."""
        if nature == VIDEO:
            return self.rng.choices((MP4, MOV), weights=(70, 30))[0]
        if nature == IMAGE:
            return self.rng.choices((JPEG, PNG, WEBP), weights=(80, 12, 8))[0]
        if nature == PLAN:
            return self.rng.choices((PDF, PNG), weights=(80, 20))[0]
        return PDF

    def library_name(self, base: str, nature: str, content_type: str, moment: datetime) -> str:
        extension = CONTENT_TYPES[content_type].extensions[0]
        if nature == VIDEO:
            return f"VID_{timezone.localtime(moment):%Y%m%d_%H%M%S}{extension}"
        if nature == IMAGE:
            return f"IMG_{self.rng.randint(1, 9999):04d}{extension}"
        if self.chance(0.7):
            return f"{_slug(base)}{extension}"
        return f"scan_{self.rng.randint(1, 9999):04d}{extension}"


class Command(BaseCommand):
    help = (
        "Dix ans d'activité fictive de taille réelle (research.md R9), pour mesurer la recherche "
        "et la liste réunie : des lignes seulement, aucun fichier. Refusé sur un environnement "
        "qui contient des données réelles et sur une base déjà remplie."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--scale",
            type=float,
            default=1.0,
            help="Multiplie chaque nombre de lignes (1 par défaut, au moins une ligne par sorte).",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=DEFAULT_SEED,
            help="Graine du tirage : les mêmes données pour la même graine et le même jour.",
        )

    def handle(self, *args, scale: float, seed: int, **options):
        refuse_if_protected("le chargement de données fictives de volume (seed_volume)")
        if not (math.isfinite(scale) and 0 < scale <= MAX_SCALE):
            raise CommandError(f"--scale : un nombre plus grand que 0, au plus {MAX_SCALE}.")
        if Intervention.objects.exists() or Worksite.objects.exists() or Document.objects.exists():
            raise CommandError(NOT_FRESH)
        started = time.monotonic()
        with transaction.atomic():
            counts = Volume(scale=scale, seed=seed, now=timezone.now()).load()
        summary = " ".join(f"{kind}={count}" for kind, count in counts.items())
        self.stdout.write(f"RESULT seed_volume {summary} seconds={time.monotonic() - started:.1f}")
