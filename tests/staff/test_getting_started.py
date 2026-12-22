"""« À faire pour démarrer » (cahier de recette, partie 5 ; V16, D-532).

Une carte en haut du tableau de bord de la Direction, au bureau et au téléphone : seulement ce
qui manque encore, une ligne et un lien chacun, dans l'ordre de la mise en route ; elle disparaît
d'elle-même quand tout est fait (ni bouton pour la masquer, ni migration). Le Bureau et le
terrain ne la voient jamais.
"""

from decimal import Decimal

import pytest
from django.urls import reverse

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


@pytest.mark.parametrize("reader", ["bureau", "technicien"])
def test_neither_the_office_nor_the_field_sees_it(request, login_client, reader):
    _empty_base()
    page = _home(login_client(request.getfixturevalue(reader)))
    assert CARD not in page and "À faire pour démarrer" not in page
