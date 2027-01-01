"""Fixtures communes. Uniquement des comptes et des données fictifs."""

import pytest
from django.test import Client

from tests import parts

PASSWORD = "Robinet-Fuite-2026!"
LOGIN_URL = "/connexion/"
# Plages d'adresses réservées à la documentation (RFC 5737) : aucune adresse réelle.
CADDY_PEER = "172.18.0.2"
ORIGIN = "203.0.113.10"


def pytest_addoption(parser):
    parser.addoption(
        "--part",
        type=parts.parse,
        metavar="N/TOTAL",
        help="ne lancer qu'une partie des fichiers d'essais (CI, tests/parts.py)",
    )


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    """Tout essai de ``tests/e2e`` est un parcours dans un navigateur, même sans la marque ``e2e``.

    Un fichier qui l'oubliait partait avec les essais unitaires : le navigateur y laissait une
    boucle ouverte, et tous les essais de base de données suivants échouaient.
    """
    for item in items:
        if "tests/e2e/" in item.path.as_posix():
            item.add_marker(pytest.mark.e2e)


@pytest.hookimpl(wrapper=True)
def pytest_collection(session):
    """``--part 2/3`` : les fichiers de cette partie seulement, chaque fichier entier, une fois les
    marques (``-m``) appliquées. Sans l'option, tout se joue, comme avant."""
    result = yield
    part = session.config.getoption("--part")
    if part:
        number, total = part
        chosen = parts.split({item.path for item in session.items}, total)[number - 1]
        kept = [item for item in session.items if item.path in chosen]
        skipped = [item for item in session.items if item.path not in chosen]
        session.config.hook.pytest_deselected(items=skipped)
        session.items[:] = kept
    return result


@pytest.fixture(autouse=True)
def _fast_passwords(request, settings):
    """Hachage rapide des mots de passe fictifs (D-873) : Argon2, réglé pour être lent, prenait plus
    de la moitié du temps des essais. Argon2 reste reconnu ; ``real_password_hashing`` garde le
    réglage de l'application là où c'est lui qu'on vérifie."""
    if "real_password_hashing" not in request.fixturenames:
        settings.PASSWORD_HASHERS = [
            "django.contrib.auth.hashers.MD5PasswordHasher",
            *settings.PASSWORD_HASHERS,
        ]


@pytest.fixture
def real_password_hashing():
    """Le hachage de l'application (Argon2), au lieu du hachage rapide des essais."""


@pytest.fixture(autouse=True)
def _plain_static_storage(settings):
    """Les tests n'exécutent pas collectstatic : stockage statique simple."""
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


@pytest.fixture(autouse=True, scope="session")
def _model_defaults_follow_the_clock():
    """Les valeurs par défaut ``timezone.now`` des modèles suivent l'horloge figée des essais.

    ``default=timezone.now`` garde la fonction prise à l'import : l'horloge figée par
    ``monkeypatch.setattr(timezone, "now", …)`` ne l'atteignait pas, et une demande créée sous
    cette horloge était « reçue » le vrai jour. Seul le calcul de la valeur change
    (``Field._get_default``, que Django garde en cache sur le champ) : ``field.default`` reste la
    fonction d'origine, donc les migrations et ``makemigrations --check`` voient les mêmes champs.
    Garde : ``tests/test_frozen_clock.py``.
    """
    from django.apps import apps
    from django.utils import timezone

    real_now = timezone.now

    def follow_the_clock():
        return timezone.now()

    fields = [
        field
        for model in apps.get_models(include_auto_created=True)
        for field in model._meta.local_fields
        if field.default is real_now
    ]
    for field in fields:
        field.__dict__["_get_default"] = follow_the_clock
    yield
    for field in fields:
        field.__dict__.pop("_get_default", None)


@pytest.fixture(autouse=True)
def _no_geocoder_network(monkeypatch):
    """Garde automatique (lot F12, revue R9) : aucun test ne joint un vrai service de conversion
    des adresses, même avec une adresse fictive ; la connexion du vrai transport lève une erreur."""
    from tests import network

    monkeypatch.setattr("apps.fleet.geocoding.HTTPSConnection", network.blocked_connection)


@pytest.fixture(autouse=True)
def _no_bexio_network(monkeypatch):
    """Garde automatique (lot F13, research.md R11) : aucun essai ne joint bexio ; le vrai
    transport lève une erreur à la connexion. Un essai qui a besoin de bexio prend
    « bexio_fake »."""
    from tests import network

    monkeypatch.setattr("apps.bexio.client.HTTPSConnection", network.blocked_connection)
    monkeypatch.setattr("apps.bexio.client.HTTPConnection", network.blocked_connection)


@pytest.fixture
def bexio_fake(monkeypatch):
    """Faux bexio à la place du transport (tests/bexio_fake.py) : chaque demande est gardée."""
    from tests.bexio_fake import FakeBexio

    fake = FakeBexio()
    monkeypatch.setattr("apps.bexio.client.transport", fake)
    return fake


@pytest.fixture
def bexio_on(settings):
    """bexio activé avec des identifiants visiblement factices (research.md R2)."""
    settings.BEXIO_CLIENT_ID = "identifiant-factice"
    settings.BEXIO_CLIENT_SECRET = "secret-factice-" + "z" * 20
    settings.BEXIO_ENABLED = True
    return settings


@pytest.fixture
def geocoder(monkeypatch):
    """Faux transport de la conversion : chaque demande est enregistrée (SC-003)."""
    from tests import network

    fake = network.FakeGeocoder()
    monkeypatch.setattr("apps.fleet.geocoding.transport", fake)
    return fake


@pytest.fixture
def make_user(db, django_user_model):
    def make(username, role="bureau", password=PASSWORD, **extra):
        return django_user_model.objects.create_user(
            username=username, password=password, role=role, **extra
        )

    return make


@pytest.fixture
def direction(make_user):
    return make_user("direction.test", role="direction", first_name="Dana", last_name="Direction")


@pytest.fixture
def bureau(make_user):
    return make_user("bureau.test", role="bureau", first_name="Basile", last_name="Bureau")


@pytest.fixture
def technicien(make_user):
    return make_user("technicien.test", role="technicien", first_name="Tom", last_name="Terrain")


@pytest.fixture
def technicien_b(make_user):
    """Second technicien : une intervention à deux intervenants (CA-3)."""
    return make_user("technicien.b.test", role="technicien", first_name="Lou", last_name="Lavabo")


@pytest.fixture
def login_client():
    """Client déjà connecté (passe par django.contrib.auth.login et ses signaux)."""

    from apps.accounts import two_factor

    def make(user):
        client = Client()
        client.force_login(user)
        # Session telle qu'une connexion la laisse : double authentification réglée, sans délai
        # (lot T2). Les tests de la double authentification posent eux-mêmes délai et repère.
        session = client.session
        two_factor.mark_deadline(session, None)
        session.save()
        return client

    return make


def post_login(client, username, password, origin=ORIGIN, claimed="198.51.100.7"):
    """Connexion telle que Caddy la transmet : la dernière valeur de X-Forwarded-For compte."""
    return client.post(
        LOGIN_URL,
        {"username": username, "password": password},
        HTTP_X_FORWARDED_FOR=f"{claimed}, {origin}",
        REMOTE_ADDR=CADDY_PEER,
    )
