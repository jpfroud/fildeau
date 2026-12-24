"""Adresses des chantiers (specs/011-chantiers/contracts/routes.md), sous /chantiers/."""

from django.urls import path

from . import views, views_files, views_finance
from .converters import NUMBER

app_name = "worksites"

ONE = f"<{NUMBER}:number>"
STEP = f"{ONE}/etapes/<int:step_id>"
EXTRA = f"{ONE}/travaux-supplementaires/<int:work_id>"

urlpatterns = [
    path("", views.worksite_list, name="list"),
    path("nouveau/", views.create, name="create"),
    path("echeances/", views.deadline_list, name="deadlines"),
    path(f"{ONE}/", views.detail, name="detail"),
    path(f"{ONE}/modifier/", views.edit, name="edit"),
    path(f"{ONE}/annuler/", views.cancel, name="cancel"),
    path(f"{ONE}/reactiver/", views.restore, name="restore"),
    path(f"{ONE}/facture/", views.invoice, name="invoice"),
    path(f"{ONE}/etapes/nouvelle/", views.step_add, name="step_add"),
    path(f"{ONE}/etapes/equipe/", views.step_team, name="step_team"),
    path(f"{ONE}/etapes/decaler/", views.steps_shift, name="steps_shift"),
    path(f"{STEP}/modifier/", views.step_edit, name="step_edit"),
    path(f"{STEP}/retirer/", views.step_remove, name="step_remove"),
    path(f"{STEP}/terminer/", views.step_done, name="step_done"),
    path(f"{STEP}/rouvrir/", views.step_reopen, name="step_reopen"),
    path(f"{STEP}/fin-annoncee/", views.step_announce, name="step_announce"),
    path(f"{ONE}/photos/ajouter/", views_files.photo_add, name="photo_add"),
    path(f"{ONE}/photos/<int:photo_id>/retirer/", views_files.photo_remove, name="photo_remove"),
    path(f"{ONE}/photos/<int:photo_id>/", views_files.photo, name="photo"),
    path(f"{ONE}/photos/<int:photo_id>/voir/", views_files.photo_open, name="photo_open"),
    path(f"{ONE}/photos/<int:photo_id>/vignette/", views_files.photo_thumb, name="photo_thumb"),
    path(f"{ONE}/observations/nouvelle/", views_files.observation_add, name="observation_add"),
    path(
        f"{ONE}/observations/<int:observation_id>/retirer/",
        views_files.observation_remove,
        name="observation_remove",
    ),
    path(f"{ONE}/travaux-supplementaires/nouveau/", views_finance.extra_add, name="extra_add"),
    path(f"{EXTRA}/classer/", views_finance.extra_classify, name="extra_classify"),
    path(f"{EXTRA}/retirer/", views_finance.extra_remove, name="extra_remove"),
    path(f"{ONE}/recapitulatif/", views_finance.recap, name="recap"),
    path(f"{ONE}/acomptes/nouveau/", views_finance.deposit_add, name="deposit_add"),
    path(
        f"{ONE}/acomptes/<int:deposit_id>/retirer/",
        views_finance.deposit_remove,
        name="deposit_remove",
    ),
    path(f"{ONE}/documents/ajouter/", views_files.document_add, name="document_add"),
    path(f"{ONE}/documents/envoyer/", views_files.document_send, name="document_send"),
    path(
        f"{ONE}/documents/<int:document_id>/modifier/",
        views_files.document_edit,
        name="document_edit",
    ),
    path(
        f"{ONE}/documents/<int:document_id>/retirer/",
        views_files.document_remove,
        name="document_remove",
    ),
    path(
        f"{ONE}/documents/<int:document_id>/fichier/",
        views_files.document_file,
        name="document_file",
    ),
]
