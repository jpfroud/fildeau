"""Rubriques du menu final des maquettes (M5) et pages « bientôt » (look « Noir Premium », D-144).

Le menu suit l'ordre de la maquette du menu final : chaque rubrique y figure dès maintenant.
Une rubrique dont la fonction n'existe pas encore ouvre une page qui le dit, sans aucune donnée
inventée ; le lot de la fonction remplace cette page par la sienne, à la même adresse.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Soon:
    title: str
    icon: str
    text: str
    section: str


# Textes en français simple : ce que la rubrique fera, sans date promise.
SOON = {
    "chantiers": Soon(
        "Chantiers",
        "i-helmet",
        "Suivre chaque chantier étape par étape : avancement, photos, plans et documents, "
        "au bureau comme sur le téléphone.",
        "chantiers",
    ),
    "employes": Soon(
        "Employés",
        "i-users",
        "La liste des employés, avec leurs congés, leurs absences et leurs heures, "
        "et la fiche de chacun.",
        "employees",
    ),
    "heures": Soon(
        "Heures",
        "i-clock",
        "Les heures de chacun : journée de 8 h, pause, heures supplémentaires et validation "
        "chaque semaine.",
        "employees",
    ),
    "conges": Soon(
        "Congés / Vacances",
        "i-plane",
        "Les demandes de congés et de vacances, leur validation et le solde de chacun.",
        "employees",
    ),
    "geolocalisation": Soon(
        "Géolocalisation",
        "i-pin",
        "La carte et les véhicules de l'entreprise, avec leur position une fois les traceurs "
        "installés.",
        "geolocation",
    ),
    "discussions": Soon(
        "Groupes de discussion",
        "i-chat",
        "Échanger par groupes, au bureau et sur les chantiers, à la place des groupes de "
        "messagerie.",
        "discussions",
    ),
    "tableaux": Soon(
        "Tableaux",
        "i-chart",
        "Les tableaux de suivi et les statistiques, pour remplacer les fichiers Excel.",
        "tables",
    ),
    "notifications": Soon(
        "Notifications",
        "i-bell",
        "Les alertes des urgences et des changements importants, avec une pastille sur la cloche.",
        "",
    ),
}
# Pages « bientôt » ouvertes à tous les rôles ; les autres sont réservées au bureau.
FOR_EVERYONE = frozenset({"chantiers", "discussions", "notifications"})


@dataclass(frozen=True)
class Tab:
    view: str
    label: str


# Onglets des rubriques (D-144) : les écrans sortis du menu restent à un clic, dans leur rubrique.
# Toutes ces pages sont réservées au bureau (Paramètres : à la Direction) ; les onglets ne
# s'affichent qu'au bureau.
TABS = {
    "requests": (
        Tab("intake:inbox", "Bons reçus"),
        Tab("interventions:list", "Demandes"),
        Tab("planning:to_plan", "À planifier"),
        Tab("directory:index", "Répertoire"),
    ),
    "interventions": (
        Tab("billing:tracking", "Suivi"),
        Tab("billing:to_reschedule", "À reprogrammer"),
        Tab("billing:to_invoice", "À facturer"),
    ),
    "settings": (
        Tab("site_settings", "Entreprise"),
        Tab("working_hours", "Horaires"),
        Tab("phrases:list", "Phrases types"),  # F1 (D-196) : nom de route seulement
        Tab("intake:mailbox", "Bons régie"),
    ),
}
# Nombre ajouté au nom d'un onglet (spec 009, D-175) : nom de la valeur du contexte, fournie
# par le processeur de contexte de l'app (paresseuse, bureau seulement) ; 0 n'est pas montré.
TAB_COUNTS = {
    "intake:inbox": "nav_orders",
    "planning:to_plan": "nav_to_plan",
}
SECTION_NAMES = {
    "requests": "Bons régie / Demandes",
    "interventions": "Interventions",
    "settings": "Paramètres",
}

# Rubrique ouverte (aria-current) d'après la vue : d'abord le nom exact, puis le préfixe.
EXACT = {
    "home": "home",
    "interventions:list": "requests",
    "interventions:create": "requests",
    "planning:to_plan": "requests",
    "billing:tracking": "interventions",
    "billing:to_reschedule": "interventions",
    "billing:to_invoice": "interventions",
    "site_settings": "settings",
    "working_hours": "settings",
    "intake:mailbox": "settings",
    "accounts:profile": "profile",
    "accounts:password_change": "profile",
    "field:planning": "planning",
    "field:week": "planning",
}
PREFIXES = (
    ("phrases:", "settings"),
    ("directory:", "requests"),
    ("intake:", "requests"),
    ("interventions:", "interventions"),
    ("planning:", "planning"),
    ("accounts:", "employees"),
    ("field:", "home"),
)


def section_of(match) -> str:
    """Rubrique du menu à marquer comme ouverte pour la vue demandée ("" : aucune)."""
    if match is None:
        return ""
    name = match.view_name
    if name.startswith("soon:"):
        soon = SOON.get(name.removeprefix("soon:"))
        return soon.section if soon else ""
    if name in EXACT:
        return EXACT[name]
    for prefix, section in PREFIXES:
        if name.startswith(prefix):
            return section
    return ""
