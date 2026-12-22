"""Aide commune : deux personnes corrigent la même fiche (``apps/core/seen.py``, D-661).

``opened(client, url)`` rend ce qu'un navigateur enverrait depuis la page qui vient de s'ouvrir,
sans rien y toucher ; ``second_one_is_told`` joue le cas entier. Chaque page qui modifie une fiche
a le sien : la deuxième personne est avertie, la première correction reste.
"""

from django.core.files import File
from django.utils.html import escape

from apps.core.seen import LATEST


def opened(client, url: str, form: str = "form") -> dict:
    """La saisie d'une page qui s'ouvre : chaque champ tel qu'affiché, l'empreinte comprise ; un
    navigateur ne renvoie jamais un fichier déjà enregistré."""
    response = client.get(url)
    assert response.status_code == 200, url
    page = response.context[form]
    data = {}
    for name in page.fields:
        value = page[name].value()
        if value is not None and value is not False and not isinstance(value, File):
            data[page.add_prefix(name)] = "on" if value is True else value
    seen = page.add_prefix("seen")
    assert data.get(seen), f"{url} : le formulaire ne porte pas « seen »"
    shown = f'name="{seen}" value="{data[seen]}"'
    assert shown in response.content.decode(), f"{url} : le gabarit n'affiche pas form.seen"
    return data


def second_one_is_told(
    first, second, url: str, *, change: dict, other: dict, label: str, form: str = "form"
) -> str:
    """Les deux ouvrent la page ; ``first`` enregistre ``change``, puis ``second`` envoie ``other``
    avec l'ancienne valeur : refusé, le champ nommé, sa saisie encore là. Rend la page refusée."""
    data_first, data_second = opened(first, url, form), opened(second, url, form)
    assert first.post(url, data_first | change).status_code == 302
    response = second.post(url, data_second | other)
    assert response.status_code == 200
    page = response.content.decode()
    assert LATEST in page
    assert escape(label) in page
    for value in other.values():
        if not isinstance(value, list):  # des cases : elles se lisent au formulaire
            assert escape(str(value)) in page
    return page
