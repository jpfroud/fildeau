from django.urls import path

from . import views, views_attachments, views_billing, views_planning, views_visits
from .converters import NUMBER

app_name = "interventions"

ONE = f"<{NUMBER}:number>"

urlpatterns = [
    path("", views.intervention_list, name="list"),
    path("nouvelle/", views.create, name="create"),
    path(f"{ONE}/", views.detail, name="detail"),
    path(f"{ONE}/modifier/", views.update, name="update"),
    # « Le répertoire note encore … dans ce logement » (R09-1, R09-3, D-782).
    path(f"{ONE}/occupant/", views.occupant, name="occupant"),
    path(f"{ONE}/planifier/", views_planning.plan, name="plan"),
    path("intervenants-du-jour/", views_planning.workers_day, name="workers_day"),
    path(f"{ONE}/pieces-jointes/", views_attachments.add, name="attachments_add"),
    # Contrôle et facturation (L4, contracts/routes.md) : bureau seulement.
    path(f"{ONE}/statut/", views_billing.status, name="status"),
    path(f"{ONE}/heures/", views_billing.hours, name="hours"),
    # Lot F6 : durée comptée (FR-018) et arrêt du chronomètre sans heures (FR-024).
    path(f"{ONE}/heures/duree-comptee/", views_billing.set_counted, name="counted"),
    path(f"{ONE}/chronometre/arreter/", views_billing.timer_stop, name="timer_stop"),
    path(
        f"{ONE}/heures/<int:entry_id>/corriger/",
        views_billing.hours_correct,
        name="hours_correct",
    ),
    path(f"{ONE}/heures/<int:entry_id>/retirer/", views_billing.hours_remove, name="hours_remove"),
    path(f"{ONE}/materiel/", views_billing.material, name="material"),
    path(
        f"{ONE}/materiel/<int:line_id>/corriger/",
        views_billing.material_correct,
        name="material_correct",
    ),
    path(
        f"{ONE}/materiel/<int:line_id>/retirer/",
        views_billing.material_remove,
        name="material_remove",
    ),
    path(f"{ONE}/compte-rendu/", views_billing.report, name="report"),
    path(f"{ONE}/journal/", views_billing.journal, name="journal"),
    # Passages signés (F1, D-195) : l'image d'une signature, bureau seulement.
    path(
        f"{ONE}/passages/<int:visit_id>/signature/",
        views_visits.signature,
        name="visit_signature",
    ),
]
