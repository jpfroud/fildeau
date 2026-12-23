"""Propositions tirées d'un bon : régie, référence, adresse (FR-010, FR-011, D-173, R5, R12).

Une proposition n'est qu'un préremplissage : en cas de doute, rien n'est proposé plutôt
qu'une régie ou une adresse fausse.
"""

import time

import pytest

from apps.intake import proposals, words
from apps.intake.models import ProposedFrom, ReadFrom, SenderMemory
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
def test_another_requester_is_proposed_by_his_own_address_only():
    """Un particulier connu qui écrit : sa fiche est choisie (R04-6, D-751) ; jamais parce que le
    texte porte son nom, ni pour une autre adresse du même domaine."""
    known = factories.requester(
        "Locataire Fictif", kind="particulier", email="loc@prive-fictif.test"
    )
    assert proposals.propose("Locataire Fictif", "loc@prive-fictif.test").requester == known
    assert proposals.propose("Locataire Fictif", "autre@prive-fictif.test").requester is None
    assert proposals.propose("Locataire Fictif").requester is None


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
    assert proposals.reference_in(words.lines_of(line)) == reference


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


# Contact sur place, téléphone, étage et problème (spéc. 026, R4, R5) -------------------------


def _four(proposal) -> tuple:
    return (
        proposal.contact_name,
        proposal.contact_role,
        proposal.phone,
        proposal.floor,
        proposal.problem,
    )


def _expected(written) -> tuple:
    return (written.contact, written.role, written.phone, written.floor, written.problem)


@pytest.mark.django_db
@pytest.mark.parametrize("written", samples.READABLE, ids=lambda written: written.name)
def test_each_written_information_is_proposed(written):
    """SC-001 : chaque information écrite avec son mot habituel est proposée."""
    proposal = proposals.propose(written.text, "", body=written.body)
    assert _four(proposal) == _expected(written)
    source = ReadFrom.PDF if written.text else ReadFrom.EMAIL
    sources = (
        proposal.contact_from,
        proposal.phone_from,
        proposal.floor_from,
        proposal.problem_from,
    )
    assert set(sources) == {source}


@pytest.mark.django_db
@pytest.mark.parametrize("written", samples.TRAPS, ids=lambda written: written.name)
def test_traps_propose_nothing_false(written):
    """SC-002 : deux locataires, téléphone de la régie seul, étage absent, autre langue."""
    proposal = proposals.propose(written.text, "", body=written.body)
    assert _four(proposal) == _expected(written)


@pytest.mark.django_db
def test_the_regie_phone_is_never_the_contact_phone(regie):
    regie.phone = samples.REGIE_PHONE
    regie.save()
    text = f"Locataire : M. Paul Fictif, tél. {samples.REGIE_PHONE}"
    proposal = proposals.propose(text, samples.REGIE_EMAIL)
    assert proposal.requester == regie
    assert (proposal.contact_name, proposal.phone) == ("M. Paul Fictif", "")


@pytest.mark.django_db
def test_the_body_completes_what_the_pdf_does_not_say():
    text = f"Locataire : {samples.TENANT}"
    body = "Bonjour,\nTél. locataire : 079 000 00 01\nProblème : robinet qui goutte.\n"
    proposal = proposals.propose(text, "", body=body)
    assert (proposal.contact_name, proposal.contact_from) == (samples.TENANT, ReadFrom.PDF)
    assert (proposal.phone, proposal.phone_from) == ("079 000 00 01", ReadFrom.EMAIL)
    assert (proposal.problem, proposal.problem_from) == ("robinet qui goutte.", ReadFrom.EMAIL)


@pytest.mark.django_db
def test_the_phone_of_another_contact_in_the_body_is_not_taken():
    text = f"Locataire : {samples.TENANT}"
    body = "Locataire : M. Paul Fictif, tél. 079 000 00 03"
    proposal = proposals.propose(text, "", body=body)
    assert (proposal.contact_name, proposal.phone) == (samples.TENANT, "")


@pytest.mark.django_db
def test_the_pdf_comes_first():
    body = "Locataire : M. Paul Fictif, tél. 079 000 00 03\nÉtage : 5e\nProblème : autre chose."
    proposal = proposals.propose("\n".join(samples.FULL_LINES), "", body=body)
    assert _four(proposal) == (
        samples.TENANT,
        "occupant",
        samples.TENANT_PHONE,
        samples.FLOOR,
        samples.PROBLEM,
    )


@pytest.mark.django_db
def test_a_doubtful_pdf_value_is_not_completed_by_the_body():
    text = f"Locataire : {samples.TENANT}\nLocataire : M. Paul Fictif\nÉtage : 3e\n2e étage"
    body = "Locataire : Mme Claire Exemple\nÉtage : 5e"
    proposal = proposals.propose(text, "", body=body)
    assert (proposal.contact_name, proposal.floor) == ("", "")


@pytest.mark.django_db
def test_quotes_and_signature_of_the_body_are_not_read():
    body = (
        "Merci de passer rapidement.\n"
        "> Locataire : Mme Citée Fictif\n"
        "> Tél. 079 000 00 98\n\n"
        "Cordialement\n"
        f"{samples.REGIE}\n"
        "Concierge : M. Signature Fictif, 079 000 00 97\n"
    )
    proposal = proposals.propose("", "", body=body)
    assert _four(proposal) == ("", "", "", "", "")


@pytest.mark.django_db
def test_an_email_without_attachment_gives_the_009_proposals_from_its_body(regie):
    body = f"Ordre de la Régie Fictive\nBon de travail n° {samples.REFERENCE}\n" + (
        f"Immeuble : {samples.STREET} {samples.NUMBER}, {samples.POSTAL_CODE} {samples.CITY}"
    )
    proposal = proposals.propose("", "", body=body)
    assert (proposal.requester, proposal.proposed_from) == (regie, ProposedFrom.TEXT)
    assert proposal.reference == samples.REFERENCE
    assert proposal.address.street == samples.STREET


@pytest.mark.django_db
def test_invisible_characters_never_reach_a_proposal():
    text = "Locataire : Mme Anne\u202e Exem\u200bple, tél. 079\u2066 000 00 01"
    proposal = proposals.propose(text, "")
    assert (proposal.contact_name, proposal.phone) == (samples.TENANT, "079 000 00 01")


def test_fields_keep_each_value_within_its_column():
    proposal = proposals.Proposal(
        contact_name="Nom " * 80,
        contact_role="occupant",
        contact_from=ReadFrom.PDF,
        phone="079 000 00 01 / " * 5,
        phone_from=ReadFrom.PDF,
        floor="3" * 80,
        floor_from=ReadFrom.PDF,
        problem="p" * 9000,
        problem_from=ReadFrom.EMAIL,
    )
    fields = proposal.fields()
    assert len(fields["proposed_contact_name"]) <= 200
    assert fields["proposed_contact_phone"] == "" and fields["phone_read_from"] == ""
    assert len(fields["proposed_floor"]) <= 50
    assert len(fields["proposed_problem"]) <= 5000


@pytest.mark.parametrize("text", ["Straße", "İstanbul", "ﬁchier", "Œuvre", "àé😀ß"])
def test_folding_keeps_one_character_for_one_character(text):
    assert len(words.fold(text)) == len(text)


@pytest.mark.parametrize(
    "text",
    [
        "Locataire : " + "Mme " * 12_000,
        "Tél. locataire : " + "0" * 49_000,
        "Étage : " + "3e étage " * 5_000,
        "Problème :\n" + "a\n" * 24_000,
        ("chez Mme " + "A" * 400 + "\n") * 120,
    ],
    ids=["civilites", "chiffres", "etages", "lignes", "noms-longs"],
)
@pytest.mark.django_db
def test_the_four_readers_stay_fast_on_crafted_text(text):
    start = time.perf_counter()
    proposals.propose(text, "", body=text)
    assert time.perf_counter() - start < 5


# Concierge nommé en plus du contact (demande A10, D-618) -----------------------------------
CONCIERGE = "M. Jean Fictif"
CONCIERGE_PHONE = "079 000 00 08"


def _concierge(proposal) -> tuple:
    return (proposal.concierge_name, proposal.concierge_phone, proposal.concierge_from)


@pytest.mark.django_db
def test_a_tenant_and_a_concierge_are_both_proposed():
    text = (
        f"Locataire : {samples.TENANT}, tél. {samples.TENANT_PHONE}\n"
        f"Concierge : {CONCIERGE}, natel {CONCIERGE_PHONE}"
    )
    proposal = proposals.propose(text, "")
    assert (proposal.contact_name, proposal.contact_role, proposal.phone) == (
        samples.TENANT,
        "occupant",
        samples.TENANT_PHONE,
    )
    assert _concierge(proposal) == (CONCIERGE, CONCIERGE_PHONE, ReadFrom.PDF)
    fields = proposal.fields()
    assert (fields["proposed_concierge_name"], fields["proposed_concierge_phone"]) == (
        CONCIERGE,
        CONCIERGE_PHONE,
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "text",
    [
        f"Locataire : {samples.TENANT}\nConcierge : {CONCIERGE}\nTél. {CONCIERGE_PHONE}",
        f"Locataire : {samples.TENANT}\nTél. concierge : {CONCIERGE_PHONE}\n"
        f"Concierge : {CONCIERGE}",
        f"Concierge : {CONCIERGE}\nTél. {CONCIERGE_PHONE}\nLocataire : {samples.TENANT}",
    ],
    ids=["sous-le-concierge", "qualifie", "concierge-d-abord"],
)
def test_the_concierge_phone_is_never_the_tenant_phone(text):
    proposal = proposals.propose(text, "")
    assert (proposal.contact_name, proposal.phone) == (samples.TENANT, "")
    assert _concierge(proposal) == (CONCIERGE, CONCIERGE_PHONE, ReadFrom.PDF)


@pytest.mark.django_db
def test_the_tenant_phone_is_never_the_concierge_phone():
    text = f"Concierge : {CONCIERGE}\nLocataire : {samples.TENANT}\nTél. {samples.TENANT_PHONE}"
    proposal = proposals.propose(text, "")
    assert (proposal.contact_name, proposal.phone) == (samples.TENANT, samples.TENANT_PHONE)
    assert _concierge(proposal) == (CONCIERGE, "", ReadFrom.PDF)


@pytest.mark.django_db
def test_a_concierge_read_in_the_body_never_takes_the_tenant_number():
    """Locataire lu dans le PDF ; concierge et locataire dans le corps : le numéro écrit sous le
    locataire est le sien (revue de recette-corrections, n° 2)."""
    body = f"Concierge : {CONCIERGE}\nLocataire : {samples.TENANT}\nTél. {samples.TENANT_PHONE}"
    proposal = proposals.propose(f"Locataire : {samples.TENANT}", "", body=body)
    assert (proposal.contact_name, proposal.phone) == (samples.TENANT, samples.TENANT_PHONE)
    assert _concierge(proposal) == (CONCIERGE, "", ReadFrom.EMAIL)


@pytest.mark.django_db
@pytest.mark.parametrize("first", ["locataire", "concierge"])
def test_two_qualified_numbers_on_one_line_stay_apart(first):
    """« Tél. locataire : … Tél. concierge : … » sur une ligne, dans les deux ordres (n° 3)."""
    parts = {
        "locataire": f"Tél. locataire : {samples.TENANT_PHONE}",
        "concierge": f"Tél. concierge : {CONCIERGE_PHONE}",
    }
    second = "concierge" if first == "locataire" else "locataire"
    text = (
        f"Locataire : {samples.TENANT}\nConcierge : {CONCIERGE}\n{parts[first]}   {parts[second]}"
    )
    proposal = proposals.propose(text, "")
    assert proposal.phone == samples.TENANT_PHONE
    assert _concierge(proposal) == (CONCIERGE, CONCIERGE_PHONE, ReadFrom.PDF)


@pytest.mark.django_db
def test_a_name_stops_at_the_word_of_another_role():
    """« Locataire : … Concierge : …, tél. » sur une ligne, en deux colonnes (n° 4)."""
    text = f"Locataire : {samples.TENANT}    Concierge : {CONCIERGE}, {CONCIERGE_PHONE}"
    proposal = proposals.propose(text, "")
    assert (proposal.contact_name, proposal.phone) == (samples.TENANT, "")
    assert _concierge(proposal) == (CONCIERGE, CONCIERGE_PHONE, ReadFrom.PDF)


@pytest.mark.django_db
def test_on_one_line_each_keeps_its_own_number():
    text = (
        f"Locataire : {samples.TENANT}, tél. {samples.TENANT_PHONE}, "
        f"concierge : {CONCIERGE}, tél. {CONCIERGE_PHONE}"
    )
    proposal = proposals.propose(text, "")
    assert proposal.phone == samples.TENANT_PHONE
    assert _concierge(proposal) == (CONCIERGE, CONCIERGE_PHONE, ReadFrom.PDF)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "text",
    [
        f"Concierge : {CONCIERGE}, natel {CONCIERGE_PHONE}",
        f"Contact sur place : {CONCIERGE}\nConcierge : {CONCIERGE}",
        f"Locataire : {samples.TENANT}\nConcierge : {CONCIERGE}\nConcierge : Mme Rose Fictif",
    ],
    ids=["seul-contact", "meme-personne", "deux-concierges"],
)
def test_no_second_concierge_proposal(text):
    """Le concierge seul est le contact ; la même personne ou deux noms : pas de concierge."""
    assert _concierge(proposals.propose(text, "")) == ("", "", "")


@pytest.mark.django_db
def test_the_body_names_the_concierge_the_pdf_does_not():
    body = f"Bonjour,\nConcierge : {CONCIERGE}, {CONCIERGE_PHONE}\n"
    proposal = proposals.propose(f"Locataire : {samples.TENANT}", "", body=body)
    assert (proposal.contact_name, proposal.contact_from) == (samples.TENANT, ReadFrom.PDF)
    assert _concierge(proposal) == (CONCIERGE, CONCIERGE_PHONE, ReadFrom.EMAIL)


def test_the_concierge_fields_keep_within_their_columns():
    proposal = proposals.Proposal(
        concierge_name="N" * 300, concierge_phone="0" * 60, concierge_from=ReadFrom.PDF
    )
    fields = proposal.fields()
    assert len(fields["proposed_concierge_name"]) == 200
    assert fields["proposed_concierge_phone"] == ""
    assert fields["concierge_read_from"] == ReadFrom.PDF
    assert proposals.Proposal().fields()["concierge_read_from"] == ""
