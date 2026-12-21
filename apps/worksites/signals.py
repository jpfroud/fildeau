"""Signaux des chantiers (lot F11, R6, D-308) : les apps du dessus s'y abonnent (groupe du
chantier, sous-traitants) ; les chantiers ne connaissent pas leurs récepteurs.

- ``team_changed`` : les personnes d'un chantier ont pu changer (étape ajoutée, équipe d'une
  étape changée, étape retirée, chantier annulé ou réactivé) ; arguments ``worksite`` et
  ``actor``. Envoyé une fois par geste, pendant le geste : dans sa transaction, le verrou du
  chantier pris et l'état déjà écrit.
- ``end_announced`` : un sous-traitant a annoncé la fin d'une de ses étapes ; arguments
  ``step`` (annonce écrite) et ``actor``.

``tests/subcontractors/test_signals.py`` classe chaque fonction publique de ``services`` :
« envoie » ou « n'envoie pas ».
"""

from django.dispatch import Signal

team_changed = Signal()
end_announced = Signal()
