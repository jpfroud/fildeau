# Registre des contrôles

Mis à jour le 11.12.2026 (fin de L0). « Exécuté » renvoie à une exécution observée ; « bloquant par `CI Success` » veut dire que le job fait partie du gate exigé par la protection de `main` (logique du gate testée par `tests/starter/test_ci_gate.py`) ; aucun blocage réel n'a encore été observé.

Statuts : À définir / Configuré / Exécuté (résultat daté) / Bloquant vérifié / Hors périmètre justifié. Un contrôle configuré n'est pas une preuve. Remplir les références vers la CI, rapports, ADR, tests et version de l'artefact.

| ID | Objectif | Outil / périmètre | Preuve / date / commit | Statut | Responsable |
|---|---|---|---|---|---|
| SEC-01 | Inventaire dépendances + SCA direct/transitif | `pip-audit --strict --require-hashes` sur toutes les dépendances verrouillées (job `security`) ; Trivy sur l'image, OS et Python (job `build`) ; Dependabot (pip, Docker, Compose, Actions) | CI verte le 11.12.2026 : PR 3 (run 48879630026, `6a8acc0`) et `main` (run 48879939912, `942a7f8`) | Exécuté ; bloquant par `CI Success` | JP |
| SEC-02 | Analyse statique sécurité | Bandit sur `apps`, `config`, `scripts/smoke_image.py`, `deploy/bin` (job `security`) ; ruff (job `quality`) | CI verte le 11.12.2026 : PR 3 (run 48879630026, `6a8acc0`) et `main` (run 48879939912, `942a7f8`) | Exécuté ; bloquant par `CI Success` | JP |
| SEC-03 | Détection secrets | Gitleaks sur tout l'historique (job `security`) ; Trivy, secrets dans l'image (job `build`) | CI verte le 11.12.2026 : PR 3 (run 48879630026, `6a8acc0`) et `main` (run 48879939912, `942a7f8`) | Exécuté ; bloquant par `CI Success` | JP |
| SEC-04 | Auth et autorisations négatives | `tests/accounts` (connexion, sessions, rôles, journal), `tests/test_access_inventory.py` (refus par défaut sur toutes les routes), E2E `tests/e2e/test_access.py` (téléphone et bureau) | CI verte le 11.12.2026 : PR 3 (run 48879630026, `6a8acc0`) et `main` (run 48879939912, `942a7f8`) ; 312 tests, couverture 96 % | Exécuté ; bloquant par `CI Success` ; revue `cso` avant l'ouverture au client | JP |
| SEC-05 | Scan artefact et OS, SBOM, provenance | Trivy (vulnérabilités et secrets) ; SBOM SPDX (artefact `sbom`) ; attestation de provenance sur `main` ; `deploy.yml` vérifie l'attestation (`gh attestation verify`) et `CI Success` du commit avant tout déploiement | run 48879939912 ; déploiements du 11.12.2026 (runs 48880240706 et 48882089966) : « Image vérifiée » avant toute action ; vérification locale : bon commit code 0, autre commit code 1 | Exécuté ; bloquant pour la publication (`CI Success`) et pour le déploiement | JP |
| SEC-06 | DAST préproduction autorisé | — | — | À définir : avant l'ouverture du dev partagé au client (`cso`, `qa`) | JP |
| SEC-07 | Tests frontières architecturales | `tests/test_boundaries.py` : le socle `apps.core` ne dépend d'aucune app métier | CI verte le 11.12.2026 : PR 3 (run 48879630026, `6a8acc0`) et `main` (run 48879939912, `942a7f8`) | Exécuté ; bloquant par `CI Success` | JP |
| SEC-08 | Scan régulier des versions en service | CI planifiée chaque nuit (03:23 UTC) : Trivy sur le digest étiqueté `dev-partage`, posé par `deploy.yml` après un déploiement réussi | Étiquette posée par les deux déploiements du 11.12.2026 | Configuré ; première exécution prévue le 12.12.2026 à 03:23 UTC | JP |
| SEC-09 | Restrictions agent, CI, secrets, egress | Workflows à permissions minimales, actions épinglées par SHA ; environnement `dev-partage` limité à `main`, seul détenteur des secrets de déploiement ; clé CI dédiée en commande forcée (`restrict`, `deploy-entry`) ; `.claude/settings.json` refuse la lecture de `.env`, `secrets/`, `*.pem`, `*.key` ; egress des runners non restreint | Clé CI : commande injectée refusée (code 2, 11.12.2026) ; `tests/ops/test_deploy_entry.py` | Configuré ; vérifié pour la clé ; egress non restreint (runners hébergés) | JP |
| SEC-10 | Restauration et incident | restic : sauvegarde vérifiée chaque nuit (02:30) et avant chaque déploiement ; test de restauration à part chaque dimanche (03:30) ; `docs/operations/runbook.md` ; copie hors du VPS reportée (D-009, obligatoire avant les données réelles) | 11.12.2026 : sauvegarde avant le premier déploiement, puis `backup ok 41870863…` et `restore-test ok` (6 tables, 7 s) ; sauvegarde vérifiée avant le second déploiement (`356e35d4…`) | Exécuté ; minuteries actives ; copie externe manquante (D-009) | JP |

## Exceptions (aucune approuvée)

| ID / contrôle | CVE ou risque | Justification + impact/exposition | Mitigation | Responsable | Approbateur et date | Expiration / revalidation |
|---|---|---|---|---|---|---|

Les exceptions expirées bloquent la promotion jusqu'à réexamen. Un mécanisme automatique doit vérifier la date et la portée des exceptions dans les formats choisis par la stack ; ce modèle Markdown ne fait pas ce contrôle tout seul.
