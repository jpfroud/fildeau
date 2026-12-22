"""Filtres du gabarit commun des champs (apps/core/templates/django/forms/field.html)."""

from django import template

register = template.Library()


@register.filter
def photo_accept(accept: str) -> bool:
    """Vrai quand un champ de fichier n'accepte que des images : sa tuile parle de photos.

    Tuile des fichiers et des photos, D-367."""
    kinds = [kind.strip() for kind in (accept or "").split(",") if kind.strip()]
    return bool(kinds) and all(kind.startswith("image/") for kind in kinds)


@register.filter
def file_noun(field) -> str:
    """Ce qu'une tuile de fichier attend, pour son texte (« Aucune photo choisie ») : le nom que le
    formulaire donne (``data-file-noun`` : un logo est une « image », pas une photo), sinon
    « photo » pour un champ qui n'accepte que des images, sinon « fichier »."""
    attrs = field.field.widget.attrs
    if noun := attrs.get("data-file-noun"):
        return noun
    return "photo" if photo_accept(attrs.get("accept", "")) else "fichier"
