"""Réglages de Fildeau.

Toute valeur propre à un environnement vient des variables d'environnement :
aucun secret ni détail d'infrastructure dans le dépôt.
"""

import os
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name, "").strip().lower()
    if not value:
        return default
    return value in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


# Environnement protégé : le dev partagé contient des données réelles (FR-018).
# La variable est fixée dans deploy/compose.yaml, jamais dans un fichier .env.
# Seules les valeurs 1, 0 ou vide sont acceptées : une faute de frappe ne doit jamais
# lever les garde-fous sans le dire.
_data_protected_flag = os.environ.get("FILDEAU_DATA_PROTECTED", "").strip()
if _data_protected_flag not in {"", "0", "1"}:
    raise ImproperlyConfigured(
        "FILDEAU_DATA_PROTECTED doit valoir 1 (données réelles), 0 ou rester vide."
    )
DATA_PROTECTED = _data_protected_flag == "1"
# Préproduction : 0, imposé par la commande fildeau d'après la marque de l'instance (D-242) ;
# vide sur un poste. Chaque page le montre (D-862).
PREPROD = _data_protected_flag == "0"

DEBUG = env_bool("DJANGO_DEBUG")
if DEBUG and DATA_PROTECTED:
    raise ImproperlyConfigured("DJANGO_DEBUG est interdit sur un environnement protégé.")

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DATA_PROTECTED:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY est obligatoire sur un environnement protégé."
        )
    # Poste local et tests seulement : refusé ci-dessus dès que les données sont protégées.
    SECRET_KEY = "django-insecure-poste-local-et-tests-uniquement"  # noqa: S105  # nosec B105
# Anciennes clés gardées le temps d'un changement de clé : sessions, signatures et secrets de
# la double authentification restent lisibles (runbook, « Secrets » ; D-161).
SECRET_KEY_FALLBACKS = env_list("DJANGO_SECRET_KEY_FALLBACKS")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

# Commit de l'image, affiché par /healthz.
FILDEAU_VERSION = os.environ.get("FILDEAU_VERSION", "unknown")

# Notifications des appareils (spec 004, D-210) : paire VAPID créée sur le serveur par
# « fildeau push-setup » (config/push.env), jamais dans Git. Vides : la cloche et l'alerte au
# bureau marchent, les appareils ne reçoivent rien.
FILDEAU_PUSH_PUBLIC_KEY = os.environ.get("FILDEAU_PUSH_PUBLIC_KEY", "")
FILDEAU_PUSH_PRIVATE_KEY = os.environ.get("FILDEAU_PUSH_PRIVATE_KEY", "")

INSTALLED_APPS = [
    # Les apps du projet d'abord : leurs commandes remplacent celles de Django (garde-fous).
    "apps.core",
    "apps.accounts",
    "apps.directory",
    "apps.interventions",
    "apps.staff",
    "apps.exports",
    "apps.intake",
    # Chantiers (lot F5, spec 011) : au-dessus du planning, qui le lit par son registre
    # apps/interventions/sites.py sans l'importer (tests/test_boundaries.py).
    "apps.worksites",
    # Heures (lot F6, spec 015) : au-dessus du planning, des employés et des chantiers, qui les
    # lisent par leurs registres sans l'importer (tests/test_boundaries.py, D-265).
    "apps.timesheets",
    # Groupes de discussion (spec 012) : au-dessus d'interventions, sous les notifications.
    "apps.chat",
    # Entretiens périodiques (spec 014) : au-dessus d'interventions et de directory, sous les
    # notifications.
    "apps.maintenance",
    # Rubrique « Documents » (lot F8, spec 016) : au-dessus des interventions et des chantiers,
    # qu'elle lit ; elle s'inscrit dans leurs registres et aucune app ne l'importe.
    "apps.documents",
    # Rubrique « Géolocalisation » (lot F12, spec 019) : au-dessus des interventions, des
    # immeubles et des chantiers, qu'elle lit ; les notifications ne lisent que sa porte
    # apps.fleet.deadlines (tests/test_boundaries.py, D-319).
    "apps.fleet",
    # Dépôt et stocks (lot F9, spec 017) : au-dessus des interventions et des chantiers, sous
    # les notifications ; il s'inscrit dans leurs registres et aucune app ne l'importe.
    "apps.stock",
    # Rubrique « Tableaux » (lot F15, spec 021) : au-dessus des chantiers, des interventions, des
    # heures, des entretiens, du répertoire et du dépôt, qu'elle lit ; aucune app ne l'importe
    # (tests/test_boundaries.py, D-345).
    "apps.tables",
    # Notifications (spec 004) : seuls les sous-traitants, au-dessus, peuvent l'importer
    # (tests/test_boundaries.py).
    "apps.notifications",
    # Sous-traitants (lot F11, spec 018) : la couche du haut, aucune app ne l'importe.
    "apps.subcontractors",
    # bexio (lot F13, spec 022, D-385) : au-dessus de tout, aucune app ne l'importe ; muet sans
    # activation (BEXIO_ENABLED) et inscrit dans les registres des apps du dessous.
    "apps.bexio",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "axes",
    # HTMX 2 servi localement (fichier statique) et sa balise {% htmx_script %}.
    "django_htmx",
    # Gabarits des formulaires de Django, en dernier : ceux d'apps/core/templates/django/forms/
    # les remplacent (un seul gabarit de champ et la tuile des fichiers, D-364, D-367).
    "django.forms",
]
# Pas de django.contrib.admin : l'administration Django n'est pas utilisée.

MIDDLEWARE = [
    # HEAD traité comme GET, contenu retiré en dernier (T1, D-152) : le premier de la liste.
    "apps.core.middleware.HeadAsGetMiddleware",
    # Au-dessus de tout ce qui peut répondre sans avoir lu l'envoi (D-550).
    "apps.core.middleware.UnreadBodyMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
    # Témoin d'un export, retiré à l'arrivée du fichier (recette R22-10, D-822).
    "apps.core.middleware.ExportMarkMiddleware",
    # Celui de Django, sauf qu'une requête passive (pastille) ne prolonge pas la session (R17).
    "apps.accounts.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    # request.htmx : les formulaires du terrain répondent par HX-Redirect (D-040).
    "django_htmx.middleware.HtmxMiddleware",
    # Avant tout ce qui lit l'adresse : un caractère nul n'y a pas sa place (D-558).
    "apps.core.middleware.PlainAddressMiddleware",
    # Avant CsrfViewMiddleware, qui lit l'envoi entier : sans compte, il n'est pas lu (D-550).
    "apps.accounts.middleware.AnonymousSubmissionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "apps.accounts.middleware.SessionPolicyMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "apps.accounts.middleware.PasswordChangeRequiredMiddleware",
    # Double authentification : rappel du délai, puis activation obligatoire (D-162).
    "apps.accounts.middleware.TwoFactorPolicyMiddleware",
    # Liste fermée du sous-traitant (lot F11, D-306) : après le mot de passe et l'activation.
    "apps.subcontractors.scope.SubcontractorScopeMiddleware",
    # Après les comptes et leurs droits : la page d'erreur porte leur menu (R28-3).
    "apps.core.middleware.WrongGestureMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "axes.middleware.AxesMiddleware",
    # Trop de mots de passe à vérifier à la fois : une page qui dit de réessayer (D-880).
    "apps.accounts.middleware.BusyMiddleware",
]

ROOT_URLCONF = "config.urls"
# Formulaires rendus par les moteurs de gabarits du projet, pour que le gabarit de champ et celui
# des fichiers d'apps/core passent avant ceux de Django (D-364, D-367).
FORM_RENDERER = "django.forms.renderers.TemplatesSetting"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.site",
                "apps.interventions.context_processors.shell",
                "apps.intake.context_processors.shell",
                # Cloche et pastille des groupes de discussion, en une lecture (spec 012).
                "apps.notifications.context_processors.bell",
            ],
            # « 0 article » : le pluriel du français remplace celui de Django (D-770).
            "builtins": ["apps.core.templatetags.french"],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.environ.get("FILDEAU_DB_HOST", "localhost"),
        "PORT": os.environ.get("FILDEAU_DB_PORT", "5432"),
        "NAME": os.environ.get("FILDEAU_DB_NAME", "fildeau"),
        "USER": os.environ.get("FILDEAU_DB_USER", "fildeau_app"),
        "PASSWORD": os.environ.get("FILDEAU_DB_PASSWORD", ""),
        # Chaque requête est une transaction : une modification et son entrée de journal
        # sont enregistrées ensemble ou pas du tout.
        "ATOMIC_REQUESTS": True,
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
        # Pas de compilation des requêtes (JIT) : sur les listes filtrées par droit, PostgreSQL
        # passait plus de temps à compiler qu'à lire (D-905).
        "OPTIONS": {"options": "-c jit=off"},
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    # Limites par compte et par adresse, avant toute vérification du mot de passe (T111).
    "apps.accounts.limits.LoginLimitsBackend",
    # Compte désactivé : reconnu après son mot de passe, pour dire pourquoi il n'entre pas (D-722).
    "apps.accounts.auth.ClosedAccountBackend",
    "django.contrib.auth.backends.ModelBackend",
]

PASSWORD_HASHERS = [
    # Argon2 de Django, un calcul à la fois par processus (D-880).
    "apps.accounts.hashers.OneAtATimeArgon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "accounts:login"

# Sessions : 7 jours sans utilisation (renouvelées à chaque requête) ; plafond de 30 jours
# et fermeture à distance appliqués par apps.accounts.middleware.SessionPolicyMiddleware.
SESSION_COOKIE_AGE = 7 * 24 * 60 * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SAMESITE = "Lax"

# Derrière Caddy, seul proxy de confiance, qui pose X-Forwarded-Proto et X-Forwarded-For.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Caddy redirige déjà HTTP vers HTTPS ; /healthz reste joignable en interne.
SECURE_SSL_REDIRECT = False
SECURE_HSTS_SECONDS = 0 if DEBUG else 365 * 24 * 60 * 60
# Nom de domaine provisoire : ni sous-domaines ni preload (plan L0.1).
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SILENCED_SYSTEM_CHECKS = [
    "security.W005",  # includeSubDomains volontairement absent (nom provisoire)
    "security.W008",  # redirection HTTPS faite par Caddy
    "security.W021",  # preload volontairement absent
]

# django-axes : 5 échecs pour un même compte depuis une même origine → refus pendant 15 minutes.
# Un essai pendant ce temps est refusé sans rien vérifier et ne le prolonge pas (D-712).
AXES_ENABLED = True
AXES_HANDLER = "apps.accounts.limits.LoginHandler"
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_RESET_COOL_OFF_ON_FAILURE_DURING_LOCKOUT = False
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_CALLABLE = "apps.accounts.views.locked_out"
# Une adresse IPv6 compte pour son bloc /64 (apps.core.http.client_network).
AXES_CLIENT_IP_CALLABLE = "apps.core.http.client_network"
AXES_USERNAME_CALLABLE = "apps.accounts.auth.axes_username"
# Le journal de sécurité est tenu par AuditEntry ; axes ne garde que les tentatives
# nécessaires au blocage et n'écrit pas les identifiants saisis dans les journaux.
AXES_DISABLE_ACCESS_LOG = True
AXES_ENABLE_ACCESS_FAILURE_LOG = False
AXES_VERBOSE = False

# Limites plus larges, comptées sur les mêmes tentatives (apps.accounts.limits, T111) :
# au-delà, connexion refusée 15 minutes au plus, sauf depuis un navigateur où le compte s'est
# déjà connecté (cookie d'appareil, valable 90 jours).
LOGIN_FAILURES_PER_ACCOUNT = 10
LOGIN_FAILURES_PER_ADDRESS = 30
LOGIN_DEVICE_AGE = timedelta(days=90)

LANGUAGE_CODE = "fr"
TIME_ZONE = "Europe/Zurich"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = Path(os.environ.get("FILDEAU_STATIC_ROOT", BASE_DIR / "staticfiles"))
MEDIA_ROOT = Path(os.environ.get("FILDEAU_MEDIA_ROOT", BASE_DIR / "media"))
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # WhiteNoise, avec nos feuilles de style sans leurs commentaires (D-741).
    "staticfiles": {"BACKEND": "apps.core.static_storage.LightManifestStorage"},
}
# Mémoire de chaque processus, rien sur le disque. « vignettes » : les vignettes des photos du
# terrain (D-147), faites une fois par le serveur ; 300 au plus, environ 40 ko chacune.
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "vignettes": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "vignettes",
        "TIMEOUT": 24 * 3600,
        "OPTIONS": {"MAX_ENTRIES": 300},
    },
}

# Géolocalisation (lot F12, spec 019, D-315) : conversion des adresses par le serveur, chez
# swisstopo (Suisse) et la Géoplateforme de l'IGN (France voisine), sans clé ni compte. Toute
# valeur autre que on, 1, true ou yes coupe les demandes : seules les adresses déjà converties
# sont placées (serveur des E2E de la CI, kit du look). Le User-Agent est générique par défaut ;
# un contact s'y ajoute sur décision de JP (« Pour JP »).
FLEET_GEOCODING = env_bool("FLEET_GEOCODING", default=True)
FLEET_GEOCODER_USER_AGENT = (
    os.environ.get("FLEET_GEOCODER_USER_AGENT", "").strip() or "geocodage/1.0"
)
# Réception des positions des traceurs (D-311, contracts/positions.md) : secret du fournisseur,
# posé sur le serveur dans config/trackers.env (runbook, « Positions des véhicules :
# activation »), jamais dans Git, la base ni un journal. Tenu pour absent sous 32 caractères :
# la réception reste coupée tant qu'il manque, même activée par la Direction.
FLEET_TRACKER_SECRET_MIN_LENGTH = 32
_tracker_secret = os.environ.get("FLEET_TRACKER_SECRET", "").strip()
FLEET_TRACKER_SECRET = (
    _tracker_secret if len(_tracker_secret) >= FLEET_TRACKER_SECRET_MIN_LENGTH else ""
)
del _tracker_secret

# bexio (lot F13, D-386, research.md R2 et R11) : identifiants de l'application posés sur le
# serveur dans config/bexio.env (runbook, « bexio : activation »), jamais dans Git, la base ni un
# journal. Sans les deux, rien de bexio n'existe : ni adresse, ni élément à l'écran, ni requête.
BEXIO_CLIENT_ID = os.environ.get("BEXIO_CLIENT_ID", "").strip()
BEXIO_CLIENT_SECRET = os.environ.get("BEXIO_CLIENT_SECRET", "").strip()
BEXIO_ENABLED = bool(BEXIO_CLIENT_ID and BEXIO_CLIENT_SECRET)
# Faux bexio du kit local seulement (research.md R11) : origine vue par le serveur et origine
# vue par le navigateur. Refusées sur un environnement aux données réelles.
BEXIO_KIT_ORIGIN = os.environ.get("BEXIO_KIT_ORIGIN", "").strip()
BEXIO_KIT_BROWSER_ORIGIN = os.environ.get("BEXIO_KIT_BROWSER_ORIGIN", "").strip()
for _kit_name, _kit_value in (
    ("BEXIO_KIT_ORIGIN", BEXIO_KIT_ORIGIN),
    ("BEXIO_KIT_BROWSER_ORIGIN", BEXIO_KIT_BROWSER_ORIGIN),
):
    if _kit_value and DATA_PROTECTED:
        raise ImproperlyConfigured(f"{_kit_name} est interdit sur un environnement protégé.")
del _kit_name, _kit_value

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {"format": "{asctime} {levelname} {name} {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
}
