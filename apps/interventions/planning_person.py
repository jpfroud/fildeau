"""Planning d'une seule personne (rang 15 du plan des manques, D-483 ; spécification 002, FR-028).

``?personne=<numéro>`` sur le mois, la semaine et le jour du planning du bureau : seules restent
les interventions, les étapes de chantier et les absences de cette personne, avec sa couleur et
ses initiales, celles qu'elle a dans le planning de toute l'équipe (sa légende). Une valeur fausse
ou un compte inconnu est ignoré : toute l'équipe est montrée. La tuile « Planning » de la fiche
d'un employé ouvre son mois.
"""

from django.contrib.auth import get_user_model

PARAM = "personne"
# Un numéro de compte : des chiffres ASCII (« ² » passe ``isdigit`` mais pas ``int``), assez
# courts pour la colonne de la base.
MAX_DIGITS = 9
# Les vues du planning du bureau : ce qui est noté depuis l'une d'elles y ramène (R25-4).
VIEWS = ("planning:month", "planning:week", "planning:day")


def person_from(value):
    """Le compte désigné par ``value``, sinon ``None`` (valeur fausse ou compte inconnu)."""
    if not isinstance(value, str) or not value.isascii() or not value.isdigit():
        return None
    if len(value) > MAX_DIGITS:
        return None
    return get_user_model().objects.filter(pk=int(value)).first()


def keep(person) -> str:
    """Le morceau d'adresse qui garde la personne d'une vue à l'autre (« personne=12 »)."""
    return f"{PARAM}={person.pk}" if person is not None else ""


def _mine(markers, person) -> list:
    return [marker for marker in markers if marker.worker.pk == person.pk]


def only_week(week, person) -> None:
    """La semaine (``planning.OfficeWeek``) réduite à la ligne de la personne ; les offres à
    rendre, qui n'ont personne, n'y sont pas (recette R26-4)."""
    week.rows = [row for row in week.rows if row.worker.pk == person.pk]
    week.offers = {}


def only_month(month, person) -> None:
    """Le mois (``agenda.Month``) : dans chaque case, les repères de la personne seulement, et
    la légende réduite au sien ; les offres à rendre, qui n'ont personne, n'y sont pas
    (spécification 025)."""
    for days in month.weeks:
        for day in days:
            day.busy = _mine(day.busy, person)
            day.meeting = _mine(day.meeting, person)
            day.on_site = _mine(day.on_site, person)
            day.absent = _mine(day.absent, person)
            day.offers = 0
    month.legend = _mine(month.legend, person)


def only_day(view, person) -> None:
    """Le jour (``agenda.DayView``) : les rendez-vous où la personne est (avec ceux qui y vont
    avec elle), rendez-vous simples compris, et sa seule ligne d'état ; jamais les offres à
    rendre, qui n'ont personne (spécification 025)."""
    view.visits = [visit for visit in view.visits if _mine(visit.people, person)]
    view.offers = []
    view.workers = [worker for worker in view.workers if worker.marker.worker.pk == person.pk]
