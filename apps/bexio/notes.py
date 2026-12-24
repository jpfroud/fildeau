"""Inscriptions de bexio dans les registres des apps du dessous (research.md R1, revue RV7).

Garde commune : sans activation, chaque fonction rend « rien » sans aucune requête ; la connexion
est lue une seule fois par requête. Sans connexion ou « à renouveler », seuls les liens et les
numéros déjà notés restent visibles, sans action (US1, scénario 4 ; analyse I1).
"""

from django.conf import settings
from django.utils.safestring import SafeString

from apps.directory import history
from apps.interventions import extensions
from apps.worksites import boxes

from . import connection as bexio_connection

NOTHING = SafeString("")


def guard(request):
    """``(actif, connexion)`` : actif seulement avec l'activation et une personne du bureau."""
    if not settings.BEXIO_ENABLED or request is None:
        return False, None
    user = getattr(request, "user", None)
    if not getattr(user, "is_office", False):
        return False, None
    return True, bexio_connection.current(request)


def invoice_notes(request, *, intervention, part):
    active, _connection = guard(request)
    if not active:
        return NOTHING
    from . import pages

    return pages.intervention_note(request, intervention, part)


def invoice_header(request):
    active, _connection = guard(request)
    if not active:
        return NOTHING
    from . import pages

    return pages.invoice_header(request)


def worksite_invoice_notes(request, *, number):
    active, _connection = guard(request)
    if not active:
        return NOTHING
    from . import pages

    return pages.worksite_note(request, number)


def deposit_notes(request, *, deposit_pk):
    active, _connection = guard(request)
    if not active:
        return NOTHING
    from . import pages

    return pages.deposit_note(request, deposit_pk)


def creation_block(request):
    active, _connection = guard(request)
    if not active:
        return NOTHING
    from . import pages

    return pages.quotes_block(request)


def requester_block(request, *, requester):
    active, _connection = guard(request)
    if not active:
        return NOTHING
    from . import pages

    return pages.requester_block(request, requester)


extensions.register_invoice_notes(invoice_notes)
extensions.register_invoice_header(invoice_header)
boxes.register_invoice_notes(worksite_invoice_notes)
boxes.register_deposit_notes(deposit_notes)
boxes.register_creation_block(creation_block)
history.register_requester(requester_block, first=True)
