"""Qui a écrit, et qui demande (recette du 22.12.2026, R01-7, R03-6, R04-3, R04-5, R04-6 ; D-744,
D-751) : e-mail transféré par le bureau, réponse qui cite un ancien travail, régie absente du
répertoire, client privé. Personnes, sociétés, adresses et numéros inventés.
"""

import time

import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.core.models import SiteSettings
from apps.directory.models import Requester, RequesterKind
from apps.intake import newcomers, proposals, quoted, services, words
from apps.intake.models import MailboxState, ProposedFrom, ReceivedOrder, SenderMemory
from apps.intake.requesters import Author
from apps.intake.titles import proposed_title
from apps.intake.views import initial_for
from tests import factories

from . import samples
from .test_emails import jpeg, receive
from .test_services import _request_data

pytestmark = pytest.mark.django_db

OFFICE = "bureau@sanitaire-fictif.test"
WRITER = "gerance@regie-modele.test"
LEAK = (
    "Bonjour,\n\nFuite au robinet chez Mme Xena Fictif, Rue des Essais 25, 1005 Exempleville, "
    "1er étage, tél. 078 000 09 07.\n\nRégie Modèle\nTél. 022 000 00 10"
)
OUTLOOK = (
    "À traiter svp\n\n-----Message d'origine-----\n"
    f"De : Régie Modèle <{WRITER}>\n"
    "Envoyé : lundi 21 décembre 2026 16:15\n"
    "À : Sanitaire Fictif <bons@sanitaire-fictif.test>\n"
    "Objet : Fuite chez Mme Xena Fictif\n\n"
)
GMAIL = (
    "\n---------- Forwarded message ---------\n"
    f"De : Régie Modèle <{WRITER}>\n"
    "Date: lun. 21 déc. 2026 à 16:15\n"
    "Subject: Fuite chez Mme Xena Fictif\n"
    "To: <bons@sanitaire-fictif.test>\n\n\n"
)
RULED = (
    "\n\n________________________________\n"
    f"De : Régie Modèle <{WRITER}>\n\nEnvoyé : lundi 21 décembre 2026 16:15\n\n"
    "À : bons@sanitaire-fictif.test\n\nObjet : Fuite\n\n"
)
THUNDERBIRD = (
    "Alix\n\n-------- Message transféré --------\n"
    "Sujet : Fuite\nDate : Mon, 21 Dec 2026 16:15:00 +0100\n"
    f"De : Régie Modèle <{WRITER}>\nPour : bons@sanitaire-fictif.test\n\n"
)
FORWARDS = {"outlook": OUTLOOK, "gmail": GMAIL, "filet": RULED, "thunderbird": THUNDERBIRD}
APPLE = "\n".join(
    [
        "Envoyé de mon iPhone",
        "",
        "Début du message réexpédié :",
        "",
        f"> De: Régie Modèle <{WRITER}>",
        "> Date: 21 décembre 2026 à 16:15:00 UTC+1",
        "> À: bons@sanitaire-fictif.test",
        "> Objet: Fuite",
        "> ",
        *(f"> {line}" for line in LEAK.split("\n")),
    ]
)


@pytest.fixture
def box():
    """La boîte des bons de l'entreprise : son domaine est celui du bureau."""
    return MailboxState.objects.create(id=1, address="bons@sanitaire-fictif.test", enabled=True)


def read(body="", sender=OFFICE, sender_name="Alix Bureau", subject="TR : Fuite", text=""):
    return proposals.propose(text, sender, body, sender_name=sender_name, subject=subject)


# Transféré par le bureau (R04-5) ------------------------------------------------------------


@pytest.mark.parametrize("body", [*(head + LEAK for head in FORWARDS.values()), APPLE])
def test_a_forwarded_email_is_read_like_the_original(box, body):
    """Outlook, Gmail, Thunderbird, un filet, Apple : l'adresse, la personne, l'étage et la régie
    du message transféré, jamais celui qui l'a transféré."""
    proposal = read(body)
    address = proposal.address
    assert (address.street, address.number, address.city) == (
        "Rue des Essais",
        "25",
        "Exempleville",
    )
    assert (proposal.contact_name, proposal.phone) == ("Mme Xena Fictif", "078 000 09 07")
    assert (proposal.floor, proposal.problem) == ("1er", "Fuite au robinet.")
    found = proposal.newcomer
    assert (found.name, found.kind, found.email) == ("Régie Modèle", RequesterKind.REGIE, WRITER)
    assert found.phone == "022 000 00 10"


def test_the_author_of_a_forward_is_recognised_and_remembered(box, bureau):
    """La régie est celle de l'auteur ; c'est son adresse qui est retenue, jamais celle du
    bureau, qui transfère les e-mails de toutes les régies."""
    regie = factories.requester("Régie Modèle", email=WRITER)
    assert read(OUTLOOK + LEAK).requester == regie
    [order] = receive(body=OUTLOOK + LEAK, sender=OFFICE, subject="TR : Fuite")
    assert (order.proposed_requester, order.proposed_from) == (regie, ProposedFrom.EMAIL)
    services.create_request(order, _request_data(requester_id=regie.pk), actor=bureau)
    assert list(SenderMemory.objects.values_list("address", flat=True)) == [WRITER]


def test_a_very_long_address_in_the_text_is_not_remembered(box, bureau):
    """Lue dans le texte, elle ne se retient pas, et le bon se traite quand même."""
    regie = factories.requester("Régie Modèle")
    long = f"{'a' * 60}@{'.'.join(['b' * 60] * 4)}.test"
    [order] = receive(body=(OUTLOOK + LEAK).replace(WRITER, long), sender=OFFICE, subject="TR : x")
    services.create_request(order, _request_data(requester_id=regie.pk), actor=bureau)
    assert not SenderMemory.objects.filter(address__startswith="a" * 60).exists()


def test_an_address_of_the_office_designates_nobody(box):
    """Une ancienne mémoire avec l'adresse du bureau ne propose plus la régie d'un autre bon."""
    regie = factories.requester("Régie Voisine", email="info@regie-voisine.test")
    SenderMemory.objects.create(address=OFFICE, requester=regie)
    proposal = read("Fuite au salon.", subject="Fuite")
    assert proposal.requester is None and proposal.newcomer == newcomers.NOBODY


def test_someone_of_fildeau_writes_from_a_private_address(bureau):
    User.objects.filter(pk=bureau.pk).update(email="alix.fictif@gmail.com")
    proposal = read("Fuite dans ma cuisine", "ALIX.fictif@gmail.com", "Alix Fictif", "Fuite")
    assert proposal.newcomer == newcomers.NOBODY


def test_the_office_signature_above_a_forward_is_not_read(box):
    note = (
        "Tu peux passer ?\nAlix Bureau\nSanitaire Fictif Sàrl\nRoute du Dépôt 4\n"
        "1027 Exemplebourg\nTél. 022 000 01 00\n\n"
    )
    proposal = read(note + OUTLOOK.split("\n", 2)[2] + LEAK)
    assert proposal.address.street == "Rue des Essais" and not proposal.other_addresses
    assert "022 000 01 00" not in proposal.phone


def test_an_older_message_inside_a_forward_is_not_read(box):
    older = (
        "\n\n-----Message d'origine-----\nDe : Alix Bureau <bureau@sanitaire-fictif.test>\n"
        f"Envoyé : lundi 1 juin 2026 08:00\nÀ : Régie Modèle <{WRITER}>\nObjet : Ancien\n\n"
        "Rue de l'Ancienne-Adresse 99, 1005 Exempleville, chez M. Ancien Fictif."
    )
    proposal = read(OUTLOOK + LEAK + older)
    assert proposal.address.number == "25" and not proposal.other_addresses
    assert proposal.contact_name == "Mme Xena Fictif"


@pytest.mark.parametrize(
    "quoted_part",
    [
        "Le lundi 21 décembre 2026 à 10:02, Sanitaire Fictif <bons@sanitaire-fictif.test> a "
        "écrit :\n> Rue de l'Ancienne-Adresse 99, 1005 Exempleville",
        "Le lun. 21 déc. 2026 à 10:02, Sanitaire Fictif <bons@sanitaire-fictif.test>\n"
        "a écrit :\n> Rue de l'Ancienne-Adresse 99, 1005 Exempleville",
        "De : Sanitaire Fictif <bons@sanitaire-fictif.test>\nEnvoyé : lundi 21 décembre 2026\n"
        "À : Régie Modèle\nObjet : Bon\n\nRue de l'Ancienne-Adresse 99, 1005 Exempleville",
    ],
)
def test_the_message_a_reply_quotes_is_never_read(box, quoted_part):
    body = (
        "Nouvelle fuite chez Mme Yael Fictif, Rue des Essais 26, 1005 Exempleville.\n\n"
        + quoted_part
    )
    proposal = read(body, WRITER, "Régie Modèle", "RE: Bon de travail BT-2026-0199")
    assert proposal.address.number == "26" and not proposal.other_addresses
    alone = read(quoted_part, WRITER, "Régie Modèle", "RE: Bon de travail BT-2026-0199")
    assert alone.address is None and not alone.other_addresses


def test_a_message_that_only_looks_like_a_header_stays_whole(box):
    text = "De : la cave\nObjet : fuite\nRue des Essais 27, 1005 Exempleville"
    assert quoted.headers_in(text.split("\n")) == []
    assert read(text).address.number == "27"


def test_a_long_list_of_recipients_belongs_to_the_header(box):
    people = "".join(f"\npersonne{n}@regie-modele.test;" for n in range(4))
    head = OUTLOOK.replace("\nObjet", f";{people}\nObjet")
    assert read(head + LEAK).address.number == "25"


def test_the_writer_is_never_in_the_title(box):
    [order] = receive(body=OUTLOOK + "Merci.", sender=OFFICE, subject="TR : Régie Modèle, fuite")
    assert proposed_title(order) == "Fuite"


@pytest.mark.parametrize(
    "line",
    ["De : " + "a" * 50_000, "> " * 25_000, "le " + "x" * 50_000 + " a écrit :", "de:" * 16_000],
)
def test_long_lines_are_read_in_time(line):
    start = time.monotonic()
    quoted.parts("\n".join([line, "Envoyé : hier", "À : vous", "Objet : rien", "", line]))
    assert time.monotonic() - start < 2


# Référence (R03-6, R01-10) --------------------------------------------------------------------


def test_the_reference_of_the_subject_when_nothing_else_gives_it():
    subject = "Régie Fictive - Bon de travail BT-2026-0309 - Rue des Essais 9"
    assert read("Lavabo bouché.", WRITER, "", subject).reference == "BT-2026-0309"
    text = "Bon de travail n° BT-2026-0400\nImmeuble : Rue des Essais 12, 1000 Exempleville"
    assert read("", WRITER, "", subject, text).reference == "BT-2026-0400"


@pytest.mark.parametrize(
    ("line", "reference"),
    [
        ("Bon BT-2026-0304", "BT-2026-0304"),
        ("ORDRE DE TRAVAUX N° 456789", "456789"),
        ("Bon d'intervention n° 2026/77", "2026/77"),
        ("Commande de travaux 88-12", "88-12"),
        ("Mandat 4711", "4711"),
        ("Bon de travail du 21.12.2026", ""),
        ("Ordre de travail 21.12.2026", ""),
        ("BT n° 4512", "4512"),
        ("Mandat de gérance", ""),
    ],
)
def test_more_ways_to_write_a_reference(line, reference):
    assert proposals.reference_in(words.lines_of(line)) == reference


# Régie absente du répertoire (R01-7) ----------------------------------------------------------


@pytest.mark.parametrize(
    ("head", "name", "phone"),
    [
        (
            "Régie Modèle\nRue de la Régie 3, 1004 Exempleville\nTél. gérance 022 000 00 20",
            "Régie Modèle",
            "022 000 00 20",
        ),
        (
            "RÉGIE MODÈLE SA\nService technique\nQuai de la Gérance 1\nTél. 022 000 00 10\n"
            "technique@regie-modele.test Sanitaire Fictif Sàrl\nRoute du Dépôt 4",
            "RÉGIE MODÈLE SA",
            "022 000 00 10",
        ),
        ("Fictif & Cie SA – Régie immobilière\nTél. 022 000 00 11", "Fictif & Cie SA", None),
        ("Modèle Immobilier SA, Case postale 12, 1001 Exempleville", "Modèle Immobilier SA", ""),
        ("Régie Modèle Sanitaire Fictif Sàrl\nTél. direct 022 000 00 12", "Régie Modèle", ""),
        ("Quai de la Gérance 1, 1001 Exempleville\nTél. 022 000 00 10", "", ""),
        ("Service de gérance\nTél. 022 000 00 10", "", ""),
        ("À l'attention de la Régie Modèle", "", ""),
        ("Propriétaire : Fondation Immobilière Modèle", "", ""),
        ("Votre régie vous écrit", "", ""),
    ],
)
def test_the_regie_at_the_head_of_a_bon(head, name, phone):
    text = f"{head}\nBon de travail n° RM-1\nImmeuble : Rue des Essais 12, 1000 Exempleville"
    found = newcomers.on_bon(words.prepared(text), "Sanitaire Fictif Sàrl")
    assert found.name == name
    if phone is not None:
        assert found.phone == phone
    assert found.kind == (RequesterKind.REGIE if name else "")


def test_a_labelled_regie_is_read_wherever_it_is():
    text = (
        "Bon de travail n° RM-2\nImmeuble : Rue des Essais 12, 1000 Exempleville\n"
        "Régie : Modèle & Fils SA\nLocataire : Mme Anne Exemple"
    )
    assert newcomers.on_bon(words.prepared(text)).name == "Modèle & Fils SA"
    person = "Bon n° 12\nGérance : Mme Claude Fictif\nImmeuble : Rue des Essais 12"
    assert newcomers.on_bon(words.prepared(person)) == newcomers.NOBODY


def test_the_unknown_regie_is_proposed_then_known(office_client, bureau):
    """Deux bons déposés d'un coup : le premier propose la régie comme nouvelle ; créée, le second
    la reconnaît dès qu'on l'ouvre, sans que l'ouvrir n'écrive rien."""
    SiteSettings.objects.create(pk=1, company_name="Sanitaire Fictif Sàrl")
    first, second = (
        services.store(
            [
                services.prepare(
                    samples_upload(
                        "Régie Modèle",
                        "Tél. gérance 022 000 00 20",
                        f"Bon de travail n° RM-778{number}",
                        f"Immeuble : Rue des Essais 1{number}, 1000 Exempleville",
                    )
                )
            ],
            source="depot",
            actor=bureau,
        )[0]
        for number in (1, 2)
    )
    page = office_client.get(reverse("intake:detail", args=[first.pk])).content.decode()
    assert "Régie Modèle" in page and "nouveau : à ajouter au répertoire" in page
    initial = initial_for(first)
    assert initial["requester_name"] == "Régie Modèle"
    assert (initial["requester_kind"], initial["requester_phone"]) == ("regie", "022 000 00 20")
    form = office_client.get(reverse("intake:create_request", args=[first.pk])).content.decode()
    assert 'name="requester_name" value="Régie Modèle"' in form
    assert '<option value="regie" selected>' in form
    data = {name: value for name, value in initial.items() if name.startswith("requester_")}
    services.create_request(first, _request_data(requester_id=None, **data), actor=bureau)
    regie = Requester.objects.get(name="Régie Modèle")
    page = office_client.get(reverse("intake:detail", args=[second.pk])).content.decode()
    assert reverse("directory:requester", args=[regie.pk]) in page
    second.refresh_from_db()
    assert second.proposed_requester_id is None and second.read_requester_name == "Régie Modèle"
    form = office_client.get(reverse("intake:create_request", args=[second.pk])).content.decode()
    assert f'name="requester_id" value="{regie.pk}"' in form


def samples_upload(*lines):
    from .conftest import upload

    return upload(samples.text_pdf(*lines))


@pytest.fixture
def office_client(login_client, bureau):
    return login_client(bureau)


def test_the_building_added_since_is_known_at_opening(office_client):
    [order] = receive(body="Fuite Rue des Essais 12, 1000 Exempleville.", key="b")
    assert order.proposed_building is None and order.proposed_street == "Rue des Essais"
    building = factories.building("Rue des Essais", "12", "1000", "Exempleville")
    page = office_client.get(reverse("intake:detail", args=[order.pk])).content.decode()
    assert reverse("directory:building", args=[building.pk]) in page and "déjà connu" in page
    order.refresh_from_db()
    assert order.proposed_building_id is None


# Client privé (R04-6) --------------------------------------------------------------------------

KITCHEN = (
    "Pouvez-vous me rappeler au 079 000 09 16 ? C'est pour ma cuisine.\n\n"
    "Ida Fictif\nRue des Essais 34\n1005 Exempleville"
)


def test_a_private_client_is_proposed_as_the_requester(office_client):
    [order] = receive(
        body=KITCHEN, sender="ida.fictif@exemple.test", subject="Rdv", key="p", name="Ida Fictif"
    )
    initial = initial_for(order)
    assert initial["requester_name"] == "Ida Fictif"
    assert initial["requester_kind"] == RequesterKind.PARTICULIER
    assert initial["requester_phone"] == "079 000 09 16"
    assert initial["requester_email"] == "ida.fictif@exemple.test"
    assert (initial["street"], initial["number"]) == ("Rue des Essais", "34")
    assert "contact_name" not in initial and "contact_phone" not in initial
    page = office_client.get(reverse("intake:create_request", args=[order.pk])).content.decode()
    box = page[page.index('id="id_contact_is_requester"') :]
    assert "checked" in box[: box.index(">")]  # « C'est le demandeur » (D-735)


def test_the_address_under_the_signature_of_a_private_client():
    text = (
        "Bonjour,\nMon évier est bouché, tél. 079 000 09 17.\nMerci d'avance et bonne journée\n"
        "Cordialement\nIda Fictif\nRue des Essais 35\n1005 Exempleville"
    )
    proposal = read(text, "ida.fictif@gmail.com", "Ida Fictif", "Évier")
    assert proposal.newcomer.kind == RequesterKind.PARTICULIER
    assert proposal.address.number == "35" and proposal.address_from == "email"


def test_a_known_client_is_chosen_by_the_same_address_only():
    client = factories.requester("Ida Fictif", kind="particulier", email="ida.fictif@gmail.com")
    found = read(KITCHEN, "ida.fictif@gmail.com", "Ida Fictif", "Rdv")
    assert (found.requester, found.newcomer) == (client, newcomers.NOBODY)
    assert found.address.number == "34"
    other = read(KITCHEN, "noe.fictif@gmail.com", "Noé Fictif", "Rdv")
    assert other.requester is None


@pytest.mark.parametrize(
    ("sender", "name", "body"),
    [
        # Quelqu'un d'une régie inconnue, avec son seul nom.
        ("claude.fictif@regie-inconnue.test", "Claude Fictif", "Fuite Rue des Essais 12."),
        ("claude.fictif@regie-inconnue.test", "Claude Fictif", "Notre locataire a une fuite."),
        ("concierge@immeuble-fictif.test", "Conciergerie", "Fuite dans ma cave."),
        ("info@societe-fictive.test", "Société Fictive SA", "Fuite dans notre cuisine."),
        ("noreply@portail-fictif.test", "Portail Fictif", "Bon de travail n° 12 à traiter."),
        ("ida@exemple.test", "Ida", "Fuite dans ma cuisine."),
    ],
)
def test_nothing_is_proposed_when_the_requester_is_not_sure(sender, name, body):
    found = read(body, sender, name, "Fuite")
    assert (found.requester, found.newcomer) == (None, newcomers.NOBODY)


def test_a_public_mailbox_alone_does_not_say_the_kind():
    """Une personne écrit d'une messagerie publique pour quelqu'un d'autre : son nom et son
    adresse sont repris, le type est au bureau de le dire."""
    body = "Fuite chez Mme Lou Fictif, Rue des Essais 12, 1005 Exempleville, tél. 078 000 09 30."
    found = read(body, "ida.fictif@gmail.com", "Ida Fictif", "Fuite")
    assert (found.newcomer.name, found.newcomer.kind) == ("Ida Fictif", "")
    assert (found.contact_name, found.phone) == ("Mme Lou Fictif", "078 000 09 30")


def test_the_phone_of_the_tenant_is_never_the_one_of_the_regie():
    author = Author(WRITER, "Régie Modèle")
    body = "Lavabo bouché chez Mme Jo Fictif, Rue des Essais 9, tél. 078 000 09 19."
    found = read(body, author.address, author.name, "Lavabo")
    assert (found.newcomer.phone, found.phone) == ("", "078 000 09 19")


def test_what_the_mail_says_of_the_requester_is_erased_with_its_text(bureau):
    """D-446 : le nom, le téléphone et l'adresse lus partent avec le texte ; ni journal ni alerte
    ne les portent."""
    [order] = receive(
        jpeg("a.jpg"), body=KITCHEN, sender="ida.fictif@exemple.test", key="q", name="Ida Fictif"
    )
    assert order.read_requester_phone == "079 000 09 16"
    services.create_request(order, _request_data(), actor=bureau)
    order.refresh_from_db()
    read_fields = [name for name in ReceivedOrder.PERSONAL_FIELDS if name.startswith("read_")]
    assert len(read_fields) == 4
    assert [getattr(order, name) for name in read_fields] == [""] * 4


# NPA à compléter (R04-3) -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "written",
    [
        "Rue des Essais 41, Exempleville",
        "au 42 rue des Essais à Exempleville",
        "Rue des Essais 43",
    ],
)
def test_an_address_without_postal_code_asks_for_it(office_client, written):
    [order] = receive(body=f"Fuite chez Mme Lou Fictif, {written}, 3e étage.", key="n")
    assert order.needs_postal_code and order.proposed_number in written
    for name in ("detail", "create_request"):
        page = office_client.get(reverse(f"intake:{name}", args=[order.pk])).content.decode()
        assert "NPA à compléter" in page
    factories.building(order.proposed_street, order.proposed_number, "1005", "Exempleville")
    page = office_client.get(reverse("intake:detail", args=[order.pk])).content.decode()
    assert "NPA à compléter" not in page and "immeuble déjà connu" in page
