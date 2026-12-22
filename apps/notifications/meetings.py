"""Notifications des rendez-vous simples (spécification 025, FR-016, R7).

Auditeur inscrit dans ``interventions.extensions`` : appelé dans la transaction de chaque
enregistrement d'un rendez-vous, avec ses jours, son moment et ses personnes avant et après.

- Ajoutée → « Rendez-vous : <jour et moment> » ; retirée de la liste, ou rendez-vous retiré →
  « Rendez-vous retiré : <jour et moment d'avant> » ; restée, jour, heure ou lieu changés →
  « Rendez-vous déplacé : <nouveau jour et moment> » et « nouveau lieu » s'il change (lieu :
  D-600 ; constat R26-5).
- Le texte gardé dit le jour et le moment, jamais le titre, le lieu ni un prix. Le titre et le
  lieu connus à l'envoi sont gardés à part pour la cloche (D-625) : qui est ôté garde ceux
  d'avant, sans lien (TM-100) ; jamais vers l'appareil.
- Un rendez-vous passé ne notifie plus ; une offre n'a personne : elle ne notifie personne ;
  l'auteur du geste non plus (règle de ``services.notify``).
"""

from django.utils import timezone

from . import services
from .models import Kind


def _facts(span) -> str:
    return f" : {span.label()}"


def _moved(before, after) -> str:
    """Ce qui change : le nouveau jour et moment, « nouveau lieu », ou les deux (constat R26-5,
    D-625)."""
    parts = [after.span.label()] if after.span != before.span else []
    if after.place != before.place:
        parts.append("nouveau lieu")
    return " : " + ", ".join(parts)


def _upcoming(span, today) -> bool:
    return bool(span) and span.end_date >= today


def changes(before, after, today) -> dict[int, tuple[str, str]]:
    """Type et précisions de la notification de chaque personne concernée."""
    found: dict[int, tuple[str, str]] = {}
    if _upcoming(before.span, today):
        for pk in before.people - after.people:
            found[pk] = (Kind.MEETING_REMOVED, _facts(before.span))
    if _upcoming(after.span, today):
        for pk in after.people - before.people:
            found[pk] = (Kind.MEETING_ADDED, _facts(after.span))
        if after.span != before.span or after.place != before.place:
            for pk in after.people & before.people:
                found[pk] = (Kind.MEETING_MOVED, _moved(before, after))
    return found


def on_meeting_changed(meeting, before, after, actor) -> None:
    groups: dict[tuple[str, str], list[int]] = {}
    for pk, kind in changes(before, after, timezone.localdate()).items():
        groups.setdefault(kind, []).append(pk)
    for (kind, facts), people in sorted(groups.items()):
        # Ôtée du rendez-vous, la personne garde le titre et le lieu d'avant (D-625, TM-100).
        known = before if kind == Kind.MEETING_REMOVED else after
        services.notify(
            people,
            kind,
            actor=actor,
            meeting=meeting,
            facts=facts,
            known=(known.title, known.place),
        )
