# Registre des contrôles — aucun contrôle applicatif validé au départ

Statuts : À définir / Configuré / Exécuté (résultat daté) / Bloquant vérifié / Hors périmètre justifié. Un contrôle configuré n'est pas une preuve. Remplir les références vers la CI, rapports, ADR, tests et version de l'artefact.

| ID | Objectif | Outil / périmètre | Preuve / date / commit | Statut | Responsable |
|---|---|---|---|---|---|
| SEC-01 | Inventaire dépendances + SCA direct/transitif | À choisir | — | À définir | — |
| SEC-02 | Analyse statique sécurité | À choisir | — | À définir | — |
| SEC-03 | Détection secrets | À choisir | — | À définir | — |
| SEC-04 | Auth et autorisations négatives | À définir | — | À définir | — |
| SEC-05 | Scan artefact et OS, SBOM, provenance | À définir | — | À définir | — |
| SEC-06 | DAST préproduction autorisé | À définir | — | À définir | — |
| SEC-07 | Tests frontières architecturales | À définir | — | À définir | — |
| SEC-08 | Scan régulier des versions en service | À définir | — | À définir | — |
| SEC-09 | Restrictions agent, CI, secrets, egress | À définir | — | À définir | — |
| SEC-10 | Restauration et incident | À définir | — | À définir | — |

## Exceptions (aucune approuvée)

| ID / contrôle | CVE ou risque | Justification + impact/exposition | Mitigation | Responsable | Approbateur et date | Expiration / revalidation |
|---|---|---|---|---|---|---|

Les exceptions expirées bloquent la promotion jusqu'à réexamen. Un mécanisme automatique doit vérifier la date et la portée des exceptions dans les formats choisis par la stack ; ce modèle Markdown ne fait pas ce contrôle tout seul.
