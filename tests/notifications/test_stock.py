"""Notifications du dépôt (spec 017, US3, T023 ; FR-022 à FR-025, D-291, D-293, revue R5, R7).

La Direction est prévenue de chaque prise si le réglage est actif : une seule ligne non lue par
personne (« 3 prises au dépôt », heure remise), une alerte de l'appareil par prise, jamais pour
l'auteur. Elle est prévenue aussi d'un article qui passe à son seuil ou sous zéro, une fois par
passage, l'auteur du mouvement compris. Jamais un technicien ni le Bureau ; vers l'appareil, le
libellé seulement. Données fictives, aucun prix.
"""

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.notifications import push
from apps.notifications import services as notifications
from apps.notifications.models import (
    GROUPED,
    KINDS,
    MAX_TEXT,
    TO_STOCK_ARTICLE,
    TO_STOCK_MOVEMENTS,
    Kind,
    Notification,
)
from apps.stock import notify, services
from apps.stock.models import Movement, StockSettings
from tests import factories
from tests.locks import race
from tests.notifications.conftest import FakePushService
from tests.notifications.test_push import Phone
from tests.stock.test_concurrency import together

pytestmark = pytest.mark.django_db

NAME = "Joint d'essai 40 mm"


@pytest.fixture
def committed(django_capture_on_commit_callbacks):
    def run(action, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return action(*args, **kwargs)

    return run


@pytest.fixture
def item(bureau):
    return factories.article(bureau, name=NAME, quantity="10")


@pytest.fixture
def other_direction(make_user):
    return make_user("direction.b.test", role="direction", first_name="Hugo", last_name="Modèle")


@pytest.fixture
def field_direction(make_user):
    """Une personne de la Direction qui va aussi sur le terrain : elle peut prendre au dépôt."""
    return make_user(
        "direction.terrain.test",
        role="direction",
        is_field_worker=True,
        first_name="Lina",
        last_name="Source",
    )


def take(actor, article, quantity="2"):
    return services.take(
        actor=actor, article=article, quantity=quantity, unit=article.unit, token=uuid.uuid4()
    )


def count(actor, article, counted):
    return services.count(
        article,
        actor=actor,
        counted=Decimal(counted),
        unit=article.unit,
        seen=services.last_movement(article),
    )


def notes(kind) -> list[Notification]:
    return list(Notification.objects.filter(kind=kind).order_by("recipient_id", "pk"))


def by_pk(*users) -> list:
    return sorted(users, key=lambda user: user.pk)


# Types ----------------------------------------------------------------------------------------


def test_kinds_targets_and_device_texts():
    assert KINDS[Kind.STOCK_TAKEN].target == TO_STOCK_MOVEMENTS
    assert KINDS[Kind.STOCK_LOW].target == TO_STOCK_ARTICLE
    assert push.push_text(Kind.STOCK_TAKEN, "") == "Prise au dépôt"
    assert push.push_text(Kind.STOCK_LOW, "") == "Stock à racheter"
    assert not KINDS[Kind.STOCK_TAKEN].urgent and not KINDS[Kind.STOCK_LOW].urgent
    assert {Kind.CHAT_MESSAGE, Kind.STOCK_TAKEN} == GROUPED


# Prises ---------------------------------------------------------------------------------------


def test_every_active_direction_account_is_told_never_the_others(
    committed, technicien, bureau, direction, other_direction, make_user, item
):
    make_user("direction.partie.test", role="direction", is_active=False)
    committed(take, technicien, item)
    found = notes(Kind.STOCK_TAKEN)
    assert [note.recipient for note in found] == by_pk(direction, other_direction)
    assert {(note.text, note.count) for note in found} == {
        (f"Prise au dépôt : 2 pce {NAME} (Tom T.)", 1)
    }
    assert not Notification.objects.filter(recipient__in=[technicien, bureau]).exists()


def test_the_author_is_never_told_of_their_own_take(committed, field_direction, direction, item):
    committed(take, field_direction, item)
    assert [note.recipient for note in notes(Kind.STOCK_TAKEN)] == [direction]


def test_one_unread_line_counts_the_takes(committed, technicien, bureau, direction, item):
    elbow = factories.article(bureau, name="Coude d'essai")
    committed(take, technicien, item)
    first = Notification.objects.get(kind=Kind.STOCK_TAKEN, recipient=direction)
    earlier = first.created_at - timedelta(hours=1)
    Notification.objects.filter(pk=first.pk).update(created_at=earlier)
    committed(take, technicien, elbow, "1")
    committed(take, technicien, item, "3")
    line = Notification.objects.get(kind=Kind.STOCK_TAKEN, recipient=direction)
    assert (line.pk, line.count, line.text) == (first.pk, 3, "3 prises au dépôt")
    assert line.created_at > earlier + timedelta(minutes=30)


def test_once_read_a_new_line_starts(committed, technicien, direction, item):
    committed(take, technicien, item)
    notifications.mark_all_read(direction)
    committed(take, technicien, item)
    lines = Notification.objects.filter(kind=Kind.STOCK_TAKEN, recipient=direction)
    assert sorted((line.count, line.read_at is None) for line in lines) == [(1, False), (1, True)]


def test_the_device_gets_one_alert_per_take_with_the_label_only(
    committed, push_service, technicien, direction, item
):
    phone = Phone(direction)
    committed(take, technicien, item)
    committed(take, technicien, item)
    line = Notification.objects.get(kind=Kind.STOCK_TAKEN, recipient=direction)
    assert [phone.read(call) for call in push_service.calls] == [
        {
            "body": "Prise au dépôt",
            "url": reverse("notifications:open", args=[line.pk]),
            "tag": f"fildeau-{line.pk}-{number}",
        }
        for number in (1, 2)
    ]


def test_the_setting_off_stops_the_take_lines_not_the_alerts(
    committed, technicien, bureau, direction
):
    services.update_settings(actor=direction, notify_each_take=False)
    article = factories.article(bureau, name=NAME, quantity="6", threshold="5")
    committed(take, technicien, article, "1")
    assert notes(Kind.STOCK_TAKEN) == []
    assert [note.text for note in notes(Kind.STOCK_LOW)] == [f"À racheter : {NAME}, 5 pce"]


def test_the_text_is_cut_at_the_bell_limit(committed, bureau, direction, make_user):
    worker = make_user("technicien.long.test", role="technicien", first_name="W" + "m" * 59)
    article = factories.article(bureau, name="W" + "m" * 119)
    committed(take, worker, article)
    text = Notification.objects.get(kind=Kind.STOCK_TAKEN, recipient=direction).text
    assert len(text) == MAX_TEXT and text.startswith(f"Prise au dépôt : 2 pce W{'m' * 119} (")


def test_without_an_active_direction_the_take_is_kept(committed, technicien, direction, item):
    direction.is_active = False
    direction.save(update_fields=["is_active"])
    committed(take, technicien, item)
    assert Notification.objects.count() == 0
    assert Movement.objects.filter(article=item, actor=technicien).count() == 1


def test_an_unreachable_device_keeps_the_take(committed, push_keys, technicien, direction, item):
    Phone(direction)
    with push.use_transport(FakePushService(status=500)):
        committed(take, technicien, item)
    assert Movement.objects.filter(article=item, actor=technicien).count() == 1
    assert Notification.objects.filter(kind=Kind.STOCK_TAKEN, recipient=direction).count() == 1


# Alertes de seuil -----------------------------------------------------------------------------


def test_an_alert_goes_to_every_direction_account_author_included(
    committed, bureau, technicien, direction, other_direction
):
    article = factories.article(bureau, name=NAME, quantity="8", threshold="5")
    committed(count, direction, article, "4")
    found = notes(Kind.STOCK_LOW)
    assert [note.recipient for note in found] == by_pk(direction, other_direction)
    assert {(note.text, note.stock_article_id) for note in found} == {
        (f"À racheter : {NAME}, 4 pce", article.pk)
    }
    assert not Notification.objects.filter(recipient__in=[bureau, technicien]).exists()


def test_six_five_four_seven_five_gives_two_alerts(committed, bureau, technicien, direction):
    """SC-004 : une alerte par passage au seuil, une autre seulement après une remontée."""
    article = factories.article(bureau, name=NAME, quantity="6", threshold="5")
    committed(take, technicien, article, "1")  # 5 : alerte
    committed(take, technicien, article, "1")  # 4 : déjà en dessous
    committed(services.entry, article, actor=bureau, quantity=Decimal("3"), unit="pce")  # 7
    committed(take, technicien, article, "2")  # 5 : nouvelle alerte
    assert [note.text for note in notes(Kind.STOCK_LOW)] == [
        f"À racheter : {NAME}, 5 pce",
        f"À racheter : {NAME}, 5 pce",
    ]


def test_without_threshold_a_negative_stock_is_told_once(committed, bureau, technicien, direction):
    article = factories.article(bureau, name=NAME, quantity="1")
    committed(take, technicien, article, "2")
    committed(take, technicien, article, "1")
    assert [note.text for note in notes(Kind.STOCK_LOW)] == [f"Stock négatif : {NAME}, \u22121 pce"]


def test_a_zero_threshold_crossed_straight_below_zero_says_to_buy(
    committed, bureau, technicien, direction
):
    article = factories.article(bureau, name=NAME, quantity="2", threshold="0")
    committed(take, technicien, article, "3")
    assert [note.text for note in notes(Kind.STOCK_LOW)] == [f"À racheter : {NAME}, \u22121 pce"]


def test_already_below_the_threshold_then_negative_says_nothing(
    committed, bureau, technicien, direction
):
    article = factories.article(bureau, name=NAME, quantity="3", threshold="5")
    committed(take, technicien, article, "4")
    assert notes(Kind.STOCK_LOW) == []


def test_a_threshold_set_above_the_stock_says_nothing(committed, bureau, technicien, direction):
    article = factories.article(bureau, name=NAME, quantity="3")
    committed(
        services.update_article,
        article,
        actor=bureau,
        version=article.version,
        family=article.family,
        name=article.name,
        unit=article.unit,
        threshold=Decimal("5"),
        location="",
    )
    article.refresh_from_db()
    committed(take, technicien, article, "1")
    assert notes(Kind.STOCK_LOW) == []


def test_an_archived_article_never_alerts(committed, bureau, direction):
    article = factories.article(bureau, name=NAME, quantity="8", threshold="5")
    services.archive(article, actor=bureau)
    article.refresh_from_db()
    committed(count, direction, article, "1")
    assert notes(Kind.STOCK_LOW) == []


def test_creation_entry_and_reactivation_never_alert(committed, bureau, direction):
    family = factories.family(bureau)
    article = committed(
        services.create_article,
        actor=bureau,
        family=family,
        name=NAME,
        unit="pce",
        quantity=Decimal("0"),
        threshold=Decimal("5"),
    )
    committed(services.entry, article, actor=bureau, quantity=Decimal("1"), unit="pce")
    services.archive(article, actor=bureau)
    committed(services.reactivate, article, actor=bureau)
    assert notes(Kind.STOCK_LOW) == []


# Liens ----------------------------------------------------------------------------------------


def test_the_office_opens_the_movements_and_the_article(committed, technicien, bureau, direction):
    article = factories.article(bureau, name=NAME, quantity="6", threshold="5")
    committed(take, technicien, article, "1")
    taken = Notification.objects.get(kind=Kind.STOCK_TAKEN, recipient=direction)
    low = Notification.objects.get(kind=Kind.STOCK_LOW, recipient=direction)
    assert notifications.open_notification(direction, taken.pk)[1] == reverse("stock:movements")
    assert notifications.open_notification(direction, low.pk)[1] == reverse(
        "stock:article", args=[article.pk]
    )


@pytest.mark.parametrize("kind", [Kind.STOCK_TAKEN, Kind.STOCK_LOW])
def test_no_link_for_a_worker_nor_without_the_article(technicien, direction, item, kind):
    lost = Notification.objects.create(recipient=technicien, kind=kind, text="Texte fictif")
    lost.stock_article_id = item.pk
    lost.save(update_fields=["stock_article"])
    assert notifications.open_notification(technicien, lost.pk)[1] == ""
    gone = Notification.objects.create(recipient=direction, kind=Kind.STOCK_LOW, text="Fictif")
    assert notifications.open_notification(direction, gone.pk)[1] == ""


# Deux prises en même temps (vraies transactions) ----------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_two_takes_at_the_same_instant_make_one_line_of_two(technicien, direction):
    first = notify.Taken(actor_id=technicien.pk, text="2 pce Joint d'essai 40 mm (Tom T.)")
    second = notify.Taken(actor_id=technicien.pk, text="1 pce Coude d'essai (Tom T.)")
    race(
        lambda: notifications.notify_stock_taken(first),
        lambda: notifications.notify_stock_taken(second),
    )
    line = Notification.objects.get(kind=Kind.STOCK_TAKEN, recipient=direction)
    assert (line.count, line.text) == (2, "2 prises au dépôt")


@pytest.mark.django_db(transaction=True)
def test_two_real_takes_of_different_articles_at_once(technicien, bureau, direction):
    joint = factories.article(bureau, name=NAME)
    elbow = factories.article(bureau, name="Coude d'essai")
    together([lambda: take(technicien, joint, "1"), lambda: take(technicien, elbow, "1")])
    line = Notification.objects.get(kind=Kind.STOCK_TAKEN, recipient=direction)
    assert (line.count, line.text) == (2, "2 prises au dépôt")
    assert StockSettings.load().notify_each_take is True
