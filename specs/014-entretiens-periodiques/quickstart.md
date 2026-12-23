# Quickstart : valider les entretiens périodiques (spécification 014)

Données fictives seulement (comptes de démonstration du kit local, lieux et régies fictifs). Jamais le dev partagé.

## Prérequis

- Kit local du lot (`.local/kit-f14/`, hors dépôt) : base PostgreSQL jetable, conteneur de développement, port 8799.
- Tests : `bash .local/kit-f14/dev.sh sh -c "cd /src && uv run --frozen pytest -m 'not e2e' tests/maintenance"`.

## Parcours

1. **Enregistrer** (US1) : compte du bureau → « Demandes » → « Entretiens » → « Nouvel entretien » ; lieu fictif, « Détartrage du chauffe-eau », tous les 6 mois, prochaine échéance le 31 du mois prochain. Attendu : l'aperçu dit « Tous les 6 mois » et liste trois échéances (dernier jour du mois quand le 31 n'existe pas) ; après enregistrement, la fiche montre « Demande prévue le … ».
2. **Créer les demandes** (US2) : `python manage.py create_maintenance_requests --date <échéance − 30 jours>` deux fois. Attendu : `created=1` puis `created=0` ; une seule demande « À planifier », pastille « Entretien », échéance affichée ; une notification « Entretien à planifier avant le <échéance> », sous l'objet « Détartrage du chauffe-eau », pour chaque compte du bureau, auteur de l'entretien compris.
3. **Planifier** (US5) : « Planifier » depuis « À planifier » ; les intervenants habituels sont cochés ; planifier pour un technicien. Attendu : pastille « Entretien » au planning et au tableau de bord.
4. **Téléphone** (US5) : technicien, 390 × 844 puis 320 px : la carte de l'accueil et la fiche disent « Entretien » ; aucune page ne contient « CHF », « Prix » ni « factur » ; `entretiens/` répond 403.
5. **Suspendre, reprendre, arrêter** (US3) : suspendre, lancer la commande à l'échéance suivante → `created=0` ; reprendre après cette échéance → elle n'est pas rattrapée ; arrêter après confirmation → plus d'action possible.
6. **Historique** (US4) : la fiche montre les demandes créées et le journal (création, suspension, reprise, arrêt) ; la fiche de la demande montre l'encadré « Entretien périodique ».
7. **Fiche du lieu** (US6) : répertoire → le lieu → bloc « Entretiens » et « Ajouter un entretien » (lieu déjà choisi).

## Contrôles

- Calendrier et idempotence : `pytest tests/maintenance/test_schedule.py tests/maintenance/test_generate.py tests/maintenance/test_simulation.py`.
- Droits : `pytest tests/maintenance/test_rights.py` (403 pour chaque adresse et méthode).
- E2E : `pytest -m e2e tests/e2e/test_maintenance.py` (bureau et téléphone, 320 px, axe).
- Migrations : `manage.py makemigrations --check` et le contrôle de compatibilité du programme (`migration_safety`).
