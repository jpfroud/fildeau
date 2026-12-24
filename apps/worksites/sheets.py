"""Ce que les pages des chantiers montrent, construit côté serveur (D-221, D-228).

Les gabarits ne reçoivent jamais le chantier lui-même : une ``Card`` (liste, fiche) et des
``StepView`` ne portent que ce que tout le monde peut lire ; le bureau reçoit en plus son
``OfficePanel`` (client, devis, responsable, équipe, facture, historique). Une page du terrain
ne peut donc pas montrer un prix ou la facturation par erreur : ils ne sont pas dans son
contexte (research.md R3).
"""

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef, Prefetch, Q, Subquery
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.core.templatetags import french
from apps.core.templatetags.texts import chf
from apps.interventions.planning import name_order

from . import crew, finance, states
from . import extras as extra_works
from . import hours as site_hours
from .access import author_name, can_act_on_step, can_remove, can_withdraw
from .forms import ExtraStateForm, person_name, team_names
from .gallery import WITHOUT_STEP
from .models import (
    Document,
    DocumentKind,
    ExtraWork,
    ExtraWorkState,
    Observation,
    Photo,
    Step,
    Worksite,
)

ILLUSTRATION = "worksites/chantier.svg"
THUMBS_SHOWN = 2
# Pastilles d'état (classes ``status--*`` du look) : toujours avec leur mot (FR-030). Décision 19 du
# plan du bureau (lot L5, C-G15, et rang 21) : « Terminé » et « Terminée » en vert, « À facturer »
# en vert-jaune, celui de la tuile de l'accueil, « En cours » d'une étape en bleu, retard en rouge ;
# l'icône de la fiche suit l'état, pas la couleur.
STATE_TONES = {
    states.PREPARATION: "warn",
    states.RUNNING: "ok",
    states.FINISHED: "ok",
    states.INVOICED: "off",
    states.CANCELLED: "off",
}
STEP_TONES = {
    states.DONE: "ok",
    states.CURRENT: "live",
    states.TODO: "off",
    states.LATE: "late",
    states.CANCELLED: "off",
}
# Pastilles des travaux supplémentaires, au bureau seulement (lot F7) : toujours avec leur mot.
# « À facturer » en vert-jaune, comme la tuile de l'accueil (rang 21, qui précise la décision 19) ;
# « Compris dans la facture … » neutre, comme « Facturé » (R38-4, D-673).
EXTRA_TONES = {
    ExtraWorkState.TO_CLASSIFY: "warn",
    ExtraWorkState.BILLABLE: "due",
    ExtraWorkState.NOT_BILLABLE: "off",
    extra_works.INCLUDED: "off",
}
STEP_ICONS = {
    states.DONE: "i-check",
    states.CURRENT: "i-play",
    states.TODO: "i-clock",
    states.LATE: "i-alert",
    states.CANCELLED: "i-x",
}


def latest_photo():
    """Plus récente photo non retirée d'un chantier (photo de la liste à défaut d'un choix)."""
    return Subquery(
        Photo.objects.filter(worksite=OuterRef("pk"), removed_at__isnull=True)
        .order_by("-uploaded_at", "-pk")
        .values("pk")[:1]
    )


def rows(queryset, today: date):
    """Chantiers avec avancement, dates et photo, en une requête (D-226)."""
    return (
        queryset.with_progress(today)
        .annotate(latest_photo_id=latest_photo())
        .select_related("building", "requester")
    )


def thumb_url(number: str, photo_id: int | None) -> str:
    if not photo_id:
        return ""
    return reverse("worksites:photo_thumb", args=[number, photo_id])


def place_of(building) -> str:
    """« Rue de l'Exemple 18, Genève »."""
    return f"{building.street_line}, {building.city}"


@dataclass(frozen=True)
class Card:
    """Un chantier tel que tout le monde le lit : jamais de prix ni de facturation."""

    number: str
    name: str
    place: str
    dates: str
    progress: int
    state: str
    state_label: str
    late: bool
    photo_url: str
    steps_total: int = 0
    steps_done: int = 0
    next_end: date | None = None
    last_day: date | None = None
    first_day: date | None = None
    client: str = ""  # bureau seulement (D-221)
    # Étape à suivre et son retard, sur la liste (lot L5, C-G6) : ni prix ni facturation.
    focus: str = ""
    focus_late: str = ""
    # Bureau seulement, sur la liste : travaux supplémentaires « À classer » (R35-1, D-805).
    to_decide: str = ""

    @property
    def period(self) -> str:
        """« Du 10.11.2026 au 28.11.2026 » sur la fiche (s1-10)."""
        if self.first_day is None or self.last_day is None:
            return states.NO_DATES
        if self.first_day == self.last_day:
            return f"Le {self.first_day:%d.%m.%Y}"
        return f"Du {self.first_day:%d.%m.%Y} au {self.last_day:%d.%m.%Y}"

    @property
    def url(self) -> str:
        return reverse("worksites:detail", args=[self.number])

    @property
    def tone(self) -> str:
        """Couleur de la pastille, toujours avec son mot (FR-030, jamais la couleur seule)."""
        return "late" if self.late else STATE_TONES[self.state]


def card(row: Worksite, today: date, *, office: bool) -> Card:
    """Carte d'une ligne de ``rows`` ; « Terminé » au terrain pour un chantier facturé."""
    summary = states.summary(row, today)
    photo_id = row.cover_id or getattr(row, "latest_photo_id", None)
    label = summary.office_label if office else summary.field_label
    return Card(
        number=row.number,
        name=row.name,
        place=place_of(row.building),
        dates=summary.dates,
        progress=summary.progress,
        state=summary.state if office or summary.state != states.INVOICED else states.FINISHED,
        state_label=states.LATE_LABEL if summary.late else label,
        late=summary.late,
        photo_url=thumb_url(row.number, photo_id),
        steps_total=summary.steps_total,
        steps_done=summary.steps_done,
        next_end=summary.next_end,
        last_day=summary.last_day,
        first_day=summary.first_day,
        client=row.requester.name if office else "",
    )


@dataclass(frozen=True)
class PhotoView:
    pk: int
    name: str
    url: str
    thumb_url: str
    step_label: str
    author: str
    at: datetime
    can_remove: bool
    remove_url: str


def photo_view(worksite: Worksite, photo: Photo, user, steps: dict, *, shut: bool) -> PhotoView:
    number = worksite.number
    step = steps.get(photo.step_id)
    return PhotoView(
        pk=photo.pk,
        name=photo.original_name,
        url=reverse("worksites:photo_open", args=[number, photo.pk]),
        thumb_url=reverse("worksites:photo_thumb", args=[number, photo.pk]),
        step_label=step.label if step else "",
        author=author_name(photo.uploaded_by),
        at=timezone.localtime(photo.uploaded_at),
        can_remove=can_remove(user, photo) and not shut,
        remove_url=reverse("worksites:photo_remove", args=[number, photo.pk]),
    )


@dataclass(frozen=True)
class PhotoGroup:
    """Photos d'une étape dans l'onglet « Photos » (R33-4, D-680), le nom de l'étape en titre."""

    title: str
    photos: tuple


def photo_groups(steps, by_step: dict, photos) -> list[PhotoGroup]:
    """Photos par étape, dans l'ordre du chantier (``steps``), chacune la plus récente d'abord ;
    « Sans étape » à la fin (même ordre que ``gallery.tab_order``)."""
    groups = [
        PhotoGroup(step.label, tuple(by_step[step.pk])) for step in steps if step.pk in by_step
    ]
    placed = {photo.pk for group in groups for photo in group.photos}
    rest = tuple(photo for photo in photos if photo.pk not in placed)
    return [*groups, PhotoGroup(WITHOUT_STEP, rest)] if rest else groups


@dataclass(frozen=True)
class ObservationView:
    pk: int
    text: str
    author: str
    at: datetime
    step_label: str
    photos: tuple
    can_remove: bool
    remove_url: str


@dataclass(frozen=True)
class ExtraWorkView:
    """Un travail supplémentaire tel que l'équipe le lit (spec 020, FR-006) : jamais son état
    ni son classement ; ``can_remove`` dit seulement si son auteur peut encore le retirer, et
    ``ask_office`` qu'il doit le demander au bureau (R35-2)."""

    pk: int
    text: str
    author: str
    at: datetime
    step_label: str
    photos: tuple
    can_remove: bool
    ask_office: bool
    remove_url: str


@dataclass(frozen=True)
class ClassChoice:
    value: str
    label: str


@dataclass(frozen=True)
class OfficeExtraWorkView(ExtraWorkView):
    """Réservée au bureau (D-330, D-331, D-673) : l'état écrit, « Compris dans la facture … »
    compris, « Noté après la facture » et les boutons de classement. Jamais construite pour une
    page du terrain."""

    state: str = ""
    state_label: str = ""
    reference: str = ""  # de la facture qui le comprend
    note: str = ""
    excerpt: str = ""
    classify_url: str = ""
    choices: tuple = ()
    seen: str = ""  # empreinte de l'état lu, envoyée par ses boutons (D-671)

    @property
    def tone(self) -> str:
        return EXTRA_TONES[self.state]


@dataclass(frozen=True)
class StepView:
    pk: int
    position: int
    total: int
    label: str
    dates: str
    span: str
    state: str
    state_label: str
    photos: tuple
    more: int
    observations: tuple
    can_act: bool
    team: str = ""  # bureau seulement : les employés
    outsiders: tuple = ()  # bureau seulement : les sous-traitants, un par ligne (``crew.Outsider``)
    shut: str = ""  # tous ses jours sont fermés (R28-2, D-684), pour tous ceux qui voient la fiche
    moment: str = ""  # spec 024 : vide pour « Toute la journée »
    # Étape terminée : quand et par qui pour le bureau ; ailleurs, le jour, à la place d'une fin
    # annoncée (R38-7, D-803).
    finished: str = ""
    was_announced: bool = False  # la fin annoncée que ``finished`` remplace
    # Début et fin, pour la ligne « En cours : …, jusqu'au … » de la carte (lot L5, C-B1).
    start: date | None = None
    end: date | None = None
    # Ses gestes (« ⋯ », D-803) : le bureau partout, l'ouvrier sur l'étape où l'on travaille et sur
    # les siennes, le sous-traitant sur chacune de ses étapes non terminées (lot F11, FR-023).
    gestures: bool = False
    # Fin annoncée par un sous-traitant (lot F11, FR-025), montrée à tous ceux qui voient la
    # fiche ; « Annoncer la fin » pour le sous-traitant de l'équipe.
    announced: str = ""
    announced_note: str = ""
    # Écart d'une fin annoncée après la fin prévue (V7, D-534) : « 3 jours après la fin prévue ».
    announced_gap: str = ""
    can_announce: bool = False
    has_extras: bool = False  # un travail supplémentaire non retiré : l'étape ne se retire pas
    # Au terrain : il est dans l'équipe de cette étape, et pas de toutes (R39-3, D-802).
    mine: bool = False

    @property
    def is_done(self) -> bool:
        return self.state == states.DONE

    @property
    def working(self) -> bool:
        """Étape en cours ou en retard : celle où l'on travaille."""
        return self.state in (states.CURRENT, states.LATE)

    @property
    def leads(self) -> bool:
        """Son bouton principal a sa ligne sous la carte : « Terminer », ou « Annoncer la fin »
        pour un sous-traitant ; tous les autres gestes sont dans « ⋯ » (D-803)."""
        return self.gestures and self.working and (self.can_act or self.can_announce)

    @property
    def tone(self) -> str:
        return STEP_TONES[self.state]

    @property
    def icon(self) -> str:
        return STEP_ICONS[self.state]


@dataclass(frozen=True)
class RecapStep:
    """Une étape du récapitulatif (R38-1, D-676) : son nom, ses dates prévues et le jour où elle
    a été terminée."""

    position: int
    label: str
    dates: str
    span: str
    moment: str
    done: str


def recap_steps(worksite: Worksite) -> tuple[RecapStep, ...]:
    """Étapes gardées d'un chantier terminé, dans l'ordre du chantier (une requête)."""
    steps = states.ordered(Step.objects.filter(worksite=worksite))
    return tuple(
        RecapStep(
            position=position,
            label=step.label,
            dates=states.step_dates(step.start_date, step.end_date),
            span=states.step_span(step.start_date, step.end_date),
            moment=step_moment(step),
            done=done_on(step),
        )
        for position, step in enumerate(steps, start=1)
    )


@dataclass(frozen=True)
class OutlookLine:
    """Une phrase de « où en est le chantier » (lot L5, C-B1) ; ``late`` : écrite en rouge, avec
    son mot (jamais la couleur seule)."""

    text: str
    late: bool = False


def late_days(days: int) -> str:
    return "1 jour de retard" if days == 1 else f"{days} jours de retard"


def done_text(done: int, total: int) -> str:
    """« 1 étape sur 3 terminée. », « Aucune des 3 étapes n'est terminée. », « Les 3 étapes
    sont terminées. » (une seule étape : « L'étape est terminée. »)."""
    if done == total:
        return "L'étape est terminée." if total == 1 else f"Les {total} étapes sont terminées."
    if done == 0:
        if total == 1:
            return "L'étape n'est pas terminée."
        return f"Aucune des {total} étapes n'est terminée."
    plural = "s" if done > 1 else ""
    return f"{done} étape{plural} sur {total} terminée{plural}."


def outlook(steps: list, today: date, *, active: bool = True) -> tuple[OutlookLine, ...]:
    """Où en est le chantier et ce qui suit, pour tous ceux qui voient la fiche (lot L5, C-B1) :
    « 1 étape sur 3 terminée. », l'étape en cours (ou en retard) et sa fin, puis la suivante
    et son début. Aucune étape : rien (la frise le dit). Un chantier terminé ou facturé
    (``active`` faux) n'a que la première phrase. Ni prix ni facturation."""
    if not steps:
        return ()
    done = sum(1 for step in steps if step.is_done)
    lines = [OutlookLine(done_text(done, len(steps)))]
    if not active:
        return tuple(lines)
    for step in steps:
        if step.state == states.LATE:
            lines.append(
                OutlookLine(
                    f"En retard : {step.label}, fin prévue le {step.end:%d.%m.%Y} "
                    f"({late_days((today - step.end).days)}).",
                    late=True,
                )
            )
        elif step.state == states.CURRENT:
            lines.append(OutlookLine(f"En cours : {step.label}, jusqu'au {step.end:%d.%m.%Y}."))
    upcoming = next((step for step in steps if step.state == states.TODO), None)
    if upcoming is not None:
        word = "Ensuite" if len(lines) > 1 else "Prochaine étape"
        lines.append(OutlookLine(f"{word} : {upcoming.label}, dès le {upcoming.start:%d.%m.%Y}."))
    return tuple(lines)


@dataclass(frozen=True)
class Focus:
    """Étape à suivre d'un chantier de la liste (lot L5, C-G6) : la première non terminée qui
    finit le plus tôt, son rang, et son retard écrit."""

    text: str
    late_text: str = ""


def _late_text(step: Step, today: date) -> str:
    """« Fin prévue le 20.12, 2 jours de retard » ; vide tant qu'elle n'est pas en retard."""
    if step.end_date >= today:
        return ""
    return f"Fin prévue le {step.end_date:%d.%m}, {late_days((today - step.end_date).days)}"


def _own_focus(own: list[Step], today: date) -> Focus:
    """« Votre étape : Carrelage, du 19.01 au 26.01 » : la prochaine des siennes, et combien
    d'autres suivent (R39-3, D-802)."""
    step = min(own, key=lambda item: (item.end_date, item.start_date, item.pk))
    text = f"Votre étape : {step.label}"
    late = _late_text(step, today)
    if not late:  # la date est dans la ligne du retard, pas deux fois
        # Ses dates passent entières à la ligne.
        days = crew.days_text([step.start_date, step.end_date]).replace(" ", "\u00a0")
        text = f"{text}, {days}"
    if others := len(own) - 1:
        text = f"{text}, puis {others} autre{'s' if others > 1 else ''}"
    return Focus(text, late)


def focus(worksites, today: date, *, person=None) -> dict[str, Focus]:
    """Étape à suivre de chaque chantier, par numéro, en une requête quel que soit leur
    nombre : « Étape 2 sur 3 : Colonnes et attentes, jusqu'au 24.12 » ; en retard, « Fin
    prévue le 20.12, 2 jours de retard ». Un chantier sans étape ouverte n'en a pas.
    ``person`` : au terrain, sa propre étape d'abord ; un sous-traitant qui n'en a plus ne lit pas
    celle d'une autre équipe (R39-3, D-802)."""
    numbers = {worksite.pk: worksite.number for worksite in worksites}
    found: dict[str, list] = {}
    steps = Step.objects.filter(worksite_id__in=list(numbers), removed_at__isnull=True)
    if person is not None:
        teams = Step.team.through.objects.filter(step_id=OuterRef("pk"), user_id=person.pk)
        steps = steps.annotate(own=Exists(teams))
    for step in steps:
        found.setdefault(numbers[step.worksite_id], []).append(step)
    result = {}
    for number, steps in found.items():
        ordered = states.ordered(steps)
        open_ = [step for step in ordered if step.done_at is None]
        if person is not None:
            if own := [step for step in open_ if step.own]:
                result[number] = _own_focus(own, today)
                continue
            if person.is_subcontractor:
                continue
        if not open_:
            continue
        step = min(open_, key=lambda item: (item.end_date, item.start_date, item.pk))
        name = f"Étape {ordered.index(step) + 1} sur {len(ordered)} : {step.label}"
        if late := _late_text(step, today):  # la date est dans cette ligne, pas deux fois
            result[number] = Focus(name, late)
        elif step.start_date > today:
            result[number] = Focus(f"{name}, dès le {step.start_date:%d.%m}")
        else:
            result[number] = Focus(f"{name}, jusqu'au {step.end_date:%d.%m}")
    return result


def with_focus(item: Card, found: Focus | None) -> Card:
    """La carte de la liste avec son étape à suivre, s'il y en a une."""
    if found is None:
        return item
    return replace(item, focus=found.text, focus_late=found.late_text)


def with_to_decide(item: Card, count: int) -> Card:
    """« 2 travaux supplémentaires à décider » sur la carte de la liste du bureau (D-805)."""
    return replace(item, to_decide=finance.works_left(0, count)) if count else item


def count_text(count: int) -> str:
    """« 1 chantier », « 12 chantiers » : le total au-dessus de la liste (C-G6)."""
    return f"{french.count_text(count)} chantier{'s' if count > 1 else ''}"


# Le dessin de chaque sorte de fichier : celui de la rubrique « Documents » (D-615).
FILE_ICONS = {"plan": "i-plan", "video": "i-video", "photo": "i-image", "document": "i-file"}


@dataclass(frozen=True)
class DocumentView:
    pk: int
    title: str
    original_name: str
    kind: str
    look: str
    url: str
    at: datetime
    author: str = ""  # comme « Documents » et l'onglet « Photos » (R34-3)
    has_prices: bool = False  # bureau seulement
    team_visible: bool = False  # bureau seulement
    # Rangé ailleurs que dans le chantier (« Immeuble », R52-4) : ses gestes sont sur sa fiche.
    origin: str = ""
    withdrawn: str = ""  # bureau seulement : retiré par celui qui l'a envoyé (D-804)
    # Au terrain, le sien : « Retirer » le jour même, puis « Demandez au bureau » (D-804).
    can_withdraw: bool = False
    ask_office: bool = False
    # Un PDF, une image ou une vidéo s'ouvre à part ; un tableur se télécharge.
    opens_apart: bool = False

    @property
    def icon(self) -> str:
        return FILE_ICONS[self.look]


@dataclass(frozen=True)
class HistoryLine:
    at: datetime
    who: str
    text: str


@dataclass(frozen=True)
class KeyFact:
    """Un des trois faits du haut de la fiche (lot L5, C-B1, comme l'en-tête de s1-14) : devis,
    reste à facturer (ou la facture), heures. Bureau seulement : dans ``OfficePanel``."""

    label: str
    value: str
    alert: str = ""  # dépassement du budget d'heures, écrit en mots


def key_facts(worksite: Worksite, card, hours) -> tuple[KeyFact, ...]:
    """Les trois faits, tirés de la carte « Suivi financier » déjà calculée (aucune requête)."""
    quote = card.quote
    facts = [KeyFact("Devis", finance.chf(quote) if quote is not None else "À saisir")]
    if worksite.is_invoiced:
        facts.append(KeyFact("Facture", worksite.invoice_reference))
    elif card.balance.remaining is None:
        facts.append(KeyFact("Reste à facturer", "—"))
    else:
        facts.append(KeyFact("Reste à facturer", finance.chf(card.balance.remaining)))
    budget = card.budget
    if budget is not None and budget.use is not None:
        over = f"Dépassé de {budget.over}" if budget.use.over else ""
        facts.append(KeyFact("Heures", f"{budget.done} sur {budget.planned}", over))
    elif hours is not None:
        facts.append(KeyFact("Heures", hours.total))
    else:
        facts.append(KeyFact("Heures", "—"))
    return tuple(facts)


@dataclass(frozen=True)
class OfficePanel:
    """Réservé au bureau : jamais mis dans le contexte d'une page du terrain."""

    client: str
    client_phone: str
    quote_reference: str
    quote_amount: Decimal | None
    manager: str
    team: str
    invoice_reference: str
    invoiced: str
    cancelled: str
    history: tuple = field(default_factory=tuple)
    # Plus de HISTORY_LINES lignes : « Voir tout » (R-11, D-537).
    history_more: bool = False
    finished: bool = False
    is_cancelled: bool = False
    is_invoiced: bool = False
    # Total des heures jusqu'à maintenant (lot F6, D-264), par l'app des heures ; None sans elle.
    hours: site_hours.WorksiteHours | None = None
    # Carte « Suivi financier » (lot F7) ; sa rentabilité n'existe que pour la Direction.
    finance: finance.FinanceCard | None = None
    # Haut de la fiche (lot L5, C-B1) : devis, reste à facturer, heures.
    facts: tuple = field(default_factory=tuple)
    # Le nom du client mène à sa fiche, comme le demandeur d'une intervention (R-140, D-539).
    client_id: int | None = None
    # La Direction complète la fiche d'une personne dont des jours manquent (R37-1, D-675).
    can_complete: bool = False

    @property
    def hours_line(self) -> str:
        """« 45 h 21 sur 120 h (38 %) », ou « 45 h 21 » sans budget (lot L5, C-G16) : une seule
        ligne d'heures, au-dessus des personnes."""
        return finance.hours_line(self.hours, self.finance.budget if self.finance else None)


@dataclass
class Sheet:
    """Fiche complète d'un chantier pour une personne donnée (même fiche, D-229)."""

    card: Card
    steps: list
    photo_groups: list
    observations: list  # celles du chantier, sans étape
    plans: list
    documents: list
    photo_count: int
    office: OfficePanel | None = None
    closed: bool = False  # annulé : plus aucun ajout (le bureau le réactive d'abord)
    frozen: bool = False  # annulé ou facturé : ses étapes ne changent plus (FR-061)
    # Travaux supplémentaires (lot F7), du plus récent au plus ancien : vues du terrain
    # (``ExtraWorkView``) ou du bureau (``OfficeExtraWorkView``) selon la personne.
    extras: list = field(default_factory=list)
    extras_frozen: str = ""  # bureau : pourquoi des travaux ne changent plus (D-673)
    # Où en est le chantier et ce qui suit (lot L5, C-B1), pour tous : jamais de prix.
    outlook: tuple = field(default_factory=tuple)
    # Contact sur place (lot L5, rang 12, D-487), pour toute l'équipe : ni prix ni régie.
    contact_name: str = ""
    contact_phone: str = ""
    # Tuile « Ajouter un document » du terrain (lot L5, rang 17, D-488) ; le serveur refait
    # chaque contrôle (``views_files.document_send``).
    can_send_document: bool = False

    @property
    def can_shift(self) -> bool:
        """« Décaler la suite » (R32-1, D-801), au bureau : au moins une étape reste à faire."""
        return (
            self.office is not None and not self.frozen and any(not s.is_done for s in self.steps)
        )


# Action du journal sans libellé à elle : jamais sa clé brute à l'écran (planche f7-6) ; chaque
# action écrite dans le code a le sien (tests/worksites/test_history_labels.py).
UNKNOWN_ACTION = "Modification enregistrée"
STEP_ACTIONS = {
    "worksite.step_add": "Étape ajoutée",
    "worksite.step_update": "Étape modifiée",
    "worksite.step_remove": "Étape retirée",
    "worksite.step_done": "Étape terminée",
    "worksite.step_reopen": "Étape rouverte",
}
FIELD_NAMES = {
    "name": "nom",
    "requester": "client",
    "building": "lieu",
    "contact_name": "contact sur place",
    "contact_phone": "téléphone du contact",
    "quote_reference": "référence du devis",
    "quote_amount": "montant du devis",
    "hours_budget": "budget d'heures",
    "manager": "responsable",
    "cover": "photo du chantier",
    "team": "équipe",
    "label": "libellé",
    "start_date": "début",
    "end_date": "fin",
    "moment": "moment",
    "kind": "classement",
    "has_prices": "contient des prix",
    "team_visible": "montré à l'équipe",  # « Montré à l'équipe » partout (C-G2)
}


def step_moment(step: Step) -> str:
    """Moment écrit à côté des dates de la frise, s'il n'est pas « Toute la journée » (spec 024,
    FR-013) : « Matin », « 10:00–15:30 ». La frise le met dans son propre bloc, qui ne se coupe
    pas au téléphone (revue GStack, design)."""
    moment = step.moment
    return "" if moment.all_day else moment.when


def finished_text(step: Step, *, office: bool) -> str:
    """Une étape terminée ne dit plus la fin annoncée, mais le jour où elle l'a été (R38-7) ; le
    bureau lit toujours l'heure et la personne."""
    if step.done_at is None:
        return ""
    if office:
        return f"Terminée {_when(step.done_at, step.done_by)}"
    return done_on(step) if step.announced_end else ""


def done_on(step: Step) -> str:
    """« Terminée le 26.01.2027 » ; vide tant qu'elle ne l'est pas."""
    if step.done_at is None:
        return ""
    return f"Terminée le {timezone.localtime(step.done_at):%d.%m.%Y}"


def _announced(step: Step) -> date | None:
    """Fin annoncée, tant qu'elle vaut encore : une étape terminée, ou déplacée après elle
    (« Modifier », « Décaler la suite »), n'a plus de fin annoncée ; l'historique la garde
    (D-685, D-801, D-803)."""
    if step.done_at is not None or step.announced_end is None:
        return None
    if step.announced_end < step.start_date:
        return None
    return step.announced_end


def announced_text(step: Step) -> str:
    """« Fin annoncée le JJ.MM.AAAA par Prénom Nom (Entreprise) » (lot F11, FR-025)."""
    if _announced(step) is None:
        return ""
    return f"Fin annoncée le {step.announced_end:%d.%m.%Y} par {author_name(step.announced_by)}"


def announced_gap(step: Step) -> str:
    """« 3 jours après la fin prévue » quand la fin annoncée dépasse la fin prévue (V7, D-534) ;
    rien sinon. Jours du calendrier, comme les deux dates."""
    if _announced(step) is None or step.announced_end <= step.end_date:
        return ""
    days = (step.announced_end - step.end_date).days
    return f"{days} jour{'s' if days > 1 else ''} après la fin prévue"


def _announce_history(entry: AuditEntry, label: str) -> str:
    """Ligne de l'historique d'une annonce : nouvelle date, ancienne, remarque (journal :
    ``new_value`` = date ISO puis la remarque, ``old_value`` = ancienne date ISO)."""
    new, _, note = entry.new_value.partition(" ")
    text = f"Fin annoncée : {label}, le {_day(new)}"
    if entry.old_value:
        text += f" (avant : {_day(entry.old_value)})"
    return f"{text} — {note}" if note else text


def _day(value: str) -> str:
    """Date ISO du journal au format suisse ; une valeur d'une autre forme reste telle quelle,
    comme dans les autres lignes de l'historique (jamais d'erreur sur la fiche du bureau)."""
    try:
        return f"{date.fromisoformat(value):%d.%m.%Y}"
    except ValueError:
        return value


def _from_to(entry: AuditEntry) -> str:
    """« avant → après » ; une première valeur se lit seule, une valeur effacée se lit « vide » :
    jamais un tiret à la place d'un mot (relecture iOS du groupe 3, constat 21, D-615). Le montant
    du devis s'écrit comme partout, « CHF 12'500.00 » (R31-10) : le journal, lui, ne change pas."""
    old, new = entry.old_value, entry.new_value
    if entry.field == "quote_amount":
        old, new = chf(old) or old, chf(new) or new
    if not old:
        return new
    return f"{old} → {new or 'vide'}"


def _change(entry: AuditEntry) -> str:
    return f"{FIELD_NAMES.get(entry.field, entry.field)} : {_from_to(entry)}"


# Une case d'un document qui change, dite d'un trait (R34-4), jamais « oui → non ».
DOCUMENT_SAYS = {
    ("team_visible", "oui"): "montré à l'équipe",
    ("team_visible", "non"): "n'est plus montré à l'équipe",
    ("has_prices", "oui"): "contient des prix",
    ("has_prices", "non"): "ne contient plus de prix",
}


def _document_text(entry: AuditEntry) -> str:
    """Document corrigé (R34-4) : le journal garde « titre : valeur » avant et après, l'historique
    n'écrit le titre qu'une fois. Une entrée d'une autre forme se lit comme elle est."""
    if entry.field == "label":
        # Après un changement de titre, la valeur est le titre lui-même, ou rien s'il est effacé.
        new = entry.new_value
        title = new.removesuffix(" : ") if new.endswith(" : ") else new[: (len(new) - 3) // 2]
        if title and new in (f"{title} : ", f"{title} : {title}"):
            old = entry.old_value.removeprefix(f"{title} : ")
            return f"Document {f'« {old} » ' if old else ''}renommé « {title} »"
    title, _, new = entry.new_value.rpartition(" : ")
    if said := DOCUMENT_SAYS.get((entry.field, new)):
        return f"{title} : {said}"
    if entry.field == "kind" and title:
        old = entry.old_value.removeprefix(f"{title} : ")
        return f"Document « {title} », {FIELD_NAMES['kind']} : {old} → {new}"
    return f"Document modifié, {_change(entry)}"


EXTRA_ACTIONS = ("worksite.extra_add", "worksite.extra_classify", "worksite.extra_remove")


def _extra_text(entry: AuditEntry, works: dict) -> str:
    """Travaux supplémentaires (lot F7, D-330) : désignés par le début de leur description."""
    if entry.action == "worksite.extra_add":
        return f"Travail supplémentaire noté : {entry.new_value}"
    if entry.action == "worksite.extra_remove":
        return f"Travail supplémentaire retiré : {entry.old_value}"
    key = entry.field.removeprefix("extra:")
    name = works.get(int(key), "") if key.isdigit() else ""
    return (
        f"Travail supplémentaire « {name} » classé : {entry.old_value} → {entry.new_value}"
        if name
        else f"Travail supplémentaire classé : {entry.old_value} → {entry.new_value}"
    )


def history_text(entry: AuditEntry, steps: dict, works: dict | None = None) -> str:
    """Phrase lisible d'une entrée du journal d'un chantier (historique du bureau, FR-013) ;
    ``works`` : début de la description de chaque travail supplémentaire, par numéro."""
    action = entry.action
    if action == "worksite.step_announce":
        step = steps.get(int(entry.object_id)) if entry.object_id.isdigit() else None
        return _announce_history(entry, step.label if step else "étape")
    if action in EXTRA_ACTIONS:
        return _extra_text(entry, works or {})
    if action == "worksite.document_update":
        return _document_text(entry)
    if action in STEP_ACTIONS:
        step = steps.get(int(entry.object_id)) if entry.object_id.isdigit() else None
        label = step.label if step else (entry.new_value or entry.old_value)
        text = f"{STEP_ACTIONS[action]} : {label}"
        if action == "worksite.step_update" and entry.field == "moment":
            # Spec 024, FR-007 : « Moment de l'étape « Dépose » modifié : … → … ».
            text = f"Moment de l'étape « {label} » modifié : {_from_to(entry)}"
        elif action == "worksite.step_update":
            text = f"Étape « {label} », {_change(entry)}"
        if action == "worksite.step_done" and entry.field == "sans_photo":
            text += " (sans photo)"
        return text
    texts = {
        "worksite.create": f"Chantier créé : {entry.new_value}",
        "worksite.update": f"Fiche modifiée, {_change(entry)}",
        "worksite.cancel": "Chantier annulé",
        "worksite.restore": "Chantier réactivé",
        "worksite.invoice": (
            f"Référence de facture : {entry.new_value}"
            if entry.new_value
            else f"Référence de facture effacée ({entry.old_value})"
        ),
        "worksite.photo_add": f"Photo ajoutée : {entry.new_value}",
        "worksite.photo_remove": "Photo retirée",  # jamais le nom du fichier (D-615)
        "worksite.observation_add": "Observation ajoutée",
        "worksite.observation_remove": "Observation retirée",
        "worksite.document_add": f"Document ajouté : {entry.new_value}",
        "worksite.document_remove": f"Document retiré : {entry.old_value}",
        "worksite.document_withdraw": f"Document retiré par son auteur : {entry.old_value}",
        "worksite.deposit_add": f"Acompte ajouté : {entry.new_value}",
        "worksite.deposit_remove": f"Acompte retiré : {entry.old_value}",
    }
    return texts.get(action, UNKNOWN_ACTION)


# Historique de la fiche (relecture iOS du groupe 2, R-11, D-537 ; décision 9 du plan du
# bureau) : les dix lignes les plus récentes, puis « Voir tout ».
HISTORY_LINES = 10


def history(
    worksite: Worksite, steps: dict, works: dict | None = None, *, limit: int | None = None
) -> tuple[HistoryLine, ...]:
    """Journal du chantier et de ses étapes, le plus récent d'abord (bureau seulement), sans
    les photos ajoutées ni la photo du chantier qui change avec elles (R-11, D-537) : le
    journal les garde, l'onglet « Photos » les montre. ``limit`` : au plus ce nombre de lignes."""
    step_ids = [str(pk) for pk in steps]
    entries = (
        AuditEntry.objects.filter(
            Q(object_type="worksite", object_id=str(worksite.pk))
            | Q(object_type="worksite_step", object_id__in=step_ids)
        )
        .exclude(action="worksite.photo_add")
        .exclude(action="worksite.update", field="cover")
        .select_related("actor")
        .order_by("-at", "-id")
    )
    if limit is not None:
        entries = entries[:limit]
    return tuple(
        HistoryLine(
            timezone.localtime(entry.at),
            entry.actor.display_name if entry.actor else "Système",
            history_text(entry, steps, works),
        )
        for entry in entries
    )


def _when(at, who) -> str:
    if at is None:
        return ""
    name = who.display_name if who else "?"
    return f"le {timezone.localtime(at):%d.%m.%Y à %H:%M} par {name}"


def invoiced_text(worksite: Worksite) -> str:
    """« le 22.12.2026 à 10:00 par … » : la facture d'un chantier ; vide tant qu'il n'y en a pas."""
    return _when(worksite.invoiced_at, worksite.invoiced_by)


def office_panel(
    worksite: Worksite,
    steps: dict,
    *,
    finished: bool,
    works=(),
    direction: bool = False,
    progress: int = 0,
    history_all: bool = False,
) -> OfficePanel:
    """Panneau du bureau ; ``works`` : tous les travaux supplémentaires du chantier, retirés
    compris (l'historique les nomme, la carte compte ceux qui restent)."""
    names = {work.pk: extra_works.excerpt(work.text) for work in works}
    # Une ligne de plus que celles écrites dit s'il faut « Voir tout ».
    lines = history(worksite, steps, names, limit=None if history_all else HISTORY_LINES + 1)
    hours = site_hours.of(worksite, timezone.now())
    money = finance.card(
        worksite,
        works=works,
        hours=hours,
        finished=finished,
        direction=direction,
        progress=progress,
    )
    return OfficePanel(
        client=worksite.requester.name,
        client_id=worksite.requester_id,
        client_phone=worksite.requester.phone,
        quote_reference=worksite.quote_reference,
        quote_amount=worksite.quote_amount,
        manager=person_name(worksite.manager) if worksite.manager else "",
        team=team_names(worksite.team.all()),
        invoice_reference=worksite.invoice_reference,
        invoiced=invoiced_text(worksite),
        cancelled=_when(worksite.cancelled_at, worksite.cancelled_by),
        history=lines[:HISTORY_LINES] if not history_all else lines,
        history_more=not history_all and len(lines) > HISTORY_LINES,
        finished=finished,
        is_cancelled=worksite.is_cancelled,
        is_invoiced=worksite.is_invoiced,
        hours=hours,
        finance=money,
        facts=key_facts(worksite, money, hours),
        can_complete=direction,
    )


def _withdrawals(worksite: Worksite, documents) -> dict[int, str]:
    """« Retiré le 15.12.2026 à 10:00 par Tom Terrain » (D-804), lu au journal, pour un document
    envoyé par l'équipe et repris depuis par la même personne ; jamais par son titre, que le
    bureau change et que deux envois partagent."""
    hidden = {
        f"document:{item.pk}": item.pk
        for item in documents
        if item.step_id and not item.team_visible
    }
    if not hidden:
        return {}
    entries = AuditEntry.objects.filter(
        action="worksite.document_withdraw",
        object_type="worksite",
        object_id=str(worksite.pk),
        field__in=hidden,
    ).select_related("actor")
    return {
        hidden[entry.field]: f"Retiré {_when(entry.at, entry.actor)}"
        for entry in entries.order_by("at", "pk")
    }


def _document_view(
    worksite: Worksite, document: Document, *, user, office: bool, withdrawn: str = ""
) -> DocumentView:
    his = not office and document.uploaded_by_id == user.pk
    withdraws = his and can_withdraw(user, worksite, document)
    return DocumentView(
        pk=document.pk,
        title=document.title,
        original_name=document.original_name,
        kind=document.kind,
        look=document.look,
        url=reverse("worksites:document_file", args=[worksite.number, document.pk]),
        at=timezone.localtime(document.uploaded_at),
        author=author_name(document.uploaded_by),
        has_prices=document.has_prices if office else False,
        team_visible=document.team_visible if office else False,
        withdrawn=withdrawn if office else "",
        can_withdraw=withdraws,
        ask_office=his and not withdraws,
        opens_apart=not document.is_spreadsheet,
    )


def _paper_view(paper, *, office: bool) -> DocumentView:
    """Un document de l'immeuble (``boxes.papers``) dans la même liste que ceux du chantier."""
    return DocumentView(
        pk=paper.pk,
        title=paper.title,
        original_name=paper.original_name,
        kind=DocumentKind.PLAN if paper.look == "plan" else DocumentKind.DOCUMENT,
        look=paper.look,
        url=paper.url,
        at=timezone.localtime(paper.at),
        author=paper.author,
        has_prices=paper.has_prices if office else False,
        team_visible=paper.team_visible if office else False,
        origin=paper.origin,
    )


def _extra_view(worksite: Worksite, work: ExtraWork, user, steps: dict, photos: dict, *, office):
    """Vue d'un travail : celle du terrain n'a ni état ni classement (FR-006, D-330)."""
    step = steps.get(work.step_id)
    can_remove = extra_works.removable(worksite, work, user)
    common = {
        "pk": work.pk,
        "text": work.text,
        "author": work.author.display_name,
        "at": timezone.localtime(work.created_at),
        "step_label": step.label if step else "",
        "photos": tuple(photos.get(work.pk, ())),
        "can_remove": can_remove,
        "ask_office": not office and work.author_id == user.pk and not can_remove,
        "remove_url": reverse("worksites:extra_remove", args=[worksite.number, work.pk]),
    }
    if not office:
        return ExtraWorkView(**common)
    state = extra_works.reading(worksite, work)
    return OfficeExtraWorkView(
        **common,
        state=state,
        state_label=extra_works.LABELS[state],
        reference=worksite.invoice_reference if state == extra_works.INCLUDED else "",
        note=extra_works.note(worksite, work),
        excerpt=extra_works.excerpt(work.text),
        classify_url=reverse("worksites:extra_classify", args=[worksite.number, work.pk]),
        seen=ExtraStateForm(initial={"state": state})["seen"].value(),
        choices=tuple(
            ClassChoice(choice, extra_works.GESTURES[choice])
            for choice in extra_works.choices(worksite, work)
        ),
    )


def sheet(
    worksite: Worksite, user, today: date, documents, *, papers=(), history_all: bool = False
) -> Sheet:
    """Fiche d'un chantier pour ``user`` ; ``documents`` : ceux qu'il peut ouvrir
    (``access.field_documents``, le seul choix des documents, revue du plan R4) ; ``papers`` :
    ceux de l'immeuble qu'il peut ouvrir (``boxes.papers``), dans les mêmes listes (R52-4) ;
    ``history_all`` : tout l'historique du bureau (« Voir tout », R-11)."""
    office = user.allows("office")
    row = rows(Worksite.objects.filter(pk=worksite.pk), today).get()
    summary = states.summary(row, today)
    all_steps = list(
        Step.objects.filter(worksite=worksite)
        .select_related("done_by", "announced_by__company")
        .prefetch_related(
            Prefetch("team", queryset=get_user_model().objects.select_related("company"))
        )
        .order_by("start_date", "end_date", "pk")
    )
    by_pk = {step.pk: step for step in all_steps}
    active = states.ordered(all_steps)
    photos = list(
        Photo.objects.filter(worksite=worksite, removed_at__isnull=True)
        .select_related("uploaded_by__company")
        .order_by("-uploaded_at", "-pk")
    )
    observations = list(
        Observation.objects.filter(worksite=worksite, removed_at__isnull=True)
        .select_related("author__company")
        .order_by("created_at", "pk")
    )
    # Tous les travaux du chantier, retirés compris : l'historique du bureau les nomme.
    works = list(
        ExtraWork.objects.filter(worksite=worksite)
        .select_related("author")
        .order_by("-created_at", "-pk")
    )
    # Sous-traitant, chantier terminé ou facturé (``access.closed_to_subcontractors``, lu ici des
    # étapes déjà chargées) : il n'y ajoute ni n'y retire plus rien (FR-023).
    shut = (
        user.is_subcontractor and bool(active) and all(step.done_at is not None for step in active)
    )
    photo_views = [photo_view(worksite, photo, user, by_pk, shut=shut) for photo in photos]
    by_observation: dict[int, list] = {}
    by_work: dict[int, list] = {}
    by_step: dict[int, list] = {}
    for photo, shown in zip(photos, photo_views, strict=True):
        if photo.observation_id:
            by_observation.setdefault(photo.observation_id, []).append(shown)
        if photo.extra_work_id:
            by_work.setdefault(photo.extra_work_id, []).append(shown)
        if photo.step_id:
            by_step.setdefault(photo.step_id, []).append(shown)
    notes: dict[int | None, list] = {}
    for observation in observations:
        step = by_pk.get(observation.step_id)
        notes.setdefault(observation.step_id, []).append(
            ObservationView(
                pk=observation.pk,
                text=observation.text,
                author=author_name(observation.author),
                at=timezone.localtime(observation.created_at),
                step_label=step.label if step else "",
                photos=tuple(by_observation.get(observation.pk, ())),
                can_remove=can_remove(user, observation) and not shut,
                remove_url=reverse(
                    "worksites:observation_remove", args=[worksite.number, observation.pk]
                ),
            )
        )
    frozen = worksite.is_cancelled or worksite.is_invoiced
    closed_steps = {} if frozen else crew.shut(active)
    # « Votre étape », au terrain, seulement si d'autres étapes ne sont pas les siennes (D-802).
    own = set()
    if not office:
        own = {step.pk for step in active if user.pk in {member.pk for member in step.team.all()}}
        if len(own) == len(active):
            own = set()
    current_works = [work for work in works if work.removed_at is None]
    steps_with_works = {work.step_id for work in current_works if work.step_id}
    step_views = []
    for position, step in enumerate(active, start=1):
        state = states.step_state(
            done=step.done_at is not None,
            start_date=step.start_date,
            end_date=step.end_date,
            today=today,
            cancelled=worksite.is_cancelled,
        )
        can_act = can_act_on_step(user, step, worksite=worksite)
        if office:
            gestures = not frozen
        elif user.is_subcontractor:
            in_team = any(member.pk == user.pk for member in step.team.all())
            gestures = not frozen and in_team and state != states.DONE
        else:
            gestures = not frozen and (can_act or state in (states.CURRENT, states.LATE))
        shown = by_step.get(step.pk, [])
        team = list(step.team.all()) if office else []
        step_views.append(
            StepView(
                pk=step.pk,
                position=position,
                total=len(active),
                label=step.label,
                dates=states.step_dates(step.start_date, step.end_date),
                span=states.step_span(step.start_date, step.end_date),
                moment=step_moment(step),
                state=state,
                state_label=states.STEP_LABELS[state],
                photos=tuple(shown[:THUMBS_SHOWN]),
                more=max(0, len(shown) - THUMBS_SHOWN),
                observations=tuple(notes.get(step.pk, ())),
                can_act=can_act,
                team=team_names(person for person in team if not person.is_subcontractor),
                outsiders=tuple(
                    crew.outsider(person, step, today, moving=not frozen)
                    for person in sorted(team, key=name_order)
                    if person.is_subcontractor
                ),
                shut=closed_steps.get(step.pk, ""),
                finished=finished_text(step, office=office),
                was_announced=step.done_at is not None and step.announced_end is not None,
                gestures=gestures,
                announced=announced_text(step),
                announced_gap=announced_gap(step),
                announced_note=step.announced_note if _announced(step) else "",
                can_announce=gestures and user.is_subcontractor,
                has_extras=step.pk in steps_with_works,
                mine=step.pk in own,
                start=step.start_date,
                end=step.end_date,
            )
        )
    lines = ()
    if summary.state != states.CANCELLED:
        lines = outlook(step_views, today, active=summary.is_active)
    documents = list(
        documents.select_related("uploaded_by__company").order_by("-uploaded_at", "-pk")
    )
    withdrawals = _withdrawals(worksite, documents) if office else {}
    shown_documents = [
        _document_view(
            worksite, item, user=user, office=office, withdrawn=withdrawals.get(item.pk, "")
        )
        for item in documents
    ]
    shown_documents += [_paper_view(item, office=office) for item in papers]
    shown_documents.sort(key=lambda item: item.at, reverse=True)
    # Membre de l'équipe d'une étape, chantier ni annulé ni facturé ; pour un sous-traitant,
    # chantier non terminé.
    can_send_document = (
        not office
        and not frozen
        and any(member.pk == user.pk for step in active for member in step.team.all())
        and not shut
    )
    return Sheet(
        card=card(row, today, office=office),
        steps=step_views,
        photo_groups=photo_groups(active, by_step, photo_views),
        observations=list(notes.get(None, ())),
        plans=[item for item in shown_documents if item.kind == DocumentKind.PLAN],
        documents=[item for item in shown_documents if item.kind == DocumentKind.DOCUMENT],
        photo_count=len(photos),
        closed=worksite.is_cancelled,
        frozen=frozen,
        office=office_panel(
            worksite,
            by_pk,
            finished=summary.state in (states.FINISHED, states.INVOICED),
            works=works,
            direction=user.allows("direction"),
            progress=summary.progress,
            history_all=history_all,
        )
        if office
        else None,
        outlook=lines,
        # Sous-traitant (lot F11, FR-009) : aucun travail supplémentaire, qui mène à la
        # facturation (lot F7).
        extras=[
            _extra_view(worksite, work, user, by_pk, by_work, office=office)
            for work in current_works
            if not user.is_subcontractor
        ],
        extras_frozen=extra_works.INVOICED
        if office and any(extra_works.settled(worksite, work) for work in current_works)
        else "",
        can_send_document=can_send_document,
        contact_name=worksite.contact_name,
        contact_phone=worksite.contact_phone,
    )
