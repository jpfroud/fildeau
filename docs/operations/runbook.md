# Runbook exploitation — à compléter avant préproduction

Aucune infrastructure ni déploiement encore configuré.

| Sujet | Décision / procédure / preuve |
|---|---|
| Environnements et droits | À définir ; dev/test séparés de préprod/prod |
| Déploiement | Identité de l'artefact/digest, promotion, approbateur |
| Configuration et secrets | Coffre autorisé, rotation, aucun secret dans Git |
| Logs/métriques/traces | Données minimisées, alertes, tableaux de bord |
| SLO, RTO, RPO | Objectifs mesurables approuvés |
| Sauvegarde | Périmètre, chiffrement, rétention, test de restauration |
| Migrations | Compatibilité, préconditions, tests, plan de retour arrière |
| Rollback | Procédure testée, impact sur données, dernier artefact sain |
| Incidents | Responsable, alerte, escalade, communication, postmortem |
| Vulnérabilités | Veille, triage, SLA, CVE→PR→build→promotion→preuve |
| Continuité | Dépendances externes, renouvellement certificats, coûts, fin de contrat |

Exécuter une restauration en environnement isolé et un exercice de retour arrière. Ne pas utiliser une base réelle sans autorisation. Journaliser les interventions, versions et preuves.
