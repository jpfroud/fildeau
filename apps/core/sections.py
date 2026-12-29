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


# Textes en français simple : ce que la rubrique fera, sans date promise. Les heures ont leur
# page depuis le lot F6 (spec 015), la géolocalisation depuis le lot F12 (spec 019), les tableaux
# depuis le lot F15 (spec 021), à la même adresse : chaque rubrique du menu final a maintenant sa
# page, et la liste est vide.
SOON: dict[str, Soon] = {}
# Pages « bientôt » ouvertes à tous les rôles ; les autres sont réservées au bureau. La cloche
# a sa page depuis le lot F2 (spec 004), les groupes de discussion depuis le lot F10 (spec 012),
# les chantiers depuis le lot F5 (spec 011) : aucune pour le moment.
FOR_EVERYONE: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Tab:
    view: str
    label: str
    # Politique de la page de l'onglet (lot F15, D-345) : un onglet que le rôle ne peut pas ouvrir
    # n'est pas montré (« Statistiques » et « Import » des tableaux, Direction seulement).
    policy: str = "office"
    # Réglage qui doit être vrai pour montrer l'onglet (lot F13, revue RV7) : « bexio » n'existe
    # qu'avec ses secrets posés (BEXIO_ENABLED).
    setting: str = ""
    # Autres vues qui montrent la même page (une saisie refusée, la recherche d'un article de
    # bexio) : l'onglet y reste allumé.
    also: tuple[str, ...] = ()


# Onglets des rubriques (D-144) : les écrans sortis du menu restent à un clic, dans leur rubrique.
# Toutes ces pages sont réservées au bureau (Paramètres : à la Direction) ; les onglets ne
# s'affichent qu'au bureau, chacun au rôle que sa politique admet.
TABS = {
    "requests": (
        Tab("intake:inbox", "Bons reçus"),
        # « Demandes » et l'ancienne page « À planifier » avaient le même filtre : un seul onglet
        # (décision 27) ; /a-planifier/ y renvoie.
        Tab("interventions:list", "À planifier"),
        Tab("maintenance:list", "Entretiens"),  # F14 (D-256) : après « À planifier »
        Tab("directory:index", "Répertoire"),
    ),
    "interventions": (
        Tab("billing:tracking", "Suivi"),
        Tab("billing:to_reschedule", "À reprogrammer"),
        Tab("billing:to_invoice", "À facturer"),
    ),
    # Lot F12 (spec 019, s1-16) : la carte du jour et les véhicules ; la réception des positions
    # (Direction seule) se règle depuis la page des véhicules.
    "geolocation": (
        Tab("fleet:map", "Carte du jour"),
        Tab("fleet:vehicles", "Véhicules"),
    ),
    # Pages de la Direction (D-144), sauf les étapes habituelles des chantiers, que le Bureau
    # règle aussi (lot L5, rang 10, D-485) : il ne voit que cet onglet (D-345).
    "settings": (
        Tab("site_settings", "Entreprise", policy="direction"),
        Tab("working_hours", "Horaires", policy="direction"),
        Tab("staff:holidays", "Jours fériés", policy="direction", also=("staff:closure_add",)),
        # Lot L6 (D-428) : la conservation des données des employés
        Tab("staff:retention", "Conservation", policy="direction"),
        Tab("phrases:list", "Phrases types", policy="direction"),  # F1 (D-196)
        Tab("intake:mailbox", "Bons régie", policy="direction"),
        # F2 : délai d'alerte des urgences
        Tab("notifications:settings", "Notifications", policy="direction"),
        Tab("stock:settings", "Dépôt", policy="direction"),  # F9 (D-293) : notifications de prise
        # F7 (D-334) : rentabilité des chantiers
        Tab("hourly_cost:settings", "Coût horaire", policy="direction"),
        # « Chantiers » (D-718) : une seule rangée d'onglets dès 1280 px ; la page garde son titre,
        # « Étapes habituelles des chantiers ».
        Tab("usual_steps:settings", "Chantiers"),
        # F13 (D-386) ; la recherche d'un article rouvre le même onglet
        Tab(
            "bexio:settings",
            "bexio",
            policy="direction",
            setting="BEXIO_ENABLED",
            also=("bexio:articles",),
        ),
    ),
    # Lot F9 (spec 017) : la liste des articles, les familles et les mouvements du dépôt.
    "depot": (
        Tab("stock:index", "Articles"),
        Tab("stock:families", "Familles"),
        Tab("stock:movements", "Mouvements"),
    ),
    # Lot F15 (spec 021, D-345) : les cinq tableaux du bureau ; « Statistiques » et « Import »
    # pour la Direction seulement.
    "tables": (
        Tab("tables:worksites", "Chantiers"),
        Tab("tables:no_order", "Sans bon reçu"),
        Tab("tables:hours", "Heures par mois"),
        Tab("tables:to_invoice", "À facturer"),
        Tab("tables:maintenance", "Entretiens à venir"),
        Tab("tables:stats", "Statistiques", policy="direction"),
        Tab("tables:import", "Import", policy="direction"),
    ),
    # F11 de la relecture du bureau (D-439) : « Mes groupes » dit quelle liste on lit ; « Tous les
    # groupes » pour la Direction seulement (FR-002a).
    "discussions": (
        Tab("chat:groups", "Mes groupes"),
        Tab("chat:all", "Tous les groupes", policy="direction"),
    ),
    # Lot F11 (D-304) : les sous-traitants dans la rubrique « Chantiers », menu inchangé (D-144).
    "chantiers": (
        Tab("worksites:list", "Chantiers"),
        Tab("subcontractors:list", "Sous-traitants"),
    ),
}
# Nombre ajouté au nom d'un onglet (spec 009, D-175) : nom de la valeur du contexte, fournie
# par le processeur de contexte de l'app (paresseuse, bureau seulement) ; 0 n'est pas montré.
TAB_COUNTS = {
    "intake:inbox": "nav_orders",
    "interventions:list": "nav_to_plan",
    "billing:to_reschedule": "nav_to_reschedule",
    # Le nombre de la tuile « À facturer » de l'accueil (G9, D-443) ; pas une alerte.
    "billing:to_invoice": "nav_to_invoice",
}
# Onglets dont le nombre est une alerte (lot F5, D-220) : pastille rouge à côté du nom.
TAB_ALERTS = frozenset({"billing:to_reschedule"})
# Mot du nombre d'onglets repliés au téléphone (D-406) : « Horaires … 10 pages » se lisait comme si
# cette page en avait dix (D-615) ; « pages » pour les autres rubriques.
COUNTED_AS = {"settings": "réglages"}
SECTION_NAMES = {
    "requests": "Bons régie / Demandes",
    "interventions": "Interventions",
    "geolocation": "Géolocalisation",
    "settings": "Paramètres",
    "chantiers": "Chantiers",
    "depot": "Dépôt",
    "tables": "Tableaux",
    "discussions": "Groupes de discussion",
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
    # T-A21, E-G15 (D-394) : la double authentification de son compte est dans son profil ; la
    # remise à zéro de celle d'un autre compte reste dans « Employés » (préfixe « accounts: »).
    "accounts:two_factor": "profile",
    "accounts:two_factor_replace": "profile",
    "accounts:two_factor_recovery_codes": "profile",
    "field:planning": "planning",
    "field:week": "planning",
    # Lot F4 (spec 010) : « Mes congés » est dans « Profil », les jours fériés dans Paramètres.
    "staff:my_leave": "profile",
    "staff:my_leave_new": "profile",
    "staff:my_leave_cancel": "profile",
    # Lot L6 : « Mes documents » aussi ; ceux d'un employé restent dans « Employés » (PREFIXES).
    "staff:my_documents": "profile",
    "staff:my_document_file": "profile",
    "staff:my_payslips": "profile",
    "staff:my_payslip_file": "profile",
    "staff:holidays": "settings",
    "staff:closure_add": "settings",
    "staff:closure_remove": "settings",
    "staff:retention": "settings",
    # Lot F2 (spec 004) : appareils dans « Profil », délai d'alerte dans Paramètres ; l'envoi
    # d'une urgence part de la fiche d'une intervention, sa fiche réduite de l'accueil.
    "notifications:devices": "profile",
    "notifications:settings": "settings",
    "notifications:dispatch": "interventions",
    # Lot F7 (spec 020) : le coût horaire moyen, onglet de Paramètres (Direction).
    "hourly_cost:settings": "settings",
    # Lot L5 (rang 10, D-485) : les étapes habituelles de « Nouveau chantier ».
    "usual_steps:settings": "settings",
    # Lot F13 (spec 022) : l'onglet « bexio » de Paramètres (Direction), présent avec ses secrets,
    # et sa recherche d'article ; la préparation d'un brouillon s'ouvre depuis « À facturer ».
    "bexio:settings": "settings",
    "bexio:articles": "settings",
    "bexio:intervention_draft": "interventions",
    "bexio:worksite_draft": "interventions",
    "notifications:card": "home",
    # Lot F6 (spec 015) : « Mes heures » et ses gestes sont dans « Profil » ; les pages des
    # heures du bureau sont dans « Employés » (PREFIXES).
    "timesheets:mine": "profile",
    "timesheets:my_overtime_add": "profile",
    "timesheets:my_overtime_remove": "profile",
    "timesheets:my_request_new": "profile",
    "timesheets:my_request_withdraw": "profile",
    # Lot F11 (spec 018) : l'accueil du sous-traitant ; ses pages du bureau sont dans
    # « Chantiers » (PREFIXES).
    "subcontractors:home": "home",
    # Lot F9 (spec 017) : le réglage du dépôt est dans Paramètres.
    "stock:settings": "settings",
}
PREFIXES = (
    ("phrases:", "settings"),
    ("directory:", "requests"),
    # Lot F13 (spec 022) : le contact bexio d'un demandeur, ouvert depuis sa fiche.
    ("bexio:contact_", "requests"),
    ("intake:", "requests"),
    # Lot F14 (spec 014) : la liste, la fiche, la saisie et chaque geste d'un entretien.
    ("maintenance:", "requests"),
    ("interventions:", "interventions"),
    ("planning:", "planning"),
    ("accounts:", "employees"),
    ("staff:", "employees"),
    ("field:", "home"),
    ("chat:", "discussions"),
    # Lot F5 (spec 011) : la liste, la fiche et chaque geste d'un chantier.
    ("worksites:", "chantiers"),
    ("subcontractors:", "chantiers"),
    # Lot F6 (spec 015) : la semaine de tous, la fiche des heures, les demandes.
    ("timesheets:", "employees"),
    # Lot F8 (spec 016) : la rubrique « Documents », sa fiche et ses gestes.
    ("documents:", "documents"),
    # Lot F9 (spec 017) : la liste du bureau, ses fiches et « J'ai pris au dépôt » (le réglage,
    # dans EXACT, reste dans Paramètres).
    ("stock:", "depot"),
    # Lot F12 (spec 019) : la carte du jour, les véhicules et la réception des positions.
    ("fleet:", "geolocation"),
    # Lot F15 (spec 021) : les tableaux, leurs exports, les statistiques et l'import.
    ("tables:", "tables"),
)

# Page ouverte depuis plusieurs rubriques : le menu reste sur celle où « ‹ » ramène (R05-11).
FOLLOWS_BACK = frozenset({"interventions:create"})


def tab_named(section: str, label: str) -> Tab:
    """L'onglet d'une rubrique, par son nom : une liste vide ou la liste de la mise en route y mène
    sans nommer la route d'une autre app (tests/test_boundaries.py)."""
    [tab] = [tab for tab in TABS[section] if tab.label == label]
    return tab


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


@dataclass(frozen=True)
class Quick:
    view: str
    label: str
    icon: str
    policy: str
    # Politique qui cache la tuile (lot F9, revue R4) : une personne du bureau qui va sur le
    # terrain n'a qu'une tuile « Dépôt », celle de la liste du bureau, comme son menu.
    unless: str = ""


# « Accès rapide » de l'accueil du téléphone (D-119, FR-040) : les rubriques du menu, dans son
# ordre, chacune avec la politique d'accès de sa page. Seules celles que le rôle peut ouvrir sont
# produites : un technicien n'y voit ni bons régie, ni employés, ni géolocalisation, ni tableaux
# (FR-042) ; les tests ouvrent chaque lien avec le rôle qui le voit. Les traits d'union
# conditionnels (\u00ad) coupent les mots longs dans les tuiles étroites, comme la maquette (s1-17).
QUICK = (
    Quick("intake:inbox", "Bons\u00a0régie\u00a0/ Demandes", "i-clipboard", "office"),
    Quick("billing:tracking", "Inter\u00adventions", "i-wrench", "office"),
    Quick("worksites:list", "Chantiers", "i-helmet", "authenticated"),
    Quick("planning:month", "Planning", "i-calendar", "office"),
    Quick("field:planning", "Mon planning", "i-calendar", "field"),
    Quick("staff:list", "Employés", "i-users", "office"),
    # Lot F8 (FR-001, D-284) : le technicien la lit, ses documents seulement.
    Quick("documents:list", "Docu\u00adments", "i-folder", "authenticated", unless="subcontractor"),
    # Lot F9 (spec 017) : la liste du bureau ; « J'ai pris au dépôt » pour le terrain seul.
    Quick("stock:index", "Dépôt", "i-box", "office"),
    Quick("stock:take", "Dépôt", "i-box", "field", unless="office"),
    # Lot F12 (spec 019) : règle explicite sur la tuile, le bureau ; jamais un technicien. « Carte »
    # sur la tuile (décision 10, R-138 : « Géo-localisation » s'y coupait en deux) ; le menu garde
    # « Géolocalisation », comme la maquette.
    Quick("fleet:map", "Carte", "i-pin", "office"),
    Quick("chat:groups", "Groupes", "i-chat", "authenticated"),
    # Lot F15 (spec 021) : le premier tableau ; jamais un technicien.
    Quick("tables:index", "Tableaux", "i-chart", "office"),
    Quick("site_settings", "Para\u00admètres", "i-gear", "direction"),
)


def quick_links(user) -> list[Quick]:
    """Rubriques de l'« Accès rapide » que ce compte peut ouvrir, dans l'ordre du menu."""
    return [
        link
        for link in QUICK
        if user.allows(link.policy) and not (link.unless and user.allows(link.unless))
    ]
