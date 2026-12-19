"""Bloc « Sous-traitants » de la fiche d'une entreprise du Répertoire (lot F11, FR-006).

Inscrit au démarrage dans ``apps.directory.history`` : le Répertoire ne connaît pas cette
app. Chaque sous-traitant mène à sa fiche, avec sa fin d'accès en mots ; « Ajouter un
sous-traitant » préchoisit l'entreprise.
"""

from django.template.loader import render_to_string
from django.utils import timezone

from . import labels, services


def company_subcontractors(request, *, company):
    today = timezone.localdate()
    people = (
        services.subcontractors()
        .filter(company=company)
        .order_by("last_name", "first_name", "username")
    )
    rows = [(person, *labels.access(person, today)) for person in people]
    return render_to_string(
        "subcontractors/_company_block.html", {"company": company, "rows": rows}, request
    )
