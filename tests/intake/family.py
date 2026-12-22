"""Vingt bons inventés, tous différents, écrits comme les régies les écrivent (recette du
22.12.2026, R01-1 à R01-3, R04-1, R04-2) : tableau à deux colonnes, lettre, e-mail court, bon de
cinq pages.

Régies, entreprise, rues, personnes et numéros inventés (« 0xx 000 xx xx »). Le texte est celui
que rend la lecture d'un PDF : deux colonnes se suivent sur une ligne, une cellule de tableau
prend sa propre ligne, un saut de page est « \\f ». ``never`` : ce qu'un technicien ne lit jamais.
"""

from dataclasses import dataclass

COMPANY = "Sanitaire Fictif Sàrl"
PAGE = "\f"


@dataclass(frozen=True)
class Bon:
    """Un bon inventé et ce qui doit en être proposé (vide : rien, et la page le dit)."""

    name: str
    text: str = ""
    body: str = ""
    address: str = ""  # « rue numéro, NPA localité »
    offered: tuple[str, ...] = ()  # plusieurs adresses possibles : chacune en un toucher
    contact: str = ""
    phone: str = ""
    floor: str = ""
    problem: str = ""
    never: tuple[str, ...] = ()


def lines(*written: str) -> str:
    return "\n".join(written)


_TERMS = [
    line
    for number in range(1, 13)
    for line in (
        f"2.{number} Immeuble : tout dommage est annoncé à la Régie Fictive, "
        f"Rue du Siège 2{number},",
        "1007 Exempleville, téléphone : 022 000 02 01. Locataire : prévenu 48 heures avant.",
        "Étage : à préciser sur la facture. Travaux : CHF 300.– au plus sans devis.",
    )
]

BONS = (
    Bon(
        "fiche-simple",
        text=lines(
            "Régie Fictive",
            "Chemin de la Gérance 1, 1001 Exempleville",
            "Tél. gérance 022 000 00 10",
            "Bon de travail n° BT-2026-1001",
            "Date : 21.12.2026",
            "Immeuble : Rue des Essais 12, 1000 Exempleville",
            "Étage : 3e étage",
            "Locataire : Mme Anne Exemple",
            "Téléphone : 078 000 00 01",
            "Problème :",
            "Fuite sous l'évier de la cuisine.",
            "Délai : sous 5 jours ouvrables",
            "Facture à adresser à la gérance.",
        ),
        address="Rue des Essais 12, 1000 Exempleville",
        contact="Mme Anne Exemple",
        phone="078 000 00 01",
        floor="3e",
        problem="Fuite sous l'évier de la cuisine.",
        never=("gérance", "Régie"),
    ),
    Bon(
        "deux-colonnes-sans-deux-points",
        text=lines(
            "RÉGIE FICTIVE SA",
            "Service technique",
            "Chemin de la Gérance 1",
            "1001 Exempleville",
            "Tél. 022 000 00 10",
            f"technique@regie-fictive.test {COMPANY}",
            "Route du Dépôt 4",
            "1027 Exemplebourg",
            "Exempleville, le 21 décembre 2026",
            "ORDRE DE TRAVAUX N° 456789",
            "Immeuble 2045 – Rue des Essais 14 bis, 1005 Exempleville",
            "Locataire Mme Alice Fictif",
            "Appartement 3 pièces, 2ème étage droite",
            "Tél. privé 022 000 00 31",
            "Tél. portable 079 000 00 32",
            "Description des travaux",
            "Le mitigeur de la douche fuit en continu.",
            "Merci de prendre contact avec la locataire.",
            "Facture en deux exemplaires à la régie, avec le n° 456789.",
        ),
        address="Rue des Essais 14 bis, 1005 Exempleville",
        contact="Mme Alice Fictif",
        phone="022 000 00 31 / 079 000 00 32",
        floor="2ème",
        problem=(
            "Le mitigeur de la douche fuit en continu.\nMerci de prendre contact avec la locataire."
        ),
        never=("régie", "Facture"),
    ),
    Bon(
        "lettre",
        text=lines(
            "Régie Fictive",
            "Chemin de la Gérance 1, 1001 Exempleville",
            "Tél. 022 000 00 10",
            COMPANY,
            "Route du Dépôt 4",
            "1027 Exemplebourg",
            "Concerne : fuite dans la salle de bain – notre référence BT-2026-1003",
            "Madame, Monsieur,",
            "Nous vous prions de bien vouloir intervenir chez Mme Dominique Fictif, au 4ème étage,",
            "Rue des Essais 22, 1005 Exempleville. La locataire signale une fuite au plafond.",
            "Elle est joignable au 076 000 00 44, le matin seulement.",
            "La facture est à envoyer à notre adresse.",
            "Avec nos meilleures salutations.",
            "Régie Fictive",
            "M. Claude Exemple, gérant technique, 022 000 00 15",
        ),
        address="Rue des Essais 22, 1005 Exempleville",
        contact="Mme Dominique Fictif",
        phone="076 000 00 44",
        floor="4ème",
        problem="La locataire signale une fuite au plafond.",
        never=("022 000 00 15", "Claude", "facture", "Régie"),
    ),
    Bon(
        "lettre-a-l-attention",
        text=lines(
            "Régie Fictive",
            "Tél. 022 000 00 10 – gerance@regie-fictive.test",
            f"À l'attention de {COMPANY}, Route du Dépôt 4, 1027 Exemplebourg",
            "Demande de travaux",
            "Madame, Monsieur,",
            "Merci d'intervenir chez Mme Dominique Fictif, 4e étage, Rue des Essais 59, 1005 "
            "Exempleville.",
            "Elle signale une fuite dans la salle de bain. Tél. 076 000 05 01.",
            "Avec nos meilleures salutations.",
            "Régie Fictive",
        ),
        address="Rue des Essais 59, 1005 Exempleville",
        contact="Mme Dominique Fictif",
        phone="076 000 05 01",
        floor="4e",
        problem="Elle signale une fuite dans la salle de bain.",
        never=("Dépôt", "Régie", COMPANY),
    ),
    Bon(
        "facturation-avant",
        text=lines(
            "Régie Modèle",
            "Rue de la Régie 3, 1004 Exempleville",
            "Bon de travail n° RM-8803",
            "Adresse de facturation : Régie Modèle, Rue de la Régie 3, 1004 Exempleville",
            "Adresse des travaux : Boulevard du Modèle 45, 1006 Exempleville",
            "Étage : 3e gauche",
            "Locataire : Mme Lou Exemple",
            "Téléphone : +41 79 000 00 09",
            "Problème :",
            "WC bouché.",
        ),
        address="Boulevard du Modèle 45, 1006 Exempleville",
        contact="Mme Lou Exemple",
        phone="+41 79 000 00 09",
        floor="3e",
        problem="WC bouché.",
    ),
    Bon(
        "facturation-apres-et-proprietaire",
        text=lines(
            "Régie Modèle",
            "Bon de travail n° RM-8822",
            "Propriétaire : M. Bob Exemple, Chemin du Modèle 90, 1022 Exemplebourg, "
            "tél. 022 000 05 09",
            "Immeuble : Rue des Essais 55, 1005 Exempleville",
            "Facture à : Régie Modèle, Rue de la Régie 3, 1004 Exempleville",
            "Locataire : M. Karim ben Fictif",
            "Téléphone : 078 000 05 03",
            "Problème :",
            "WC bouché.",
            "Le propriétaire ne paie pas au-delà de CHF 300.–.",
        ),
        address="Rue des Essais 55, 1005 Exempleville",
        contact="M. Karim ben Fictif",
        phone="078 000 05 03",
        problem="WC bouché.",
        never=("300", "CHF", "propriétaire"),
    ),
    Bon(
        "adresse-du-locataire",
        text=lines(
            "Régie Modèle",
            "Rue de la Régie 3, 1004 Exempleville",
            "Bon de travail n° RM-8823",
            "Locataire : Mme Rosa de la Fictive, Rue des Essais 57, 1005 Exempleville, 2e étage, "
            "tél. 078 000 05 04",
            "Problème :",
            "Siphon bouché.",
            "Budget accordé par le propriétaire : CHF 800.–",
        ),
        address="Rue des Essais 57, 1005 Exempleville",
        contact="Mme Rosa de la Fictive",
        phone="078 000 05 04",
        floor="2e",
        problem="Siphon bouché.",
        never=("800", "Budget"),
    ),
    Bon(
        "tableau",
        text=lines(
            "Régie Modèle",
            "Rue de la Régie 3, 1004 Exempleville",
            "Tél. gérance 022 000 00 20",
            "Commande de travaux",
            "N° de bon",
            "RM-8810",
            "Immeuble",
            "Rue des Essais 41, 1005 Exempleville",
            "Étage",
            "3ème",
            "Locataire",
            "Mme Sam Modèle",
            "Téléphone",
            "077 000 00 81",
            "Travaux demandés",
            "Changer le joint de la chasse d'eau.",
        ),
        address="Rue des Essais 41, 1005 Exempleville",
        contact="Mme Sam Modèle",
        phone="077 000 00 81",
        floor="3ème",
        problem="Changer le joint de la chasse d'eau.",
    ),
    Bon(
        "tableau-deux-colonnes",
        text=lines(
            "Gérance Fictive",
            "Bon de travail n° GF-12",
            "Adresse de facturation : Adresse des travaux :",
            "Rue de la Régie 3 Rue des Essais 63",
            "1004 Exempleville 1005 Exempleville",
            "Locataire : Mme Ana dos Exemple",
            "Problème : robinet du lavabo bloqué.",
        ),
        address="Rue des Essais 63, 1005 Exempleville",
        contact="Mme Ana dos Exemple",
        problem="robinet du lavabo bloqué.",
    ),
    Bon(
        "deux-immeubles",
        text=lines(
            "Régie Modèle",
            "Bon de travail n° RM-8830",
            "Immeuble : Rue des Essais 71, 1005 Exempleville",
            "Immeuble : Rue des Essais 73, 1005 Exempleville",
            "Problème :",
            "Contrôler les deux chaufferies.",
        ),
        offered=(
            "Rue des Essais 71, 1005 Exempleville",
            "Rue des Essais 73, 1005 Exempleville",
        ),
        problem="Contrôler les deux chaufferies.",
    ),
    Bon(
        "cinq-pages",
        text=PAGE.join(
            [
                lines(
                    "Régie Fictive",
                    "Chemin de la Gérance 1, 1001 Exempleville",
                    "Bon de travail n° BT-2026-1048",
                    "Immeuble : Rue des Essais 37, 1005 Exempleville",
                    "Étage : 2e",
                    "Locataire : Mme Ange Modèle",
                    "Téléphone : 078 000 00 71",
                    "Problème :",
                    "Remplacer la batterie de lavabo.",
                    "page 1/5",
                ),
                *(
                    lines(f"Conditions générales, page {page}", *_TERMS, f"page {page}/5")
                    for page in range(2, 6)
                ),
            ]
        ),
        address="Rue des Essais 37, 1005 Exempleville",
        contact="Mme Ange Modèle",
        phone="078 000 00 71",
        floor="2e",
        problem="Remplacer la batterie de lavabo.",
        never=("CHF", "dommage", "page"),
    ),
    Bon(
        "pied-de-la-regie",
        text=lines(
            "Régie Fictive",
            "Bon de travail n° BT-2026-1081",
            "Immeuble : Chemin de l'Essai 7, 1005 Exempleville",
            "Étage : rez",
            "Locataire : M. João dos Santos",
            "Téléphone : 078 000 02 01",
            "Problème :",
            "Siphon bouché.",
            "Régie Fictive SA – Chemin de la Gérance 1 – 1001 Exempleville – "
            "www.regie-fictive.test",
        ),
        address="Chemin de l'Essai 7, 1005 Exempleville",
        contact="M. João dos Santos",
        phone="078 000 02 01",
        floor="rez",
        problem="Siphon bouché.",
        never=("Régie", "Gérance", "www"),
    ),
    Bon(
        "salutations-sans-ligne-vide",
        text=lines(
            "Régie Fictive",
            "Bon de travail n° BT-2026-1086",
            "Immeuble : Chemin de l'Essai 9, 1005 Exempleville",
            "Locataire : M. Jan van der Exemple",
            "Problème :",
            "Siphon bouché.",
            "Avec nos meilleures salutations",
            "Régie Fictive",
            "M. Claude Exemple",
        ),
        address="Chemin de l'Essai 9, 1005 Exempleville",
        contact="M. Jan van der Exemple",
        problem="Siphon bouché.",
        never=("salutations", "Claude"),
    ),
    Bon(
        "npa-a-la-ligne",
        text=lines(
            "Régie Fictive",
            "Bon de travail n° BT-2026-1090",
            "Bâtiment : Rue des Essais 61",
            "NPA / Ville : 1005 Exempleville",
            "Étage : 2e",
            "Locataire : Mme Lou Exemple",
            "Travaux à exécuter :",
            "Déboucher l'évier. Prix convenu CHF 450.– TTC.",
        ),
        address="Rue des Essais 61, 1005 Exempleville",
        contact="Mme Lou Exemple",
        floor="2e",
        problem="Déboucher l'évier.",
        never=("450", "TTC"),
    ),
    Bon(
        "numero-devant-la-rue",
        text=lines(
            "Régie Fictive",
            "Case postale 1234, 1011 Exempleville 26",
            "Bon n° 2026/0150",
            "Immeuble : 14, chemin du Modèle – 1090 Exemplebourg",
            "Situation : appartement 12 au premier étage",
            "Nom du locataire : Mme Andréa Modèle-Exemple",
            "Natel : 079/000.00.82",
            "Travaux à effectuer :",
            "Déboucher l'évier.",
        ),
        address="chemin du Modèle 14, 1090 Exemplebourg",
        contact="Mme Andréa Modèle-Exemple",
        phone="079/000.00.82",
        floor="1er",
        problem="Déboucher l'évier.",
    ),
    Bon(
        "majuscules",
        text=lines(
            "REGIE FICTIVE",
            "CHEMIN DE LA GERANCE 1 - 1001 EXEMPLEVILLE",
            "TEL 0220000010",
            "BON DE TRAVAIL NO 0099871",
            "IMMEUBLE: RUE DES ESSAIS 45 - 1005 EXEMPLEVILLE",
            "ETAGE: 2EME",
            "LOCATAIRE: MODELE CAMILLE",
            "TEL: 0780000072",
            "PROBLEME:",
            "FUITE RADIATEUR CHAMBRE.",
        ),
        address="RUE DES ESSAIS 45, 1005 EXEMPLEVILLE",
        contact="MODELE CAMILLE",
        phone="0780000072",
        floor="2EME",
        problem="FUITE RADIATEUR CHAMBRE.",
    ),
    Bon(
        "e-mail-court",
        body=(
            "Bonjour,\n\nFuite sous l'évier chez Mme Camille Modèle, 3e étage, Chemin du Modèle 8, "
            "1005 Exempleville. Merci de passer rapidement.\n\nRégie Fictive\n"
        ),
        address="Chemin du Modèle 8, 1005 Exempleville",
        contact="Mme Camille Modèle",
        floor="3e",
        problem="Fuite sous l'évier.",
        never=("Régie", "Merci"),
    ),
    Bon(
        "e-mail-avec-montant",
        body=(
            "Bonjour,\n\nPouvez-vous passer Rue du Courriel 10, 1005 Exempleville, 2e étage, chez "
            "M. Kai Modèle, tél. 078 000 09 20 : lavabo bouché. Montant maximum CHF 300.- sans "
            "devis.\n\nRégie Modèle SA\n"
        ),
        address="Rue du Courriel 10, 1005 Exempleville",
        contact="M. Kai Modèle",
        phone="078 000 09 20",
        floor="2e",
        problem="lavabo bouché.",
        never=("300", "CHF", "devis", "Régie"),
    ),
    Bon(
        "e-mail-localite-puis-chez",
        body=(
            "Bonjour,\n\nSiphon à remplacer au Chemin du Modèle 8, 1005 Exempleville chez "
            "Mme Camille Modèle, 3e étage.\n\nMeilleures salutations\nRégie Fictive\n"
            "Tél. 022 000 00 10\n"
        ),
        address="Chemin du Modèle 8, 1005 Exempleville",
        contact="Mme Camille Modèle",
        floor="3e",
        problem="Siphon à remplacer.",
        never=("022 000 00 10", "Régie"),
    ),
    Bon(
        "e-mail-tableau",
        body=(
            "\nBonjour,\n\n\n\tImmeuble\tRue du Courriel 23, 1005 Exempleville\n\n\tÉtage\t5e\n\n"
            "\tLocataire\tMme Vera Modèle\n\n\tTéléphone\t078 000 09 05\n\n"
            "\tProblème\tSiphon bouché & mauvaises odeurs\n\n\n\n\t\tRégie Fictive\n"
            "Chemin de la Gérance 1, 1001 Exempleville\nTél. 022 000 00 10 · Mobile 079 000 99 99\n"
        ),
        address="Rue du Courriel 23, 1005 Exempleville",
        contact="Mme Vera Modèle",
        phone="078 000 09 05",
        floor="5e",
        problem="Siphon bouché & mauvaises odeurs",
        never=("Régie", "Gérance", "022", "99 99"),
    ),
)
