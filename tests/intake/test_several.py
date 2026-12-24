"""Deux bons dans un PDF (R01-8, D-755), PDF protégé, photo ou PDF sans texte (R01-20, R02-2,
R02-4 ; recette du 22.12.2026). Régies, adresses et numéros inventés."""

import pytest
from django.urls import reverse

from apps.intake import several
from apps.intake.models import OrderStatus, ReceivedOrder
from apps.intake.views import initial_for
from apps.interventions.models import Attachment, Intervention
from tests import files
from tests.interventions.test_create import PHONE_CALL

from . import samples
from .test_emails import jpeg, receive

pytestmark = pytest.mark.django_db


def _page(number: str, street: str, problem: str) -> tuple[str, ...]:
    return (
        "Régie Fictive",
        f"Bon de travail n° {number}",
        f"Immeuble : Rue des Essais {street}, 1005 Exempleville",
        f"Problème : {problem}",
    )


FIRST = _page("BT-2026-0151", "47", "évier bouché")
SECOND = _page("BT-2026-0152", "49", "chauffe-eau en panne")
FOLLOWS = ("Suite du bon", "Prendre les clés chez la voisine.")


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _get(client, name, order) -> str:
    response = client.get(reverse(f"intake:{name}", args=[order.pk]))
    assert response.status_code == 200
    return samples.as_read(response)


# Deux bons dans un PDF ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("pages", "count", "maybe"),
    [
        ((FIRST,), 1, False),
        ((FIRST, SECOND), 2, False),
        ((FIRST, FOLLOWS, SECOND, FOLLOWS), 2, False),
        ((FIRST, FIRST), 1, False),
        ((("Page de garde",), FIRST, SECOND), 2, False),
        ((FIRST, SECOND, FIRST), 1, True),
        # Deux adresses, un seul numéro ou aucun : jamais coupé, la page le dit.
        ((FIRST, tuple(line for line in SECOND if "BT" not in line)), 1, True),
        ((FIRST, FOLLOWS), 1, False),
        # Une annexe avec son propre numéro n'est pas un bon.
        ((FIRST, ("Offre n° 4412", "Référence : 77-12")), 1, False),
    ],
)
def test_where_a_pdf_is_cut(pages, count, maybe):
    found = several.bons_in("\f".join("\n".join(page) for page in pages), len(pages))
    assert (len(found.texts), found.maybe) == (count, maybe)


def test_pages_never_read_forbid_to_cut():
    text = "\f".join("\n".join(page) for page in (FIRST, SECOND, FOLLOWS, FOLLOWS, FOLLOWS))
    assert several.bons_in(text, 5).texts != (text,)
    assert several.bons_in(text, 8) == several.Bons((text,), maybe=True)


def test_two_bons_in_one_pdf_make_two_bons(office, bureau, deposit, media):
    deposit(samples.paged_pdf(FIRST, SECOND))
    first, second = ReceivedOrder.objects.order_by("part")
    assert (first.proposed_reference, first.proposed_number) == ("BT-2026-0151", "47")
    assert (second.proposed_reference, second.proposed_number) == ("BT-2026-0152", "49")
    assert "chauffe-eau" not in first.proposed_problem.lower()
    assert "évier" not in second.proposed_problem and first.sha256 != second.sha256
    assert len(files.stored_files(media)) == 2
    for order, said in ((first, "bon 1 sur 2 de ce PDF"), (second, "bon 2 sur 2 de ce PDF")):
        for name in ("detail", "create_request"):
            assert said in _get(office, name, order)
    inbox = office.get(reverse("intake:inbox")).content.decode()
    assert "À traiter (2)" in inbox and "bon 2 sur 2 de ce PDF" in inbox
    # Le premier traité, le second reste, avec son fichier.
    values = {name: value for name, value in initial_for(first).items() if value is not None}
    office.post(reverse("intake:create_request", args=[first.pk]), PHONE_CALL | values)
    second.refresh_from_db()
    assert second.status == OrderStatus.A_TRAITER and second.has_file
    assert Attachment.objects.count() == 1


def test_a_detached_bon_reads_its_own_pages_again(office, deposit):
    deposit(samples.paged_pdf(FIRST, SECOND))
    second = ReceivedOrder.objects.get(part=2)
    values = {name: value for name, value in initial_for(second).items() if value is not None}
    office.post(reverse("intake:create_request", args=[second.pk]), PHONE_CALL | values)
    office.post(reverse("intake:detach", args=[second.pk]))
    second.refresh_from_db()
    assert second.is_open and Intervention.objects.count() == 1
    assert (second.proposed_reference, second.proposed_number) == ("BT-2026-0152", "49")
    assert "chauffe-eau" in second.proposed_problem.lower()


def test_an_email_with_two_bons_in_its_pdf(office):
    """Le texte est montré sur chacun et ne remplit rien : on ne sait pas duquel il parle."""
    pdf = samples.pdf_attachment(content=samples.paged_pdf(FIRST, SECOND))
    orders = receive(pdf, body="Étage : 4e étage", key="1")
    assert [order.part for order in orders] == [1, 2]
    for order in orders:
        assert order.proposed_floor == "" and order.message_text == "Étage : 4e étage"
        assert "ne remplit aucun champ" in _get(office, "detail", order)


def test_the_same_pdf_twice_is_known_bon_by_bon(office, deposit):
    deposit(samples.paged_pdf(FIRST, SECOND))
    deposit(samples.paged_pdf(FIRST, SECOND))
    again = ReceivedOrder.objects.filter(part=2).with_duplicates().order_by("-pk").first()
    assert ReceivedOrder.objects.get(pk=again.duplicate_of_id).part == 2


def test_a_pdf_that_may_hold_several_says_it(office, deposit):
    other = tuple(line for line in SECOND if "BT" not in line)
    order = deposit(samples.paged_pdf(FIRST, other))
    assert order.maybe_several and ReceivedOrder.objects.count() == 1
    for name in ("detail", "create_request"):
        assert "Ce PDF contient peut-être plusieurs bons" in _get(office, name, order)


# Rien n'est lu --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "sentence"),
    [
        ({"content_type": "image/jpeg"}, "Une photo n'est pas lue : recopiez le bon."),
        ({"protected": True, "reading": "unreadable"}, "Ce PDF est protégé par un mot de passe"),
        ({"reading": "no_text"}, "Ce PDF est une image : il n'est pas lu, recopiez le bon."),
        ({"reading": "unreadable"}, "Ce PDF n'a pas pu être lu : recopiez le bon."),
    ],
)
def test_one_sentence_when_nothing_is_read(office, deposit, changes, sentence):
    """Ni sept « Aucun », ni « Prérempli d'après le bon » (R02-2, R02-4)."""
    order = deposit(samples.text_pdf())
    ReceivedOrder.objects.filter(pk=order.pk).update(**changes)
    order.refresh_from_db()
    assert order.nothing_read
    detail, form = _get(office, "detail", order), _get(office, "create_request", order)
    written = sentence.replace("'", "&#x27;")
    assert written in detail and written in form
    assert "Aucun</dd>" not in detail and "Aucune</dd>" not in detail
    assert "Prérempli d" not in form


def test_a_protected_pdf_is_noted(deposit):
    order = deposit(samples.locked_pdf("secret-fictif"))
    assert order.protected and order.reading == "unreadable"


def test_an_email_that_says_nothing_of_the_work(office):
    [order] = receive(jpeg("a.jpg"), subject="")
    assert order.nothing_read
    assert "Une photo n&#x27;est pas lue" in _get(office, "detail", order)
    [empty] = receive(subject="", body="Bonjour", key="2")
    assert "Rien n'est lu dans cet e-mail" in _get(office, "detail", empty)
