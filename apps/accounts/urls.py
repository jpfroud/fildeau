from django.urls import path

from . import views, views_manage, views_two_factor

app_name = "accounts"

urlpatterns = [
    path("connexion/", views.login_view, name="login"),
    # Sous /connexion/ : les cookies d'appareil (chemin /connexion/) y sont envoyés.
    path("connexion/code/", views_two_factor.login_code, name="login_code"),
    path("connexion/code-de-secours/", views_two_factor.login_recovery, name="login_recovery"),
    path("deconnexion/", views.logout_view, name="logout"),
    # Réseau et session vérifiés avant l'envoi d'un formulaire (liste C2, R25-12, R43-6).
    path("session/etat/", views.session_state, name="session_state"),
    path("mot-de-passe/", views.password_change, name="password_change"),
    path("profil/", views.profile, name="profile"),
    path("profil/double-authentification/", views_two_factor.two_factor_page, name="two_factor"),
    path(
        "profil/double-authentification/changer/",
        views_two_factor.two_factor_replace,
        name="two_factor_replace",
    ),
    path(
        "profil/double-authentification/codes-de-secours/",
        views_two_factor.two_factor_recovery_codes,
        name="two_factor_recovery_codes",
    ),
    path("comptes/", views_manage.account_list, name="list"),
    path("comptes/nouveau/", views_manage.account_create, name="create"),
    path("comptes/<int:pk>/", views_manage.account_detail, name="detail"),
    path("comptes/<int:pk>/a-son-nom/", views_manage.account_open_work, name="open_work"),
    path("comptes/<int:pk>/desactiver/", views_manage.account_deactivate, name="deactivate"),
    path("comptes/<int:pk>/reactiver/", views_manage.account_reactivate, name="reactivate"),
    path("comptes/<int:pk>/debloquer/", views_manage.account_unlock, name="unlock"),
    path(
        "comptes/<int:pk>/mot-de-passe/",
        views_manage.account_password_reset,
        name="password_reset",
    ),
    path(
        "comptes/<int:pk>/fermer-sessions/",
        views_manage.account_close_sessions,
        name="close_sessions",
    ),
    path(
        "comptes/<int:pk>/double-authentification/",
        views_manage.account_two_factor_reset,
        name="two_factor_reset",
    ),
]
