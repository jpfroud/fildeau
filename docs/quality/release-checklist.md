# Checklist de mise en production

**Application multi-profils :** lire `docs/engineering/active-profile.md` et `starter.project.json`. Les adaptations explicites du profil actif prévalent sur les exigences Entreprise non pertinentes ; les contrôles de sécurité minimaux et les approbations restent obligatoires. Pour Codex, suivre `docs/engineering/codex.md` pour les installations, skills et revues ; ne pas exécuter les instructions Claude littéralement.

Version / SHA / digest : à définir. Environnement, date, responsable et approbateur : à définir.

- [ ] Périmètre de la release validé ; notes de version, migration et compatibilité documentées.
- [ ] CI Success effectivement bloquant, contrôles complets réussis pour le commit/artefact ; SBOM, provenance, scans et preuves conservés.
- [ ] Vulnérabilités high/critical non acceptées absentes selon les outils et périmètres définis ; exceptions encore valides ; risques sans patch traités.
- [ ] Préprod teste le même artefact que prod, données synthétiques ; parcours critiques, droits, DAST autorisé, accessibilité, perf/SLO applicables validés.
- [ ] Authentification, accès, secrets, egress, TLS et permissions conformes ; aucun service tiers non autorisé.
- [ ] Sauvegarde/restauration réellement testées si données ; migration répétée et rollback compatible avec les données.
- [ ] Runbook, alertes, responsabilité de maintenance, scans périodiques et circuit d'incident opérationnels.
- [ ] Autorisation humaine explicite de la production (date, identité et version) ; pas d'auto-approbation IA.
- [ ] Après déploiement : smoke test, santé, logs, version/digest effectif, alertes et vérification des risques ; retour arrière si critères non satisfaits.

Aucun item n'est réputé validé par la présence de ce fichier.
