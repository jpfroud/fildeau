"""Qui est prêt sur le terrain (constat P50-2) : sous le nom d'une personne du terrain,
« Jamais connecté » ou « Alertes pas activées », en gris ; rien quand tout va bien.

La liste « Employés » et la fiche d'un employé lisent ``notes`` ; ``alerts_step`` donne la ligne
de « À faire pour démarrer » (vide quand chacun est prêt). Les appareils se lisent par
``accounts.devices`` : cette app ne connaît pas les notifications.
"""

from django.contrib.auth import get_user_model

from apps.accounts import devices

NEVER_LOGGED_IN = "Jamais connecté"
NO_ALERTS = "Alertes pas activées"


def notes(people) -> dict[int, str]:
    """Une mention par personne active du terrain qui n'est pas prête ; une lecture de plus,
    quel que soit le nombre de personnes ou de gens du terrain (liste à lectures fixes)."""
    people = list(people)
    alerted = devices.with_alerts(people) if people else set()
    found = {}
    for person in people:
        if not (person.is_active and person.is_field_worker):
            continue
        if person.last_login is None:
            found[person.pk] = NEVER_LOGGED_IN
        elif person.pk not in alerted:
            found[person.pk] = NO_ALERTS
    return found


def not_ready() -> int:
    """Personnes actives du terrain (sans les sous-traitants) qui ne se sont jamais connectées
    ou chez qui rien ne sonne."""
    people = get_user_model().objects.staff().filter(is_active=True, is_field_worker=True)
    return len(notes(people))


def alerts_step(facts=None) -> str:
    """Ligne de « À faire pour démarrer » ; vide quand chacun reçoit ses alertes."""
    count = not_ready()
    if not count:
        return ""
    if count == 1:
        return "1 personne du terrain n'a pas activé ses alertes."
    return f"{count} personnes du terrain n'ont pas activé leurs alertes."
