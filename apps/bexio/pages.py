"""Éléments de bexio rendus dans les pages des apps du dessous (appelés par ``notes.py``).

Chaque fonction lit ce qu'il faut une seule fois par requête (mémoire sur la requête) et rend
du HTML échappé par son gabarit. Elles ne sont appelées qu'avec l'activation, pour le bureau.
"""

from django.template.loader import render_to_string
from django.utils.safestring import SafeString

from . import connection as bexio_connection
from . import contacts

NOTHING = SafeString("")


def intervention_note(request, intervention):
    return NOTHING


def invoice_header(request):
    return NOTHING


def worksite_note(request, number):
    return NOTHING


def deposit_note(request, deposit_pk):
    return NOTHING


def quotes_block(request):
    return NOTHING


def requester_block(request, requester):
    """Encadré « Contact bexio » de la fiche d'un demandeur (US3, FR-010 à FR-014)."""
    connection = bexio_connection.current(request)
    link, other_company = contacts.current_link(requester, connection)
    context = {
        "requester": requester,
        "link": link,
        "other_company": other_company,
        "usable": bexio_connection.usable(connection),
    }
    return render_to_string("bexio/_requester_block.html", context, request=request)
