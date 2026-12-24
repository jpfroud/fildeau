"""« Envoyer le rapport » (rang 9 du plan des manques, D-469) : objet, texte et message
prérempli du rapport d'une intervention, pour le partage du téléphone ou de l'ordinateur et,
sans partage de fichiers, le message adressé au demandeur (le PDF téléchargé à joindre)."""

from urllib.parse import quote

from django import template

from apps.exports import sending

register = template.Library()


@register.simple_tag
def report_share(intervention) -> dict:
    subject, text = sending.message(intervention)
    email = intervention.requester.email if intervention.requester_id else ""
    # RFC 6068 : espaces en %20, fins de ligne en %0D%0A ; l'adresse garde son « @ ».
    body = quote(text.replace("\n", "\r\n"), safe="")
    return {
        "subject": subject,
        "text": text,
        "mailto": f"mailto:{quote(email, safe='@')}?subject={quote(subject, safe='')}&body={body}",
        "file": f"rapport-{intervention.number}.pdf",
        **sending.offer(intervention),
    }
