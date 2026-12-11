# Scénarios d'acceptation (à intégrer à la spec)

Feature / besoin / ID :
Source de l'exigence et statut : confirmé / hypothèse / proposition / question

## AC-001 — Résultat observable
Étant donné [état initial et rôle]
Quand [action]
Alors [résultat observable, donnée, invariant et droit]

## AC-002 — Refus / cas négatif
Étant donné [rôle non autorisé ou état invalide]
Quand [tentative]
Alors [refus sans effet de bord ni fuite de données]

## Matrice de preuves
| AC | Test prévu (unit/intégration/E2E/propriété) | Résultat observé / rapport / SHA | Validation |
|---|---|---|---|

Prévoir concurrence, erreurs d'intégration, reprise, droits, suppression/rétention, accessibilité, migrations, charge selon le risque. Ne pas inventer les règles métier pour remplir le tableau.
