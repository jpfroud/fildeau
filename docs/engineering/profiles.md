# Profils de rigueur
Le profil est choisi à la création et enregistré dans starter.project.json. Le fichier active-profile.md est généré à partir du profil correspondant ci-dessous. Modifier un profil existant exige un ADR et un accord explicite ; ce lanceur ne modifie jamais un projet existant.

| Contrôle | Léger | Production | Entreprise |
|---|---|---|---|
| GStack, Git, versions verrouillées, CI, SCA, secrets, tests critiques | Obligatoire | Obligatoire | Obligatoire |
| Spec Kit | Spécification courte pour changement significatif | Cycle SDD pour fonctionnalités significatives | Cycle SDD complet et traçabilité |
| Revue indépendante | Risque élevé | Changements significatifs | Changements significatifs + sécurité dédiée |
| E2E | Parcours critiques | Critiques + erreurs | Critiques, droits, intégrité, concurrence |
| SAST, SBOM, provenance, scans périodiques | Selon risque et artefact | SAST, SBOM et scans périodiques ; provenance adaptée | SAST, SBOM, provenance, DAST autorisé selon surface |
| Exploitation | Minimal adapté | Préprod, rollback, sauvegarde si données | Séparation, SLO/RTO/RPO, restauration, audit et alertes |
| Approbation production | Obligatoire | Obligatoire | Obligatoire |

Un produit exposé, sensible ou critique impose les contrôles adaptés quel que soit le profil ; ne pas utiliser Léger pour contourner la sécurité. Si le risque dépasse le profil, recommander la montée de profil et demander l’accord. Aucun profil ne garantit zéro CVE.
