"""Recherche des employés (lot F8 ; R5, R7, FR-020) : une seule règle pour la liste
« Employés » et pour son groupe de la recherche globale, avec les mêmes droits.

Chaque mot tapé est un morceau du prénom, du nom ou de la fonction, et de l'identifiant pour la
Direction, accents et majuscules ignorés. Le Bureau voit les comptes actifs (revue R2 du lot F4)
et les employés archivés (D-868), jamais un compte seulement désactivé ; la Direction, tous.
"""

from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.db.models import Count, Exists, OuterRef, Q, Window
from django.urls import reverse

from apps.core.search import SHOWN, Group, Hit, containing

from .models import Employee


def employees_for(user):
    """Comptes de la liste, dans son ordre : actifs d'abord, puis par nom ; jamais un
    sous-traitant (lot F11, R6)."""
    users = (
        get_user_model()
        .objects.staff()
        .select_related("employee")
        .order_by("-is_active", "last_name", "first_name", "username")
    )
    if not user.allows("direction"):
        users = users.shown_to_office()
    return users


def searched(users, text: str, *, direction: bool):
    """Chaque mot est un morceau d'un des champs (la fonction est lue par une sous-requête :
    un compte sans fiche reste trouvé par son nom)."""
    for word in text.split():
        job = Employee.objects.filter(user=OuterRef("pk")).filter(containing("job_title", word))
        found = containing("first_name", word) | containing("last_name", word) | Q(Exists(job))
        if direction:
            found |= containing("username", word)
        users = users.filter(found)
    return users


class EmployeeSearch:
    title = "Employés"

    def search(self, user, text: str) -> Group | None:
        if not user.allows("office"):
            return None
        found = searched(employees_for(user), text, direction=user.allows("direction"))
        rows = list(found.annotate(found_total=Window(Count("pk")))[:SHOWN])
        if not rows:
            return None
        hits = []
        for person in rows:
            employee = getattr(person, "employee", None)
            detail = (employee.job_title if employee else "") or person.get_role_display()
            if person.is_archived:
                detail += f" · inactif, {person.departure}"
            elif not person.is_active:
                detail += " · compte désactivé"
            url = reverse("staff:detail", args=[person.pk])
            hits.append(Hit(person.display_name, detail, url, "i-user"))
        more = f"{reverse('staff:list')}?{urlencode({'q': text})}"
        return Group(self.title, rows[0].found_total, hits, more)
