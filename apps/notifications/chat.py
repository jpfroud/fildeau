"""Auditeurs des groupes de discussion (spec 012, research.md R9) : inscrits au démarrage dans
``apps/chat/notify.py``, appelés dans la transaction de l'envoi, de l'ajout ou de la lecture.

``notifications`` ne lit ``chat`` que par deux portes : ``notify`` (ici) et ``access``
(``member_group_names``, dans ``services``) ; ``tests/test_boundaries.py`` le vérifie.
"""

from apps.chat import notify

from . import services


def on_message_posted(message, recipients, actor) -> None:
    services.notify_chat_message(message, recipients, actor)


def on_member_added(group, user, actor) -> None:
    services.notify_chat_added(group, user, actor)


def on_group_read(group, user) -> None:
    services.mark_chat_read(group, user)


def register() -> None:
    notify.register("message_posted", on_message_posted)
    notify.register("member_added", on_member_added)
    notify.register("group_read", on_group_read)
