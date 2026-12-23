"""Notes des apps du dessus dans les gabarits des chantiers (lot F13, ``boxes``)."""

from django import template

from apps.worksites import boxes

register = template.Library()


@register.simple_tag(takes_context=True)
def worksite_invoice_notes(context, number):
    return boxes.invoice_notes(context.get("request"), number)


@register.simple_tag(takes_context=True)
def worksite_deposit_notes(context, deposit_pk):
    return boxes.deposit_notes(context.get("request"), deposit_pk)
