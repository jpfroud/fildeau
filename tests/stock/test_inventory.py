"""Entrées et inventaires (spec 017, US4, T028) : stock, note, écart signé, écran périmé, unité
changée, article archivé sans alerte ; écrans du bureau. Données fictives, aucun prix."""

import uuid
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.html import escape

from apps.interventions.forms_field import NOT_POSITIVE, TOO_LARGE
from apps.stock import notify, services
from apps.stock.models import LIMIT, Article, Kind, Movement
from tests import factories

pytestmark = pytest.mark.django_db


def stock(article) -> Decimal:
    return Article.objects.get(pk=article.pk).quantity


def refused(call, *args, **kwargs):
    with pytest.raises(ValidationError) as caught:
        call(*args, **kwargs)
    error = caught.value
    return error.message_dict if hasattr(error, "error_dict") else error.messages


def count(article, actor, counted, **values):
    values = {"unit": article.unit, "seen": services.last_movement(article)} | values
    return services.count(article, actor=actor, counted=Decimal(counted), **values)


# Entrées ------------------------------------------------------------------------------------


def test_an_entry_raises_the_stock_with_its_note(bureau):
    article = factories.article(bureau, quantity="3")
    movement = services.entry(
        article, actor=bureau, quantity=Decimal("20"), unit="pce", note="  Livraison  "
    )
    assert stock(article) == Decimal("23")
    assert (movement.kind, movement.quantity, movement.balance, movement.note) == (
        Kind.ENTRY,
        Decimal("20"),
        Decimal("23"),
        "Livraison",
    )
    assert movement.actor == bureau


def test_an_entry_is_refused_when_the_unit_changed(bureau, item):
    Article.objects.filter(pk=item.pk).update(unit="m")
    assert refused(services.entry, item, actor=bureau, quantity=Decimal("1"), unit="pce") == {
        "quantity": [services.UNIT_CHANGED]
    }
    assert stock(item) == Decimal("10")


def test_an_entry_beyond_the_bounds_is_refused(bureau, item):
    Article.objects.filter(pk=item.pk).update(quantity=LIMIT)
    assert refused(services.entry, item, actor=bureau, quantity=Decimal("1"), unit="pce") == {
        "quantity": [TOO_LARGE]
    }


def test_an_entry_never_alerts(bureau, django_capture_on_commit_callbacks):
    article = factories.article(bureau, quantity="0", threshold="5")
    # Le stock de départ ne peut être négatif : le stock en dessous de zéro est posé ensuite.
    Article.objects.filter(pk=article.pk).update(quantity=Decimal("-3"))
    article.refresh_from_db()
    heard = []
    with notify.use(low=[heard.append]), django_capture_on_commit_callbacks(execute=True):
        services.entry(article, actor=bureau, quantity=Decimal("1"), unit="pce")
    assert heard == []


# Inventaires --------------------------------------------------------------------------------


def test_a_count_replaces_the_stock_and_notes_the_gap(bureau):
    article = factories.article(bureau, quantity="23")
    movement = count(article, bureau, "21", note="Inventaire de fin d'année")
    assert stock(article) == Decimal("21")
    assert (movement.kind, movement.quantity, movement.balance) == (
        Kind.COUNT,
        Decimal("-2"),
        Decimal("21"),
    )
    assert movement.note == "Inventaire de fin d'année"


def test_a_count_of_zero_is_accepted(bureau, item):
    assert count(item, bureau, "0").quantity == Decimal("-10")


def test_a_count_after_a_movement_is_refused_with_the_new_stock(technicien, bureau, item):
    seen = services.last_movement(item)
    services.take(actor=technicien, article=item, quantity="2", unit="pce", token=uuid.uuid4())
    with pytest.raises(services.StockChangedError) as caught:
        count(item, bureau, "21", seen=seen)
    assert caught.value.messages == [
        "Le stock a changé pendant votre saisie : il est maintenant de 8 pce. Vérifiez votre "
        "comptage, puis recommencez."
    ]
    assert stock(item) == Decimal("8")


def test_a_count_is_refused_when_the_unit_changed(bureau, item):
    Article.objects.filter(pk=item.pk).update(unit="m")
    assert refused(count, item, bureau, "5", unit="pce") == {"quantity": [services.UNIT_CHANGED]}


def test_a_count_whose_gap_leaves_the_bounds_is_refused(bureau):
    tube = factories.article(bureau, name="Tube d'essai", unit="m", quantity="10")
    Article.objects.filter(pk=tube.pk).update(quantity=-LIMIT)
    assert refused(count, tube, bureau, str(LIMIT)) == {"quantity": [TOO_LARGE]}


def test_a_count_crossing_the_threshold_alerts_once(bureau, django_capture_on_commit_callbacks):
    article = factories.article(bureau, name="Joint", quantity="8", threshold="5")
    heard = []
    with notify.use(low=[heard.append]), django_capture_on_commit_callbacks(execute=True):
        count(article, bureau, "4")
        count(article, bureau, "3")
    # Une seule alerte ; la ligne déjà reçue dit le dernier nombre (D-687).
    assert heard == [notify.Low(article_id=article.pk)]
    assert notify.alert(article.pk).text == "À racheter : Joint, il en reste 3 (seuil 5)"


def test_an_archived_article_is_counted_without_alert(bureau, django_capture_on_commit_callbacks):
    article = factories.article(bureau, quantity="8", threshold="5")
    services.archive(article, actor=bureau)
    article.refresh_from_db()
    heard = []
    with notify.use(low=[heard.append]), django_capture_on_commit_callbacks(execute=True):
        count(article, bureau, "1")
    assert heard == [] and stock(article) == Decimal("1")


def test_the_stock_is_the_sum_of_its_movements(technicien, bureau):
    tube = factories.article(bureau, name="Tube d'essai", unit="m", quantity="10")
    services.take(actor=technicien, article=tube, quantity="3", unit="m", token=uuid.uuid4())
    services.entry(tube, actor=bureau, quantity=Decimal("5"), unit="m")
    count(tube, bureau, "11")
    services.take(actor=technicien, article=tube, quantity="1,5", unit="m", token=uuid.uuid4())
    total = sum(Movement.objects.filter(article=tube).values_list("quantity", flat=True))
    assert stock(tube) == total == Decimal("9.5")


# Écrans -------------------------------------------------------------------------------------


def test_the_entry_page_records_and_returns_to_the_article(office, item):
    url = reverse("stock:entry", args=[item.pk])
    html = office.get(url).content.decode()
    assert "Quantité livrée (pce)" in html and "Stock actuel" in html
    response = office.post(url, {"quantity": "20", "note": "Livraison", "unit": "pce"})
    assert response.status_code == 302
    assert response["Location"] == reverse("stock:article", args=[item.pk])
    assert stock(item) == Decimal("30")


def test_a_refused_entry_shows_the_new_unit_and_can_be_sent_again(office, item):
    Article.objects.filter(pk=item.pk).update(unit="m")
    url = reverse("stock:entry", args=[item.pk])
    response = office.post(url, {"quantity": "2", "unit": "pce"})
    html = response.content.decode()
    assert response.status_code == 200 and escape(services.UNIT_CHANGED) in html
    assert 'name="unit" value="m"' in html and "Quantité livrée (m)" in html
    assert office.post(url, {"quantity": "2", "unit": "m"}).status_code == 302


def test_a_zero_entry_says_why_next_to_the_quantity(office, item):
    html = office.post(reverse("stock:entry", args=[item.pk]), {"quantity": "0", "unit": "pce"})
    assert escape(NOT_POSITIVE) in html.content.decode()


def test_a_stale_count_shows_the_new_stock_and_accepts_a_new_count(office, technicien, item):
    url = reverse("stock:count", args=[item.pk])
    seen = services.last_movement(item)
    services.take(actor=technicien, article=item, quantity="2", unit="pce", token=uuid.uuid4())
    data = {"quantity": "21", "unit": "pce", "last_movement": seen}
    html = office.post(url, data).content.decode()
    assert "il est maintenant de 8 pce" in html
    assert f'name="last_movement" value="{services.last_movement(item)}"' in html
    data["last_movement"] = services.last_movement(item)
    assert office.post(url, data).status_code == 302
    assert stock(item) == Decimal("21")


# Mots et aides du dépôt (relecture du bureau, F8) -------------------------------------------


def test_the_sheet_says_add_and_correct_the_stock(office, item):
    html = office.get(reverse("stock:article", args=[item.pk])).content.decode()
    assert ">Ajouter du stock</a>" in html and ">Corriger le stock</a>" in html
    assert ">Entrée</a>" not in html and ">Inventaire</a>" not in html


@pytest.mark.parametrize(
    ("route", "mode", "submit", "done"),
    [
        ("stock:entry", "add", "Ajouter au stock", "Stock ajouté."),
        ("stock:count", "set", "Corriger le stock", "Stock corrigé."),
    ],
)
def test_the_movement_pages_show_the_stock_before_saving(office, item, route, mode, submit, done):
    """F8 : le stock actuel et sa valeur après la saisie (movement.js) ; mots d'action."""
    url = reverse(route, args=[item.pk])
    html = office.get(url).content.decode()
    assert 'data-stock-current="10.00"' in html and f'data-stock-mode="{mode}"' in html
    assert 'data-stock-after aria-live="polite"' in html and "stock/movement.js" in html
    assert f">{submit}</button>" in html
    data = {"quantity": "12", "unit": "pce"}
    if mode == "set":
        data["last_movement"] = services.last_movement(item)
    response = office.post(url, data, follow=True)
    assert done in response.content.decode()


def test_the_edit_page_says_where_the_stock_changes(office, item):
    html = office.get(reverse("stock:article_edit", args=[item.pk])).content.decode()
    assert escape("Il se change avec « Ajouter du stock » et « Corriger le stock »") in html
    assert "stock/movement.js" not in html


def test_the_unit_is_chosen_from_the_list(office, item):
    """F8 : une liste d'unités, plus de texte libre ; une autre valeur est refusée."""
    url = reverse("stock:article_new")
    html = office.get(url).content.decode()
    assert '<select name="unit"' in html and '<option value="m">m (mètres)</option>' in html
    data = {"family": item.family.pk, "name": "Tube d'essai", "unit": "pièces", "quantity": "1"}
    response = office.post(url, data)
    assert escape("Choisissez une unité de la liste.") in response.content.decode()
    assert not Article.objects.filter(name="Tube d'essai").exists()


def test_an_older_unit_stays_on_its_article(office, item):
    """Un article d'avant la liste garde son unité, que la modification renvoie telle quelle."""
    Article.objects.filter(pk=item.pk).update(unit="pièce")
    url = reverse("stock:article_edit", args=[item.pk])
    assert '<option value="pièce" selected>pièce</option>' in office.get(url).content.decode()
    data = {
        "family": item.family.pk,
        "name": "Joint d'essai 40 mm",
        "unit": "pièce",
        "threshold": "",
        "location": "Étagère C",
        "version": Article.objects.get(pk=item.pk).version,
    }
    assert office.post(url, data).status_code == 302
    item.refresh_from_db()
    assert item.unit == "pièce" and item.location == "Étagère C"
    other = office.get(reverse("stock:article_new")).content.decode()
    assert 'value="pièce"' not in other  # la liste des nouveaux articles reste la même


def test_the_rename_page_goes_back_to_the_families(office, item):
    html = office.get(reverse("stock:family_rename", args=[item.family.pk])).content.decode()
    assert '<span class="visually-hidden">Retour aux familles</span>' in html
