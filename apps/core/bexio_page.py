"""Page « Nouvelle facture » de bexio, ouverte par « Facturer » (retour du client, D-865).

Une simple adresse : Fildeau n'y envoie rien, ni dans l'adresse ni autrement. Constat du
29.12.2026, sans être connecté : elle mène à la connexion de bexio, quand une adresse inventée
répond 404. Que la page connectée soit bien « Nouvelle facture » reste à confirmer par le client.
La préparation d'un brouillon (``apps.bexio``, spec 022) n'en dépend pas.
"""

NEW_INVOICE_URL = "https://office.bexio.com/index.php/kb_invoice/edit"
