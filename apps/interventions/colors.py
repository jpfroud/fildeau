"""Couleurs et initiales des intervenants dans le planning (FR-009 à FR-011, D-073, D-074).

Une couleur ne va jamais seule : le repère porte toujours les initiales ou le nom. Chaque
intervenant reçoit sa couleur à la première lecture d'un planning qui le montre, sous un verrou
consultatif de transaction (deux entiers, R5), puis la garde : la même dans le mois, le jour et
la semaine. La Direction peut la changer depuis la fiche de l'employé (``choose_color``, lot
F4), sous le même verrou. La palette et ses contrastes sont vérifiés par un test qui relit
site.css. Les initiales sont celles de toutes les pages (``apps.accounts.initials``, D-547).
"""

from collections import Counter
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction

from apps.accounts.initials import team_initials
from apps.core.audit import record

from .access import worker_note
from .models import PlanningColor, WorkerColor

PALETTE = tuple(PlanningColor.values)
# Verrou consultatif à deux entiers (R5) : l'espace de noms de Fildeau, puis l'objet verrouillé.
LOCK_NAMESPACE = 0x46494C44  # « FILD »
LOCK_COLORS = 1


def colors_for(workers) -> dict[int, str]:
    """Couleur de chaque intervenant montré ; attribue d'abord celles qui manquent.

    Une seule requête quand tous ont déjà leur couleur. Sinon, sous le verrou (tenu jusqu'à
    la fin de la transaction de la requête), les couleurs sont relues, puis chaque intervenant
    sans couleur, dans l'ordre des identifiants, reçoit la première couleur de la palette
    qu'aucune personne active du planning n'a, ou à défaut la moins employée : le bureau et la
    Direction y sont depuis leurs rendez-vous (spécification 025 ; relecture de f4 n° 14).
    """
    ids = sorted({worker.pk for worker in workers})
    known = dict(WorkerColor.objects.filter(worker_id__in=ids).values_list("worker_id", "color"))
    if all(pk in known for pk in ids):
        return known
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [LOCK_NAMESPACE, LOCK_COLORS])
        assigned = dict(WorkerColor.objects.values_list("worker_id", "color"))
        active = set(get_user_model().objects.filter(is_active=True).values_list("pk", flat=True))
        used = Counter(color for pk, color in assigned.items() if pk in active)
        new = []
        for pk in ids:
            if pk not in assigned:
                assigned[pk] = _free_color(used)
                used[assigned[pk]] += 1
                new.append(WorkerColor(worker_id=pk, color=assigned[pk]))
        WorkerColor.objects.bulk_create(new)
    return {pk: assigned[pk] for pk in ids}


def known_colors() -> dict[int, str]:
    """Couleurs déjà données, sans en attribuer : le rond d'une personne hors du planning
    (``{% person_ring %}``, D-608)."""
    return dict(WorkerColor.objects.values_list("worker_id", "color"))


def _free_color(used: Counter) -> str:
    """Première couleur libre de la palette, sinon la moins employée (ordre de la palette)."""
    return min(PALETTE, key=lambda color: (used[color], PALETTE.index(color)))


@transaction.atomic
def choose_color(worker, color: str, *, actor) -> list:
    """Couleur de planning choisie par la Direction (lot F4, D-073), journalisée.

    Rend les autres intervenants actifs du terrain qui ont déjà cette couleur : un
    avertissement, jamais un refus (12 couleurs pour une équipe qui peut grandir). Sous le
    verrou des couleurs : une attribution automatique simultanée relit ce choix."""
    if not (actor is not None and actor.is_authenticated and actor.allows("direction")):
        raise PermissionDenied
    if color not in PALETTE:
        raise ValidationError("Choisissez une couleur de la liste.")
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [LOCK_NAMESPACE, LOCK_COLORS])
    old = WorkerColor.objects.filter(worker_id=worker.pk).values_list("color", flat=True).first()
    if old != color:
        WorkerColor.objects.update_or_create(worker_id=worker.pk, defaults={"color": color})
        record(
            "planning_color.change",
            actor=actor,
            object_type="account",
            object_id=worker.pk,
            old_value=old or "",
            new_value=color,
        )
    return list(
        get_user_model()
        .objects.filter(is_active=True, is_field_worker=True, planning_color__color=color)
        .exclude(pk=worker.pk)
        .order_by("last_name", "first_name", "username")
    )


# Initiales ----------------------------------------------------------------------------------


def initials(workers) -> dict[int, str]:
    """Pastille de ces personnes, la même sur toutes les pages (FR-011, D-547)."""
    team = team_initials()
    return {worker.pk: team[worker.pk] for worker in workers}


def short_name(worker) -> str:
    """Nom court des repères au bureau : « Tom T. » ; le nom du compte s'il n'y a rien d'autre."""
    first, last = worker.first_name.strip(), worker.last_name.strip()
    if first and last:
        return f"{first} {last[:1].upper()}."
    return first or last or worker.username


# Repères ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Marker:
    """Ce qui désigne un intervenant dans le planning : couleur, initiales et nom."""

    worker: object
    color: str
    initials: str

    @property
    def name(self) -> str:
        return self.worker.display_name

    @property
    def short_name(self) -> str:
        return short_name(self.worker)

    @property
    def note(self) -> str:
        return worker_note(self.worker)


def markers(workers) -> dict[int, Marker]:
    """Repère de chaque intervenant affiché : une lecture des couleurs, rien par personne."""
    workers = list({worker.pk: worker for worker in workers}.values())
    colors = colors_for(workers)
    labels = initials(workers)
    return {worker.pk: Marker(worker, colors[worker.pk], labels[worker.pk]) for worker in workers}
