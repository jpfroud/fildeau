# Cycle de développement agentique

**Application multi-profils :** lire `docs/engineering/active-profile.md` et `starter.project.json`. Les adaptations explicites du profil actif prévalent sur les exigences Entreprise non pertinentes ; les contrôles de sécurité minimaux et les approbations restent obligatoires. Pour Codex, suivre `docs/engineering/codex.md` pour les installations, skills et revues ; ne pas exécuter les instructions Claude littéralement.

## Responsabilités (pas de duplication des outils)

- GStack : discussion initiale, revues d'architecture/design, investigation, revue de code, QA réelle, préparation de livraison. Routeur natif à chaque prompt, avec sélection explicite des skills lorsque nécessaire. Il peut générer des artefacts locaux : intégrer les conclusions validées aux docs/specs du dépôt et ne pas entretenir deux vérités. Les skills peuvent changer de nom ; utiliser la liste installée.
- Spec Kit : constitution, exigences et clarifications, plan technique, critères d'acceptation, liste des tâches et convergence. Le mode de commande documenté pour Claude Code est `/speckit-...` et pour Codex `$speckit-...` (adapter aux skills installés). Les commandes sont dans le chat, pas le terminal. Un plan GStack ne remplace pas la spec.
- Claude Code : implémente en petites tranches avec tests. Agent reviewer et agent sécurité indépendants en lecture seule ; le développeur ne s'auto-valide pas. L'IA peut proposer les résultats, le responsable valide les décisions métier et les risques.
- CI/CD : arbitre mécanique, contrôles indépendants des déclarations de l'IA. Les hooks fournissent le contexte ; ils ne suffisent pas à empêcher toutes les mauvaises actions.

## 0. Initialisation (une fois)

Bootstrap validé → description métier → GStack office-hours (cadrage) → brief validé. Identifier utilisateurs, objectifs mesurables, données, contraintes, intégrations, non-objectifs. Comparer build / buy / réutilisation pour éviter de recréer inutilement. Distinguer confirmé, hypothèse, proposition et question ouverte. Écrire l'architecture générale et ADR structurants (stack, authentification, données, déploiement). Ne pas sélectionner un hébergement ou un fournisseur payant sans accord. Valider le premier incrément et ses critères. Définir les environnements, exigences non fonctionnelles et modèle de menaces. L'agent prépare les commandes de vérification et la CI réelle avant le premier incrément exécutable ; ne pas laisser une dette de sécurité au démarrage.

## 1. Boucle pour une fonctionnalité structurante

| Étape | Outil / résultat | Porte |
|---|---|---|
| Spécifier | `/speckit-specify`, critères Given/When/Then, IDs, non-objectifs | Besoin compris |
| Clarifier | `/speckit-clarify`, règles et exemples chiffrés, cas limites | Pas d'inconnue bloquante |
| Planifier | `/speckit-plan` + GStack plan-eng-review (design si UX) | Valider les choix risqués et ADR |
| Préparer | `/speckit-checklist` → `/speckit-tasks` → `/speckit-analyze` | Cohérence, critères testables ; checklists approuvées selon responsabilités |
| Réaliser | `/speckit-implement` une tranche à la fois ; tests et docs associés | Vérification rapide à chaque tranche |
| Converger | `/speckit-converge` ; corriger les écarts | Critères réellement démontrés |
| Revoir | GStack review + enterprise-reviewer, security-reviewer selon risque | Constats bloquants résolus, revue humaine sensible |
| QA | GStack qa/qa-only + automatisation Playwright ou équivalent | Parcours principaux, droits, erreurs, rendu réel |
| PR | CI Success, revue, preuve de qualité, approbations | Pas de merge sans règles actives |
| Livrer | GStack ship si explicitement demandé, vérification de l'artefact, préprod, approbation prod | Voir checklist release |

Fildeau (D-078, ADR-0005, approuvé par JP le 14.12.2026) : une fois la revue GStack propre, la session d'un lot active la fusion automatique de sa PR (commit de fusion) et termine son tour sans attendre la CI. GitHub fusionne quand `CI Success` est vert, puis met en ligne le dev partagé après la CI réussie de `main` (action `deploy` seule, sauvegarde vérifiée d'abord, sans coupure, preuves dans le résumé du run). Le relevé du déploiement se fait au début du lot suivant (`docs/plans/current.md`, « Économie de crédits ») ; `deploy-maintenance`, le retour arrière et toute migration destructive restent à la main, avec l'accord de JP quand il est exigé.

Les conclusions de GStack modifiant une exigence sont reprises dans la spec et ses tests après validation. Les commandes Spec Kit sont des étapes distinctes, avec lecture des résultats entre elles. Pas de génération de toute l'application en un seul run. Les tâches peuvent être parallélisées uniquement lorsque les interfaces sont stabilisées ; un seul écrivain par branche/fichier, worktrees isolés, intégration avec tests. Respecter l'état de la feature active Spec Kit.

## 2. Variantes

- Bug : GStack investigate, reproduction isolée, test qui échoue si possible, correction limitée, test passe, revue + CI. Si l'attendu change, actualiser spec et demander arbitrage ; utiliser extension bug Spec Kit seulement si choisie et installée.
- Petite modification sans risque : plan bref, tests ciblés + CI complète, revue proportionnée. Aucune exception pour auth, intégrité des données, changements de CI, permissions et secrets.
- Dépendances : PR bot, changelog, vulnérabilités et compatibilité, CI normale, classification sûre ; merge autorisé selon politique, puis nouveau build et promotion. CVE urgente suit un circuit accéléré mais testé.
- Reprise : `/enterprise-resume`. Mettre à jour `docs/plans/current.md` avant de s'arrêter ou de changer de session. Nouvelle session reviewer avec un contexte borné (spec, diff, preuves), pas l'historique d'autojustification.

## 3. Les points où tu demandes un accord humain

Cadrage et premier parcours ; choix d'architecture difficile à renverser ; changement de règle métier ou de périmètre ; droits et données sensibles ; exception sécurité ; migrations destructives ; engagement financier ; promotion production. Les décisions ordinaires et réversibles peuvent être prises par l'agent et notées. L'agent ne s'attribue pas les approbations. Les validations humaines importantes sont journalisées, sans inventer un nom ou une date.

## 4. Harness progressif

Fournir à l'agent des commandes documentées et rapides, base de données de test éphémère, fixtures synthétiques, navigateur local, logs de test, rapports E2E et scripts de santé. Les règles d'architecture/test deviennent exécutables dès qu'elles sont stabilisées. Si l'agent répète une erreur, ajouter un test, un lint ou un contrôle déterministe ; mettre à jour les règles au lieu d'allonger les prompts sans fin. Tout changement d'un hook, d'une politique, d'une CI ou d'un skill exige sa propre revue et un test de non-contournement.
