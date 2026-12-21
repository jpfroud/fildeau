"""Bloc « Sous-traitants » de la fiche d'une entreprise du Répertoire (lot F11, FR-006).

Inscrit au démarrage dans ``apps.directory.history`` : le Répertoire ne connaît pas cette
app. Chaque sous-traitant mène à sa fiche, en rangée comme la liste (s1-16) : fin d'accès en
mots, double authentification, nombre de chantiers ; « Ajouter un sous-traitant » préchoisit
l'entreprise.
"""

from django.template.loader import render_to_string
from django.utils import timezone

from . import labels, services


def company_subcontractors(request, *, company):
    today = timezone.localdate()
    people = (
        services.subcontractors()
        .filter(company=company)
        .select_related("company", "two_factor")
        .order_by("last_name", "first_name", "username")
    )
    counts = services.worksite_counts(people)
    rows = [labels.row(person, counts, today) for person in people]
    return render_to_string(
        "subcontractors/_company_block.html", {"company": company, "rows": rows}, request
    )
