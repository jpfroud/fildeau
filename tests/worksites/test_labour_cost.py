"""Coût horaire moyen (spec 020, US6 ; FR-017, FR-019, D-334 ; tâche T027). Montants fictifs.

Onglet « Coût horaire » de Paramètres, la Direction seulement ; un seul montant actuel ; journal
d'un changement seulement, le premier réglage compris ; deux premiers réglages en même temps
sans erreur ; jamais dans l'historique d'un chantier."""

import re
import threading
from decimal import Decimal
from html import unescape

import pytest
from django.db import connection, transaction
from django.urls import reverse
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.worksites import finance
from apps.worksites.models import LabourCost
from tests import pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

URL = reverse("hourly_cost:settings")


def _journal() -> list[tuple[str, str]]:
    entries = AuditEntry.objects.filter(action="labour_cost.update").order_by("at", "id")
    return [(entry.old_value, entry.new_value) for entry in entries]


def test_the_rate_is_set_then_changed_and_only_changes_are_journaled(direction):
    assert finance.current_rate() is None
    assert finance.set_rate(Decimal("65"), actor=direction) is True
    assert finance.set_rate(Decimal("65.00"), actor=direction) is False  # même montant
    assert finance.set_rate(Decimal("72.50"), actor=direction) is True
    assert finance.current_rate() == Decimal("72.50")
    assert _journal() == [
        ("", "CHF 65.00 de l'heure"),
        ("CHF 65.00 de l'heure", "CHF 72.50 de l'heure"),
    ]
    entry = AuditEntry.objects.filter(action="labour_cost.update").first()
    assert (entry.object_type, entry.object_id, entry.actor) == ("labour_cost", "1", direction)
    assert LabourCost.objects.get().updated_by == direction


def test_the_direction_reads_and_sets_the_rate_in_its_tab(login_client, direction):
    client = login_client(direction)
    page = client.get(URL).content.decode()
    assert "Coût horaire pas encore réglé" in page
    assert f'href="{URL}"' in page  # onglet « Coût horaire » de Paramètres
    response = client.post(URL, {"hourly_rate": "1'065.00"})
    assert escape("Le coût horaire ne dépasse pas CHF 999.99 de l'heure.") in (
        response.content.decode()
    )
    response = client.post(URL, {"hourly_rate": "65,50"}, follow=True)
    page = response.content.decode()
    assert escape("Coût horaire enregistré : CHF 65.50 de l'heure.") in page
    # E-F9 (D-394) : le montant une seule fois, dans le champ ; « modifié le … par … ».
    assert "fin-cost-now" not in page and page.count("65.50") == 3  # message, champ, historique
    # R-82 (D-548) : le premier montant est saisi, les suivants sont modifiés ; la date et l'auteur
    # sur leur ligne, comme l'historique d'un chantier (D-615).
    first = '<span class="ws-history-text">Montant saisi\u00a0: CHF 65.50 de l\'heure</span>'
    when = r'<span class="hint ws-history-when">\d\d\.\d\d\.\d{4} à \d\d:\d\d · '
    line = re.escape(first) + when + re.escape(direction.display_name)
    assert re.search(line, unescape(pages.as_read(page)))
    assert "Premier montant" not in page and "Montant modifié" not in page
    assert 'value="65.50"' in page  # le montant réaffiché se relit tel quel
    page = client.post(URL, {"hourly_rate": "65.50"}, follow=True).content.decode()
    assert "Aucune modification." in page
    assert len(_journal()) == 1
    sent = {"hourly_rate": "68", "confirmed": "68"}  # la question a été lue (R37-3)
    page = unescape(client.post(URL, sent, follow=True).content.decode())
    changed = "Montant modifié\u00a0: CHF 65.50 de l'heure → CHF 68.00 de l'heure"
    assert f'<span class="ws-history-text">{changed}</span>' in page
    assert page.count("Montant modifié\u00a0: ") == page.count("Montant saisi\u00a0: ") == 1


def test_a_changed_rate_is_asked_first_because_every_site_changes(login_client, direction):
    """R37-3 (D-334, un seul coût sans date) : la page et la question avant d'enregistrer disent
    que les chantiers déjà facturés changent aussi ; rien n'est enregistré avant la réponse."""
    client = login_client(direction)
    told = "Ce coût vaut pour tous les chantiers, aussi ceux déjà facturés."
    assert told in client.get(URL).content.decode()
    # Le premier montant ne change aucun résultat : pas de question.
    client.post(URL, {"hourly_rate": "65"})
    assert finance.current_rate() == Decimal("65")
    page = unescape(client.post(URL, {"hourly_rate": "80"}).content.decode())
    assert "Changer le coût horaire ?" in page and told in page
    assert "CHF 65.00 de l'heure" in page and "CHF 80.00 de l'heure" in page
    assert '<input type="hidden" name="confirmed" value="80">' in page
    assert finance.current_rate() == Decimal("65") and len(_journal()) == 1
    # Une réponse à une autre question, ou un autre montant : la question revient.
    for sent in (
        {"hourly_rate": "80", "confirmed": "70"},
        {"hourly_rate": "90", "confirmed": "80"},
    ):
        assert "Changer le coût horaire ?" in unescape(client.post(URL, sent).content.decode())
    assert finance.current_rate() == Decimal("65")
    response = client.post(URL, {"hourly_rate": "80", "confirmed": "80"}, follow=True)
    assert "Coût horaire enregistré : CHF 80.00" in unescape(response.content.decode())
    assert finance.current_rate() == Decimal("80") and len(_journal()) == 2


def test_the_page_says_how_the_profit_is_counted_without_a_formula(login_client, direction):
    """R-82 (D-548) : des mots, pas « × »."""
    page = login_client(direction).get(URL).content.decode()
    told = (
        "La rentabilité d'un chantier&nbsp;: le devis, moins le coût des heures, sans le matériel."
    )
    assert told in page and "×" not in page


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("0", "Le montant doit être plus grand que zéro."),
        ("-1", "Le montant ne peut pas être négatif."),
        ("65.555", "Deux décimales au plus : les centimes."),
        ("", "Indiquez le montant."),
    ],
)
def test_wrong_rates_are_refused(login_client, direction, text, message):
    page = login_client(direction).post(URL, {"hourly_rate": text}).content.decode()
    # R-83 (D-548) : la raison une seule fois, sous le champ ; le bandeau dit ce qui s'est passé.
    assert page.count(escape(message)) == 1
    assert '<div class="errors" role="alert"><p>Le montant n\'est pas enregistré.</p></div>' in page
    assert not LabourCost.objects.exists() and not _journal()


def test_the_office_and_the_field_get_403_without_tab_or_link(
    login_client, office, field, bureau, direction
):
    finance.set_rate(Decimal("67.85"), actor=direction)
    for client in (office, field):
        assert client.get(URL).status_code == 403
        assert client.post(URL, {"hourly_rate": "1"}).status_code == 403
    assert finance.current_rate() == Decimal("67.85")
    settings_page = login_client(direction).get(reverse("site_settings")).content.decode()
    assert f'href="{URL}"' in settings_page and "Coût horaire" in settings_page
    for client in (office, field):
        page = client.get(reverse("home")).content.decode()
        assert URL not in page
        pages.assert_absent(page, ("Coût horaire", "67,85", "67.85"), "accueil")


def test_a_worksite_history_never_shows_the_rate(login_client, bureau, direction):
    site = make.worksite(bureau, name="Villa sans Coût")
    finance.set_rate(Decimal("67.85"), actor=direction)
    finance.set_rate(Decimal("68.15"), actor=direction)
    page = login_client(direction).get(reverse("worksites:detail", args=[site.number]))
    history = page.content.decode().split('id="ws-history-title"', 1)[1]
    pages.assert_absent(
        history, ("67,85", "68,15", "Coût horaire", "de l&#x27;heure"), "historique"
    )


@pytest.mark.django_db(transaction=True)
def test_two_first_settings_at_once_raise_no_error(direction, bureau):
    """Deux premiers réglages en même temps (deux connexions) : l'un crée la ligne, l'autre la
    lit puis la change ; aucune erreur, deux lignes justes au journal."""
    barrier = threading.Barrier(2)
    results: list = [None, None]

    def run(rank, rate):
        try:
            barrier.wait()
            with transaction.atomic():
                results[rank] = finance.set_rate(rate, actor=direction)
        except Exception as error:  # noqa: BLE001 - le résultat est relu par le test
            results[rank] = error
        finally:
            connection.close()

    threads = [
        threading.Thread(target=run, args=(rank, rate))
        for rank, rate in enumerate((Decimal("60.00"), Decimal("70.00")))
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [True, True]
    final = LabourCost.objects.get().hourly_rate
    journal = _journal()
    assert len(journal) == 2
    assert journal[0][0] == ""  # premier réglage : ancien montant vide
    assert journal[1][0] == journal[0][1]  # le second part du premier
    assert journal[1][1] == finance.rate_text(final)
