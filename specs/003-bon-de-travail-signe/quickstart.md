# Quickstart: valider le bon de travail signé

Sur une instance locale jetable uniquement, avec des données fictives ; jamais sur le dev partagé.

## Prérequis

- Outillage du projet : image `fildeau-dev`, base PostgreSQL jetable (`docs/plans/current.md`, outillage local ; `.github/workflows/ci.yml` pour les commandes).
- Comptes fictifs de `seed_demo` (Direction, Bureau, techniciens) et interventions fictives de `seed_demo_planning`, avec quelques phrases types fictives.

## Tests automatiques

- Rapides : `uv run pytest -m "not e2e" tests/interventions/ tests/exports/` (récapitulatif, traits, image, passage, ajout seul, corrections, phrases types, étiquettes, objet, PDF, exports, droits).
- Complets : `uv run pytest -m "not e2e" --cov` (seuil de la CI), puis `uv run pytest -m e2e tests/e2e/test_signed_report.py` contre un serveur local, et le reste de l'E2E (la fin de la V1 passe désormais par le passage).
- Compatibilité des migrations : `uv run pytest tests/test_migration_safety.py tests/test_data_intact.py` ; `uv run python manage.py makemigrations --check --dry-run`.
- Inventaire des routes et frontières : `uv run pytest tests/test_access_inventory.py tests/test_boundaries.py`.

## Parcours à la main (téléphone 390 × 844, puis bureau 1280 × 800)

1. Bureau : nouvelle demande avec un objet ; le titre apparaît dans la liste, le planning, la fiche ; une demande sans objet est titrée par le début de sa description.
2. Direction : « Paramètres » → onglet « Phrases types » : ajouter trois phrases, en monter une, en désactiver une.
3. Technicien : démarrer l'intervention, saisir des heures, du matériel, deux photos (« Avant », « Après »), toucher une phrase type dans le compte rendu.
4. « Terminer » (`/mes-interventions/<numéro>/terminer/`) : écran « Rapport d'intervention » : durée, travaux, photos, matériel, récapitulatif sans prix ; signer au doigt, « Effacer », signer de nouveau, tourner le téléphone (la signature reste), écrire le nom, « Terminer et envoyer le rapport » : « Rapport envoyé au bureau », fiche avec « Signé par … le … ».
5. Une autre intervention : « À poursuivre » avec le motif, puis « Client absent » avec une remarque ; le lendemain, second passage « Terminée » avec « Refus de signer ».
6. Pendant qu'un technicien signe, le bureau corrige une ligne d'heures : l'envoi est refusé, le nouveau récapitulatif s'affiche, la signature est effacée ; s'il change seulement l'objet, l'envoi passe. Envoi sans nom : la page revient, la signature est redessinée, la zone répond toujours.
7. Technicien : retirer une ligne d'heures couverte par un passage : refusé avec le message ; retirer une photo couverte : possible.
8. Bureau : fiche : section « Passages et signatures », image de la signature, motif, remarque ; corriger une ligne couverte : marque « corrigé après signature » ; ajouter des heures après le dernier passage : « ajouté après le dernier passage » ; PDF : section des passages, signatures, marques, étiquettes, ni remarque ni motif. Une ancienne page `/fin/` envoyée : renvoi, rien d'enregistré.
9. Technicien : l'adresse de l'image de signature répond 403 ; aucun prix nulle part.
10. Sans script (désactivé dans le navigateur) : la zone de signature ne s'affiche pas, « Client absent » et « Refus de signer » restent possibles.
11. Contrôles visuels : aucun défilement horizontal, cibles de 44 px, focus visible, aucune erreur de CSP dans la console, axe sans violation ; planches à côté des maquettes s1-09 et s1-08 (hors du dépôt).

## Résultat attendu

Tous les tests verts ; les onze points vérifiés aux deux tailles ; captures avec données fictives seulement, hors du dépôt pour les planches.
