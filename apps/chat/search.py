"""Groupe « Groupes de discussion » de la recherche globale (lot F8 ; FR-018, FR-020, D-283).

Le nom seulement, par début de mot et sans accents : jamais un message ni un fichier. Les
groupes dont la personne est membre ; tous pour la Direction, comme « Tous les groupes ».
Un groupe dont la Direction n'est pas membre mène à ses membres, la page qu'elle peut ouvrir
(FR-002a) ; aucun « Voir tout » : la liste des groupes n'a pas de recherche.
"""

from django.db.models import Count, Exists, F, OuterRef, Window
from django.urls import reverse
from django.utils import timezone

from apps.core.search import SHOWN, Group, Hit, matching, words

from .models import Group as ChatGroup
from .models import Membership


class ChatGroupSearch:
    title = "Groupes de discussion"

    def search(self, user, text: str) -> Group | None:
        if not user.allows("office"):
            return None
        member = Membership.objects.filter(group=OuterRef("pk"), user=user)
        found = ChatGroup.objects.annotate(joined=Exists(member)).filter(
            matching("name", words(text))
        )
        if not user.allows("direction"):
            found = found.filter(joined=True)
        # Ordre de « Tous les groupes » : les actifs d'abord, le dernier message en tête.
        found = found.order_by(
            F("archived_at").desc(nulls_first=True),
            F("last_message_at").desc(nulls_last=True),
            "-created_at",
            "-pk",
        )
        rows = list(found.annotate(found_total=Window(Count("pk")))[:SHOWN])
        if not rows:
            return None
        return Group(self.title, rows[0].found_total, [self._hit(group) for group in rows])

    @staticmethod
    def _hit(group) -> Hit:
        last = timezone.localtime(group.last_message_at or group.created_at)
        detail = [f"Dernier message le {last:%d.%m.%Y}"]
        if not group.is_active:
            detail.append("archivé")
        if group.joined:
            url = reverse("chat:conversation", args=[group.pk])
        else:
            url = reverse("chat:members", args=[group.pk])
            detail.append("vous n'en êtes pas membre")
        return Hit(group.name, " · ".join(detail), url, "i-chat")
