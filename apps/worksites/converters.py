"""Numéro d'un chantier dans les adresses : « CH-AAAA-NNN » (trois chiffres ou plus, D-222)."""

from django.urls import register_converter

NUMBER = "chantier"


class WorksiteNumberConverter:
    regex = r"CH-[0-9]{4}-[0-9]{3,}"

    def to_python(self, value: str) -> str:
        return value

    def to_url(self, value) -> str:
        return str(value)


# Enregistré une seule fois, à l'import de ce module, pour toutes les routes des chantiers.
register_converter(WorksiteNumberConverter, NUMBER)
