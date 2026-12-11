"""Inventaire des routes : accès refusé par défaut (FR-001, lacune 4, revue D9)."""

import pytest
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from apps.core.policies import POLICIES, access_policy

EXPECTED_PUBLIC = {"accounts:login", "healthz"}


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
    kwargs = dict.fromkeys(pattern.pattern.converters, 1)
    url = reverse(name, kwargs=kwargs)
    for method in ("get", "post"):
        response = getattr(Client(), method)(url)
        assert response.status_code == 302, (name, method)
        assert response.url.startswith("/connexion/?next="), (name, method)


def test_unknown_policy_is_rejected():
    with pytest.raises(ValueError, match="inconnue"):
        access_policy("tout-le-monde")
