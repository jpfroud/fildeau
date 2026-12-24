"""Ce qui est lu dans un bon (recette du 22.12.2026, partie B ; décisions D-742 à D-746).

Règle de fond : ce qui n'est pas sûr n'est pas rempli. Une adresse fausse envoie un ouvrier au
mauvais endroit ; ni prix ni nom de régie n'arrivent chez un technicien par un texte rempli
d'avance. Un essai par phrase relevée pendant la recette (noms et rues inventés), puis une famille
de vingt bons (``family``)."""

import time

import pytest

from apps.core.models import SiteSettings
from apps.intake import proposals
from tests import factories

from . import family, samples

HEAD = (
    "Régie Fictive\nChemin de la Gérance 1, 1001 Exempleville\nTél. gérance 022 000 00 10\n"
    "Bon de travail n° BT-2026-0200\n"
)


@pytest.fixture
def company(db):
    """Nom de l'entreprise des Paramètres : son adresse, sur un bon, est celle du destinataire."""
    return SiteSettings.objects.create(pk=1, company_name=family.COMPANY)


def written(address) -> str:
    if address is None:
        return ""
    return f"{address.street} {address.number}, {address.postal_code} {address.city}"


def read(text: str = "", body: str = "", **kwargs):
    return proposals.propose(text, body=body, **kwargs)


# L'adresse des travaux (R01-1) -------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Régie Fictive\nTél. 022 000 00 10\n"
        f"À l'attention de {family.COMPANY}, Route du Dépôt 4, 1027 Exemplebourg\n"
        "Demande de travaux\nMadame, Monsieur,\n"
        "Merci d'intervenir chez Mme Dominique Fictif, 4e étage, "
        "Rue des Essais 12, 1000 Exempleville.\nAvec nos meilleures salutations.\nRégie Fictive",
        "Régie Fictive\nChemin de la Gérance 1\n1001 Exempleville\n"
        f"{family.COMPANY}\nRoute du Dépôt 4\n1027 Exemplebourg\nDemande de travaux\n"
        "Merci d'intervenir chez Mme Dominique Fictif, Rue des Essais 12, 1000 Exempleville.",
        "Régie Fictive\nBon de travail n° RM-8803\n"
        "Adresse de facturation : Régie Fictive, Chemin de la Gérance 1, 1001 Exempleville\n"
        "Adresse des travaux : Rue des Essais 12, 1000 Exempleville",
        "Régie Fictive\nBon de travail n° RM-8804\n"
        "Adresse des travaux : Rue des Essais 12, 1000 Exempleville\n"
        "Adresse de facturation : Régie Fictive, Chemin de la Gérance 1, 1001 Exempleville",
        "Régie Fictive\nBon de travail n° RM-8805\n"
        "Facture à :\nM. Bob Exemple\nChemin de la Gérance 1\n1001 Exempleville\n"
        "Lieu des travaux : Rue des Essais 12, 1000 Exempleville",
        "Régie Fictive\nChemin de la Gérance 1, 1001 Exempleville\nBon de travail n° RM-8806\n"
        "Locataire : Mme Lou Exemple, Rue des Essais 12, 1000 Exempleville, tél. 078 000 05 04",
        "Régie Fictive\nBon de travail n° RM-8807\nLocataire : Mme Lou Exemple\n"
        "Rue des Essais 12\n1000 Exempleville",
        "Régie Fictive\nBon de travail n° RM-8808\n"
        "Propriétaire : M. Exemple, Chemin du Modèle 90, 1022 Exemplebourg\n"
        "Immeuble : Rue des Essais 12, 1000 Exempleville",
        "Bon de travail n° RM-8809\nImmeuble : Rue des Essais 12, 1000 Exempleville\n"
        "Problème : évier bouché.\n"
        "Merci d'envoyer votre facture à la Régie Fictive, Chemin de la Gérance 1, "
        "1001 Exempleville.",
    ],
    ids=[
        "a-l-attention-de",
        "sous-le-nom-de-l-entreprise",
        "facturation-avant",
        "facturation-apres",
        "facture-a-sur-plusieurs-lignes",
        "ligne-du-locataire",
        "sous-le-locataire",
        "proprietaire",
        "pied-de-page",
    ],
)
def test_the_address_is_the_one_of_the_work(company, text):
    proposal = read(text)
    assert written(proposal.address) == "Rue des Essais 12, 1000 Exempleville"
    assert proposal.other_addresses == []


def test_the_address_of_the_company_is_never_proposed(company):
    """Sans adresse des travaux : rien, jamais celle du destinataire ni de la régie."""
    text = (
        "Régie Fictive\nChemin de la Gérance 1, 1001 Exempleville\n"
        f"{family.COMPANY.upper()}\nRoute du Dépôt 4\n1027 Exemplebourg\n"
        "Demande de travaux\nMerci de nous rappeler."
    )
    proposal = read(text)
    assert (proposal.address, proposal.other_addresses) == (None, [])


@pytest.mark.django_db
def test_two_possible_addresses_fill_nothing_and_are_both_offered():
    text = HEAD + (
        "Immeuble : Rue des Essais 12, 1000 Exempleville\n"
        "Bâtiment : Rue des Essais 14, 1000 Exempleville\n"
    )
    proposal = read(text)
    assert proposal.address is None and proposal.building is None
    assert [written(address) for address in proposal.other_addresses] == [
        "Rue des Essais 12, 1000 Exempleville",
        "Rue des Essais 14, 1000 Exempleville",
    ]
    assert proposal.fields()["proposed_street"] == ""


@pytest.mark.django_db
def test_the_same_address_written_twice_is_one_address():
    text = HEAD + (
        "Immeuble : Ch. des Essais 12, 1000 Exempleville\n"
        "Adresse d'intervention : Chemin des Essais 12\n"
    )
    assert written(read(text).address) == "Ch. des Essais 12, 1000 Exempleville"


@pytest.mark.django_db
def test_an_address_only_under_another_person_is_offered_not_filled():
    text = HEAD + "Concierge : M. Paul Exemple, Rue des Essais 14, 1000 Exempleville\n"
    proposal = read(text)
    assert proposal.address is None
    assert [written(address) for address in proposal.other_addresses] == [
        "Rue des Essais 14, 1000 Exempleville"
    ]


@pytest.mark.parametrize("number", ["12-14", "65-67", "16/18", "12 bis", "24 A", "3B"])
@pytest.mark.parametrize(
    "line",
    [
        "Immeuble : Rue des Essais {}, 1000 Exempleville",
        "Merci d'intervenir chez Mme Lou Exemple, Rue des Essais {}, 1000 Exempleville.",
    ],
    ids=["champ", "phrase"],
)
@pytest.mark.django_db
def test_the_number_of_the_building_is_read_whole(line, number):
    """« 12-14 » n'est pas « 12 » : tout le numéro va dans « N° » (R01-4)."""
    proposal = read(HEAD + line.format(number))
    assert written(proposal.address) == f"Rue des Essais {number}, 1000 Exempleville"
    assert proposal.fields()["proposed_number"] == number


# Le problème, sans prix ni régie (R01-2, R04-2) ---------------------------------------------

FORBIDDEN = ("CHF", "300", "450", "800", "Régie", "Gérance", "Claude", "www", "022 000 00 1")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "after",
    [
        "Budget accordé par le propriétaire : CHF 800.–",
        "Régie Fictive SA – Chemin de la Gérance 1 – 1001 Exempleville – www.regie-fictive.test",
        "Le propriétaire ne paie pas au-delà de CHF 300.–.",
        "Avec nos meilleures salutations\nRégie Fictive\nM. Claude Exemple",
        "Montant maximum sans devis : CHF 300.–",
        "Prix convenu : CHF 450.– TTC",
        "Délai : sous 5 jours",
        "En cas de question : M. Claude Exemple, gérant technique, 022 000 00 15",
        "Fr. 300.- au plus.",
        "Merci d'envoyer votre facture à la Régie Fictive, Chemin de la Gérance 1.",
        "Tél. gérance 022 000 00 10",
        "page 1/5\fConditions générales, page 2\n2.1 Immeuble : tout dommage est annoncé à la "
        "Régie Fictive, Rue du Siège 21, 1007 Exempleville, téléphone : 022 000 02 01.",
        "Conditions générales\nLes travaux de plus de 450 francs demandent un devis.",
    ],
    ids=[
        "budget",
        "pied-de-page",
        "proprietaire",
        "salutations",
        "montant-maximum",
        "prix",
        "delai",
        "question",
        "francs",
        "facture",
        "telephone-de-la-regie",
        "page-suivante",
        "conditions-generales",
    ],
)
def test_the_problem_stops_before_the_price_and_the_regie(after):
    text = HEAD + f"Locataire : Mme Lou Exemple\nProblème :\nSiphon bouché.\n{after}"
    problem = read(text).problem
    assert problem == "Siphon bouché."
    assert not [word for word in FORBIDDEN if word in problem]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Siphon bouché. Montant maximum CHF 300.- sans devis.", "Siphon bouché."),
        ("Siphon bouché, budget max. CHF 300.-", "Siphon bouché"),
        ("Siphon bouché. La Régie Fictive passera jeudi.", "Siphon bouché."),
        (
            "Siphon bouché. Rappeler la gérance à la fin.",
            "Siphon bouché. Rappeler la gérance à la fin.",
        ),
        ("Refaire 12 joints. 300 fr. au plus. Sécher le sol.", "Refaire 12 joints. Sécher le sol."),
    ],
    ids=["phrase", "fin-de-phrase", "nom-de-la-regie", "mot-gerance", "milieu"],
)
def test_in_a_kept_line_the_sentence_with_a_price_or_the_regie_goes(line, expected):
    assert read(HEAD + f"Problème : {line}").problem == expected


@pytest.mark.django_db
def test_a_known_regie_never_stays_in_the_problem():
    """Le nom sans le mot « régie » : reconnu parce que la régie est au répertoire."""
    factories.requester("Dupontel & Fictif SA", email=samples.REGIE_EMAIL)
    text = "Bon de travail n° 12\nProblème : évier bouché. Dupontel & Fictif attend votre appel."
    assert read(text, sender=samples.REGIE_EMAIL).problem == "évier bouché."


@pytest.mark.django_db
def test_the_ten_lines_of_a_problem_stay():
    steps = [
        "1. Fuite au raccord du lave-vaisselle.",
        "2. Le voisin du dessous, M. Exemple (076 000 00 63), a une tache au plafond.",
        "3. Fermer l'arrivée d'eau avant de démonter.",
        "4. La vanne d'arrêt est derrière le meuble.",
        "5. Démonter le socle avec soin.",
        "6. Remplacer le flexible.",
        "7. Contrôler le siphon.",
        "8. Sécher le sol.",
        "9. Faire des photos avant et après.",
        "10. Rappeler la gérance à la fin.",
    ]
    text = HEAD + "Problème :\n" + "\n".join(steps) + "\nDélai : sous 3 jours"
    assert read(text).problem == "\n".join(steps)


SIGNATURE = (
    "Meilleures salutations\n\nClaude Exemple\nGérant technique\nRégie Fictive SA\n"
    "Chemin de la Gérance 1\n1001 Exempleville\nTél. direct : 022 000 00 55\n"
    "Mobile : 079 000 99 99\nwww.regie-fictive.test\n"
)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            "Bonjour,\n\nPouvez-vous passer Rue du Courriel 10, 1005 Exempleville, 2e étage, chez "
            "M. Kai Modèle, tél. 078 000 09 20 : lavabo bouché. Montant maximum CHF 300.- sans "
            "devis.\n\nRégie Modèle SA\n",
            "lavabo bouché.",
        ),
        (family.BONS[-1].body, "Siphon bouché & mauvaises odeurs"),
        (
            "Bonjour,\n\nLe chauffe-eau de Mme Abi Modèle ne chauffe plus. Rue du Courriel 27, "
            f"1005 Exempleville, 2e étage. On peut l'appeler au 078 000 09 09.\n\n{SIGNATURE}",
            "Le chauffe-eau de Mme Abi Modèle ne chauffe plus.",
        ),
        (
            "Bonjour,\n\nURGENT : grosse fuite, l'eau coule chez les voisins.\n"
            "M. et Mme Noé et Zoé Modèle, Rue du Courriel 43, 1005 Exempleville, 4e étage, "
            "078/000.09.24 ou 022 000 09 24.\nMerci de passer aujourd'hui.\n\nRégie Fictive\n",
            "grosse fuite, l'eau coule chez les voisins.",
        ),
        (
            "Bonjour,\n\nTache d'humidité au plafond chez M. Ugo Modèle, Rue du Courriel 22, "
            "1005 Exempleville, 2e étage, tél. 078 000 09 04. Photos jointes.\n\nRégie Fictive\n",
            "Tache d'humidité au plafond.",
        ),
        ("Bonjour,\n\nMerci de traiter le bon ci-joint.\n\nRégie Fictive\n", ""),
        ("Je suis absent jusqu'au 5 janvier 2027. En cas d'urgence : 022 000 00 10.", ""),
        ("Profitez de nos prix d'hiver. Pour vous désinscrire, cliquez ici.", ""),
    ],
    ids=[
        "montant",
        "tableau",
        "signature",
        "urgent",
        "photos-jointes",
        "voir-le-bon",
        "absence",
        "publicite",
    ],
)
def test_the_text_of_an_email_gives_the_problem_alone(body, expected):
    """Rien de sûr : description vide, le texte de l'e-mail se lit à côté (R04-2)."""
    problem = read(body=body).problem
    assert problem == expected
    assert not [word for word in (*FORBIDDEN, "salutations", "99 99") if word in problem]


# Les noms en entier (R01-3) ----------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    "name",
    [
        "Mme Rosa de la Fictive",
        "Mme Ana dos Exemple",
        "M. João dos Santos",
        "M. Jan van der Exemple",
        "M. Karim ben Exemple",
        "Mme Maria das Fictives",
        "M. Omar bin Exemple",
        "Mme Eva zu Exemple",
        "M. Bas ten Exemple",
        "Mme Nora el Exemple",
        "M. Juan y Exemple",
        "M. Pierre d'Exemple",
        "Mme Lina ter Exemple",
        "M. J.-P. Exemple",
        "Mme Maria da Fictive",
        "Mlle Kim von Exemple",
        "M. Ali El Exemple",
        "Mme Le Exemple",
        "M. Paolo del Exemple",
        "Mme Marie-Antoinette de la Très-Longue-Rivière-Exemple",
        "M. et Mme Exemple",
        "Famille Exemple",
        "EXEMPLE Camille",
    ],
)
def test_the_name_is_read_whole(name):
    assert read(HEAD + f"Locataire : {name}\nTéléphone : 078 000 03 01").contact_name == name
    if name.startswith(("M", "F")):
        assert read(body=f"Bonjour, évier bouché chez {name}, 2e étage.").contact_name == name


@pytest.mark.django_db
@pytest.mark.parametrize(
    "line",
    ["Locataire : Mme Rosa fuente", "Locataire : Rosa pérez exemple"],
    ids=["civilite", "sans-civilite"],
)
def test_a_name_half_understood_is_not_proposed(line):
    assert read(HEAD + line).contact_name == ""


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("line", "name"),
    [
        ("Évier bouché chez Mme Exemple au 2e étage", "Mme Exemple"),
        ("Évier bouché chez Mme Exemple et chez son voisin", "Mme Exemple"),
        ("Évier bouché chez Mme Anne Exemple de la Régie Fictive", "Mme Anne Exemple"),
        ("Évier bouché chez Mme Exemple dans la cuisine", "Mme Exemple"),
        ("Évier bouché chez Mme Exemple tél. 078 000 00 01", "Mme Exemple"),
    ],
)
def test_the_sentence_after_the_name_is_not_the_name(line, name):
    assert read(body=line).contact_name == name


# Les autres façons de l'écrire (R01-10) -----------------------------------------------------

SAME_PERSON = "Locataire : Mme Lou Exemple\n"


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (
            "Locataires : Mme Lou Exemple et M. Bob Fictif\n"
            "Tél. : +41 (0)79 000 00 41 / 079 000 00 42",
            {
                "contact_name": "Mme Lou Exemple et M. Bob Fictif",
                "phone": "+41 (0)79 000 00 41 / 079 000 00 42",
            },
        ),
        (
            SAME_PERSON + "Téléphones : 078 000 00 43 et 078 000 00 44",
            {"contact_name": "Mme Lou Exemple", "phone": "078 000 00 43 / 078 000 00 44"},
        ),
        (
            SAME_PERSON + "Tél. privé 022 000 00 45\nTél. portable 079 000 00 46",
            {"phone": "022 000 00 45 / 079 000 00 46"},
        ),
        (
            SAME_PERSON + "Tél. 022 000 00 45\n079 000 00 46",
            {"phone": "022 000 00 45 / 079 000 00 46"},
        ),
        ("ORDRE DE TRAVAUX N° 456789", {"reference": "456789"}),
        (
            "Description des travaux\nLe siphon de l'évier fuit.\nLe meuble est mouillé.",
            {"problem": "Le siphon de l'évier fuit.\nLe meuble est mouillé."},
        ),
        (
            "Travaux demandés : remplacer le mitigeur de la douche.",
            {"problem": "remplacer le mitigeur de la douche."},
        ),
        (
            "Travaux demandés\nRemplacer le mitigeur de la douche.",
            {"problem": "Remplacer le mitigeur de la douche."},
        ),
    ],
    ids=[
        "locataires",
        "telephones",
        "prive-et-portable",
        "l-un-sous-l-autre",
        "ordre-de-travaux",
        "texte-a-la-ligne",
        "travaux-demandes",
        "travaux-demandes-a-la-ligne",
    ],
)
@pytest.mark.django_db
def test_the_other_ways_of_writing_it_are_read_too(lines, expected):
    head = "Régie Fictive\nChemin de la Gérance 1, 1001 Exempleville\nTél. gérance 022 000 00 10\n"
    proposal = read(head + lines + "\n")
    assert {name: getattr(proposal, name) for name in expected} == expected


@pytest.mark.parametrize(
    "below",
    [
        "Tél. concierge\n079 000 00 42",
        "Tél. concierge : 079 000 00 42",
        "Tél. de la régie\n022 000 00 42",
        "4567890123",
        "Régie Fictive\n022 000 00 42",
    ],
)
@pytest.mark.django_db
def test_the_phone_of_another_person_is_never_the_second_of_the_tenant(below):
    text = HEAD + SAME_PERSON + f"Tél. 079 000 00 41\n{below}\nTravaux : évier bouché.\n"
    assert read(text).phone == "079 000 00 41"


# La localité (R04-1) -----------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("street", "number", "body"),
    [
        (
            "Rue des Essais",
            "12",
            "Bonjour, je n'ai pas eu de réponse pour la fuite chez M. Modèle, 2e étage, "
            "Rue des Essais 12, 1005 Exempleville. Quand passez-vous ?",
        ),
        (
            "Chemin du Modèle",
            "8",
            "Bonjour,\n\nFuite sous l'évier chez Mme Camille Modèle, 3e étage, Chemin du Modèle 8, "
            "1005 Exempleville. Merci de passer rapidement.\n\nRégie Fictive\n",
        ),
        (
            "Chemin du Modèle",
            "8",
            "Bonjour,\n\nSiphon à remplacer au Chemin du Modèle 8, 1005 Exempleville chez "
            "Mme Camille Modèle, 3e étage.\n\nRégie Fictive\n",
        ),
    ],
    ids=["relance", "merci-de-passer", "chez"],
)
def test_a_known_building_is_recognised_in_a_sentence(street, number, body):
    building = factories.building(street, number, "1005", "Exempleville")
    proposal = read(body=body)
    assert proposal.address.city == "Exempleville"
    assert proposal.building == building


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("place", "city"),
    [
        ("1005 Exempleville. Quand passez-vous ?", "Exempleville"),
        ("1005 Exempleville chez Mme Modèle", "Exempleville"),
        ("1005 Exempleville Merci de passer", "Exempleville"),
        ("1005 Exempleville, 2e étage", "Exempleville"),
        ("1005 Exempleville – 2e étage", "Exempleville"),
        ("1005 Exempleville (rez)", "Exempleville"),
        ("1011 Exempleville 26", "Exempleville"),
        ("1018 Le Grand-Exemple, 2e étage", "Le Grand-Exemple"),
        ("1018 Le Grand Exemple. Merci", "Le Grand Exemple"),
        ("1028 Plan-les-Exemples", "Plan-les-Exemples"),
        ("1028 Plan les Exemples et environs", "Plan les Exemples"),
        ("1013 Petit-Exemple Mme Modèle", "Petit-Exemple"),
        ("1052 L'Exemple-sur-Lac", "L'Exemple-sur-Lac"),
        ("CH-1005 Exempleville Tél. 078 000 00 01", "Exempleville"),
        ("1005 EXEMPLEVILLE LOCATAIRE MODELE", "EXEMPLEVILLE"),
    ],
)
def test_the_city_stops_where_the_sentence_goes_on(place, city):
    text = HEAD + f"Immeuble : Rue des Essais 12, {place}"
    assert read(text).address.city == city


@pytest.mark.django_db
def test_the_directory_gives_the_city_of_the_postal_code():
    """« 1005 EXEMPLEVILLE » : la localité du répertoire pour ce NPA, écrite comme lui."""
    building = factories.building("Rue des Essais", "14", "1005", "Exempleville")
    address = read(HEAD + "Immeuble : RUE DES ESSAIS 16, 1005 EXEMPLEVILLE GE").address
    assert (address.postal_code, address.city) == ("1005", "Exempleville")
    known = read(HEAD + "Immeuble : RUE DES ESSAIS 14 - 1005 EXEMPLEVILLE-CENTRE")
    assert known.building == building


# La famille de vingt bons --------------------------------------------------------------------


def test_the_family_is_twenty_different_bons():
    assert len(family.BONS) == 20
    assert len({bon.text or bon.body for bon in family.BONS}) == 20


@pytest.mark.parametrize("bon", family.BONS, ids=lambda bon: bon.name)
def test_a_bon_of_the_family_is_read_right_or_not_at_all(company, bon):
    proposal = read(bon.text, body=bon.body)
    found = {
        "adresse": written(proposal.address),
        "autres": tuple(written(address) for address in proposal.other_addresses),
        "contact": proposal.contact_name,
        "telephone": proposal.phone,
        "etage": proposal.floor,
        "probleme": proposal.problem,
    }
    assert found == {
        "adresse": bon.address,
        "autres": bon.offered,
        "contact": bon.contact,
        "telephone": bon.phone,
        "etage": bon.floor,
        "probleme": bon.problem,
    }
    assert not [word for word in bon.never if word in proposal.problem]


# Texte fabriqué exprès -----------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    "line",
    [
        "Rue des Essais " * 3_400,
        "12-14/" * 8_400,
        "1005 Le Grand de la " * 2_500,
        "chez Mme de la van der " * 2_200,
        "CHF 300.- " * 5_000,
        "Régie Fictive " * 3_600,
        "a" * 50_000,
        "« " * 25_000,
        "Immeuble : " * 4_600,
        "fuite, " * 7_200,
        "fuite " + "a " * 24_000 + "x",
    ],
    ids=[
        "rues",
        "numeros",
        "localites",
        "noms",
        "montants",
        "regies",
        "mot",
        "signes",
        "mots-du-lieu",
        "problemes",
        "petits-mots",
    ],
)
def test_one_line_of_fifty_thousand_characters_is_read_quickly(line):
    text = f"Problème : {line}"[:50_000]
    started = time.perf_counter()
    read(text, body=text)
    assert time.perf_counter() - started < 2.0


@pytest.mark.django_db
@pytest.mark.parametrize("words", ["a la", "a l'adresse", "de la", "au", "et", "n°", "chez de la"])
def test_a_line_that_repeats_small_words_is_read_quickly(words):
    """« fuite », cent fois « a la », puis « x » : lue en moins d'une seconde, et gardée."""
    line = f"fuite {f'{words} ' * 100}x"
    started = time.perf_counter()
    problem = read("", body=line).problem
    assert time.perf_counter() - started < 1.0
    assert problem.lower().startswith("fuite")
