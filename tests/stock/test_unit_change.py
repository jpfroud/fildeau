"""Changer l'unité d'un article qui a un stock (R51-5, D-693) : 4 mètres ne sont pas 4 rouleaux.
La page redemande le stock et le seuil dans la nouvelle unité, et l'histoire de l'article le dit.
Deux personnes qui corrigent le même article ne s'effacent plus (D-661). Données fictives."""

import re
import uuid
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.urls import reverse
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.interventions.forms_field import NEGATIVE
from apps.stock import notify, services
from apps.stock.models import Article, Kind, Movement
from tests import factories
from tests.seen import opened, second_one_is_told

pytestmark = pytest.mark.django_db

HTMX = {"HX-Request": "true"}


@pytest.fixture
def tube(bureau):
    """« 4 m », seuil 10 : le cas de la recette."""
    return factories.article(
        bureau, name="Tube d'essai 20 mm", unit="m", quantity="4", threshold="10"
    )


def edit_url(article) -> str:
    return reverse("stock:article_edit", args=[article.pk])


def change(article, actor, **values):
    article.refresh_from_db()
    kept = {
        "family": article.family,
        "name": article.name,
        "unit": "rouleau",
        "threshold": None,
        "location": article.location,
        "seen": services.last_movement(article),
    }
    return services.update_article(article, actor=actor, version=article.version, **(kept | values))


def refused(call, *args, **kwargs):
    with pytest.raises(ValidationError) as caught:
        call(*args, **kwargs)
    error = caught.value
    return error.message_dict if hasattr(error, "error_dict") else error.messages


def saved(article) -> tuple:
    article.refresh_from_db()
    return article.unit, article.quantity, article.threshold


def typed(response) -> dict:
    """Ce que la page affichée renverrait."""
    form = response.context["form"]
    return {form.add_prefix(name): form[name].value() or "" for name in form.fields}


def value_of(html: str, name: str) -> str | None:
    """Valeur écrite dans ce champ ; ``None`` s'il n'est pas dans la page."""
    found = re.search(rf'<input[^>]*name="{name}"[^>]*>', html)
    if not found:
        return None
    inside = re.search(r'value="([^"]*)"', found[0])
    return inside[1] if inside else ""


# Le service -----------------------------------------------------------------------------------


def test_a_new_unit_asks_for_a_new_count(bureau, tube):
    """« 4 rouleau », seuil « 10 rouleau », sans un mot : c'était le constat."""
    assert refused(change, tube, bureau) == {"unit": [services.COUNT_AGAIN]}
    assert saved(tube) == ("m", Decimal("4"), Decimal("10"))
    assert not Movement.objects.filter(kind=Kind.UNIT).exists()


def test_the_stock_becomes_the_new_count_and_the_history_says_it(bureau, tube):
    assert change(tube, bureau, counted=Decimal("2"), threshold=Decimal("1")) == ["Unité", "Seuil"]
    assert saved(tube) == ("rouleau", Decimal("2"), Decimal("1"))
    move = Movement.objects.filter(article=tube).order_by("-pk").first()
    assert (move.kind, move.unit, move.balance, move.note) == (
        Kind.UNIT,
        "rouleau",
        Decimal("2"),
        "4 m",
    )
    # Le stock reste la somme de ses mouvements (SC-005).
    total = Movement.objects.filter(article=tube).aggregate(total=Sum("quantity"))["total"]
    assert total == tube.quantity
    entries = AuditEntry.objects.filter(action="stock.article.update").order_by("pk")
    assert [(e.field, e.old_value, e.new_value) for e in entries] == [
        ("Unité", "m", "rouleau"),
        ("Seuil", "10", "1"),
    ]


def test_without_stock_nor_threshold_nothing_is_asked(bureau):
    """Une unité mal choisie se corrige aussitôt ; l'histoire garde le changement."""
    article = factories.article(bureau, name="Colle d'essai", unit="m", quantity="0")
    assert change(article, bureau) == ["Unité"]
    assert saved(article) == ("rouleau", Decimal("0"), None)
    move = Movement.objects.get(article=article, kind=Kind.UNIT)
    assert (move.quantity, move.balance, move.note) == (0, 0, "0 m")


def test_a_take_meanwhile_asks_to_check_the_count(technicien, bureau, tube):
    seen = services.last_movement(tube)
    services.take(actor=technicien, article=tube, quantity="1", unit="m", token=uuid.uuid4())
    with pytest.raises(services.StockChangedError) as caught:
        change(tube, bureau, counted=Decimal("2"), seen=seen)
    assert "il est maintenant de 3 m" in caught.value.messages[0]
    assert saved(tube)[:2] == ("m", Decimal("3"))


@pytest.mark.parametrize(
    ("counted", "message"),
    [
        ("-1", NEGATIVE),
        ("1.5", "Les rouleaux se comptent en nombres entiers, par exemple 2."),
    ],
)
def test_the_new_count_follows_the_new_unit(bureau, tube, counted, message):
    assert refused(change, tube, bureau, counted=Decimal(counted)) == {"stock": [message]}
    assert saved(tube)[:2] == ("m", Decimal("4"))


def test_the_bell_follows_without_a_new_alert(bureau, django_capture_on_commit_callbacks):
    """La personne qui recompte est devant l'article : aucune alerte, la ligne reçue suit."""
    article = factories.article(bureau, name="Tube", unit="m", quantity="40", threshold="10")
    low, changed = [], []
    with (
        notify.use(low=[low.append], changed=[changed.append]),
        django_capture_on_commit_callbacks(execute=True),
    ):
        change(article, bureau, counted=Decimal("1"), threshold=Decimal("2"))
    assert low == [] and changed == [notify.Changed(article_id=article.pk)]
    assert notify.alert(article.pk).text == "À racheter : Tube, il en reste 1 rouleau (seuil 2)"


# La page --------------------------------------------------------------------------------------


def test_without_script_the_page_asks_after_sending(office, tube):
    """La page d'origine n'a pas posé la question : rien n'est enregistré, elle la pose."""
    data = opened(office, edit_url(tube))
    response = office.post(edit_url(tube), data | {"unit": "rouleau", "name": "Tube renommé"})
    html = response.content.decode()
    assert response.status_code == 200 and escape(services.COUNT_AGAIN) in html
    assert "Stock en rouleaux" in html and "Avant : 4 m. Comptez le stock en rouleaux." in html
    assert escape("Seuil d'alerte en rouleaux") in html and "Avant : 10 m." in html
    # « 10 » était en mètres : le champ est vide, et le reste de la saisie est là.
    assert (value_of(html, "stock"), value_of(html, "threshold")) == ("", "")
    assert value_of(html, "name") == "Tube renommé"
    assert html.count('class="errorlist"') == 1
    assert saved(tube) == ("m", Decimal("4"), Decimal("10"))

    answer = typed(response) | {"stock": "2", "threshold": "1"}
    assert office.post(edit_url(tube), answer).status_code == 302
    assert saved(tube) == ("rouleau", Decimal("2"), Decimal("1")) and tube.name == "Tube renommé"


def test_the_count_is_required_and_the_threshold_is_not(office, tube):
    data = opened(office, edit_url(tube))
    asked = office.post(edit_url(tube), data | {"unit": "rouleau"})
    response = office.post(edit_url(tube), typed(asked))
    html = response.content.decode()
    assert response.status_code == 200 and 'id="id_stock_error"' in html
    assert office.post(edit_url(tube), typed(response) | {"stock": "0"}).status_code == 302
    assert saved(tube) == ("rouleau", Decimal("0"), None)


def test_the_page_asks_as_soon_as_the_unit_changes(office, tube):
    """HTMX remplace le stock et le seuil seulement ; l'unité d'origine les rend tels quels."""
    page = office.get(edit_url(tube)).content.decode()
    assert f'hx-get="{edit_url(tube)}"' in page and 'id="unit-fields"' in page
    assert value_of(page, "stock") is None and value_of(page, "threshold") == "10"
    part = office.get(edit_url(tube), {"unit": "rouleau"}, headers=HTMX).content.decode()
    assert "<html" not in part and "id_family" not in part and "errorlist" not in part
    assert (value_of(part, "stock"), value_of(part, "threshold")) == ("", "")
    assert value_of(part, "counted_in") == "rouleau"
    assert value_of(part, "last_movement") == str(services.last_movement(tube))
    back = office.get(edit_url(tube), {"unit": "m"}, headers=HTMX).content.decode()
    assert value_of(back, "stock") is None and value_of(back, "threshold") == "10"
    strange = office.get(edit_url(tube), {"unit": "caisse"}, headers=HTMX).content.decode()
    assert value_of(strange, "stock") is None


def test_a_take_during_the_count_keeps_what_was_typed(office, technicien, tube):
    data = opened(office, edit_url(tube))
    asked = office.post(edit_url(tube), data | {"unit": "rouleau"})
    services.take(actor=technicien, article=tube, quantity="1", unit="m", token=uuid.uuid4())
    response = office.post(edit_url(tube), typed(asked) | {"stock": "2"})
    html = response.content.decode()
    assert response.status_code == 200 and "il est maintenant de 3 m" in html
    assert value_of(html, "stock") == "2" and "Avant : 3 m." in html
    assert office.post(edit_url(tube), typed(response)).status_code == 302
    assert saved(tube)[:2] == ("rouleau", Decimal("2"))


def test_the_history_shows_the_old_stock(office, bureau, tube):
    change(tube, bureau, counted=Decimal("2"))
    for url in (
        reverse("stock:article", args=[tube.pk]),
        reverse("stock:movements") + "?type=inventaires",
    ):
        html = office.get(url).content.decode()
        assert '<span class="status status--off">Unité changée</span>' in html
        assert "au lieu de 4 m" in html and "2 rouleaux" in html
        assert '<span class="stock-move-note">4 m</span>' not in html
    page = office.get(reverse("stock:movements") + "?type=inventaires")
    assert page.context["page"].total == 1
    assert ("Inventaires", 1, True) in [choice[:3] for choice in page.context["filters"]]


def test_an_imported_unit_is_escaped(office, tube):
    """Une liste importée écrit ce qu'elle veut comme unité (20 caractères)."""
    Article.objects.filter(pk=tube.pk).update(unit="<b>tas</b>")
    part = office.get(edit_url(tube), {"unit": "rouleau"}, headers=HTMX).content.decode()
    assert "<b>" not in part and "Avant : 4 &lt;b&gt;tas&lt;/b&gt;." in part


# Deux personnes -------------------------------------------------------------------------------


@pytest.fixture
def two(login_client, bureau, direction):
    return login_client(bureau), login_client(direction)


def test_the_second_correction_never_erases_the_first(two, tube):
    second_one_is_told(
        *two,
        edit_url(tube),
        change={"location": "Rack 1"},
        other={"location": "Rack 2"},
        label="Emplacement",
    )
    tube.refresh_from_db()
    assert tube.location == "Rack 1"


def test_a_page_opened_before_the_update_still_works(office, bureau, tube):
    """Sans empreinte, avec la version vue (D-071) : gardée comme avant."""
    old = {"family": tube.family_id, "name": tube.name, "unit": "m", "threshold": "10"}
    old |= {"location": "Rack 1", "version": 1}
    assert office.post(edit_url(tube), old).status_code == 302
    response = office.post(edit_url(tube), old | {"location": "Rack 2"})
    assert response.status_code == 200 and escape(services.STALE) in response.content.decode()
    tube.refresh_from_db()
    assert tube.location == "Rack 1"
    assert value_of(response.content.decode(), "location") == "Rack 1"


def test_two_corrections_at_the_same_moment(office, tube, monkeypatch):
    """L'autre enregistre entre la lecture de la page et l'écriture : la saisie reste."""

    def meanwhile(*args, **kwargs):
        raise services.StaleArticleError(services.STALE)

    data = opened(office, edit_url(tube)) | {"name": "Tube renommé"}
    monkeypatch.setattr(services, "update_article", meanwhile)
    response = office.post(edit_url(tube), data)
    html = response.content.decode()
    assert response.status_code == 200 and escape(services.SAME_MOMENT) in html
    assert value_of(html, "name") == "Tube renommé"
