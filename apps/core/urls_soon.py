"""Rubriques du menu final dont la fonction arrive avec un lot suivant (D-144).

Chaque adresse est celle que la rubrique gardera : son lot remplace la vue, pas le lien.
"""

app_name = "soon"

# La géolocalisation a sa rubrique depuis le lot F12 (spec 019), les tableaux depuis le lot F15
# (spec 021), à la même adresse : chaque rubrique du menu final a maintenant sa page. Une rubrique
# à venir ajouterait ici la sienne, servie par ``views.coming_soon`` ou ``views.coming_soon_office``
# avec son entrée dans ``apps.core.sections.SOON``.
urlpatterns: list = []
