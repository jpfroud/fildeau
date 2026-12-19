"""Couleurs et initiales des intervenants dans le planning (FR-009 à FR-011, D-073, D-074).

Une couleur ne va jamais seule : le repère porte toujours les initiales ou le nom. Chaque
intervenant reçoit sa couleur à la première lecture d'un planning qui le montre, sous un verrou
consultatif de transaction (deux entiers, R5), puis la garde : la même dans le mois, le jour et
la semaine. La Direction peut la changer depuis la fiche de l'employé (``choose_color``, lot
F4), sous le même verrou. La palette et ses contrastes sont vérifiés par un test qui relit
site.css.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction

from apps.core.audit import record

from .access import worker_note
from .models import PlanningColor, WorkerColor

PALETTE = tuple(PlanningColor.values)
# Verrou consultatif à deux entiers (R5) : l'espace de noms de Fildeau, puis l'objet verrouillé.
LOCK_NAMESPACE = 0x46494C44  # « FILD »
LOCK_COLORS = 1
# Des initiales qui s'allongent restent courtes ; au-delà, un numéro (homonymes, D-074).
MAX_INITIALS = 4


def colors_for(workers) -> dict[int, str]:
    """Couleur de chaque intervenant montré ; attribue d'abord celles qui manquent.

    Une seule requête quand tous ont déjà leur couleur. Sinon, sous le verrou (tenu jusqu'à
    la fin de la transaction de la requête), les couleurs sont relues, puis chaque intervenant
    sans couleur, dans l'ordre des identifiants, reçoit la première couleur de la palette
    qu'aucun intervenant actif du terrain n'a, ou à défaut la moins employée.
    """
    ids = sorted({worker.pk for worker in workers})
    known = dict(WorkerColor.objects.filter(worker_id__in=ids).values_list("worker_id", "color"))
    if all(pk in known for pk in ids):
        return known
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [LOCK_NAMESPACE, LOCK_COLORS])
        assigned = dict(WorkerColor.objects.values_list("worker_id", "color"))
        active = set(
            get_user_model()
            .objects.filter(is_active=True, is_field_worker=True)
            .values_list("pk", flat=True)
        )
        used = Counter(color for pk, color in assigned.items() if pk in active)
        new = []
        for pk in ids:
            if pk not in assigned:
                assigned[pk] = _free_color(used)
                used[assigned[pk]] += 1
                new.append(WorkerColor(worker_id=pk, color=assigned[pk]))
        WorkerColor.objects.bulk_create(new)
    return {pk: assigned[pk] for pk in ids}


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


def _capitalized(text: str) -> str:
    return text[:1].upper() + text[1:].lower()


def _letters(text: str) -> str:
    """Lettres seulement (accents gardés) : « Le Gall » donne « LeGall »."""
    return "".join(character for character in text if character.isalpha())


def _digits(text: str) -> str:
    """Chiffres d'un nom, gardés dans les initiales : « Technicien 2 » donne « 2 »."""
    return "".join(character for character in text if character in "0123456789")


def _candidates(worker) -> list[str]:
    """Initiales de plus en plus longues : le nom s'allonge, puis le prénom."""
    first, last = _letters(worker.first_name), _letters(worker.last_name)
    digits = _digits(f"{worker.first_name}{worker.last_name}")
    if first and last:
        found = [
            _capitalized(first[:size_first]) + _capitalized(last[:size_last]) + digits
            for size_first in range(1, MAX_INITIALS)
            for size_last in range(1, MAX_INITIALS - size_first + 1)
        ]
    elif first or last:
        name = first or last
        found = [name[:2].upper() + digits] + [
            _capitalized(name[:size]) + digits for size in range(3, MAX_INITIALS + 1)
        ]
    else:
        username = worker.username
        found = [username[:2].upper()] + [username[:size] for size in range(3, MAX_INITIALS + 1)]
    return list(dict.fromkeys(found))


def _clashes(shown: dict[int, str]) -> list[list[int]]:
    groups = defaultdict(list)
    for pk, label in shown.items():
        groups[label.casefold()].append(pk)
    return [group for group in groups.values() if len(group) > 1]


def initials(workers) -> dict[int, str]:
    """Initiales distinctes parmi les personnes affichées ensemble (FR-011, D-074).

    Première lettre du prénom et du nom, plus les chiffres du nom (« DT2 ») ; celles qui se
    ressemblent (sans tenir compte des majuscules) s'allongent d'une lettre à la fois jusqu'à
    se distinguer, par exemple « JDu » et « JDr » ; sans prénom ni nom, les premières lettres
    du nom du compte. Des homonymes restent courts : numérotés dans l'ordre de leurs comptes
    (« LR1 », « LR2 »), jamais le nom du compte en entier.
    """
    people = {worker.pk: worker for worker in workers}
    options = {pk: _candidates(worker) for pk, worker in people.items()}
    level = dict.fromkeys(options, 0)
    while True:
        shown = {pk: options[pk][level[pk]] for pk in options}
        clashing = [
            pk for group in _clashes(shown) for pk in group if level[pk] < len(options[pk]) - 1
        ]
        if not clashing:
            break
        for pk in clashing:
            level[pk] += 1
    for group in _clashes(shown):
        for number, pk in enumerate(sorted(group, key=lambda pk: people[pk].username), start=1):
            shown[pk] = f"{options[pk][0]}{number}"
    return shown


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
