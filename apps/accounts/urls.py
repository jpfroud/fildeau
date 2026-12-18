from django.urls import path

from . import views, views_manage

app_name = "accounts"

urlpatterns = [
    path("connexion/", views.login_view, name="login"),
    path("deconnexion/", views.logout_view, name="logout"),
    path("mot-de-passe/", views.password_change, name="password_change"),
    path("profil/", views.profile, name="profile"),
    path("comptes/", views_manage.account_list, name="list"),
    path("comptes/nouveau/", views_manage.account_create, name="create"),
    path("comptes/<int:pk>/", views_manage.account_detail, name="detail"),
    path("comptes/<int:pk>/desactiver/", views_manage.account_deactivate, name="deactivate"),
    path("comptes/<int:pk>/reactiver/", views_manage.account_reactivate, name="reactivate"),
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
]
