"""Adresses des employés, des congés et des jours fériés (contracts/routes.md, spec 010)."""

from django.urls import path

from . import views

app_name = "staff"

urlpatterns = [
    # « À faire pour démarrer » (D-721) : un point de la liste, vers l'écran à remplir.
    path("demarrer/<slug:key>/", views.start_step, name="start_step"),
    path("employes/", views.employee_list, name="list"),
    path("employes/nouveau/", views.employee_new, name="new"),
    path("employes/<int:pk>/", views.employee_detail, name="detail"),
    path("employes/<int:pk>/modifier/", views.employee_edit, name="edit"),
    # Départ d'un employé (D-868) : l'archiver ou changer sa date, puis le réintégrer.
    path("employes/<int:pk>/depart/", views.departure, name="departure"),
    path("employes/<int:pk>/reintegrer/", views.reinstate, name="reinstate"),
    # Anciens envois de la photo, à part de la fiche (avant D-427) : à retirer au lot suivant.
    path("employes/<int:pk>/photo/ajouter/", views.photo_moved, name="photo_set"),
    path("employes/<int:pk>/photo/retirer/", views.photo_moved, name="photo_remove"),
    path("employes/<int:pk>/photo/", views.photo, name="photo"),
    path("employes/<int:pk>/conges/", views.employee_leave, name="employee_leave"),
    path("employes/<int:pk>/conges/droit/", views.entitlement, name="entitlement"),
    path("employes/<int:pk>/conges/ajouter/", views.leave_add, name="leave_add"),
    path("employes/<int:pk>/absences/", views.employee_absences, name="employee_absences"),
    path("employes/<int:pk>/documents/", views.employee_documents, name="documents"),
    path(
        "employes/<int:pk>/documents/<int:document_id>/", views.document_file, name="document_file"
    ),
    path(
        "employes/<int:pk>/documents/<int:document_id>/retirer/",
        views.document_remove,
        name="document_remove",
    ),
    # Fiches de salaire (US11, D-864) : le bureau les range, la personne lit les siennes.
    path("employes/<int:pk>/fiches-de-salaire/", views.employee_payslips, name="payslips"),
    path(
        "employes/<int:pk>/fiches-de-salaire/<int:document_id>/",
        views.payslip_file,
        name="payslip_file",
    ),
    path(
        "employes/<int:pk>/fiches-de-salaire/<int:document_id>/retirer/",
        views.payslip_remove,
        name="payslip_remove",
    ),
    path("employes/<int:pk>/jours-de-travail/", views.schedule, name="schedule"),
    path("conges/", views.leave_overview, name="leave"),
    path("conges/ajouter/", views.leave_new, name="leave_new"),
    path("conges/droits/", views.entitlements, name="entitlements"),
    path("conges/<int:leave_id>/accepter/", views.leave_accept, name="leave_accept"),
    path("conges/<int:leave_id>/refuser/", views.leave_refuse, name="leave_refuse"),
    path("conges/<int:leave_id>/retirer/", views.leave_withdraw, name="leave_withdraw"),
    path("conges/conservation/", views.retention, name="retention"),
    path("profil/conges/", views.my_leave, name="my_leave"),
    path("profil/conges/nouvelle/", views.my_leave_new, name="my_leave_new"),
    path("profil/conges/<int:leave_id>/annuler/", views.my_leave_cancel, name="my_leave_cancel"),
    path("profil/documents/", views.my_documents, name="my_documents"),
    path("profil/documents/<int:document_id>/", views.my_document_file, name="my_document_file"),
    path("profil/fiches-de-salaire/", views.my_payslips, name="my_payslips"),
    path(
        "profil/fiches-de-salaire/<int:document_id>/", views.my_payslip_file, name="my_payslip_file"
    ),
    path("reglages/jours-feries/", views.holidays_settings, name="holidays"),
    path("reglages/jours-feries/fermetures/", views.closure_add, name="closure_add"),
    path(
        "reglages/jours-feries/fermetures/<int:closure_id>/retirer/",
        views.closure_remove,
        name="closure_remove",
    ),
]
