"""Point d'appel unique des notifications de congé (D-188, FR-024), pour le lot F2.

``leave`` appelle ``notify_leave_decision`` après la validation de chaque transaction qui
enregistre une demande, une décision, une annulation ou un retrait. Dans ce lot, la fonction ne
fait rien : F2 y branchera les notifications (Direction pour une nouvelle demande, employé pour
une décision), sans toucher aux règles des congés.

Événements : ``request`` (demande de l'employé), ``add`` (saisie directe par la Direction),
``accept``, ``refuse``, ``cancel`` (l'employé annule), ``withdraw`` (la Direction retire).
"""

EVENTS = ("request", "add", "accept", "refuse", "cancel", "withdraw")


def notify_leave_decision(leave, event: str, actor) -> None:
    """Sans effet jusqu'à F2. Ne doit jamais lever d'erreur : la transaction est déjà validée."""
    return None
