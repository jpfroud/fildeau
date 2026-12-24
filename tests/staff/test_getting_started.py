"""« À faire pour démarrer » (cahier de recette, partie 5 ; V16, D-532 ; D-720 et D-721).

Une carte en haut du tableau de bord de la Direction, au bureau et au téléphone : seulement ce
qui manque encore, une ligne et un lien chacun, dans l'ordre de la mise en route ; elle disparaît
d'elle-même quand tout est fait (ni bouton pour la masquer, ni migration). Le Bureau et le
terrain ne la voient jamais. Chaque ligne ouvre l'écran à remplir ; un réglage ouvert depuis la
liste, puis enregistré, propose le point suivant et le retour à la liste.
"""

import html
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts import two_factor
from apps.accounts.models import TwoFactor
from apps.core.models import SiteSettings, WorkingDay
from apps.notifications.models import Device
from apps.staff import getting_started
from apps.staff.models import LeaveEntitlement, StaffSettings
from tests.accounts.conftest import TWO_FACTOR_URL, code_for, pending_secret

pytestmark = pytest.mark.django_db

CARD = 'class="card start-card"'
STRIP = 'class="start-next"'
LINES = [
    ("Saisir le nom de l'entreprise", "entreprise", reverse("site_settings")),
    ("Régler les horaires de l'entreprise", "horaires", reverse("working_hours")),
    ("Choisir le canton des jours fériés", "canton", reverse("staff:holidays")),
    ("Ajouter le premier employé de terrain", "employe", reverse("staff:new")),
    ("Saisir les droits de vacances", "droits", reverse("staff:entitlements")),
    (
        "Confirmer que les absences sont tenues dans Fildeau",
        "absences",
        reverse("working_hours") + "#id_absences_tracked",
    ),
]


def _start(key: str) -> str:
    return reverse("staff:start_step", args=[key])


def _empty_base():
    SiteSettings.objects.all().delete()
    WorkingDay.objects.all().delete()
    StaffSettings.objects.all().delete()
    LeaveEntitlement.objects.all().delete()


def _home(client) -> str:
    return client.get(reverse("home")).content.decode()


def _strip(response) -> str:
    """Ce qui est proposé sous le message d'un enregistrement, comme on le lit ; vide sans rien."""
    page = html.unescape(response.content.decode()).replace("\u00a0", " ")
    if STRIP not in page:
        return ""
    strip = page[page.index(STRIP) :]
    return strip[: strip.index("</nav>")]


def _name_the_company(client):
    return client.post(
        reverse("site_settings"), {"company_name": "Exemple Sanitaire SA"}, follow=True
    )


def _ready(employee) -> None:
    """L'employé du terrain s'est connecté et a activé ses alertes (constat P50-2)."""
    employee.last_login = timezone.now()
    employee.save(update_fields=["last_login"])
    Device.objects.create(
        user=employee,
        endpoint=f"https://fcm.googleapis.com/fcm/send/appareil-fictif-{employee.pk}",
        p256dh="BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
        auth="A" * 22,
        name="Chrome sur Android",
    )


def _everything_set(employee, direction) -> None:
    SiteSettings.objects.update_or_create(
        pk=1, defaults={"company_name": "Exemple Sanitaire SA", "absences_tracked": True}
    )
    WorkingDay.objects.get_or_create(weekday=0)
    StaffSettings.objects.update_or_create(pk=1, defaults={"canton": "GE"})
    LeaveEntitlement.objects.create(
        employee=employee, year=2026, days=Decimal("25"), updated_by=direction
    )
    _ready(employee)


def test_the_direction_sees_what_is_missing_in_order_with_a_link(login_client, direction):
    _empty_base()
    page = _home(login_client(direction))
    # Au bureau et au téléphone (les deux mises en page sont dans la page).
    assert page.count(CARD) == 2
    card = page[page.index(CARD) :]
    card = card[: card.index("</section>")]
    escaped = [(text.replace("'", "&#x27;"), key) for text, key, _url in LINES]
    found = [card.index(f'href="{_start(key)}">{text}</a>') for text, key in escaped]
    assert found == sorted(found)
    assert "Bientôt" not in page


@pytest.mark.parametrize(("key", "url"), [(key, url) for _text, key, url in LINES])
def test_each_line_opens_the_screen_to_fill_in(login_client, direction, key, url):
    """P50-4 : « Saisir les droits » ouvrait les congés, « Ajouter le premier employé » la liste."""
    client = login_client(direction)
    assert client.get(_start(key)).url == url
    assert '<form method="post"' in client.get(url).content.decode()


def test_an_unknown_line_is_not_found(login_client, direction):
    client = login_client(direction)
    assert client.get(_start("autre-chose")).status_code == 404
    assert client.post(_start("entreprise")).status_code == 405


@pytest.mark.parametrize("reader", ["bureau", "technicien"])
def test_only_the_direction_follows_the_list(request, login_client, reader):
    client = login_client(request.getfixturevalue(reader))
    assert client.get(_start("entreprise")).status_code == 403


def test_a_setting_saved_from_the_list_offers_the_next_one_and_the_way_back(
    login_client, direction
):
    """P50-5 : après « Réglages enregistrés. », il fallait penser à revenir à l'accueil."""
    _empty_base()
    client = login_client(direction)
    opened = client.get(_start("entreprise"), follow=True)
    assert STRIP not in opened.content.decode()  # rien n'est encore enregistré
    strip = _strip(_name_the_company(client))
    assert (
        f'href="{_start("horaires")}">Suivant : régler les horaires de l\'entreprise</a>' in strip
    )
    assert f'href="{reverse("home")}">Revenir à la liste</a>' in strip


def test_the_next_one_comes_after_it_then_the_list_starts_again(
    login_client, direction, technicien
):
    """Le canton choisi en premier : « Saisir les droits », plus bas, puis, tout le reste fait, le
    premier point laissé de côté."""
    _empty_base()
    WorkingDay.objects.create(weekday=0)
    client = login_client(direction)
    client.get(_start("canton"))
    holidays = {"canton": "GE"}
    saved = client.post(reverse("staff:holidays"), holidays, follow=True)
    assert "Suivant : saisir les droits de vacances" in _strip(saved)
    LeaveEntitlement.objects.create(
        employee=technicien, year=2026, days=Decimal("25"), updated_by=direction
    )
    _ready(technicien)
    SiteSettings.objects.create(pk=1, absences_tracked=True)
    StaffSettings.objects.all().delete()
    saved = client.post(reverse("staff:holidays"), holidays, follow=True)
    assert "Suivant : saisir le nom de l'entreprise" in _strip(saved)


def test_the_first_employee_then_the_rights(login_client, direction):
    """L'employé ajouté mène à sa fiche : la suite se lit là, et nulle part ailleurs."""
    _empty_base()
    client = login_client(direction)
    client.get(_start("employe"))
    password = "Provisoire-Vanne-2026!"
    person = {
        "first_name": "Alex",
        "last_name": "Exemple",
        "role": "technicien",
        "username": "",
        "password1": password,
        "password2": password,
    }
    added = client.post(reverse("staff:new"), person, follow=True)
    assert added.resolver_match.view_name == "staff:detail"
    assert "Suivant : saisir les droits de vacances" in _strip(added)
    assert STRIP not in client.get(reverse("staff:list")).content.decode()


def test_the_end_of_the_list_is_said_once(login_client, direction, technicien):
    _everything_set(technicien, direction)
    SiteSettings.objects.filter(pk=1).update(company_name="")
    client = login_client(direction)
    client.get(_start("entreprise"))
    strip = _strip(_name_the_company(client))
    assert "Tout est réglé : la liste est finie." in strip
    assert f'href="{reverse("home")}">Revenir à l\'accueil</a>' in strip and "Suivant" not in strip
    assert not _strip(_name_the_company(client))


def test_a_setting_opened_from_elsewhere_offers_nothing_more(login_client, direction):
    _empty_base()
    client = login_client(direction)
    assert not _strip(_name_the_company(client))
    # Revenue à la liste, la personne est libre : un réglage ouvert par le menu n'y ramène pas.
    client.get(_start("entreprise"))
    _home(client)
    assert not _strip(_name_the_company(client))


def test_a_reminder_alone_is_not_a_setting_saved(login_client, direction):
    """Le rappel de la double authentification se lit aussi sur ces pages, une fois par jour."""
    _empty_base()
    deadline = timezone.now() + timedelta(days=6)
    TwoFactor.objects.create(user=direction, deadline=deadline)
    client = login_client(direction)
    session = client.session
    two_factor.mark_deadline(session, deadline)
    session.save()
    opened = client.get(_start("entreprise"), follow=True)
    assert "Activez la double authentification avant le" in opened.content.decode()
    assert not _strip(opened)


def test_the_recovery_codes_are_noted_before_anything_else(login_client, direction):
    """Montrés une seule fois : rien n'invite à quitter leur page avant de les avoir notés."""
    _empty_base()
    TwoFactor.objects.create(user=direction, deadline=timezone.now() + timedelta(days=6))
    client = login_client(direction)
    client.get(_start("double-authentification"), follow=True)
    code = code_for(pending_secret(direction))
    shown = client.post(TWO_FACTOR_URL, {"action": "activate", "code": code})
    assert "Double authentification activée." in shown.content.decode()
    assert not _strip(shown)


def test_another_app_adds_its_line_at_the_end(login_client, direction, monkeypatch):
    monkeypatch.setattr(getting_started, "_registered", [])
    step = getting_started.Step("essai", "staff:list", lambda facts: "Un point de plus")
    getting_started.register(step)
    getting_started.register(step)
    _empty_base()
    client = login_client(direction)
    page = _home(client)
    line = f'href="{_start("essai")}">Un point de plus</a>'
    assert page.count(line) == 2  # au bureau et au téléphone
    assert page.index(line) > page.index("Confirmer que les absences")
    assert client.get(_start("essai")).url == reverse("staff:list")


def test_the_card_shrinks_then_goes_away_once_everything_is_set(
    login_client, direction, technicien
):
    _empty_base()
    client = login_client(direction)
    SiteSettings.objects.create(pk=1, company_name="Exemple Sanitaire SA")
    WorkingDay.objects.create(weekday=0)
    StaffSettings.objects.create(pk=1, canton="GE")
    page = _home(client)
    for text, _key, _url in LINES[:4]:
        assert text.replace("'", "&#x27;") not in page
    assert "Saisir les droits de vacances" in page
    LeaveEntitlement.objects.create(
        employee=technicien, year=2026, days=Decimal("25"), updated_by=direction
    )
    _ready(technicien)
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
    line = f"authentification avant le\u00a0{timezone.localtime(deadline):%d.%m}</a>"
    assert page.count(line) == 2
    assert page.index(line) < page.index("Saisir le nom de l&#x27;entreprise")
    TwoFactor.objects.filter(user=direction).update(
        deadline=None, secret="jeton-fictif", confirmed_at=timezone.now()
    )
    assert "Activer votre double authentification" not in _home(client)


@pytest.mark.parametrize(
    ("reader", "line", "notice"), [("direction", 2, 0), ("bureau", 0, 2), ("technicien", 0, 0)]
)
def test_the_two_factor_deadline_is_said_once_on_the_home_page(
    request, login_client, reader, line, notice
):
    """La Direction le lit en tête de la liste, sans l'avis du haut qui disait la même chose ; le
    bureau, qui n'a pas la liste, garde l'avis (D-720) ; le terrain n'a rien à activer. Deux fois
    dans la page : la mise en page du bureau et celle du téléphone. Lu là, il ne revient pas le
    même jour sur la page suivante."""
    user = request.getfixturevalue(reader)
    deadline = timezone.now() + timedelta(days=6)
    TwoFactor.objects.create(user=user, deadline=deadline)
    client = login_client(user)
    session = client.session
    two_factor.mark_deadline(session, deadline)
    session.save()
    said = "Activez la double authentification avant le"
    for _ in range(2):
        page = _home(client)
        assert page.count("Activer votre double authentification avant le") == line
        assert page.count(said) == notice
    assert said not in client.get(reverse("accounts:profile")).content.decode()


def test_only_the_two_factor_line_when_everything_else_is_set(login_client, direction, technicien):
    """Une nouvelle personne de la Direction, dans une entreprise déjà réglée : la carte revient
    avec cette seule ligne."""
    _everything_set(technicien, direction)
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
