"""Inventaire des routes : accès refusé par défaut (FR-001, lacune 4, revue D9)."""

import re

import pytest
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from apps.core.policies import POLICIES, READS_ANONYMOUS_BODY, access_policy
from tests.unread import browser, send_unread

# Le code de la double authentification (T2) : publiques, elles n'ouvrent rien sans connexion
# en attente valable (tests/accounts/test_two_factor_login.py). Le service worker des
# notifications (spec 004, D-213) : un fichier fixe, sans donnée, que le navigateur recharge
# lui-même, sans cookie de session (tests/notifications/test_views.py). La réception des
# positions des traceurs (lot F12, revue D7) : appelée par le service du fournisseur, POST seul,
# 404 sans le bon secret (tests/fleet/test_tracking.py).
EXPECTED_PUBLIC = {
    "accounts:login",
    "accounts:login_code",
    "accounts:login_recovery",
    # Dit « ouvert » ou « session finie » avant un envoi, sans rien écrire (liste C2).
    "accounts:session_state",
    "fleet:tracker",
    "healthz",
    "notifications:service_worker",
}


def _patterns(resolver=None, namespace=None):
    resolver = resolver or get_resolver()
    for pattern in resolver.url_patterns:
        if isinstance(pattern, URLResolver):
            nested = pattern.namespace or namespace
            yield from _patterns(pattern, nested)
        elif isinstance(pattern, URLPattern):
            name = f"{namespace}:{pattern.name}" if namespace else pattern.name
            yield name, pattern


ROUTES = list(_patterns())

# Valeurs d'exemple : un identifiant, un mot, un numéro d'intervention (AAAA-NNNN), un numéro
# de chantier (CH-AAAA-NNN, lot F5).
SAMPLE_VALUES = (1, "demandeurs", "2026-0001", "CH-2026-001")


def _sample(converter):
    for value in SAMPLE_VALUES:
        if re.fullmatch(converter.regex, str(value)):
            return value
    raise AssertionError(f"Aucune valeur d'exemple pour {converter!r}")


def test_every_route_is_named():
    assert all(name for name, _ in ROUTES)


@pytest.mark.parametrize(("name", "pattern"), ROUTES, ids=[name for name, _ in ROUTES])
def test_every_view_declares_an_access_policy(name, pattern):
    assert getattr(pattern.callback, "access_policy", None) in POLICIES, name


def test_public_routes_are_exactly_the_expected_ones():
    public = {name for name, p in ROUTES if p.callback.access_policy == "public"}
    assert public == EXPECTED_PUBLIC


@pytest.mark.django_db
@pytest.mark.parametrize(
    "name",
    [name for name, p in ROUTES if name not in EXPECTED_PUBLIC],
)
def test_anonymous_visitor_is_sent_to_login(name):
    pattern = dict(ROUTES)[name]
    kwargs = {name: _sample(conv) for name, conv in pattern.pattern.converters.items()}
    url = reverse(name, kwargs=kwargs)
    for method in ("get", "head", "post"):  # HEAD comme GET depuis T1 (D-152)
        response = getattr(Client(), method)(url)
        assert response.status_code == 302, (name, method)
        assert response.url.startswith("/connexion/?next="), (name, method)


def test_the_views_that_read_a_submission_without_account_are_exactly_these():
    """D-550 : les pages de connexion, et la réception des traceurs, qui vérifie son secret."""
    reading = {name for name, p in ROUTES if getattr(p.callback, READS_ANONYMOUS_BODY, False)}
    assert reading == {
        "accounts:login",
        "accounts:login_code",
        "accounts:login_recovery",
        "fleet:tracker",
    }
    assert reading <= EXPECTED_PUBLIC


@pytest.mark.django_db
def test_no_other_page_reads_a_submission_without_account():
    """D-550 : l'envoi de ``tests.unread`` échoue dès qu'une seule lecture le touche."""
    client = browser()
    for name, pattern in ROUTES:
        if getattr(pattern.callback, READS_ANONYMOUS_BODY, False):
            continue
        kwargs = {key: _sample(conv) for key, conv in pattern.pattern.converters.items()}
        expected = 405 if name in EXPECTED_PUBLIC else 302
        assert send_unread(client, reverse(name, kwargs=kwargs)).status_code == expected, name


def test_mixed_policy_only_opens_files():
    """« office_or_field » sert seulement à ouvrir une pièce jointe ou la vignette d'une photo
    (D-147) et le fichier d'un document de la rubrique (lot F8) ; le filtre par objet décide.
    Les photos et documents d'un chantier sont passés à « worksite » (lot F11, T030) : la
    seule réécriture de ce contrat (R8)."""
    mixed = {name for name, p in ROUTES if p.callback.access_policy == "office_or_field"}
    assert mixed == {
        "attachments:serve",
        "attachments:photo_open",  # la photo en grand (D-679)
        "attachments:thumb",
        "documents:file",
    }


def test_worksite_policy_opens_only_the_worksite_files():
    """« worksite » (lot F11, D-306) : les fichiers d'un chantier, pour le bureau, le terrain
    et le sous-traitant ; la vue décide par l'objet (chantier visible, document montré)."""
    files = {name for name, p in ROUTES if p.callback.access_policy == "worksite"}
    assert files == {
        "worksites:photo",
        "worksites:photo_open",  # la photo en grand (D-679)
        "worksites:photo_thumb",
        "worksites:document_file",
    }


def test_subcontractor_policy_opens_only_his_pages():
    """« subcontractor » (lot F11, D-306) : l'accueil du sous-traitant et l'annonce de la fin
    d'une de ses étapes (T035)."""
    own = {name for name, p in ROUTES if p.callback.access_policy == "subcontractor"}
    assert own == {"subcontractors:home", "worksites:step_announce"}


@pytest.mark.django_db
def test_only_the_tracker_and_the_import_uploads_skip_the_csrf_middleware():
    """Lot F12 (revue D7) : la réception des positions des traceurs, publique et POST seule,
    est la seule vue sans jeton CSRF. Lot F15 (D-346, revue R1) : les deux envois de l'import
    sautent le contrôle du middleware le temps de poser le gestionnaire d'envoi en mémoire,
    puis ``csrf_protect`` contrôle le jeton (tests/tables/test_import_views.py)."""
    exempt = {name for name, p in ROUTES if getattr(p.callback, "csrf_exempt", False)}
    assert exempt == {"fleet:tracker", "tables:import_check", "tables:import_run"}
    tracker = reverse("fleet:tracker")
    assert Client().get(tracker).status_code == 405
    assert Client().head(tracker).status_code == 405


def test_unknown_policy_is_rejected():
    with pytest.raises(ValueError, match="inconnue"):
        access_policy("tout-le-monde")
