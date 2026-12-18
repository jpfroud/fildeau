"""Aucun secret ni code dans les journaux, le journal d'audit, les sessions ni les adresses.

Critère du backlog T2 : « aucun secret n'apparaît dans un journal ». Les codes de
l'application (6 chiffres) sont cherchés comme nombres entiers, pas à l'intérieur d'une date.
"""

import logging
import re

import pytest
from django.contrib.sessions.models import Session
from django.test import Client
from django.views.debug import SafeExceptionReporterFilter

from apps.accounts import two_factor
from apps.core.models import AuditEntry
from tests.accounts.conftest import (
    CODE_URL,
    RECOVERY_URL,
    REPLACE_URL,
    TWO_FACTOR_URL,
    code_for,
    pending_secret,
)
from tests.conftest import PASSWORD, post_login

pytestmark = pytest.mark.django_db


def _everything_kept(caplog, locations) -> str:
    journal = [
        " ".join((e.action, e.object_id, e.field, e.old_value, e.new_value))
        for e in AuditEntry.objects.all()
    ]
    sessions = [str(s.get_decoded()) for s in Session.objects.all()]
    return "\n".join([caplog.text, *journal, *sessions, *locations])


def test_full_journey_leaves_no_secret_or_code_behind(caplog, clock, login_client, bureau):
    caplog.set_level(logging.DEBUG)
    locations = []
    client = login_client(bureau)
    client.get(TWO_FACTOR_URL)
    secret = pending_secret(bureau)
    client.post(TWO_FACTOR_URL, {"action": "activate", "code": "000000"})
    first = code_for(secret)
    codes = client.post(TWO_FACTOR_URL, {"action": "activate", "code": first}).context["codes"]
    client.post("/deconnexion/")

    clock.advance(30)
    login = Client()
    locations.append(post_login(login, "bureau.test", PASSWORD).url)
    login.post(CODE_URL, {"code": "111111"})
    second = code_for(secret)
    locations.append(login.post(CODE_URL, {"code": second, "remember": "on"}).url)
    login.post("/deconnexion/")

    rescue = Client()
    post_login(rescue, "bureau.test", PASSWORD)
    locations.append(rescue.post(RECOVERY_URL, {"code": codes[0]}).url)
    # Session sans code récent : la confirmation est demandée, ici avec un code de secours.
    confirm = login_client(bureau).post(REPLACE_URL, {"action": "confirm", "code": codes[1]})
    locations.append(confirm.url)

    kept = _everything_kept(caplog, locations)
    assert AuditEntry.objects.filter(action="account.2fa_enabled").exists()
    for value in (secret, two_factor.group_key(secret), secret[:16]):
        assert value not in kept
    for code in codes:
        assert code not in kept and code.replace("-", "") not in kept
    for code in (first, second):
        assert not re.search(rf"(?<![\d.]){code}(?!\d)", kept)


def test_error_reports_hide_the_codes(enroll, bureau, login_client):
    enroll(bureau)
    client = Client()
    post_login(client, "bureau.test", PASSWORD)
    for url in (CODE_URL, RECOVERY_URL):
        request = client.post(url, {"code": "123456"}).wsgi_request
        cleaned = SafeExceptionReporterFilter().get_post_parameters(request)
        assert cleaned["code"] != "123456"
    request = login_client(bureau).post(REPLACE_URL, {"action": "confirm", "code": "123456"})
    cleaned = SafeExceptionReporterFilter().get_post_parameters(request.wsgi_request)
    assert cleaned["code"] != "123456"


def test_secret_is_never_in_an_address(login_client, technicien):
    response = login_client(technicien).get(TWO_FACTOR_URL)
    secret = pending_secret(technicien)
    assert secret not in response.wsgi_request.get_full_path()
    assert "?" not in response.wsgi_request.get_full_path()
