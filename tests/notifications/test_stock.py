"""Notifications du dépôt (spec 017, US3, T023 ; FR-022 à FR-025, D-291, D-293, revue R5, R7).

La Direction est prévenue de chaque prise si le réglage est actif : une seule ligne non lue par
personne (« 3 prises au dépôt », heure remise), une alerte de l'appareil par prise, jamais pour
l'auteur. Une prise annulée se lit comme annulée dans la ligne qui l'annonçait (D-686). Elle est
prévenue aussi d'un article qui passe à son seuil ou sous zéro, une fois par passage, l'auteur du
mouvement compris : une seule ligne non lue par article, qui dit toujours ce qu'il en reste
maintenant (D-687). Jamais un technicien ni le Bureau ; vers l'appareil, le libellé seulement.
Données fictives, aucun prix.
"""

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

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


def cancel(result) -> Movement:
    """La personne annule sa prise, le jour même."""
    return services.cancel_take(result.movement.pk, actor=result.movement.actor)


def update(actor, article, **changes):
    article.refresh_from_db()
    values = {
        "family": article.family,
        "name": article.name,
        "unit": article.unit,
        "threshold": article.threshold,
        "location": article.location,
    }
    return services.update_article(
        article, actor=actor, version=article.version, **(values | changes)
    )


def notes(kind) -> list[Notification]:
    return list(Notification.objects.filter(kind=kind).order_by("recipient_id", "pk"))


def read_and_text(kind) -> list[tuple[bool, str]]:
    """Chaque ligne, de la plus ancienne à la plus récente : lue ou non, et son texte."""
    found = Notification.objects.filter(kind=kind).order_by("pk")
    return [(note.is_read, note.text) for note in found]


def by_pk(*users) -> list:
    return sorted(users, key=lambda user: user.pk)


# Types ----------------------------------------------------------------------------------------


def test_kinds_targets_and_device_texts():
    assert KINDS[Kind.STOCK_TAKEN].target == TO_STOCK_MOVEMENTS
    assert KINDS[Kind.STOCK_LOW].target == TO_STOCK_ARTICLE
    assert push.push_text(Kind.STOCK_TAKEN, "") == "Prise au dépôt"
    assert push.push_text(Kind.STOCK_LOW, "") == "Stock à racheter"
    assert not KINDS[Kind.STOCK_TAKEN].urgent and not KINDS[Kind.STOCK_LOW].urgent
    assert {Kind.CHAT_MESSAGE, Kind.STOCK_TAKEN, Kind.STOCK_LOW} == GROUPED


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
    assert [note.text for note in notes(Kind.STOCK_LOW)] == [
        f"À racheter : {NAME}, il en reste 5 (seuil 5)"
    ]


def test_the_text_is_cut_at_the_bell_limit(committed, bureau, direction, make_user):
    worker = make_user("technicien.long.test", role="technicien", first_name="W" + "m" * 59)
    article = factories.article(bureau, name="W" + "m" * 119)
    committed(take, worker, article)
    text = Notification.objects.get(kind=Kind.STOCK_TAKEN, recipient=direction).text
    assert len(text) == MAX_TEXT and text.startswith(f"Prise au dépôt : 2 pce W{'m' * 119} (")


def test_a_cancelled_take_is_told_by_its_own_line(
    committed, push_service, technicien, direction, item
):
    """La ligne qui annonçait la prise la dit annulée et ne compte plus dans la pastille : ni
    nouvelle alerte, ni nouvelle heure (D-686)."""
    Phone(direction)
    result = committed(take, technicien, item)
    line = Notification.objects.get(kind=Kind.STOCK_TAKEN, recipient=direction)
    committed(cancel, result)
    after = Notification.objects.get(kind=Kind.STOCK_TAKEN, recipient=direction)
    assert after.text == f"Prise au dépôt annulée : 2 pce {NAME} (Tom T.)"
    assert (after.pk, after.created_at, after.count) == (line.pk, line.created_at, 1)
    assert after.is_read and notifications.unread_count(direction) == 0
    assert len(push_service.calls) == 1


def test_a_grouped_line_never_counts_a_cancelled_take(committed, technicien, direction, item):
    results = [committed(take, technicien, item, quantity) for quantity in ("1", "2", "3")]
    line = Notification.objects.get(kind=Kind.STOCK_TAKEN, recipient=direction)
    assert line.text == "3 prises au dépôt"
    for result, text in zip(
        results,
        (
            "2 prises au dépôt, et 1 annulée",
            "1 prise au dépôt, et 2 annulées",
            "3 prises au dépôt annulées",
        ),
        strict=True,
    ):
        assert not line.is_read
        committed(cancel, result)
        line.refresh_from_db()
        assert line.text == text
    assert line.is_read


def test_a_take_after_a_cancelled_one_keeps_both_in_the_line(
    committed, technicien, direction, item
):
    first, second = (committed(take, technicien, item) for _ in range(2))
    committed(cancel, first)
    committed(take, technicien, item)
    assert [note.text for note in notes(Kind.STOCK_TAKEN)] == ["2 prises au dépôt, et 1 annulée"]
    committed(cancel, second)
    assert [note.text for note in notes(Kind.STOCK_TAKEN)] == ["1 prise au dépôt, et 2 annulées"]


def test_a_line_already_read_says_it_too(committed, technicien, direction, item):
    """Lue le matin, la ligne reste dans la liste : elle ne ment pas le soir."""
    first = committed(take, technicien, item)
    notifications.mark_all_read(direction)
    committed(take, technicien, item, "3")
    committed(cancel, first)
    assert read_and_text(Kind.STOCK_TAKEN) == [
        (True, f"Prise au dépôt annulée : 2 pce {NAME} (Tom T.)"),
        (False, f"Prise au dépôt : 3 pce {NAME} (Tom T.)"),
    ]


def test_a_cancelled_take_nobody_was_told_of_changes_no_line(
    committed, technicien, direction, item
):
    """Une prise faite pendant que le réglage était coupé n'est dans aucune ligne : l'annuler ne
    touche pas celle d'une autre prise. Couper le réglage n'empêche pas une ligne de dire vrai."""
    services.update_settings(actor=direction, notify_each_take=False)
    silent = committed(take, technicien, item)
    services.update_settings(actor=direction, notify_each_take=True)
    told = committed(take, technicien, item, "3")
    committed(cancel, silent)
    assert [note.text for note in notes(Kind.STOCK_TAKEN)] == [
        f"Prise au dépôt : 3 pce {NAME} (Tom T.)"
    ]
    services.update_settings(actor=direction, notify_each_take=False)
    committed(cancel, told)
    assert [note.text for note in notes(Kind.STOCK_TAKEN)] == [
        f"Prise au dépôt annulée : 3 pce {NAME} (Tom T.)"
    ]


def test_the_nightly_purge_counts_the_lines_only(committed, technicien, direction, item):
    """Une ligne garde les prises qu'elle annonce : elles partent avec elle, sans être comptées
    comme des notifications."""
    for _ in range(3):
        committed(take, technicien, item)
    Notification.objects.update(created_at=timezone.now() - timedelta(days=91))
    assert notifications.purge() == "Notifications effacées : 1 ; appareils retirés : 0."
    assert Movement.objects.filter(article=item, actor=technicien).count() == 3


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
        (f"À racheter : {NAME}, il en reste 4 (seuil 5)", article.pk)
    }
    assert not Notification.objects.filter(recipient__in=[bureau, technicien]).exists()


def test_six_five_four_seven_five_gives_two_alerts(
    committed, push_service, bureau, technicien, direction
):
    """SC-004 : une alerte par passage au seuil, une autre seulement après une remontée. La ligne
    non lue dit à chaque fois ce qu'il en reste ; livré, l'article n'y est plus à racheter et ne
    compte plus dans la pastille (D-687)."""
    services.update_settings(actor=direction, notify_each_take=False)
    phone = Phone(direction)
    article = factories.article(bureau, name=NAME, quantity="6", threshold="5")
    committed(take, technicien, article, "1")  # 5 : alerte
    assert read_and_text(Kind.STOCK_LOW) == [
        (False, f"À racheter : {NAME}, il en reste 5 (seuil 5)")
    ]
    committed(take, technicien, article, "1")  # 4 : déjà en dessous, la ligne suit
    assert read_and_text(Kind.STOCK_LOW) == [
        (False, f"À racheter : {NAME}, il en reste 4 (seuil 5)")
    ]
    committed(services.entry, article, actor=bureau, quantity=Decimal("3"), unit="pce")  # 7
    delivered = (True, f"Stock suffisant : {NAME}, il en reste 7 (seuil 5)")
    assert read_and_text(Kind.STOCK_LOW) == [delivered]
    assert notifications.unread_count(direction) == 0
    committed(take, technicien, article, "2")  # 5 : nouvelle alerte, nouvelle ligne
    assert read_and_text(Kind.STOCK_LOW) == [
        delivered,
        (False, f"À racheter : {NAME}, il en reste 5 (seuil 5)"),
    ]
    assert [phone.read(call)["body"] for call in push_service.calls] == ["Stock à racheter"] * 2


def test_the_line_follows_a_cancelled_take_a_count_and_the_article_itself(
    committed, push_service, bureau, technicien, direction
):
    """Tout ce qui change l'article se lit dans la ligne non lue, sans nouvelle alerte ni nouvelle
    heure : une prise annulée, un inventaire, son nom, son unité, son seuil (D-687)."""
    services.update_settings(actor=direction, notify_each_take=False)
    Phone(direction)
    article = factories.article(bureau, name=NAME, quantity="10", threshold="8")
    committed(take, technicien, article, "2")
    line = Notification.objects.get(kind=Kind.STOCK_LOW)
    second = committed(take, technicien, article, "3")

    def text() -> str:
        found = Notification.objects.get(kind=Kind.STOCK_LOW)
        assert (found.pk, found.created_at, found.count) == (line.pk, line.created_at, 1)
        assert not found.is_read
        return found.text

    assert text() == f"À racheter : {NAME}, il en reste 5 (seuil 8)"
    committed(cancel, second)
    assert text() == f"À racheter : {NAME}, il en reste 8 (seuil 8)"
    committed(count, bureau, article, "1")
    assert text() == f"À racheter : {NAME}, il en reste 1 (seuil 8)"
    committed(count, bureau, article, "0")
    assert text() == f"À racheter : {NAME}, il n'en reste plus (seuil 8)"
    committed(update, bureau, article, name="Joint corrigé", threshold=Decimal("4"))
    assert text() == "À racheter : Joint corrigé, il n'en reste plus (seuil 4)"
    assert len(push_service.calls) == 1


def test_an_archived_article_is_no_longer_to_buy(committed, bureau, technicien, direction):
    article = factories.article(bureau, name=NAME, quantity="6", threshold="5")
    committed(take, technicien, article, "1")
    article.refresh_from_db()
    committed(services.archive, article, actor=bureau)
    assert read_and_text(Kind.STOCK_LOW) == [(True, f"Article archivé : {NAME}")]


def test_only_the_unread_line_of_this_article_changes(
    committed, bureau, technicien, direction, other_direction
):
    """Une ligne lue garde ce qu'elle disait ce jour-là ; celle d'un autre article n'est pas
    touchée."""
    article = factories.article(bureau, name=NAME, quantity="6", threshold="5")
    elbow = factories.article(bureau, name="Coude d'essai", quantity="6", threshold="5")
    committed(take, technicien, article, "1")
    committed(take, technicien, elbow, "1")
    notifications.mark_all_read(direction)
    committed(take, technicien, article, "2")
    before, now = f"{NAME}, il en reste 5 (seuil 5)", f"{NAME}, il en reste 3 (seuil 5)"
    lines = {
        (note.recipient_id, note.stock_article_id): note.text for note in notes(Kind.STOCK_LOW)
    }
    assert lines == {
        (direction.pk, article.pk): f"À racheter : {before}",
        (other_direction.pk, article.pk): f"À racheter : {now}",
        (direction.pk, elbow.pk): "À racheter : Coude d'essai, il en reste 5 (seuil 5)",
        (other_direction.pk, elbow.pk): "À racheter : Coude d'essai, il en reste 5 (seuil 5)",
    }


def test_without_threshold_a_negative_stock_is_told_once(committed, bureau, technicien, direction):
    article = factories.article(bureau, name=NAME, quantity="1")
    committed(take, technicien, article, "2")
    assert read_and_text(Kind.STOCK_LOW) == [(False, f"Stock négatif : {NAME}, \u22121 pce")]
    committed(take, technicien, article, "1")
    assert read_and_text(Kind.STOCK_LOW) == [(False, f"Stock négatif : {NAME}, \u22122 pce")]
    committed(services.entry, article, actor=bureau, quantity=Decimal("5"), unit="pce")
    assert read_and_text(Kind.STOCK_LOW) == [(True, f"Stock à jour : {NAME}, il en reste 3")]


def test_a_zero_threshold_crossed_straight_below_zero_says_to_buy(
    committed, bureau, technicien, direction
):
    article = factories.article(bureau, name=NAME, quantity="2", threshold="0")
    committed(take, technicien, article, "3")
    assert [note.text for note in notes(Kind.STOCK_LOW)] == [
        f"À racheter : {NAME}, stock à \u22121 pce (seuil 0)"
    ]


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
def test_two_takes_at_the_same_instant_make_one_line_of_two(technicien, direction, item):
    with notify.use():
        takes = [take(technicien, item, quantity).movement for quantity in ("2", "1")]
    first, second = (
        notify.Taken(take_id=found.pk, actor_id=technicien.pk, text="texte fictif")
        for found in takes
    )
    race(lambda: notify.taken(first), lambda: notify.taken(second))
    line = Notification.objects.get(kind=Kind.STOCK_TAKEN, recipient=direction)
    assert (line.count, line.text) == (2, "2 prises au dépôt")
    assert set(line.stock_takes.all()) == set(takes)


@pytest.mark.django_db(transaction=True)
def test_two_real_takes_of_different_articles_at_once(technicien, bureau, direction):
    joint = factories.article(bureau, name=NAME)
    elbow = factories.article(bureau, name="Coude d'essai")
    together([lambda: take(technicien, joint, "1"), lambda: take(technicien, elbow, "1")])
    line = Notification.objects.get(kind=Kind.STOCK_TAKEN, recipient=direction)
    assert (line.count, line.text) == (2, "2 prises au dépôt")
    assert StockSettings.load().notify_each_take is True


@pytest.mark.django_db(transaction=True)
def test_a_take_and_a_delivery_at_once_end_on_the_real_stock(technicien, bureau, direction):
    """La ligne se relit sous le verrou : quel que soit l'ordre, elle finit sur le stock tel qu'il
    est (D-687)."""
    article = factories.article(bureau, name=NAME, quantity="9", threshold="8")
    take(technicien, article, "3")
    together(
        [
            lambda: take(technicien, article, "2"),
            lambda: services.entry(article, actor=bureau, quantity=Decimal("1"), unit="pce"),
            lambda: take(technicien, article, "3"),
        ]
    )
    article.refresh_from_db()
    assert article.quantity == Decimal("2")
    assert read_and_text(Kind.STOCK_LOW) == [
        (False, f"À racheter : {NAME}, il en reste 2 (seuil 8)")
    ]
