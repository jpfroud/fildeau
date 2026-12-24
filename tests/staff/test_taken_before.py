"""Recette P50-6 (D-790) : « Déjà pris avant Fildeau » dans les droits annuels, pour une
entreprise qui commence avec Fildeau en cours d'année : compté dans « Pris », retiré du solde,
0 par défaut. Données fictives seulement.
"""

import html
import re
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.staff import balance, leave
from apps.staff.models import LeaveEntitlement

pytestmark = pytest.mark.django_db

RIGHTS = "/conges/droits/"


def _text(response) -> str:
    main = response.content.decode().split("<main", 1)[1]
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", main)).replace("\xa0", " ").split())


def test_days_taken_before_count_in_taken_and_leave_the_balance(direction, technicien):
    assert leave.save_entitlement(
        technicien, 2026, Decimal("25"), Decimal("0"), Decimal("6.5"), actor=direction
    )
    found = balance.balance(technicien.pk, 2026)
    assert (found.available, found.taken, found.remaining, found.before) == (
        Decimal("25"),
        Decimal("6.5"),
        Decimal("18.5"),
        Decimal("6.5"),
    )
    assert not leave.save_entitlement(
        technicien, 2026, Decimal("25"), Decimal("0"), Decimal("6.5"), actor=direction
    )
    entry = AuditEntry.objects.get(action="leave.entitlement")
    assert (entry.old_value, entry.new_value) == ("", "25/0/6.5")
    with pytest.raises(ValidationError):
        leave.save_entitlement(
            technicien, 2026, Decimal("25"), Decimal("0"), Decimal("0.25"), actor=direction
        )


def test_zero_by_default_and_the_journal_keeps_its_old_form(direction, technicien):
    assert leave.save_entitlement(technicien, 2026, Decimal("20"), Decimal("1"), actor=direction)
    assert LeaveEntitlement.objects.get().taken_before == 0
    assert AuditEntry.objects.get(action="leave.entitlement").new_value == "20/1"
    assert balance.balance(technicien.pk, 2026).before == 0


def test_the_employee_page_takes_it_with_its_help(login_client, direction, technicien):
    client = login_client(direction)
    url = reverse("staff:entitlement", args=[technicien.pk])
    page = client.get(reverse("staff:employee_leave", args=[technicien.pk]), {"annee": 2026})
    assert "Déjà pris avant Fildeau (jours)" in _text(page)
    assert "commence avec Fildeau en cours d'année" in _text(page)
    response = client.post(
        url, {"year": "2026", "days": "25", "carryover": "0", "taken_before": "3.5"}
    )
    shown = _text(client.get(response.url))
    assert "dont 3,5 jours avant Fildeau" in shown
    assert LeaveEntitlement.objects.get().taken_before == Decimal("3.5")
    response = client.post(
        url, {"year": "2026", "days": "25", "carryover": "0", "taken_before": "-1"}
    )
    assert response.status_code == 200 and LeaveEntitlement.objects.get().taken_before == 3.5


def test_the_team_rights_page_takes_it_on_each_line(
    login_client, direction, technicien, technicien_b
):
    client = login_client(direction)
    page = client.get(RIGHTS, {"annee": 2027})
    assert "Déjà pris avant Fildeau" in _text(page)
    assert f'name="e{technicien.pk}-taken_before"' in page.content.decode()
    response = client.post(
        RIGHTS,
        {
            "year": "2027",
            f"e{technicien.pk}-days": "25",
            f"e{technicien.pk}-carryover": "",
            f"e{technicien.pk}-taken_before": "4",
            f"e{technicien_b.pk}-days": "20",
        },
    )
    assert response.status_code == 302
    rows = {row.employee: row.taken_before for row in LeaveEntitlement.objects.all()}
    assert rows == {technicien: 4, technicien_b: 0}
    assert balance.balance(technicien.pk, 2027).remaining == Decimal("21")


def test_days_taken_before_need_the_yearly_right_of_the_same_line(
    login_client, direction, technicien
):
    """Un solde se calcule depuis un droit : sans lui, la ligne le demande et rien n'est écrit."""
    response = login_client(direction).post(
        RIGHTS, {"year": "2027", f"e{technicien.pk}-taken_before": "4"}
    )
    assert "Écrivez le droit annuel (0 s'il n'y en a pas)." in _text(response)
    assert not LeaveEntitlement.objects.exists()


def test_the_employee_reads_it_and_never_writes_it(login_client, direction, technicien):
    leave.save_entitlement(technicien, 2026, Decimal("25"), 0, Decimal("6.5"), actor=direction)
    client = login_client(technicien)
    page = client.get(reverse("staff:my_leave"), {"annee": 2026})
    assert "Pris : dont 6,5 jours avant Fildeau." in _text(page)
    assert "taken_before" not in page.content.decode()
    url = reverse("staff:entitlement", args=[technicien.pk])
    data = {"year": "2026", "days": "25", "carryover": "0", "taken_before": "0"}
    assert client.post(url, data).status_code == 403
    assert LeaveEntitlement.objects.get().taken_before == Decimal("6.5")
