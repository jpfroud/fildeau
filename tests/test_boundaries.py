"""Frontières entre apps : les dépendances vont dans un seul sens (plan.md, Structure Decision).

core ← accounts ← directory ← interventions ← staff ← exports : une app n'importe jamais une
app qui dépend d'elle ; intake (bons reçus) s'appuie sur interventions, à côté de staff et
d'exports, sans lien avec eux ; worksites (chantiers, lot F5) s'appuie sur le répertoire et le
planning, qui le lit par son registre (apps/interventions/sites.py) sans l'importer ; chat
(groupes de discussion, spec 012) s'appuie aussi sur interventions (chaîne des photos), sans
lien avec staff, exports, intake ni worksites ; notifications (spec 004) est la dernière
couche : elle lit le planning, les congés, les chantiers, les groupes et les bons reçus, et
aucune app ne l'importe ; documents (rubrique « Documents », lot F8) s'appuie sur interventions
et worksites, qu'elle lit et dont elle nomme les routes, et s'inscrit dans leurs registres :
aucune app ne l'importe ; des groupes, elle ne lit que le point d'appel et
``member_group_names`` (CHAT_DOORS) ; des bons reçus, que leur point d'appel (INTAKE_DOORS,
D-239). Exceptions, par le nom des routes seulement : les boutons d'export de la vue de
suivi et de la fiche d'une intervention nomment les trois routes d'``exports`` (L5) ; le menu,
les rubriques, les pages d'un compte, le profil, l'avis du planning et sa page « Absences »
mènent aux pages des employés (lot F4, STAFF_LINKS) ; la cloche du menu, le profil et les
rubriques mènent aux
notifications (NOTIFICATION_LINKS) ; le menu et les rubriques mènent à la liste des chantiers
(WORKSITE_LINKS) ; le menu, les rubriques et la tuile de l'accueil du téléphone mènent aux
groupes (CHAT_LINKS) ; le menu et les rubriques mènent à la rubrique « Documents »
(DOCUMENT_LINKS). Heures (lot F6, spec 015) : timesheets s'appuie sur interventions, staff
et worksites, qui le lisent par leurs registres sans l'importer (D-265) ; des exports, il ne lit
que les fonctions pures du tableur (EXPORT_DOORS, revue technique R2) ; les notifications le
lisent par son point d'appel (TIMESHEET_DOORS) ; les tuiles « Heures » des employés, le profil
et les rubriques nomment ses routes (TIMESHEET_LINKS). Entretiens périodiques (spec 014) :
``maintenance`` s'appuie sur interventions et directory, sous notifications, sans lien avec
staff, exports, intake, chat, worksites, timesheets ni documents ; aucune app du dessous ne
l'importe, les notifications ne lisent que son point d'appel (MAINTENANCE_DOORS) et seul
l'onglet de la rubrique « Demandes » nomme ses routes (MAINTENANCE_LINKS). Sous-traitants
(lot F11, spec 018) : ``subcontractors`` est la couche du haut ; elle lit toutes les apps sauf
les tableaux, aucune ne l'importe et seuls les liens de SUBCONTRACTOR_LINKS nomment ses routes.
Dépôt et stocks (lot F9, spec 017) : ``stock`` s'appuie sur interventions et worksites, sous
notifications, sans lien avec staff, exports, intake, chat, maintenance, timesheets ni
documents ; aucune app ne l'importe, et seuls le menu et les rubriques nomment ses routes
(STOCK_LINKS). Suivi financier (lot F7, spec 020) : seul l'onglet « Coût horaire » de
Paramètres nomme la page du coût horaire, qui vit dans worksites (COST_LINKS). Tableaux (lot
F15, spec 021, D-345) : ``tables`` lit les chantiers, le planning, les heures, les entretiens,
le répertoire et le dépôt, et crée par leurs fonctions ; des exports, elle ne lit que le
tableur (EXPORT_DOORS) ; aucune app ne l'importe, et seuls le menu et les rubriques nomment
ses routes (TABLE_LINKS). Rien d'autre.
"""

import ast
import re
from pathlib import Path

import pytest

APPS = Path(__file__).resolve().parent.parent / "apps"

FORBIDDEN = {
    "core": (
        "apps.accounts",
        "apps.directory",
        "apps.interventions",
        "apps.staff",
        "apps.exports",
        "apps.intake",
        "apps.chat",
        "apps.maintenance",
        "apps.notifications",
        "apps.worksites",
        "apps.timesheets",
        "apps.documents",
        "apps.fleet",
        "apps.stock",
        "apps.tables",
        "apps.subcontractors",
    ),
    "accounts": (
        "apps.directory",
        "apps.interventions",
        "apps.staff",
        "apps.exports",
        "apps.intake",
        "apps.chat",
        "apps.maintenance",
        "apps.notifications",
        "apps.worksites",
        "apps.timesheets",
        "apps.documents",
        "apps.fleet",
        "apps.stock",
        "apps.tables",
        "apps.subcontractors",
    ),
    "directory": (
        "apps.interventions",
        "apps.staff",
        "apps.exports",
        "apps.intake",
        "apps.chat",
        "apps.maintenance",
        "apps.notifications",
        "apps.worksites",
        "apps.timesheets",
        "apps.documents",
        "apps.fleet",
        "apps.stock",
        "apps.tables",
        "apps.subcontractors",
    ),
    # Le planning annonce ses changements et reçoit l'état des urgences et les encadrés de ses
    # pages par apps/interventions/extensions.py, sans importer les notifications (spec 004).
    # Il lit les chantiers par apps/interventions/sites.py, où l'app des chantiers s'inscrit (F5).
    # Il reçoit la garde des semaines validées et le compteur « Heures du jour » par
    # apps/interventions/timekeeping.py, et les jours de travail par schedules.py (lot F6).
    "interventions": (
        "apps.staff",
        "apps.exports",
        "apps.intake",
        "apps.chat",
        "apps.maintenance",
        "apps.notifications",
        "apps.worksites",
        "apps.timesheets",
        "apps.documents",
        "apps.fleet",
        "apps.stock",
        "apps.tables",
        "apps.subcontractors",
    ),
    # Employés, congés et jours fériés (lot F4) : lit le planning ; le planning reçoit ses jours
    # fermés par apps/interventions/closures.py et son garde-fou par absences.py, sans l'importer.
    # Ses décisions de congé partent par apps/staff/notify.py (D-188), sans nommer qui écoute.
    # La carte « Heures – <mois> » de la fiche lui vient par apps/staff/hours.py (lot F6).
    "staff": (
        "apps.exports",
        "apps.intake",
        "apps.chat",
        "apps.maintenance",
        "apps.notifications",
        "apps.worksites",
        "apps.timesheets",
        "apps.documents",
        "apps.fleet",
        "apps.stock",
        "apps.tables",
        "apps.subcontractors",
    ),
    # Dernière couche (L5) : elle lit les autres apps et aucune ne l'importe, sauf les heures
    # (lot F6), qui ne lisent que ses fonctions pures du tableur (EXPORT_DOORS) ; seuls deux
    # gabarits d'interventions nomment ses routes (EXPORT_BUTTONS, test ci-dessous).
    "exports": (
        "apps.intake",
        "apps.chat",
        "apps.maintenance",
        "apps.notifications",
        "apps.worksites",
        "apps.timesheets",
        "apps.documents",
        "apps.fleet",
        "apps.stock",
        "apps.tables",
        "apps.subcontractors",
    ),
    # Bons reçus (spec 009) : dernière couche aussi, à côté des exports ; seuls le menu
    # (base.html) et les rubriques (apps/core/sections.py) nomment ses routes.
    "intake": (
        "apps.exports",
        "apps.staff",
        "apps.chat",
        "apps.maintenance",
        "apps.notifications",
        "apps.worksites",
        "apps.timesheets",
        "apps.documents",
        "apps.fleet",
        "apps.stock",
        "apps.tables",
        "apps.subcontractors",
    ),
    # Chantiers (lot F5, spec 011) : lisent le répertoire et le planning ; s'inscrivent auprès
    # du planning (sites.py) ; leurs retards partent par les notifications, qui les lisent.
    # Le total des heures d'un chantier leur vient par apps/worksites/hours.py (lot F6).
    "worksites": (
        "apps.staff",
        "apps.exports",
        "apps.intake",
        "apps.chat",
        "apps.maintenance",
        "apps.notifications",
        "apps.timesheets",
        "apps.documents",
        "apps.fleet",
        "apps.stock",
        "apps.tables",
        "apps.subcontractors",
    ),
    # Groupes de discussion (spec 012) : lit le socle, les comptes et la chaîne des photos ;
    # ses événements partent par apps/chat/notify.py (D-231), sans nommer qui écoute.
    "chat": (
        "apps.staff",
        "apps.exports",
        "apps.intake",
        "apps.maintenance",
        "apps.notifications",
        "apps.worksites",
        "apps.timesheets",
        "apps.documents",
        "apps.fleet",
        "apps.stock",
        "apps.tables",
        "apps.subcontractors",
    ),
    # Documents (lot F8, spec 016) : lit le socle, les comptes, le répertoire, le planning et
    # les chantiers ; se montre par leurs registres (recherche, fiches, tableau de bord) ;
    # aucune app ne l'importe.
    "documents": (
        "apps.staff",
        "apps.exports",
        "apps.intake",
        "apps.chat",
        "apps.notifications",
        "apps.maintenance",
        "apps.timesheets",
        "apps.fleet",
        "apps.stock",
        "apps.tables",
        "apps.subcontractors",
    ),
    # Heures (lot F6, spec 015) : au-dessus du planning, des employés et des chantiers ; ses
    # demandes de correction partent par apps/timesheets/notify.py, sans nommer qui écoute.
    # Des exports, il ne lit que le tableur (EXPORT_DOORS, test ci-dessous).
    "timesheets": (
        "apps.intake",
        "apps.chat",
        "apps.maintenance",
        "apps.notifications",
        "apps.documents",
        "apps.fleet",
        "apps.stock",
        "apps.tables",
        "apps.subcontractors",
    ),
    # Entretiens périodiques (spec 014) : lit le répertoire et le planning (demande créée par
    # le service de la V1) ; ses événements partent par apps/maintenance/notify.py, sans nommer
    # qui écoute ; il s'inscrit dans les registres du planning et de la fiche d'un lieu.
    "maintenance": (
        "apps.staff",
        "apps.exports",
        "apps.intake",
        "apps.chat",
        "apps.notifications",
        "apps.worksites",
        "apps.timesheets",
        "apps.documents",
        "apps.fleet",
        "apps.stock",
        "apps.tables",
    ),
    # Géolocalisation (lot F12, spec 019, D-319) : lit le socle, les comptes, le répertoire, le
    # planning et les chantiers ; aucune app du dessous ne l'importe ; les notifications ne
    # lisent que sa porte des échéances (FLEET_DOORS).
    "fleet": (
        "apps.staff",
        "apps.exports",
        "apps.intake",
        "apps.chat",
        "apps.maintenance",
        "apps.notifications",
        "apps.timesheets",
        "apps.documents",
        "apps.stock",
        "apps.tables",
        "apps.subcontractors",
    ),
    # Dépôt et stocks (lot F9, spec 017) : lit le socle, les comptes, le planning (ligne de
    # matériel par le service de la V1) et les chantiers ; ses événements partent par
    # apps/stock/notify.py ; il s'inscrit dans les registres de la fiche du terrain, de la fiche
    # d'un chantier et de la recherche globale ; aucune app ne l'importe.
    "stock": (
        "apps.staff",
        "apps.exports",
        "apps.intake",
        "apps.chat",
        "apps.maintenance",
        "apps.timesheets",
        "apps.documents",
        "apps.notifications",
        "apps.fleet",
        "apps.tables",
        "apps.subcontractors",
    ),
    # Tableaux (lot F15, spec 021, D-345) : lit le socle, les comptes, le répertoire, le
    # planning, les chantiers, les heures, les entretiens et le dépôt, et crée par leurs
    # fonctions (import) ; des exports, le tableur seulement (test ci-dessous) ; aucune app ne
    # l'importe.
    "tables": (
        "apps.staff",
        "apps.intake",
        "apps.chat",
        "apps.notifications",
        "apps.documents",
        "apps.fleet",
        "apps.subcontractors",
    ),
    # Notifications et urgences (spec 004) : dernière couche ; elle s'inscrit auprès du
    # planning, des congés, des groupes et des bons reçus ; seuls les liens de
    # NOTIFICATION_LINKS nomment ses routes.
    "notifications": ("apps.exports", "apps.documents", "apps.tables", "apps.subcontractors"),
    # Sous-traitants (lot F11, spec 018) : la couche du haut ; elle lit toutes les apps sauf les
    # tableaux (lot F15, qu'aucune app n'importe) et aucune ne l'importe ; seuls les liens de
    # SUBCONTRACTOR_LINKS nomment ses routes.
    "subcontractors": ("apps.tables",),
    # bexio (lot F13, spec 022, D-385) : au-dessus de tout ; il lit le répertoire, le planning et
    # « À facturer », les chantiers et leurs acomptes ; aucune app ne l'importe (test plus bas) et
    # seuls les liens de BEXIO_LINKS nomment ses routes.
    "bexio": (
        "apps.staff",
        "apps.exports",
        "apps.intake",
        "apps.chat",
        "apps.maintenance",
        "apps.notifications",
        "apps.documents",
        "apps.fleet",
        "apps.stock",
        "apps.tables",
        "apps.subcontractors",
    ),
}

# Les deux portes des groupes pour les notifications (D-231, revue R7) : l'inscription des
# auditeurs et le nom des groupes dont la personne est membre. Rien d'autre de ``chat``.
CHAT_DOORS = ("apps.chat.notify", "apps.chat.access")
# La porte des bons reçus pour les notifications (D-239) : l'inscription des auditeurs. Ni les
# modèles, ni les services, ni les vues des bons.
INTAKE_DOORS = ("apps.intake.notify",)
# La porte des heures pour les notifications (lot F6) : l'inscription des auditeurs des
# demandes de correction. Ni les modèles, ni les services, ni les vues des heures.
TIMESHEET_DOORS = ("apps.timesheets.notify",)
# La seule porte des exports pour les heures (lot F6, revue technique R2) : les fonctions pures
# du tableur et du CSV. Ni les vues, ni le rapport, ni le PDF des exports.
EXPORT_DOORS = ("apps.exports.spreadsheet",)
# La porte des entretiens pour les notifications (spec 014, research.md R8) : l'inscription des
# auditeurs. Ni les modèles, ni le passage, ni les vues des entretiens.
MAINTENANCE_DOORS = ("apps.maintenance.notify",)
# La porte du dépôt pour les notifications (spec 017, research.md R6) : l'inscription des
# auditeurs. Ni les modèles, ni les services, ni les vues du dépôt.
STOCK_DOORS = ("apps.stock.notify",)

# La porte de la géolocalisation pour les notifications (lot F12, revue D4) : les échéances
# réservées par ``fleet`` ; ni ses modèles, ni ses vues, ni ses services.
FLEET_DOORS = ("apps.fleet.deadlines",)
# Les portes des chantiers pour les notifications : l'inscription des auditeurs des messages
# d'équipe (spec 024, D-499), et depuis le lot F5 les chantiers visibles et les retards à
# signaler. Ni les modèles, ni les services, ni les vues des chantiers.
WORKSITE_DOORS = ("apps.worksites.notify", "apps.worksites.access", "apps.worksites.late")

# Les boutons d'export (L5, D-053, D-055) : seuls endroits où une autre app nomme les routes
# d'exports. Un renommage casserait ces deux pages : ce test et ceux des boutons le montrent.
EXPORT_BUTTONS = {
    "interventions/templates/interventions/billing/tracking.html": [
        "exports:list_csv",
        "exports:list_xlsx",
    ],
    "interventions/templates/interventions/detail.html": ["exports:report_pdf"],
    # « Envoyer le rapport » (rang 9, D-469) : le PDF et la note de son envoi, deux routes
    # d'exports ; le bouton est en haut de la fiche et dans sa carte « Rapport » au téléphone.
    "interventions/templates/interventions/_send_report_button.html": [
        "exports:report_pdf",
        "exports:report_sent",
    ],
    # bexio (spec 022, FR-024) : le lien « Rapport PDF » d'une ligne préparée et de la page de
    # préparation, pour l'envoi depuis bexio (D-380).
    "bexio/templates/bexio/_intervention_note.html": ["exports:report_pdf"],
    "bexio/templates/bexio/draft.html": ["exports:report_pdf"],
}

# Liens des couches inférieures vers les pages des employés (lot F4) : seuls endroits où elles
# nomment les routes de ``staff``. Un renommage casserait ces pages : ce test le montre.
LOWER_APPS = ("core", "accounts", "directory", "interventions")
STAFF_LINKS = {
    "accounts/templates/accounts/account_detail.html": ["staff:detail"],
    "accounts/templates/accounts/profile.html": [
        "staff:my_documents",
        "staff:my_leave",
        "staff:my_payslips",
    ],
    "accounts/views_manage.py": ["staff:list", "staff:new"],
    "core/sections.py": [
        "staff:closure_add",
        "staff:closure_remove",
        "staff:holidays",
        "staff:list",  # « Employés » de l'« Accès rapide » du téléphone (D-119), comme le menu
        "staff:my_document_file",
        "staff:my_documents",
        "staff:my_leave",
        "staff:my_leave_cancel",
        "staff:my_leave_new",
        "staff:my_payslip_file",
        "staff:my_payslips",
        "staff:retention",
    ],
    "core/templates/base.html": ["staff:list"],
    "interventions/templates/interventions/planning/_holidays_notice.html": ["staff:holidays"],
    # Absences (E-G7, D-429) : le nom ouvre la fiche, « Voir le congé » mène au congé accepté ;
    # venu de la fiche, on y revient.
    "interventions/templates/interventions/planning/_absence_lines.html": [
        "staff:detail",
        "staff:employee_leave",
    ],
    # E-B1 (D-394) : « Des vacances ? Saisissez-les dans « Congés / Vacances » » ; personne sur le
    # terrain : « Employés » (R28-19).
    "interventions/templates/interventions/planning/absences.html": [
        "staff:employee_absences",
        "staff:leave",
        "staff:list",
    ],
    # Planning sans personne (cahier de recette, partie 5.3 ; D-535) : le lien vers « Employés ».
    "interventions/templates/interventions/planning/_week.html": ["staff:list"],
    "interventions/templates/interventions/planning/day.html": ["staff:list"],
    "interventions/views_planning.py": ["staff:employee_absences"],
}

# Liens des autres apps vers les notifications (spec 004) : la cloche du menu, le lien du
# profil, l'onglet des Paramètres et la rubrique de chaque page. Les pages du planning reçoivent
# leurs encadrés d'urgence par apps/interventions/extensions.py, sans nommer ces routes.
NOTIFICATION_LINKS = {
    "accounts/templates/accounts/profile.html": ["notifications:devices"],
    "core/sections.py": [
        "notifications:card",
        "notifications:devices",
        "notifications:dispatch",
        "notifications:settings",
    ],
    "core/templates/base.html": ["notifications:bell", "notifications:list"],
}

# Liens des autres apps vers les chantiers (lot F5) : le menu, l'onglet du téléphone et la tuile
# de l'« Accès rapide ». Le planning, l'accueil et le tableau de bord reçoivent les adresses des
# chantiers de leur fournisseur (apps/interventions/sites.py), sans nommer ces routes ; les
# notifications, dernière couche, mènent à la fiche d'un chantier.
WORKSITE_LINKS = {
    "core/sections.py": ["worksites:list"],
    "core/templates/base.html": ["worksites:list"],
    # bexio (spec 022) : « À vérifier dans bexio » mène à la fiche d'un chantier sorti de la liste.
    "bexio/templates/bexio/_invoice_header.html": ["worksites:detail"],
    # « Utiliser ce devis » rouvre « Nouveau chantier » avec ses valeurs de départ (R10).
    "bexio/quotes.py": ["worksites:create"],
    # « Voir les jours » d'une personne mène à chacun de ses chantiers (D-683).
    "timesheets/sites.py": ["worksites:detail"],
}

# Liens des autres apps vers les heures (lot F6) : les tuiles « Heures » de la liste et de la
# fiche des employés, « Mes heures » du profil et les rubriques. Le compteur de l'accueil du
# téléphone reçoit l'adresse de « Mes heures » de son fournisseur, sans nommer la route ; les
# notifications, dernière couche, mènent aux demandes et à « Mes heures ».
TIMESHEET_LINKS = {
    "accounts/templates/accounts/profile.html": ["timesheets:mine"],
    "core/sections.py": [
        "timesheets:mine",
        "timesheets:my_overtime_add",
        "timesheets:my_overtime_remove",
        "timesheets:my_request_new",
        "timesheets:my_request_withdraw",
    ],
    # Tuiles « Heures » de s1-16 et s1-14 (FR-036) ; la fiche des heures d'une personne vient
    # de la carte du mois, que l'app des heures rend (apps.staff.hours).
    "staff/templates/staff/employee_detail.html": ["timesheets:week"],
    "staff/templates/staff/employee_list.html": ["timesheets:week"],
}

# Liens des autres apps vers la rubrique « Documents » (spec 016, FR-001) : le menu et les
# rubriques (tuile de l'« Accès rapide », rubrique ouverte). Les fiches, la recherche et le
# tableau de bord reçoivent leurs adresses de la rubrique, par les registres du dessous.
DOCUMENT_LINKS = {
    "core/sections.py": ["documents:list"],
    "core/templates/base.html": ["documents:list"],
}

# Liens des couches inférieures vers les groupes (spec 012) : le menu, la rubrique et la tuile
# « Groupes de discussion » de l'accueil du téléphone, avec sa pastille (D-119, FR-025).
CHAT_LINKS = {
    # F11 de la relecture du bureau (D-439) : onglets « Mes groupes » et « Tous les groupes ».
    "core/sections.py": ["chat:all", "chat:groups"],
    "core/templates/base.html": ["chat:groups"],
    "interventions/templates/interventions/_home_quick.html": ["chat:groups"],
}

# Liens des autres apps vers le coût horaire (lot F7, spec 020) : l'onglet « Coût horaire » de
# la rubrique « Paramètres ». La carte « Suivi financier » de la Direction y mène depuis
# l'app des chantiers elle-même (revue technique, constat 1.6).
COST_LINKS = {"core/sections.py": ["hourly_cost:settings"]}
# Lot L5 (rang 10, D-485) : seul l'onglet de Paramètres nomme les étapes habituelles.
USUAL_STEPS_LINKS = {"core/sections.py": ["usual_steps:settings"]}

# Liens des autres apps vers les entretiens (spec 014) : l'onglet « Entretiens » de la rubrique
# « Demandes ». L'encadré de la fiche et le bloc de la fiche d'un lieu viennent de l'app elle-même.
MAINTENANCE_LINKS = {"core/sections.py": ["maintenance:list"]}
# Lot F9 (spec 017) : le menu, les rubriques et l'accès rapide du téléphone (US6). Et l'import des
# articles, qui crée par les fonctions du dépôt : « Voir les articles créés » (R56-6, D-733).
STOCK_LINKS = {
    "core/sections.py": [
        "stock:families",
        "stock:index",
        "stock:movements",
        "stock:settings",
        "stock:take",
    ],
    "core/templates/base.html": ["stock:index", "stock:take"],
    "tables/imports/articles.py": ["stock:index"],
}

# Liens des autres apps vers la géolocalisation (lot F12, D-319) : le menu, la rubrique ouverte,
# et les deux tuiles de l'« Accès rapide ». La cloche nomme la fiche d'un véhicule
# depuis les notifications, dernière couche (test ci-dessous).
FLEET_LINKS = {
    "core/sections.py": ["fleet:map", "fleet:vehicles"],
    "core/templates/base.html": ["fleet:map", "fleet:vehicles"],
}

# Liens des autres apps vers les tableaux (lot F15, D-345) : le menu, la rubrique ouverte, ses
# onglets et la tuile de l'« Accès rapide ». Aucune autre page ne nomme ses routes.
TABLE_LINKS = {
    "core/sections.py": [
        "tables:hours",
        "tables:import",
        "tables:index",
        "tables:maintenance",
        "tables:no_order",
        "tables:stats",
        "tables:to_invoice",
        "tables:worksites",
    ],
    "core/templates/base.html": ["tables:index"],
}


# La couche du haut (lot F11) : elle lit toutes les apps et nomme leurs routes (liste fermée du
# sous-traitant) ; les tests des liens ne portent que sur les apps du dessous.
TOP = {"subcontractors"}
# Lot F13 : seules les rubriques du menu nomment des routes de bexio hors de l'app : l'onglet
# « bexio » de Paramètres et, pour marquer la rubrique ouverte (comparées, jamais construites :
# elles n'existent pas sans activation), ses recherches, ses contacts et ses brouillons.
BEXIO_LINKS = {
    "core/sections.py": [
        "bexio:articles",
        "bexio:contact_",
        "bexio:intervention_draft",
        "bexio:settings",
        "bexio:worksite_draft",
    ]
}

# Liens des autres apps vers les pages des sous-traitants (lot F11) : l'onglet « Sous-traitants »
# de la rubrique « Chantiers » et la rubrique de son accueil (D-304) ; la route ``home`` mène à
# son accueil par l'intergiciel de la liste fermée (apps/subcontractors). Le bloc de la fiche
# d'une entreprise vient de l'app du dessus (apps/directory/history.py). « Prolonger l'accès », sur
# une étape qui finit après lui (R40-4, D-684), mène à la page qui en change la date.
SUBCONTRACTOR_LINKS = {
    "core/sections.py": ["subcontractors:home", "subcontractors:list"],
    "worksites/crew.py": ["subcontractors:edit"],
}


def _imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module


@pytest.mark.parametrize("app", sorted(FORBIDDEN))
def test_apps_do_not_import_the_apps_that_depend_on_them(app):
    root = APPS / app
    assert root.is_dir(), app
    offenders = [
        f"{path.relative_to(APPS.parent)} → {name}"
        for path in root.rglob("*.py")
        for name in _imports(path)
        if name.startswith(FORBIDDEN[app])
    ]
    assert offenders == []


def test_directory_does_not_even_name_intervention_routes():
    """Ni les vues ni les gabarits du répertoire n'appellent les routes des demandes.

    L'historique d'un lieu est fourni par l'app interventions (apps/directory/history.py).
    """
    for path in (APPS / "directory").rglob("*"):
        if path.suffix in {".py", ".html"}:
            assert "interventions:" not in path.read_text(encoding="utf-8"), path.name


def test_only_the_export_buttons_name_the_export_routes():
    """Aucune app n'importe ``exports`` ; seuls les boutons d'export et d'envoi du rapport nomment
    ses routes."""
    assert _named(sorted(set(FORBIDDEN) - TOP - {"exports"}), r"exports:\w+") == EXPORT_BUTTONS


def _named(apps, pattern) -> dict:
    """Routes nommées (motif ``pattern``) par fichier .py ou .html des apps données."""
    named = {}
    for app in apps:
        for path in sorted((APPS / app).rglob("*")):
            if path.suffix in {".py", ".html"}:
                found = sorted(set(re.findall(pattern, path.read_text(encoding="utf-8"))))
                if found:
                    named[path.relative_to(APPS).as_posix()] = found
    return named


def test_lower_apps_name_only_these_staff_routes():
    """Le planning, les comptes et le socle ne connaissent les employés que par ces liens."""
    assert _named(LOWER_APPS, r"staff:\w+") == STAFF_LINKS


def test_other_apps_name_only_these_notification_routes():
    """Aucune app n'importe ``notifications`` ; seuls ces liens nomment ses routes."""
    others = sorted(set(FORBIDDEN) - TOP - {"notifications"})
    assert _named(others, r"notifications:\w+") == NOTIFICATION_LINKS


def test_other_apps_name_only_these_worksite_routes():
    """Seuls le menu et les rubriques nomment les routes des chantiers (hors notifications,
    documents, dépôt et tableaux, au-dessus des chantiers)."""
    others = sorted(
        set(FORBIDDEN) - TOP - {"worksites", "notifications", "documents", "stock", "tables"}
    )
    assert _named(others, r"worksites:\w+") == WORKSITE_LINKS


def test_other_apps_name_only_these_document_routes():
    """Aucune app n'importe ``documents`` ; seuls le menu et les rubriques nomment ses routes."""
    others = sorted(set(FORBIDDEN) - TOP - {"documents"})
    assert _named(others, r"documents:\w+") == DOCUMENT_LINKS


def test_lower_apps_name_only_these_chat_routes():
    """Aucune app du dessous n'importe ``chat`` ; seuls ces liens nomment ses routes."""
    lower = sorted(set(FORBIDDEN) - TOP - {"chat", "notifications"})
    assert _named(lower, r"chat:\w+") == CHAT_LINKS


def test_other_apps_name_only_these_cost_routes():
    """Seul l'onglet de Paramètres nomme la page du coût horaire, en dehors des chantiers."""
    others = sorted(set(FORBIDDEN) - {"worksites"})
    assert _named(others, r"hourly_cost:\w+") == COST_LINKS


def test_other_apps_name_only_these_usual_steps_routes():
    """Seul l'onglet de Paramètres nomme la page des étapes habituelles (lot L5, rang 10)."""
    others = sorted(set(FORBIDDEN) - {"worksites"})
    assert _named(others, r"usual_steps:\w+") == USUAL_STEPS_LINKS


def test_other_apps_name_only_these_maintenance_routes():
    """Aucune app du dessous n'importe ``maintenance`` ; seul l'onglet nomme ses routes."""
    others = sorted(set(FORBIDDEN) - TOP - {"maintenance", "notifications", "tables"})
    assert _named(others, r"maintenance:\w+") == MAINTENANCE_LINKS


def test_other_apps_name_only_these_subcontractor_routes():
    """Aucune app n'importe ``subcontractors`` ; seuls ces liens nomment ses routes."""
    others = sorted(set(FORBIDDEN) - TOP)
    assert _named(others, r"subcontractors:\w+") == SUBCONTRACTOR_LINKS


def test_other_apps_name_only_these_fleet_routes():
    """Aucune app du dessous n'importe ``fleet`` ; seuls le menu et les rubriques nomment ses
    routes (lot F12)."""
    others = sorted(set(FORBIDDEN) - {"fleet", "notifications"})
    assert _named(others, r"fleet:\w+") == FLEET_LINKS


def test_other_apps_name_only_these_stock_routes():
    """Aucune app du dessous n'importe ``stock`` ; seuls le menu, les rubriques et l'import de ses
    articles nomment ses routes (contracts/routes.md, « Rubriques, menu et tuile »)."""
    others = sorted(set(FORBIDDEN) - TOP - {"stock", "notifications"})
    assert _named(others, r"stock:\w+") == STOCK_LINKS


def _modules(path: Path, package: str):
    """Modules de ``package`` importés par ce fichier, ``from apps.chat import notify`` compris."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names if alias.name.startswith(package))
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if node.module == package:
                yield from (f"{package}.{alias.name}" for alias in node.names)
            elif node.module.startswith(f"{package}."):
                yield node.module


def _read_by_notifications(package: str) -> set:
    return {
        (path.relative_to(APPS).as_posix(), name)
        for path in (APPS / "notifications").rglob("*.py")
        for name in _modules(path, package)
    }


def test_notifications_read_the_groups_only_through_their_two_doors():
    """Les notifications ne lisent des groupes que le point d'appel et ``member_group_names``
    (revue R7) : ni les modèles, ni les services, ni les vues des groupes."""
    found = _read_by_notifications("apps.chat")
    assert {name for _, name in found} <= set(CHAT_DOORS), found
    # Le test ne passe pas à vide : les auditeurs des groupes sont bien inscrits par cette porte.
    assert ("notifications/chat.py", "apps.chat.notify") in found


def test_notifications_read_the_received_orders_only_through_their_door():
    """Les notifications ne lisent des bons reçus que leur point d'appel (D-239)."""
    found = _read_by_notifications("apps.intake")
    assert {name for _, name in found} <= set(INTAKE_DOORS), found
    # Le test ne passe pas à vide : l'auditeur des bons est bien inscrit par cette porte.
    assert ("notifications/apps.py", "apps.intake.notify") in found


def test_notifications_read_the_maintenance_only_through_its_door():
    """Les notifications ne lisent des entretiens que leur point d'appel (research.md R8)."""
    found = _read_by_notifications("apps.maintenance")
    assert {name for _, name in found} <= set(MAINTENANCE_DOORS), found
    # Le test ne passe pas à vide : les auditeurs des entretiens sont bien inscrits par cette porte.
    assert ("notifications/maintenance.py", "apps.maintenance.notify") in found


def test_notifications_read_the_fleet_only_through_its_door():
    """Les notifications ne lisent de la géolocalisation que les échéances réservées (lot F12,
    revue D4) : ni les modèles, ni les services, ni les vues de ``fleet``."""
    found = _read_by_notifications("apps.fleet")
    assert {name for _, name in found} <= set(FLEET_DOORS), found
    # Le test ne passe pas à vide : les alertes des échéances passent bien par cette porte.
    assert ("notifications/fleet.py", "apps.fleet.deadlines") in found


def test_notifications_read_the_stock_only_through_its_door():
    """Les notifications ne lisent du dépôt que leur point d'appel (spec 017, research.md R6)."""
    found = _read_by_notifications("apps.stock")
    assert {name for _, name in found} <= set(STOCK_DOORS), found
    # Le test ne passe pas à vide : les auditeurs du dépôt sont bien inscrits par cette porte.
    assert ("notifications/stock.py", "apps.stock.notify") in found


def test_only_the_urgent_dispatches_plan_without_the_office_checks():
    """``plan_urgent`` saute le contrôle du bureau et de la version (revue technique, R2) :
    seuls son module et les envois d'urgence le nomment."""
    callers = sorted(
        path.relative_to(APPS).as_posix()
        for path in APPS.rglob("*.py")
        if "plan_urgent(" in path.read_text(encoding="utf-8")
    )
    assert callers == ["interventions/services.py", "notifications/urgent.py"]


def test_other_apps_name_only_these_timesheet_routes():
    """Seuls ces liens nomment les routes des heures (hors notifications, dernière couche)."""
    others = sorted(set(FORBIDDEN) - TOP - {"timesheets", "notifications", "tables"})
    assert _named(others, r"timesheets:\w+") == TIMESHEET_LINKS


def test_notifications_read_the_hours_only_through_their_door():
    """Les notifications ne lisent des heures que leur point d'appel (lot F6)."""
    found = _read_by_notifications("apps.timesheets")
    assert {name for _, name in found} <= set(TIMESHEET_DOORS), found
    # Le test ne passe pas à vide : l'auditeur des demandes est bien inscrit par cette porte.
    assert ("notifications/hours.py", "apps.timesheets.notify") in found


def test_timesheets_read_the_exports_only_through_the_spreadsheet():
    """Les heures ne lisent des exports que les fonctions pures du tableur (revue technique,
    R2) : ni ses vues, ni le rapport, ni le PDF ; aucune autre app n'importe les exports, hors les
    tableaux (test ci-dessous)."""
    found = {
        (path.relative_to(APPS).as_posix(), name)
        for path in (APPS / "timesheets").rglob("*.py")
        for name in _modules(path, "apps.exports")
    }
    assert {name for _, name in found} <= set(EXPORT_DOORS), found
    others = sorted(set(FORBIDDEN) - TOP - {"exports", "timesheets", "tables"})
    assert all("apps.exports" in FORBIDDEN[app] for app in others)


def test_tables_read_the_exports_only_through_the_spreadsheet():
    """Les tableaux ne lisent des exports que les fonctions pures du tableur (lot F15, R8,
    D-348), comme les heures : ni ses vues, ni le rapport, ni le PDF."""
    found = {
        (path.relative_to(APPS).as_posix(), name)
        for path in (APPS / "tables").rglob("*.py")
        for name in _modules(path, "apps.exports")
    }
    assert {name for _, name in found} <= set(EXPORT_DOORS), found


def test_other_apps_name_only_these_table_routes():
    """Aucune app n'importe ``tables`` ; seuls le menu et les rubriques nomment ses routes
    (lot F15, contracts/routes.md, « Adresses existantes touchées »)."""
    others = sorted(set(FORBIDDEN) - {"tables"})
    assert _named(others, r"tables:\w+") == TABLE_LINKS


def test_only_the_subcontractors_call_the_linked_group_services():
    """Les groupes liés à un chantier ou à une entreprise (lot F11, R6 ; lot L7, D-512)
    s'écrivent sans les contrôles « gère le groupe » ni « groupe actif » : seuls les
    sous-traitants (réconciliation) appellent un service lié, présent ou futur (revue A7)."""
    callers = sorted(
        path.relative_to(APPS).as_posix()
        for path in APPS.rglob("*.py")
        if re.search(r"\blinked_\w+\(", path.read_text(encoding="utf-8"))
    )
    assert all(
        name == "chat/services.py" or name.startswith("subcontractors/") for name in callers
    ), callers
    # Le test ne passe pas à vide : la réconciliation des groupes les appelle bien.
    assert "subcontractors/groups.py" in callers


def test_only_the_import_creates_a_closed_intervention():
    """``create_closed_intervention`` crée une intervention déjà close, sans les étapes du
    terrain ni du bureau (lot L7, D-476) : seuls son module et l'import des tableaux la nomment."""
    callers = sorted(
        path.relative_to(APPS).as_posix()
        for path in APPS.rglob("*.py")
        if "create_closed_intervention" in path.read_text(encoding="utf-8")
    )
    assert callers == ["interventions/services.py", "tables/imports/interventions.py"]


def test_notifications_read_the_worksites_only_through_their_doors():
    """Les notifications ne lisent des chantiers que leurs portes (spec 024, D-499) : ni les
    modèles, ni les services, ni les vues de ``worksites``."""
    found = _read_by_notifications("apps.worksites")
    assert {name for _, name in found} <= set(WORKSITE_DOORS), found
    # Le test ne passe pas à vide : les messages d'équipe passent bien par cette porte.
    assert ("notifications/crews.py", "apps.worksites.notify") in found


def test_no_app_imports_bexio_and_only_its_tab_names_its_routes():
    """bexio est la couche du haut (lot F13, D-385) : aucune app ne l'importe ; seuls les liens
    de BEXIO_LINKS nomment ses routes ; il s'inscrit lui-même dans les registres du dessous."""
    offenders = [
        f"{path.relative_to(APPS.parent)} → {name}"
        for path in APPS.rglob("*.py")
        if "bexio" not in path.relative_to(APPS).parts[:1]
        for name in _imports(path)
        if name.startswith("apps.bexio")
    ]
    assert offenders == []
    others = sorted({path.name for path in APPS.iterdir() if path.is_dir()} - {"bexio"})
    assert _named(others, r"bexio:\w+") == BEXIO_LINKS


def _bexio_files_matching(pattern: str) -> list[str]:
    return sorted(
        path.relative_to(APPS).as_posix()
        for path in APPS.rglob("*.py")
        if "migrations" not in path.parts and re.search(pattern, path.read_text(encoding="utf-8"))
    )


def test_only_the_connection_module_touches_the_bexio_connection_table():
    """Revue RV0 (lot F13) : seul ``bexio/connection.py`` lit et écrit la connexion ; les jetons
    n'ont qu'une porte."""
    assert _bexio_files_matching(r"\bConnection\.objects\b") == ["bexio/connection.py"]


def test_only_the_bexio_client_opens_a_network_connection():
    """Research.md R6 (lot F13) : un seul accès au réseau, avec ses délais et ses tailles."""
    network = r"(?m)^\s*(from|import) (http\.client|socket|urllib\.request|requests|httpx)\b"
    found = [name for name in _bexio_files_matching(network) if name.startswith("bexio/")]
    assert found == ["bexio/client.py"]


def test_only_the_bexio_sync_marks_invoices_by_system():
    """Revue RV2 (lot F13) : le passage à « Facturée » sans la saisie du bureau n'a qu'un
    appelant, la relecture de bexio ; les deux services le définissent."""
    callers = [
        name
        for name in _bexio_files_matching(r"\binvoice_by_system\(")
        if name not in ("interventions/billing.py", "worksites/services.py")
    ]
    assert callers == ["bexio/sync.py"], callers
