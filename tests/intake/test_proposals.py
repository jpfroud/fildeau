"""Propositions tirées d'un bon : régie, référence, adresse (FR-010, FR-011, D-173, R5, R12).

Une proposition n'est qu'un préremplissage : en cas de doute, rien n'est proposé plutôt
qu'une régie ou une adresse fausse.
"""

import time

import pytest

from apps.intake import proposals
from apps.intake.models import ProposedFrom, SenderMemory
from tests import factories

from . import samples

TEXT = "\n".join(
    [
        samples.REGIE,
        "Chemin de la Gérance 1, 1001 Exempleville",
        f"Bon de travail n° {samples.REFERENCE}",
        f"Immeuble : {samples.STREET} {samples.NUMBER}, {samples.POSTAL_CODE} {samples.CITY}",
    ]
)


@pytest.fixture
def regie(db):
    return factories.requester(
        samples.REGIE, email=samples.REGIE_EMAIL, address=samples.REGIE_ADDRESS
    )


@pytest.mark.django_db
def test_sender_already_used_for_a_regie_wins(regie):
    other = factories.requester("Gérance Autre SA", email="contact@gerance-autre.test")
    SenderMemory.objects.create(address="secretariat@ailleurs.test", requester=other)
    proposal = proposals.propose(TEXT, "secretariat@ailleurs.test")
    assert proposal.requester == other
    assert proposal.proposed_from == ProposedFrom.SENDER


@pytest.mark.django_db
def test_ambiguous_sender_is_not_used(regie):
    SenderMemory.objects.create(address="tous@ailleurs.test", requester=regie, ambiguous=True)
    assert proposals.propose("", "tous@ailleurs.test").requester is None


@pytest.mark.django_db
def test_same_email_as_the_regie(regie):
    proposal = proposals.propose("", samples.REGIE_EMAIL.upper())
    assert (proposal.requester, proposal.proposed_from) == (regie, ProposedFrom.EMAIL)


@pytest.mark.django_db
def test_same_domain_as_a_single_regie(regie):
    proposal = proposals.propose("", "comptabilite@regie-fictive.test")
    assert (proposal.requester, proposal.proposed_from) == (regie, ProposedFrom.DOMAIN)


@pytest.mark.django_db
def test_domain_shared_by_two_regies_proposes_nothing(regie):
    factories.requester("Régie Voisine SA", email="info@regie-fictive.test")
    assert proposals.propose("", "comptabilite@regie-fictive.test").requester is None


@pytest.mark.django_db
def test_public_mail_domain_never_designates_a_regie(regie):
    factories.requester("Régie Gmail SA", email="regie.gmail@gmail.com")
    assert proposals.propose("", "quelquun@gmail.com").requester is None


@pytest.mark.django_db
def test_regie_name_read_in_the_text_without_legal_form(regie):
    proposal = proposals.propose("Ordre de la Régie Fictive, à traiter", "")
    assert (proposal.requester, proposal.proposed_from) == (regie, ProposedFrom.TEXT)


@pytest.mark.django_db
def test_two_regie_names_of_same_length_propose_nothing(regie):
    factories.requester("Régie Fictiva SA")
    assert proposals.propose("Régie Fictive SA et Régie Fictiva SA", "").requester is None


@pytest.mark.django_db
def test_only_regies_are_proposed():
    factories.requester("Locataire Fictif", kind="particulier", email="loc@prive-fictif.test")
    assert proposals.propose("Locataire Fictif", "loc@prive-fictif.test").requester is None


@pytest.mark.parametrize(
    ("line", "reference"),
    [
        ("Bon de travail n° BT-2026-0042", "BT-2026-0042"),
        ("Ordre de travail : OT 7781", ""),
        ("Ordre de travail : 7781", "7781"),
        ("Réf. client 55/2026", "55/2026"),
        ("Référence : AB-12.7", "AB-12.7"),
        ("N° du bon : 123456", "123456"),
        ("Bon de travail sans numéro", ""),
        ("Référence : DOSSIER", ""),
    ],
)
def test_reference(line, reference):
    assert proposals.reference_in(proposals.lines_of(line)) == reference


@pytest.mark.django_db
def test_building_address_before_the_regie_letterhead(regie):
    proposal = proposals.propose(TEXT, samples.REGIE_EMAIL)
    address = proposal.address
    assert (address.street, address.number, address.postal_code, address.city) == (
        samples.STREET,
        samples.NUMBER,
        samples.POSTAL_CODE,
        samples.CITY,
    )
    assert proposal.reference == samples.REFERENCE


@pytest.mark.django_db
def test_regie_address_is_never_proposed_as_the_building(regie):
    text = "Chemin de la Gérance 1\n1001 Exempleville\nFuite à réparer"
    assert proposals.propose(text, samples.REGIE_EMAIL).address is None


@pytest.mark.django_db
def test_known_building_is_found():
    building = factories.building(samples.STREET, samples.NUMBER, samples.POSTAL_CODE, samples.CITY)
    proposal = proposals.propose("Concerne : rue des essais 12\n1000 Exempleville", "")
    assert proposal.building == building


@pytest.mark.django_db
def test_address_without_postal_code_is_not_proposed():
    assert proposals.propose("Rue des Essais 12, au fond de la cour", "").address is None


@pytest.mark.django_db
def test_crafted_text_is_analysed_quickly(regie):
    """Textes fabriqués pour faire durer les expressions régulières (R12) : moins d'1 s."""
    crafted = "\n".join(
        [
            "rue " + "a " * 400 + "1",
            "Bon de travail n° " + "1-" * 4000,
            "1000 " + "Ville " * 2000,
            "Référence " + "#" * 3000 + "1",
            "chemin " + "de la " * 3000 + ", 12",
        ]
        * 20
    )
    started = time.monotonic()
    proposals.propose(crafted, samples.REGIE_EMAIL)
    assert time.monotonic() - started < 1.0


def test_fields_are_cut_to_their_columns():
    address = proposals.Address("Rue " + "x" * 300, "1" * 30, "1000", "V" * 150)
    fields = proposals.Proposal(reference="R" * 150, address=address).fields()
    assert len(fields["proposed_reference"]) == 100
    assert len(fields["proposed_street"]) == 200
    assert len(fields["proposed_number"]) == 20
    assert len(fields["proposed_city"]) == 100
    assert fields["proposed_from"] == ""
