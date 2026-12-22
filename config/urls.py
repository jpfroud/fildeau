"""Routes de Fildeau. Chaque vue déclare sa politique d'accès (contracts/routes.md)."""

from django.urls import include, path

from apps.core import views as core_views
from apps.core import views_settings
from apps.interventions import views_planning

urlpatterns = [
    path("", views_planning.home, name="home"),
    path("healthz", core_views.healthz, name="healthz"),
    # Recherche globale du bureau (lot F8, spec 016) : chaque app y inscrit son groupe.
    path("recherche/", core_views.search_page, name="search"),
    path("reglages/", views_settings.site_settings, name="site_settings"),
    path("reglages/logo/", views_settings.site_logo, name="site_logo"),
    path("reglages/logo/papier/", views_settings.site_logo_paper, name="site_logo_paper"),
    path("reglages/horaires/", views_settings.working_hours, name="working_hours"),
    path("reglages/phrases-types/", include("apps.interventions.urls_phrases")),
    # Coût horaire moyen (lot F7, spec 020) : onglet de Paramètres, la Direction seulement.
    path("reglages/cout-horaire/", include("apps.worksites.urls_cost")),
    # Étapes habituelles des chantiers (lot L5, rang 10, D-485) : onglet de Paramètres, le bureau.
    path("reglages/etapes-des-chantiers/", include("apps.worksites.urls_usual")),
    path("", include("apps.accounts.urls")),
    path("", include("apps.directory.urls")),
    path("", include("apps.interventions.urls_planning")),
    path("", include("apps.interventions.urls_billing")),
    path("interventions/", include("apps.interventions.urls")),
    path("mes-interventions/", include("apps.interventions.urls_field")),
    path("pieces-jointes/", include("apps.interventions.urls_attachments")),
    # Employés, congés et jours fériés (spec 010) : /employes/…, /conges/…, /profil/conges/…
    path("", include("apps.staff.urls")),
    # Exports de L5 : /exports/liste.xlsx, /exports/liste.csv, /interventions/<numéro>/rapport.pdf
    path("", include("apps.exports.urls")),
    # Bons reçus (spec 009) : /bons/… et l'état de la relève, /reglages/bons/
    path("", include("apps.intake.urls")),
    # Groupes de discussion (spec 012) : /discussions/…, à l'adresse de l'ancienne page
    # « Bientôt » de la rubrique (D-144).
    path("discussions/", include("apps.chat.urls")),
    # Cloche, appareils et urgences (spec 004) : /notifications/…, /profil/notifications/…,
    # /urgences/…, /reglages/notifications/ et le service worker /sw.js
    path("", include("apps.notifications.urls")),
    # Sous-traitants (lot F11, spec 018) : son accueil /sous-traitant/, puis les pages du
    # bureau /chantiers/sous-traitants/…, avant les chantiers.
    path("", include("apps.subcontractors.urls")),
    # Chantiers (lot F5, spec 011) : /chantiers/…, adresse de leur ancienne page « Bientôt ».
    path("chantiers/", include("apps.worksites.urls")),
    # Rubrique « Documents » (lot F8, spec 016) : /documents/…
    path("documents/", include("apps.documents.urls")),
    # Entretiens périodiques (lot F14, spec 014) : /entretiens/…, onglet de « Demandes ».
    path("entretiens/", include("apps.maintenance.urls")),
    # Heures (lot F6, spec 015) : /heures/… et /profil/heures/…, avant les pages « Bientôt ».
    path("", include("apps.timesheets.urls")),
    # Dépôt et stocks (lot F9, spec 017) : /depot/…
    path("depot/", include("apps.stock.urls")),
    # Géolocalisation (lot F12, spec 019) : carte du jour, véhicules et réception des positions,
    # à l'adresse de l'ancienne page « Bientôt » de la rubrique.
    path("geolocalisation/", include("apps.fleet.urls")),
    # Tableaux, statistiques et reprise des fichiers Excel (lot F15, spec 021) : /tableaux/…, à
    # l'adresse de l'ancienne page « Bientôt » de la rubrique.
    path("tableaux/", include("apps.tables.urls")),
    # bexio (lot F13, spec 022) : adresses en 404 sans activation.
    path("", include("apps.bexio.urls")),
    # Rubriques du menu final dont la fonction arrive avec un lot suivant (D-144).
    path("", include("apps.core.urls_soon")),
]
