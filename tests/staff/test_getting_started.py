"""« À faire pour démarrer » (cahier de recette, partie 5 ; V16, D-532).

Une carte en haut du tableau de bord de la Direction, au bureau et au téléphone : seulement ce
qui manque encore, une ligne et un lien chacun, dans l'ordre de la mise en route ; elle disparaît
d'elle-même quand tout est fait (ni bouton pour la masquer, ni migration). Le Bureau et le
terrain ne la voient jamais.
"""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import TwoFactor
from apps.core.models import SiteSettings, WorkingDay
from apps.staff.models import LeaveEntitlement, StaffSettings

pytestmark = pytest.mark.django_db

CARD = 'class="card start-card"'
LINES = [
    ("Saisir le nom de l'entreprise", reverse("site_settings")),
    ("Régler les horaires de l'entreprise", reverse("working_hours")),
    ("Choisir le canton des jours fériés", reverse("staff:holidays")),
    ("Ajouter le premier employé de terrain", reverse("staff:list")),
    ("Saisir les droits de vacances", reverse("staff:leave")),
    (
        "Confirmer que les absences sont tenues dans Fildeau",
        reverse("working_hours") + "#id_absences_tracked",
    ),
]


def _empty_base():
    SiteSettings.objects.all().delete()
    WorkingDay.objects.all().delete()
    StaffSettings.objects.all().delete()
    LeaveEntitlement.objects.all().delete()


def _home(client) -> str:
    return client.get(reverse("home")).content.decode()


def test_the_direction_sees_what_is_missing_in_order_with_a_link(login_client, direction):
    _empty_base()
    page = _home(login_client(direction))
    # Au bureau et au téléphone (les deux mises en page sont dans la page).
    assert page.count(CARD) == 2
    card = page[page.index(CARD) :]
    card = card[: card.index("</section>")]
    escaped = [(text.replace("'", "&#x27;"), url) for text, url in LINES]
    found = [card.index(f'href="{url}">{text}</a>') for text, url in escaped]
    assert found == sorted(found)
    assert "Bientôt" not in page


def test_the_card_shrinks_then_goes_away_once_everything_is_set(
    login_client, direction, technicien
):
    _empty_base()
    client = login_client(direction)
    SiteSettings.objects.create(pk=1, company_name="Exemple Sanitaire SA")
    WorkingDay.objects.create(weekday=0)
    StaffSettings.objects.create(pk=1, canton="GE")
    page = _home(client)
    for text, _url in LINES[:4]:
        assert text.replace("'", "&#x27;") not in page
    assert "Saisir les droits de vacances" in page
    LeaveEntitlement.objects.create(
        employee=technicien, year=2026, days=Decimal("25"), updated_by=direction
    )
    SiteSettings.objects.filter(pk=1).update(absences_tracked=True)
    page = _home(client)
    assert CARD not in page and "À faire pour démarrer" not in page


def test_the_two_factor_deadline_of_the_reader_comes_first(login_client, direction):
    """P50-3 (D-720) : sept jours pour l'activer, puis plus rien d'autre ne s'ouvre ; la liste de
    la mise en route la demande donc en premier, avec sa date. Celle d'une autre personne n'y est
    pas, et la ligne part dès qu'elle est active."""
    _empty_base()
    deadline = timezone.now() + timedelta(days=6)
    TwoFactor.objects.create(user=direction, deadline=deadline)
    client = login_client(direction)
    page = _home(client)
    line = (
        f"Activer votre double authentification avant le {timezone.localtime(deadline):%d.%m}</a>"
    )
    assert page.count(line) == 2
    assert page.index(line) < page.index("Saisir le nom de l&#x27;entreprise")
    TwoFactor.objects.filter(user=direction).update(
        deadline=None, secret="jeton-fictif", confirmed_at=timezone.now()
    )
    assert "Activer votre double authentification" not in _home(client)


def test_only_the_two_factor_line_when_everything_else_is_set(login_client, direction, technicien):
    """Une nouvelle personne de la Direction, dans une entreprise déjà réglée : la carte revient
    avec cette seule ligne."""
    SiteSettings.objects.update_or_create(
        pk=1, defaults={"company_name": "Exemple Sanitaire SA", "absences_tracked": True}
    )
    WorkingDay.objects.get_or_create(weekday=0)
    StaffSettings.objects.update_or_create(pk=1, defaults={"canton": "GE"})
    LeaveEntitlement.objects.create(
        employee=technicien, year=2026, days=Decimal("25"), updated_by=direction
    )
    client = login_client(direction)
    assert CARD not in _home(client)
    TwoFactor.objects.create(user=direction, deadline=timezone.now() + timedelta(days=6))
    page = _home(client)
    card = page[page.index(CARD) :]
    card = card[: card.index("</section>")]
    assert card.count("<li>") == 1 and "Activer votre double authentification" in card


@pytest.mark.parametrize("reader", ["bureau", "technicien"])
def test_neither_the_office_nor_the_field_sees_it(request, login_client, reader):
    _empty_base()
    page = _home(login_client(request.getfixturevalue(reader)))
    assert CARD not in page and "À faire pour démarrer" not in page
