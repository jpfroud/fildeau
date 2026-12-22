"""« Envoyer le rapport » (rang 9 du plan des manques, D-469) : objet, texte et message
prérempli du rapport d'une intervention, pour le partage du téléphone ou de l'ordinateur et,
sans partage de fichiers, le message adressé au demandeur (le PDF téléchargé à joindre)."""

from urllib.parse import quote

from django import template

register = template.Library()


@register.simple_tag
def report_share(intervention) -> dict:
    number = intervention.number
    subject = f"Rapport de l'intervention {number}"
    street = intervention.location.building.street_line
    text = (
        f"Bonjour,\n\nVoici le rapport de l'intervention {number} ({street}).\n\n"
        "Meilleures salutations"
    )
    email = intervention.requester.email if intervention.requester_id else ""
    # RFC 6068 : espaces en %20, fins de ligne en %0D%0A ; l'adresse garde son « @ ».
    body = quote(text.replace("\n", "\r\n"), safe="")
    mailto = f"mailto:{quote(email, safe='@')}?subject={quote(subject, safe='')}&body={body}"
    return {"subject": subject, "text": text, "mailto": mailto, "file": f"rapport-{number}.pdf"}
