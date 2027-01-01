"""Écrans de l'intervenant : « Mon planning », sa semaine, la fiche et les saisies (D-031, D-035).

Seules les interventions affectées et planifiées s'ouvrent (``interventions_assigned_to``),
même pour un compte du bureau qui intervient aussi sur le terrain ; sinon 404. Rien de la
facturation n'y figure : ni demandeur, ni destinataire de la facture, ni référence du bon, ni
statut de facturation, ni prix. Une saisie n'est possible que sur une intervention
« Planifiée » ou « En cours », sauf un oubli (matériel, photo) sur une « Terminée » (D-809) ;
chaque écriture passe par ``fieldwork``, qui revérifie tout.

Les formulaires partent par HTMX (D-040) : en cas de succès, la réponse redirige par l'en-tête
HX-Redirect ; en cas d'erreur, la page revient avec la saisie gardée, et l'adresse ne change pas
(en-tête HX-Push-Url). Sans JavaScript, ce sont de simples envois suivis d'une redirection.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from functools import partial
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django_htmx.http import HttpResponseClientRedirect, push_url

from apps.core.policies import access_policy
from apps.core.seen import sentences
from apps.core.submissions import ALREADY, ARRIVED, already

from . import attachments, day_hours, extensions, fieldwork, phrases, planning, visits
from .access import interventions_assigned_to
from .forms_field import (
    UNITS,
    MaterialForm,
    PhotoForm,
    ReportForm,
    StartForm,
    TimeEntryForm,
    VisitForm,
)
from .models import (
    IN_PLANNING,
    MAX_DAY_MINUTES,
    Assignment,
    AttachmentKind,
    ContinueReason,
    Status,
    TimeEntry,
    VisitOutcome,
    VisitProof,
    continue_reason_text,
    duration_label,
)
from .text import moment_label
from .views import with_workers

field = access_policy("field")

NO_CHANGE = "Aucune modification."
# « Personne sur place ? » (recette R13-5, D-810) : le rapport, ses deux premiers choix déjà faits.
CLOSED_DOOR = {"outcome": VisitOutcome.A_POURSUIVRE, "kind": ContinueReason.ACCES_IMPOSSIBLE}


# Planning -----------------------------------------------------------------------------------


@field
@require_GET
def my_planning(request):
    """« Aujourd'hui », « À venir » et « Pas encore terminées » (US4-1, FR-035)."""
    lists = planning.worker_lists(request.user)
    context = {
        "field_lists": lists,
        # Spec 004 : urgences qui attendent sa réponse en tête (FR-026), état sur chaque carte.
        "top_boxes": extensions.detail_boxes(request, None, for_field=True),
        "urgent_states": extensions.urgent_states(planning.shown_interventions(lists=lists)),
    }
    return render(request, "interventions/field/planning.html", context)


@field
@require_GET
def week(request):
    """Ses interventions d'une semaine, passées comprises (FR-035, vue de L2)."""
    monday = planning.week_from(request.GET.get("semaine"))
    shown = planning.worker_week(request.user, monday)
    context = {
        "field_week": shown,
        "urgent_states": extensions.urgent_states(planning.shown_interventions(worker_week=shown)),
    }
    return render(request, "interventions/field/week.html", context)


# Outils communs -----------------------------------------------------------------------------


def _intervention(request, number, *, full=False):
    queryset = interventions_assigned_to(request.user).select_related("location__building")
    if full:
        queryset = with_workers(
            queryset.select_related(
                "onsite_contact", "location__building__concierge", "report_updated_by"
            ).prefetch_related("more_contacts__person")
        )
    return get_object_or_404(queryset, number=number)


# Pages où revenir après un envoi, nommées par le champ « retour » : une liste fermée, jamais
# une adresse reçue (pas de redirection ouverte). Le rapport y ramène ce qu'on y a ouvert :
# « Modifier », les photos et le matériel (D-148) ; sans le champ, ou fermée, c'est la fiche.
RETURNS = {"fin": "field:visit"}
FINISHED_HOURS = "Heures enregistrées. Il reste le rapport à envoyer."
# Travail prévu sur plusieurs jours, avant le dernier (recette R14-1, D-756).
CONTINUES = "Heures enregistrées. Ce travail continue {day} : rien d'autre à faire ce soir."


def _return_to(request) -> str:
    """« fin » si l'envoi ou l'adresse le demande, sinon "" (toute autre valeur est ignorée)."""
    value = request.POST.get("retour") or request.GET.get("retour", "")
    # Le mot de la liste, jamais celui reçu : l'adresse d'une redirection ne vient pas de l'envoi.
    return next((known for known in RETURNS if known == value), "")


def _back(request, intervention, *, closed=False, to=""):
    """Retour à la fiche, ou à la page de ``RETURNS`` demandée tant que l'intervention est
    ouverte (``to`` : la page qui suit, comme le rapport après « Terminer », R10-1) : par
    l'en-tête HX-Redirect pour HTMX, sinon une redirection. Un oubli ajouté après la fin
    (D-809) revient à la fiche : son rapport est parti."""
    closed = closed or intervention.is_field_done
    name = "field:detail" if closed else to or RETURNS.get(_return_to(request), "field:detail")
    url = reverse(name, args=[intervention.number])
    if request.htmx:
        return HttpResponseClientRedirect(url)
    return redirect(url)


def _form_page(request, template, context):
    """Page d'un formulaire de saisie ; revenue par HTMX (envoi refusé), l'adresse reste la même.

    HTMX 2.0.10 ignore ``hx-push-url="false"`` sur un formulaire « boosté » : sans l'en-tête,
    l'envoi refusé ajouterait l'adresse du formulaire à l'historique et perdrait « ?terminer=1 ».
    Après la fin, « ‹ » et « Annuler » mènent à la fiche : le rapport est parti (D-809).
    """
    to = "" if context["intervention"].is_field_done else _return_to(request)
    context.setdefault("retour", to)
    response = render(request, template, context)
    if request.htmx:
        push_url(response, False)
    return response


# Étiquette d'un message qui dit déjà que l'intervention ne se modifie plus : la fiche où il
# s'affiche ne le répète pas dessous (recettes R10-14 et R11-1).
SAYS_CLOSED = "says-closed"


def _already_said(request) -> bool:
    """Vrai si un message de la page porte ``SAYS_CLOSED`` ; il reste à afficher."""
    return any(SAYS_CLOSED in shown.tags.split() for shown in messages.get_messages(request))


def _say_closed(request, text, tags=SAYS_CLOSED):
    messages.info(request, text, extra_tags=tags)


def _closed(request, intervention, text=""):
    # Un envoi arrivé trop tard n'est pas enregistré : ``not-saved`` garde la saisie, qui revient si
    # le bureau rouvre l'intervention (core/send_check.js, D-912).
    tags = f"{SAYS_CLOSED} not-saved" if request.method == "POST" else SAYS_CLOSED
    _say_closed(request, text or fieldwork.locked_message(intervention), tags)
    return _back(request, intervention, closed=True)


# Envoyé trop tard, quand un collègue a terminé avant (recette R11-1, D-817) : ce qui est perdu
# d'abord, puis pourquoi, en une seule phrase.
HOURS_LOST = "Vos heures n'ont pas été gardées"
TEXT_LOST = "Votre compte rendu n'a pas été gardé"
REPORT_LOST = "Votre rapport n'a pas été gardé"


def _not_kept(intervention, lost) -> str:
    intervention.refresh_from_db(fields=["status"])
    return (
        f"{lost} : l'intervention {intervention.number} est déjà "
        f"« {intervention.field_status_display} », dites au bureau ce qui doit changer."
    )


def _report_lost(data) -> str:
    """``REPORT_LOST`` et ce que disait ce rapport : le collègue le redira au bureau."""
    proof, words = data.get("proof"), []
    if data.get("outcome") == VisitOutcome.A_POURSUIVRE:
        words.append(f"« {VisitOutcome.A_POURSUIVRE.label} »")
    if proof in (VisitProof.ABSENT, VisitProof.REFUS):
        words.append(f"« {VisitProof(proof).label} »")
    elif proof == VisitProof.SIGNATURE and data.get("strokes"):
        words.append("la signature")
    if data.get("remark", "").strip():
        words.append("la remarque")
    return f"{REPORT_LOST} ({', '.join(words)})" if words else REPORT_LOST


# Saisies dont la fiche ouverte ne montre que l'état, dans leur tuile (T-E3) : le détail est
# derrière. Les photos y sont en vignettes ; la page du rapport et la fiche fermée montrent tout.
DETAIL_IN_TILE = {
    "hours": "Saisir des heures",
    "material": "Matériel",
    "report": "Compte rendu",
}


def _already(intervention, tile="") -> str:
    """Message d'un formulaire renvoyé (D-040, D-566) : où vérifier ce qui est enregistré, et quoi
    faire de ce qui avait changé. L'état est relu : le premier envoi a pu fermer l'intervention."""
    intervention.refresh_from_db(fields=["status"])
    if not intervention.is_field_open:
        return already("vérifiez ici et dites au bureau ce qui manque")
    if tile:
        return already(f"ouvrez « {tile} », vérifiez et ajoutez ce qui manque")
    return ALREADY


def _done(request, intervention, outcome, message, *, saved_anyway=False, to="", tags=""):
    """``saved_anyway`` : un envoi sans changement dit tout de même ``message`` (le compte rendu,
    déjà gardé par une phrase type : constat R10-3). ``message`` peut se lire dans ce qui est
    enregistré : une fonction de ``outcome``. ``tags`` : l'étiquette de ce message."""
    if outcome.replayed:
        on_sheet = not _return_to(request)
        tile = DETAIL_IN_TILE.get(request.resolver_match.url_name, "") if on_sheet else ""
        text = _already(intervention, tile)  # relit l'état
        tags = "" if intervention.is_field_open else SAYS_CLOSED
        messages.info(request, text, extra_tags=tags)
    elif outcome.changed or saved_anyway:
        text = message(outcome) if callable(message) else message
        messages.success(request, text, extra_tags=tags)
    else:
        messages.info(request, NO_CHANGE)
    return _back(request, intervention, to=to)


def _added(intervention, text, seen) -> str:
    """« Matériel ajouté. » ; après la fin, l'oubli noté dit que le bureau le voit (D-809)."""
    return f"{text} : le bureau {seen} voit." if intervention.is_field_done else f"{text}."


def _write(request, intervention, form, action, message, *, to="", lost=""):
    """Écriture d'un formulaire valide ; None si elle est refusée (l'erreur va au formulaire).
    ``lost`` : ce qui est perdu quand l'intervention est déjà fermée (``_not_kept``)."""
    try:
        outcome = action()
    except fieldwork.FieldLockedError as error:
        text = _not_kept(intervention, lost) if lost else error.message
        return _closed(request, intervention, text)
    except ValidationError as error:
        form.add_error(None, error)
        return None
    return _done(request, intervention, outcome, message, to=to)


def _token(form):
    return form.cleaned_data["token"]


def route_url(intervention) -> str:
    """Itinéraire dans Google Maps, sur tous les téléphones, iPhone compris (D-480, demande B5).

    L'application Google Maps s'ouvre si elle est installée, son site sinon. L'adresse ne part
    chez ce service que si l'intervenant touche le lien. Sert aussi au chantier (lot L5, rang 12,
    D-487), qui a son immeuble sans lieu.
    """
    building = getattr(intervention, "building", None) or intervention.location.building
    address = str(building)
    return "https://www.google.com/maps/dir/?" + urlencode({"api": "1", "destination": address})


def _photos(intervention):
    """Photos que le terrain voit : celles que le bureau a masquées n'y sont pas (D-020)."""
    return intervention.attachments.filter(
        kind=AttachmentKind.PHOTO, visible_to_field=True, removed_at__isnull=True
    ).select_related("uploaded_by")


# Fiche --------------------------------------------------------------------------------------


def _tile_states(intervention, entries, material) -> dict[str, str]:
    """État des saisies dans leurs tuiles (T-E3) : la fiche ouverte n'a plus de cartes « Heures »,
    « Matériel » et « Compte rendu » qui les répètent ; le détail est sur chaque page de saisie."""
    minutes = sum(entry.minutes for entry in entries)
    lines = len(material)
    return {
        "hours": duration_label(minutes) if minutes else "Aucune",
        "material": f"{lines} ligne{'s' if lines > 1 else ''}" if lines else "Aucun",
        "report": "Écrit" if intervention.report.strip() else "À écrire",
    }


@field
@require_GET
def detail(request, number):
    """Fiche de L2, plus l'itinéraire, l'appel, les saisies et les actions (US4-2, FR-036)."""
    intervention = _intervention(request, number, full=True)
    files = list(
        intervention.attachments.filter(
            visible_to_field=True, removed_at__isnull=True
        ).select_related("uploaded_by")
    )
    # Documents rangés (lot F8) de l'intervention, de son lieu et de son immeuble que le
    # technicien peut ouvrir : dans la même carte, comptés avec les pièces jointes (revue, R4).
    tiles = [
        tile
        for tile in extensions.file_tiles(request, intervention, for_field=True)
        if not tile.is_action
    ]
    entries = list(
        intervention.time_entries.filter(removed_at__isnull=True).select_related(
            "worker", "entered_by"
        )
    )
    material = list(
        intervention.material_lines.filter(removed_at__isnull=True).select_related("added_by")
    )
    passages = list(
        intervention.visits.only(
            "intervention_id", "recorded_at", "outcome", "proof", "signer_name"
        )
    )
    context = {
        "intervention": intervention,
        "files": files,
        "tiles": tiles,
        "file_count": len(files) + len(tiles),
        "entries": entries,
        # Heures du passage en cours, pas encore dans un rapport signé (recettes R10-1, R10-2) :
        # à la visite suivante d'une intervention « À poursuivre », on démarre d'abord.
        "open_hours": any(entry.visit_id is None for entry in entries),
        # Travail prévu sur plusieurs jours, avant le dernier (recette R14-1) : « Reprendre le
        # travail » en grand, « Terminer et faire signer » en second.
        "next_day": planning.next_planned_day(intervention, timezone.localdate()),
        "material": material,
        "tile_states": _tile_states(intervention, entries, material),
        # Issue et preuve de chaque passage (FR-010) ; jamais l'image de la signature.
        "visits": passages,
        # Pourquoi il faut y retourner, en tête (recette R12-1) : même replanifiée.
        "continue_note": _continue_note(intervention, passages),
        # Chronomètre commun (lot F6, D-263) : qui l'a démarré et quand, s'il tourne.
        "timer": fieldwork.timer_among(intervention.assignments.all(), request.user),
        "others": [
            a.worker.display_name
            for a in intervention.assignments.all()
            if a.worker_id != request.user.pk
        ],
        "slot_label": planning.slot_label(intervention),
        "route": route_url(intervention),
        "start_form": StartForm(),
        # Terminée : la carte « Un oubli ? » (recette R60-1, D-809), la même quoi que le bureau en
        # ait fait depuis ; sinon, pourquoi plus rien ne se modifie, une seule fois : le message
        # d'un envoi le dit déjà.
        "forgotten": intervention.is_field_done,
        "after": visits.after(passages[-1] if passages else None),
        "locked_message": (
            ""
            if intervention.is_field_done or _already_said(request)
            else fieldwork.locked_message(intervention)
        ),
        # Spec 004 : l'urgence qui lui est envoyée et ses réponses (FR-019).
        "detail_boxes": extensions.detail_boxes(request, intervention, for_field=True),
        # Lot F9 : liens des apps du dessus dans le menu des saisies (« J'ai pris au dépôt »).
        "field_actions": (
            extensions.field_actions(request, intervention) if intervention.is_field_open else []
        ),
    }
    started = context["timer"] or context["open_hours"] or intervention.status == Status.EN_COURS
    if intervention.is_field_open and not started:
        # Porte fermée (recette R13-5, D-810) : avant de démarrer, dit depuis la fiche.
        report = reverse("field:visit", args=[intervention.number])
        context["closed_door"] = f"{report}?acces=1#resultat"
    return render(request, "interventions/field/detail.html", context)


@field
@require_POST
def start(request, number):
    """« Démarrer » (US4-3) : heure notée, « En cours » au premier démarrage."""
    intervention = _intervention(request, number)
    form = StartForm(request.POST)
    if not form.is_valid():
        messages.error(request, sentences(form.errors["token"]))
        return _back(request, intervention)
    try:
        outcome = fieldwork.start(intervention, actor=request.user, token=_token(form))
    except fieldwork.FieldLockedError as error:
        _say_closed(request, error.message)
        return _back(request, intervention)
    except ValidationError as error:
        messages.error(request, sentences(error.messages))
        return _back(request, intervention)
    if outcome.replayed:
        messages.info(request, ARRIVED)  # rien à saisir : rien n'a pu changer
    else:
        at = moment_label(outcome.started_at)
        if outcome.changed:
            messages.success(request, f"Intervention {intervention.number} démarrée {at}.")
        elif outcome.started_by:
            messages.info(
                request,
                f"L'intervention a déjà été démarrée par {outcome.started_by} {at} : "
                "rien n'est noté, « Terminer » vaut pour toute l'équipe.",
            )
        else:
            messages.info(request, f"Vous l'aviez déjà démarrée {at}.")
    return _back(request, intervention)


# Heures -------------------------------------------------------------------------------------


def _removable_entries(intervention, user) -> list:
    """Par jour et par personne (recette R14-4, D-764) : chaque ligne, retirable par son auteur
    ou par la personne concernée."""
    entries = intervention.time_entries.filter(removed_at__isnull=True).select_related(
        "worker", "entered_by"
    )
    rows = day_hours.from_entries(entries, planning.name_order)
    for row in rows:
        row.pieces = [
            (label, (entry, user.pk in (entry.entered_by_id, entry.worker_id)))
            for label, entry in row.pieces
        ]
    return rows


def _reminder_pages(intervention) -> dict[str, str]:
    hours = reverse("field:hours", args=[intervention.number])
    return {
        "finish": f"{hours}?terminer=1&retour=fin",
        "hours": f"{hours}?retour=fin",
        "report": reverse("field:report", args=[intervention.number]) + "?retour=fin",
    }


def _reminder_links(intervention, user, *, timed=None) -> list[tuple[str, str]]:
    """Chaque rappel de la page de fin, avec le lien de la page qui le règle ; on y revient
    après l'envoi (relecture du Safari d'iPhone, R-101)."""
    pages = _reminder_pages(intervention)
    found = fieldwork.end_reminders(intervention, user, timed=timed)
    return [(text, pages[target]) for text, target in found]


def _report_timer(intervention, user, now, posted=""):
    """Le travail encore en marche, démarré aujourd'hui : ses heures vont sur le rapport, déjà
    remplies (recette R10-5). Un démarrage d'un autre jour garde le rappel et « Terminer », sauf
    pour le rapport ouvert avant minuit et envoyé après (``posted`` : le démarrage qu'il montrait) :
    ses heures partent au jour du démarrage."""
    timer = fieldwork.running_timer(intervention, user)
    if timer is None:
        return None
    if timezone.localtime(timer.started_at).date() == now.date() or posted == timer.reference:
        return timer
    return None


def _report_team(intervention, user) -> list:
    """Pour qui partent les heures du rapport (recette R10-5) : l'équipe active, celle que
    « Terminer » propose cochée (D-263), sauf qui a déjà des heures depuis le dernier rapport."""
    entered = set(
        intervention.time_entries.filter(removed_at__isnull=True, visit__isnull=True).values_list(
            "worker_id", flat=True
        )
    )
    team = TimeEntryForm(intervention=intervention, user=user).fields["workers"].queryset
    return [worker for worker in team if worker.pk not in entered]


def _names(people) -> str:
    """« Noé Exemple », « Noé Exemple et Rose Fictif », « A, B et C »."""
    return _joined([person.display_name for person in people])


def _joined(names) -> str:
    return " et ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _last_team(intervention, user, now) -> list[int] | None:
    """Recette R14-3 (D-763) : les personnes encore affectées cochées à sa dernière saisie d'heures
    du jour sur ce travail, pour la suivante (l'après-midi après le matin, à cause de la pause de
    midi) ; None sans saisie aujourd'hui. Une saisie écrit d'un coup, pour chacun, les mêmes
    heures (les mêmes deux morceaux si la pause en est retirée) : les lignes de sa dernière
    ligne, au même jour et aux mêmes heures, écrites dans les secondes d'avant. Une lecture."""
    rows = list(
        TimeEntry.objects.filter(
            intervention=intervention,
            entered_by=user,
            removed_at__isnull=True,
            created_at__gte=now.replace(hour=0, minute=0, second=0, microsecond=0),
        )
        .annotate(
            assigned=Exists(
                Assignment.objects.filter(intervention=intervention, worker=OuterRef("worker"))
            )
        )
        .order_by("-created_at", "-pk")
        .values_list(
            "day",
            "start_time",
            "end_time",
            "duration_minutes",
            "created_at",
            "worker_id",
            "assigned",
        )[:60]
    )
    if not rows:
        return None
    piece, written = rows[0][:4], rows[0][4]
    team = [
        worker
        for *same, at, worker, assigned in reversed(rows)
        if assigned and tuple(same) == piece and at >= written - timedelta(seconds=10)
    ]
    return list(dict.fromkeys(team))


def _hours_saved(user):
    """Recette R14-3 (D-763) : pour qui, avec la durée de chacun : « Heures enregistrées : 3 h
    pour vous et Démo Technicien. », « … 3 h pour vous seulement. ». Un collègue décoché ne
    l'est plus sans un mot."""

    def message(outcome) -> str:
        workers = list(dict.fromkeys(entry.worker for entry in outcome.added))
        minutes = sum(entry.minutes for entry in outcome.added if entry.worker == workers[0])
        others = [worker.display_name for worker in workers if worker.pk != user.pk]
        if len(others) == len(workers):
            whom = _joined(others)
        else:
            whom = _joined(["vous", *others]) if others else "vous seulement"
        return f"Heures enregistrées : {duration_label(minutes)} pour {whom}."

    return message


def _report_hours(data, timer, team) -> dict | None:
    """Les heures écrites sur le rapport (recette R10-5), pour ``record_visit`` : toute l'équipe
    active, comme « Terminer » (D-263), le jour du démarrage (après minuit aussi)."""
    if not data.get("hours_timer") or timer is None:
        return None
    return {
        "day": timezone.localtime(timer.started_at).date(),
        "workers": team,
        "start_time": data["hours_start"],
        "end_time": data["hours_end"],
        "from_timer": True,
        "timer": data["hours_timer"],
        "remove_break": data["hours_break"],
    }


def _finish_values(timer, now) -> tuple[dict, bool]:
    """« Terminer » (lot F6, R4) : démarré aujourd'hui, le début et la fin ; un jour précédent,
    le jour du démarrage, la durée réellement écoulée (24 h au plus) et la marque « en dehors
    des heures ». Vrai en second : plus de 24 h, aucune heure n'est proposée."""
    started = timezone.localtime(timer.started_at)
    values = {"day": started.date(), "from_timer": True, "timer": timer.reference}
    if started.date() == now.date():
        return values | {
            "start_time": started.time().replace(second=0, microsecond=0),
            "end_time": now.time().replace(second=0, microsecond=0),
        }, False
    # Temps écoulé sur des instants, pas sur l'heure affichée : juste au changement d'heure.
    elapsed = round((timezone.now() - timer.started_at).total_seconds() / 60)
    if elapsed > MAX_DAY_MINUTES:
        return values, True
    return values | {
        "duration": elapsed,
        "outside_hours": True,
    }, False


def _follow_clock(form, name):
    """La fin proposée est l'heure du moment (D-850) : la page la fait avancer (hours.js), ni un
    brouillon ni le navigateur ne remettent celle d'une ouverture précédente (send_check.js)."""
    if form.initial.get(name) is not None:
        form.fields[name].widget.attrs |= {"data-now": "", "autocomplete": "off"}


NOTED_MEANWHILE = (
    "Des heures ont été notées pour ce jour depuis que cette page est ouverte : rien n'est "
    "enregistré, pour ne pas les compter deux fois. Arrêtez le chronomètre sans enregistrer, ou "
    "cochez de nouveau la personne si ces heures viennent en plus."
)


@dataclass(frozen=True)
class Noted:
    """« Terminer » : ceux qui ont déjà des heures ce jour-là ne sont pas cochés, et la page le
    dit (constat T2c-1, D-846). ``everyone`` : personne d'autre, aucune heure n'est proposée."""

    whom: str
    day: date
    everyone: bool
    people: tuple = ()

    @property
    def told(self) -> str:
        return ",".join(str(worker.pk) for worker in self.people)


def _noted(intervention, timer, team, user, now) -> tuple[list, Noted | None]:
    """L'équipe à cocher, et ceux qui restent sans coche (None : personne)."""
    noted = fieldwork.already_noted(intervention, timer, team, today=now.date())
    if not noted:
        return team, None
    rest = [worker for worker in team if worker not in noted]
    others = [worker.display_name for worker in noted if worker.pk != user.pk]
    whom = _joined(["vous", *others] if user in noted else others)
    return rest, Noted(whom, timezone.localtime(timer.started_at).date(), not rest, tuple(noted))


def _noted_meanwhile(form, noted: Noted | None) -> bool:
    """Heures ajoutées pendant que « Terminer » restait ouverte (T2c-1, D-854) : jamais comptées
    deux fois sans le dire. La page revient une fois, sans leur coche ; recochées, elles partent."""
    if noted is None:
        return False
    known = set(form.cleaned_data["told"].split(","))
    chosen = {worker.pk for worker in form.cleaned_data["workers"]}
    late = [
        worker for worker in noted.people if worker.pk in chosen and str(worker.pk) not in known
    ]
    if not late:
        return False
    data = form.data.copy()
    data.setlist("workers", [str(pk) for pk in chosen - {worker.pk for worker in late}])
    data["told"] = noted.told
    form.data = data
    form.add_error(None, NOTED_MEANWHILE)
    return True


def _continue_note(intervention, passages) -> str:
    """« À poursuivre depuis le 23.12 : pièce manquante, Thermostat 200 litres à commander. »
    (recette R12-1, D-759) : tant que le dernier passage est « À poursuivre » et que le travail
    n'est pas fini, même quand le bureau a donné une nouvelle date ; vide sinon."""
    kind = intervention.continue_reason_kind
    if not kind or intervention.status not in IN_PLANNING:
        return ""
    ordered = sorted(passages, key=lambda visit: (visit.recorded_at, visit.pk))
    waiting = intervention.status == Status.A_POURSUIVRE
    if not waiting and (not ordered or ordered[-1].outcome != VisitOutcome.A_POURSUIVRE):
        return ""
    reasons = [visit for visit in ordered if visit.outcome == VisitOutcome.A_POURSUIVRE]
    label = (
        ""
        if kind == ContinueReason.AUTRE
        else continue_reason_text(kind, intervention.continue_access, "")
    )
    parts = (label[:1].lower() + label[1:], intervention.continue_reason.strip())
    words = ", ".join(part for part in parts if part)
    if words and words[-1] not in ".!?":
        words += "."
    if not reasons:  # motif d'avant les passages : sans la date
        return f"À poursuivre : {words}"
    since = timezone.localtime(reasons[-1].recorded_at)
    return f"À poursuivre depuis le {since:%d.%m} : {words}"


@field
@require_http_methods(["GET", "POST"])
def hours(request, number):
    """Heures pour soi ou un collègue affecté ; « Terminer » reprend le chronomètre commun et
    propose toute l'équipe active, cochée (FR-037, lot F6, D-263)."""
    intervention = _intervention(request, number)
    if request.method == "GET" and not intervention.is_field_open:
        return _closed(request, intervention)
    now = timezone.localtime()
    initial = {"day": now.date(), "workers": [request.user.pk]}
    timer = fieldwork.running_timer(intervention, request.user)
    finishing = bool(request.GET.get("terminer")) and timer is not None
    too_long, noted = False, None
    if finishing:
        values, too_long = _finish_values(timer, now)
        initial |= values
    form = TimeEntryForm(
        request.POST or None, intervention=intervention, user=request.user, initial=initial
    )
    if finishing and not form.is_bound:
        _follow_clock(form, "end_time")
    if finishing:
        # Toute l'équipe active, cochée : les mêmes heures pour chacun, décochables (D-036) ; sauf
        # qui a déjà ses heures, jamais comptées deux fois sans le dire (constat T2c-1).
        team = list(form.fields["workers"].queryset)
        rest, noted = _noted(intervention, timer, team, request.user, now)
        form.initial["workers"] = [worker.pk for worker in rest]
        form.initial["told"] = noted.told if noted else ""
        if noted and noted.everyone:
            for name in ("start_time", "end_time", "duration", "outside_hours"):
                form.initial.pop(name, None)
    elif not form.is_bound and (team := _last_team(intervention, request.user, now)) is not None:
        # Recette R14-3 : les cochés de sa dernière saisie du jour, encore affectés.
        form.initial["workers"] = team or [request.user.pk]
    if request.method == "POST":
        if form.is_valid() and not (finishing and _noted_meanwhile(form, noted)):
            # « Terminer » mène au rapport, la suite du travail (recette R10-1) : l'ouvrier ne
            # croit plus avoir fini quand il reste la signature et l'envoi. Avant le dernier
            # jour prévu, il revient à la fiche : le travail continue (recette R14-1).
            next_day = planning.next_planned_day(intervention, now.date()) if finishing else None
            if next_day is not None:
                message, to = CONTINUES.format(day=planning.short_date(next_day)), "field:detail"
            elif finishing:
                message, to = FINISHED_HOURS, "field:visit"
            else:
                message, to = _hours_saved(request.user), ""
            response = _write(
                request,
                intervention,
                form,
                partial(
                    fieldwork.record_hours,
                    intervention,
                    actor=request.user,
                    token=_token(form),
                    **form.hours(),
                ),
                message,
                to=to,
                lost=HOURS_LOST,
            )
            if response:
                return response
        elif not intervention.is_field_open:
            return _closed(request, intervention, _not_kept(intervention, HOURS_LOST))
    context = {
        "intervention": intervention,
        "form": form,
        "entries": _removable_entries(intervention, request.user),
        "timer": timer if finishing else None,
        "too_long": too_long,
        "already": noted,
    }
    return _form_page(request, "interventions/field/hours.html", context)


@field
@require_POST
def stop(request, number):
    """« Arrêter sans enregistrer » (lot F6, R4) : le chronomètre s'arrête sans heures ; un
    démarrage qui ne tourne plus ne change rien."""
    intervention = _intervention(request, number)
    if fieldwork.stop_timer(intervention, actor=request.user, timer=request.POST.get("timer", "")):
        messages.success(request, "Chronomètre arrêté : aucune heure n'est enregistrée.")
    else:
        messages.info(request, fieldwork.TIMER_NOT_RUNNING)
    return _back(request, intervention)


def _removal(request, intervention, remove, message):
    """``message`` : un texte, ou une fonction lue une fois la ligne retirée."""
    try:
        removed = remove()
    except fieldwork.FieldLockedError as error:
        _say_closed(request, error.message)
        return _back(request, intervention, closed=True)
    except fieldwork.CoveredLineError as error:
        messages.error(request, error.message)
    except ValidationError as error:
        # Semaine validée (lot F6, FR-014) : le refus et son message, jamais une erreur 500.
        messages.error(request, sentences(error.messages))
    else:
        if removed:
            messages.success(request, message() if callable(message) else message)
        else:
            messages.info(request, NO_CHANGE)
    return _back(request, intervention)


@field
@require_POST
def hours_remove(request, number, pk):
    intervention = _intervention(request, number)
    return _removal(
        request,
        intervention,
        partial(fieldwork.remove_time_entry, intervention, pk, actor=request.user),
        "Heures retirées.",
    )


# Matériel -----------------------------------------------------------------------------------


@field
@require_http_methods(["GET", "POST"])
def material(request, number):
    """Matériel utilisé, avec des suggestions qui ne révèlent rien d'ailleurs (D-037) ; aussi
    ce qu'on a oublié, une fois l'intervention « Terminée » (recette R60-1, D-809)."""
    intervention = _intervention(request, number)
    refused = fieldwork.refusal(intervention, forgotten=True)
    if request.method == "GET" and refused:
        return _closed(request, intervention, refused)
    form = MaterialForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            data = form.cleaned_data
            response = _write(
                request,
                intervention,
                form,
                partial(
                    fieldwork.add_material,
                    intervention,
                    actor=request.user,
                    token=_token(form),
                    quantity=data["quantity"],
                    unit=data["unit"],
                    label=data["label"],
                ),
                _added(intervention, "Matériel ajouté", "le"),
            )
            if response:
                return response
        elif refused:
            return _closed(request, intervention, refused)
    lines = list(intervention.material_lines.filter(removed_at__isnull=True))
    mine = {
        line.pk
        for line in lines
        if line.added_by_id == request.user.pk
        and fieldwork.removable(intervention, line.visit_id, line.created_at)
    }
    # Une ligne venue du dépôt : la question le dit, ou la ligne ne se retire plus (D-689).
    origins = extensions.line_origins(mine)
    context = {
        "intervention": intervention,
        "form": form,
        "lines": [(line, line.pk in mine, origins.get(line.pk)) for line in lines],
        "suggestions": fieldwork.material_suggestions(request.user),
        "units": UNITS,
    }
    return _form_page(request, "interventions/field/material.html", context)


@field
@require_POST
def material_remove(request, number, pk):
    intervention = _intervention(request, number)

    def message() -> str:
        origin = extensions.line_origins([pk]).get(pk)
        return (origin and origin.done) or "Matériel retiré."

    return _removal(
        request,
        intervention,
        partial(fieldwork.remove_material, intervention, pk, actor=request.user),
        message,
    )


# Photos -------------------------------------------------------------------------------------


@field
@transaction.non_atomic_requests
@require_http_methods(["GET", "POST"])
def photos(request, number):
    """Photos de l'appareil photo ou de la galerie, réduites avant l'enregistrement (D-038).

    Le formulaire ne lit que les en-têtes ; les photos ne sont décodées qu'après le jeton
    d'envoi et le contrôle « intervention ouverte » (revue de sécurité de L6, M1, D-065).
    Hors de la transaction de la requête : le verrou de ces contrôles est rendu avant le
    décodage, qui peut durer quelques secondes ; un collègue n'attend pas pour écrire sur la
    même intervention. ``fieldwork.add_photos`` refait les contrôles et enregistre tout ou rien.
    Aussi une photo oubliée, une fois l'intervention « Terminée » (recette R60-1, D-809).
    """
    intervention = _intervention(request, number)
    refused = fieldwork.refusal(intervention, forgotten=True)
    if request.method == "GET" and refused:
        return _closed(request, intervention, refused)
    form = PhotoForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if form.is_valid():
            count = len(form.cleaned_data["uploads"])
            response = _write(
                request,
                intervention,
                form,
                partial(
                    fieldwork.add_photos_from,
                    intervention,
                    form.reduce,
                    actor=request.user,
                    token=_token(form),
                    label=form.cleaned_data.get("label") or "",
                ),
                _added(intervention, f"{count} photos ajoutées", "les")
                if count > 1
                else _added(intervention, "Photo ajoutée", "la"),
            )
            if response:
                return response
        elif refused:
            return _closed(request, intervention, refused)
    context = {
        "intervention": intervention,
        "form": form,
        "photos": [
            (
                photo,
                photo.uploaded_by_id == request.user.pk
                and fieldwork.removable(intervention, photo.visit_id, photo.uploaded_at),
            )
            for photo in _photos(intervention)
        ],
        "label_choices": list(attachments.LABELS.items()),
    }
    return _form_page(request, "interventions/field/photos.html", context)


@field
@require_POST
def photo_label(request, number, pk):
    """Étiquette d'une photo (F1, FR-023) : intervention ouverte, photo visible par le terrain."""
    intervention = _intervention(request, number)
    try:
        changed = fieldwork.set_photo_label(
            intervention, pk, request.POST.get("label", ""), actor=request.user
        )
    except fieldwork.FieldLockedError as error:
        _say_closed(request, error.message)
        return _back(request, intervention, closed=True)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        if changed:
            messages.success(request, "Étiquette enregistrée.")
        else:
            messages.info(request, NO_CHANGE)
    url = reverse("field:photos", args=[intervention.number])
    return HttpResponseClientRedirect(url) if request.htmx else redirect(url)


@field
@require_POST
def photo_remove(request, number, pk):
    intervention = _intervention(request, number)
    return _removal(
        request,
        intervention,
        partial(fieldwork.remove_photo, intervention, pk, actor=request.user),
        "Photo retirée.",
    )


# Compte rendu -------------------------------------------------------------------------------


@field
@require_http_methods(["GET", "POST"])
def report(request, number):
    """Compte rendu commun : une modification simultanée est montrée, jamais écrasée (D-039).

    Une phrase type (F1, FR-020) : son bouton envoie le formulaire avec ``phrase`` ; la phrase
    s'ajoute au texte envoyé, sur une nouvelle ligne, puis la même règle enregistre, et l'écran
    reste ouvert pour la suite. Phrase retirée ou texte trop long : rien n'est enregistré."""
    intervention = _intervention(request, number)
    if request.method == "GET" and not intervention.is_field_open:
        return _closed(request, intervention)
    initial = {"text": intervention.report, "base": fieldwork.fingerprint(intervention.report)}
    form = ReportForm(request.POST or None, initial=initial)
    conflict = None
    phrase = request.POST.get("phrase") if request.method == "POST" else None
    if request.method == "POST":
        if form.is_valid():
            try:
                text = form.cleaned_data["text"]
                if phrase is not None:
                    text = phrases.appended(text, phrase)
                outcome = fieldwork.save_report(
                    intervention,
                    actor=request.user,
                    token=_token(form),
                    text=text,
                    base=form.cleaned_data["base"],
                )
            except fieldwork.FieldLockedError:
                return _closed(request, intervention, _not_kept(intervention, TEXT_LOST))
            except fieldwork.ReportConflictError as error:
                conflict = error
                # Le texte saisi reste (avec la phrase) ; l'empreinte devient celle de l'autre.
                data = request.POST.copy()
                data["text"] = text
                data["base"] = fieldwork.fingerprint(error.current)
                form = ReportForm(data)
                form.is_valid()
            except ValidationError as error:
                form.add_error(None, error)
            else:
                if phrase is not None:
                    return _phrase_added(request, intervention, outcome)
                return _done(
                    request, intervention, outcome, "Compte rendu enregistré.", saved_anyway=True
                )
        elif not intervention.is_field_open:
            return _closed(request, intervention, _not_kept(intervention, TEXT_LOST))
    context = {
        "intervention": intervention,
        "form": form,
        "conflict": conflict,
        "phrases": phrases.active(),
    }
    return _form_page(request, "interventions/field/report.html", context)


def _phrase_added(request, intervention, outcome):
    """Phrase ajoutée et enregistrée : l'écran du compte rendu reste ouvert (FR-020), et garde la
    page où revenir : ouvert depuis le rapport, « Enregistrer », « ‹ » et « Annuler » y ramènent
    (recette R10-2, D-816)."""
    if outcome.replayed:
        messages.info(request, _already(intervention))
    else:
        messages.success(request, "Phrase ajoutée au compte rendu.")
    url = reverse("field:report", args=[intervention.number])
    to = _return_to(request)
    return redirect(f"{url}?retour={to}" if to else url)


# Fin de l'intervention : le passage signé (F1, US1, D-191 à D-194) -------------------------


@field
@require_http_methods(["GET", "POST"])
def end(request, number):
    """Adresse de la V1 : vers « Rapport d'intervention », sans rien enregistrer (R11).

    Une page de la V1 restée ouverte ne termine plus sans preuve : son envoi revient sur le
    nouvel écran, qui demande l'issue et la preuve. Seul un intervenant affecté y arrive (404).
    """
    intervention = _intervention(request, number)
    url = reverse("field:visit", args=[intervention.number])
    if request.htmx:
        return HttpResponseClientRedirect(url)
    return redirect(url)


@field
@transaction.non_atomic_requests
@require_http_methods(["GET", "POST"])
def visit(request, number):
    """« Rapport d'intervention » : récapitulatif, issue, preuve, puis le passage (FR-004).

    Hors de la transaction de la requête, comme les photos (D-065) : la photo facultative de
    « À poursuivre » se décode verrou rendu ; ``fieldwork.record_visit`` fait chaque écriture
    en une transaction et revérifie tout, le récapitulatif compris (D-193).
    """
    intervention = _intervention(request, number)
    if request.method == "GET" and not intervention.is_field_open:
        return _closed(request, intervention)
    now = timezone.localtime()
    posted = request.POST.get("hours_timer", "") if request.method == "POST" else ""
    timer = _report_timer(intervention, request.user, now, posted)
    team = _report_team(intervention, request.user) if timer else []
    if not team:
        timer = None  # chacun a déjà ses heures : le démarrage s'efface à l'envoi, comme avant
    next_day = planning.next_planned_day(intervention, now.date())
    form = VisitForm(next_day=next_day, initial=CLOSED_DOOR if "acces" in request.GET else None)
    if request.method == "POST":
        form = VisitForm(request.POST, request.FILES or None, next_day=next_day)
        moved = posted and (timer is None or posted != timer.reference)
        if moved and not _is_settled(intervention, form):
            # Heures d'un démarrage qui n'est plus celui en marche (arrêté, ou repris, par un
            # collègue) : rien n'est enregistré, la page revient avec l'état du moment, sans
            # « Choisissez au moins un intervenant. » (relecture de R10-5).
            form = _summary_changed(
                request, request.POST.get("shown", ""), timer=timer, now=now, next_day=next_day
            )
        elif form.is_valid():
            data = form.cleaned_data
            try:
                outcome = fieldwork.record_visit(
                    intervention,
                    form.reduce,
                    actor=request.user,
                    token=_token(form),
                    hours=_report_hours(data, timer, team),
                    **{field: data[field] for field in VISIT_FIELDS},
                )
            except fieldwork.FieldLockedError:
                lost = _not_kept(intervention, _report_lost(request.POST))
                return _closed(request, intervention, lost)
            except fieldwork.SummaryChangedError:
                pass  # la page revient avec le nouveau récapitulatif (ci-dessous)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                then = AFTER_REPORT.get(data["outcome"], "")
                tags = SAYS_CLOSED if then else ""
                if data["outcome"] == VisitOutcome.CONTINUE and next_day is not None:
                    then = f"Ce travail continue {planning.short_date(next_day)}."
                message = f"Rapport envoyé au bureau. {then}".strip()
                return _done(request, intervention, outcome, message, tags=tags)
        elif not intervention.is_field_open:
            lost = _not_kept(intervention, _report_lost(request.POST))
            return _closed(request, intervention, lost)
    if form.is_bound:  # compte rendu et objet d'après l'envoi refusé
        intervention.refresh_from_db(fields=["report", "subject", "description"])
    summary, covered = visits.build_summary(intervention)
    shown = summary.fingerprint()
    if not form.is_bound:
        form.initial["shown"] = shown
        if timer is not None:
            # Les heures du travail en marche, à la place du rappel jaune (recette R10-5).
            values, _too_long = _finish_values(timer, now)
            form.initial |= {
                "hours_timer": timer.reference,
                "hours_start": values.get("start_time"),
                "hours_end": values.get("end_time"),
            }
            _follow_clock(form, "hours_end")
    elif form.data.get("shown") != shown:
        form = _summary_changed(request, shown, timer=timer, now=now, next_day=next_day)
    tiles = {photo.pk: photo for photo in _photos(intervention).filter(pk__in=covered.photos)}
    # Comme la page des photos : on ne retire que les siennes (corbeille sur la vignette, C2).
    shown_photos = [tiles[pk] for pk in covered.photos if pk in tiles]
    has_visits = intervention.visits.exists()
    context = {
        "intervention": intervention,
        "retour": "",
        "form": form,
        "summary": summary,
        "photos": [(photo, photo.uploaded_by_id == request.user.pk) for photo in shown_photos],
        "has_visits": has_visits,
        "already": visits.already_reported(intervention) if has_visits else {},
        "report_timer": timer,
        "next_day": next_day,
        # Le nom de chacun, sauf quand les heures sont seulement les siennes.
        "report_team": "" if [w.pk for w in team] == [request.user.pk] else _names(team),
        "finish_link": _reminder_pages(intervention)["finish"],
        "warnings": _reminder_links(
            intervention, request.user, timed=timer.worker if timer else None
        ),
    }
    return _form_page(request, "interventions/field/visit.html", context)


# Ce que devient l'intervention, dans le même message que l'envoi : une seule bonne nouvelle, sans
# l'avertissement « vous ne pouvez plus la modifier » dessous (recette R10-14).
AFTER_REPORT = {
    VisitOutcome.TERMINEE: "L'intervention est terminée.",
    VisitOutcome.A_POURSUIVRE: "L'intervention attend une nouvelle date.",
}

VISIT_FIELDS = (
    "shown",
    "outcome",
    "proof",
    "kind",
    "access",
    "reason",
    "signer_name",
    "remark",
    "strokes",
)


def _is_settled(intervention, form) -> bool:
    """L'intervention est finie, ou ce rapport est déjà arrivé (réponse perdue en route) : son
    démarrage s'est arrêté pour cela. L'envoi suit alors sa route : « Déjà enregistré », ou la page
    fermée avec ce qui n'est pas gardé, jamais « rien n'est enregistré »."""
    if not intervention.is_field_open:
        return True
    return form.is_valid() and fieldwork.is_received(_token(form))


def _summary_changed(request, shown, *, timer=None, now=None, next_day=None):
    """Récapitulatif changé depuis l'affichage (D-193) : les saisies restent, la signature
    tracée est effacée et le formulaire porte l'empreinte du nouveau récapitulatif. Les heures
    du travail en marche suivent le démarrage du moment (``timer``, recette R10-5) : un autre
    démarrage propose ses propres heures ; plus rien en marche, le rappel revient."""
    data = request.POST.copy()
    data["shown"], data["strokes"] = shown, ""
    reference = timer.reference if timer is not None else ""
    if data.get("hours_timer", "") != reference:
        data["hours_timer"] = reference
        values = _finish_values(timer, now)[0] if timer is not None else {}
        for name, field in (("hours_start", "start_time"), ("hours_end", "end_time")):
            data[name] = f"{values[field]:%H:%M}" if values.get(field) else ""
    form = VisitForm(data, request.FILES or None, next_day=next_day)
    form.add_error(None, fieldwork.SummaryChangedError())
    return form
