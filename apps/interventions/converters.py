"""Numéro d'une intervention dans les adresses : « AAAA-NNNN » (quatre chiffres ou plus)."""

from django.urls import register_converter

NUMBER = "numero"


class NumberConverter:
    regex = r"[0-9]{4}-[0-9]{4,}"

    def to_python(self, value: str) -> str:
        return value

    def to_url(self, value) -> str:
        return str(value)


# Enregistré une seule fois, à l'import de ce module, pour toutes les routes des interventions.
register_converter(NumberConverter, NUMBER)
