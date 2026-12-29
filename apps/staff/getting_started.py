"""« À faire pour démarrer » (cahier de recette, partie 5 ; V16, D-532, D-721).

Carte en haut du tableau de bord de la Direction : seulement les réglages qui manquent encore,
dans l'ordre de la mise en route (partie 5.2), une ligne chacun ; elle ouvre l'écran à remplir.
La carte disparaît d'elle-même quand tout est fait : rien n'est enregistré, ni bouton pour la
masquer, ni migration. Le Bureau et le terrain ne la voient jamais.

Un réglage ouvert depuis la liste, puis enregistré, propose sous son message le point suivant et le
retour à la liste (``follow_up``) : la session retient seulement que l'on vient d'elle.

Elle s'inscrit au tableau de bord par ``interventions.extensions.register_home_box`` : le
planning n'importe pas cette app (tests/test_boundaries.py). Une app du dessus ajoute son point à
la fin de la liste par ``register``.

Une ligne est au choix, la dernière : reprendre ses fichiers Excel (R56-5, D-739). Elle part après
un premier import ; sinon elle s'en va avec les réglages de l'entreprise : jamais seule dans la
carte, elle ne la garde pas ouverte et ne la ramène pas.
"""

from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property

from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from apps.accounts import two_factor
from apps.accounts.models import Role
from apps.core.models import AuditEntry, WorkingDay
from apps.core.sections import tab_named
from apps.core.site_settings import current_settings
from apps.interventions.extensions import Box

from .models import LeaveEntitlement, StaffSettings

TEMPLATE = "staff/_getting_started.html"
FROM_LIST = "from_start_list"


class Facts:
    """Ce que plusieurs points regardent, lu une fois par page."""

    def __init__(self, user):
        self.user = user

    @cached_property
    def company(self):
        return current_settings()


@dataclass(frozen=True)
class Step:
    """Un point de la liste. ``line`` : son texte tant qu'il manque, vide une fois fait ; ``view`` :
    l'écran à remplir ; ``saved_on`` : la page où l'enregistrement mène, si c'en est une autre."""

    key: str
    view: str
    line: Callable[[Facts], str]
    anchor: str = ""
    saved_on: str = ""

    @property
    def url(self) -> str:
        return reverse(self.view) + self.anchor


def _two_factor(facts: Facts) -> str:
    # La sienne : après la date, plus rien d'autre ne s'ouvre (D-162, D-720).
    mine = two_factor.state(facts.user)
    if mine.kind != "due":
        return ""
    day = f"{timezone.localtime(mine.deadline):%d.%m}"
    return f"Activer votre double authentification avant le\u00a0{day}"


def _company(facts: Facts) -> str:
    named = facts.company is not None and facts.company.company_name.strip()
    return "" if named else "Saisir le nom de l'entreprise"


def _hours(facts: Facts) -> str:
    # Les sept jours sont créés au premier enregistrement des horaires (D-076).
    return "" if WorkingDay.objects.exists() else "Régler les horaires de l'entreprise"


def _canton(facts: Facts) -> str:
    chosen = StaffSettings.objects.filter(pk=1).exclude(canton="").exists()
    return "" if chosen else "Choisir le canton des jours fériés"


def _employee(facts: Facts) -> str:
    field = (
        get_user_model()
        .objects.reachable()
        .filter(is_field_worker=True)
        .exclude(role=Role.SOUS_TRAITANT)
    )
    return "" if field.exists() else "Ajouter le premier employé de terrain"


def _rights(facts: Facts) -> str:
    return "" if LeaveEntitlement.objects.exists() else "Saisir les droits de vacances"


def _absences(facts: Facts) -> str:
    tracked = facts.company is not None and facts.company.absences_tracked
    return "" if tracked else "Confirmer que les absences sont tenues dans Fildeau"


# Dans l'ordre de la partie 5.2 du cahier de recette.
STEPS = (
    # En tête : l'avis du haut de l'accueil ne la répète pas à la Direction (D-725, ``accounts``).
    # Les codes de secours se notent d'abord : leur page ramène elle-même à l'accueil.
    Step("double-authentification", "accounts:two_factor", _two_factor, saved_on="home"),
    Step("entreprise", "site_settings", _company),
    Step("horaires", "working_hours", _hours),
    Step("canton", "staff:holidays", _canton),
    Step("employe", "staff:new", _employee, saved_on="staff:detail"),
    Step("droits", "staff:entitlements", _rights, saved_on="staff:leave"),
    Step("absences", "working_hours", _absences, anchor="#id_absences_tracked"),
)
_registered: list[Step] = []


def _files(facts: Facts) -> str:
    # Le journal garde chaque import (« import.done ») ; aucun fichier n'est gardé (D-346).
    done = AuditEntry.objects.filter(action="import.done").exists()
    return "" if done else "Reprendre vos fichiers Excel (facultatif)"


FILES = Step("fichiers", tab_named("tables", "Import").view, _files)


def register(step: Step) -> Step:
    """Point d'une app du dessus, à la fin de la liste (une seule fois par point)."""
    if step not in _registered:
        _registered.append(step)
    return step


def steps() -> list[Step]:
    return [*STEPS, *_registered]


def step_called(key: str) -> Step | None:
    return next((step for step in (*steps(), FILES) if step.key == key), None)


def missing(user) -> list[tuple[Step, str]]:
    """Ce qui manque encore et son texte, dans l'ordre ; six lectures courtes au plus, et celles
    des apps inscrites, seulement pour la Direction."""
    facts = Facts(user)
    lines = [(step, step.line(facts)) for step in steps()]
    return [(step, line) for step, line in lines if line]


def home_box(request) -> list[Box]:
    """Encadré du tableau de bord : pour la Direction seulement, et tant qu'il manque quelque
    chose."""
    if not request.user.allows("direction"):
        return []
    request.session.pop(FROM_LIST, None)  # revenue à la liste
    lines = missing(request.user)
    # Au choix : dite pendant que l'entreprise se règle ; la double authentification d'une nouvelle
    # personne ou les alertes d'un nouvel employé ne la ramènent pas.
    setting_up = any(step in STEPS[1:] for step, _line in lines)
    files = FILES.line(Facts(request.user)) if setting_up else ""
    if files:
        lines.append((FILES, files))
    return [Box(TEMPLATE, {"lines": lines})] if lines else []


def follow_up(request) -> str:
    """Sous le message d'un réglage enregistré, ouvert depuis la liste : le point qui le suit (ou le
    premier laissé de côté) et le retour à la liste ; tout fait, elle le dit, une seule fois."""
    page = request.resolver_match
    if page is None or not request.session.get(FROM_LIST) or not request.user.allows("direction"):
        return ""
    listed = [*steps(), FILES]
    pages = [step.saved_on or step.view for step in listed]
    if page.view_name not in pages:
        return ""
    here = pages.index(page.view_name)
    left = missing(request.user)
    after = [item for item in left if listed.index(item[0]) > here]
    step, line = (after or left or [(None, "")])[0]
    if step is None:
        del request.session[FROM_LIST]
    # « Suivant : régler les horaires… » : la ligne de la liste, à l'intérieur d'une phrase.
    context = {"step": step, "line": line[:1].lower() + line[1:]}
    return render_to_string("staff/_next_step.html", context)
