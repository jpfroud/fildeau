# Constitution de Fildeau

Fildeau (nom de travail) : application de suivi des interventions d'une entreprise sanitaire, de la
demande à la facturation. Cette constitution reprend les principes du starter
(`docs/engineering/constitution.md`) appliqués au profil **Production**
(`docs/engineering/active-profile.md`). Le détail opérationnel reste dans `docs/engineering/` ; en
cas de divergence, corriger la source plutôt que dupliquer.

## Core Principles

### I. Produit vérifiable

Toute fonctionnalité significative DOIT avoir des critères d'acceptation approuvés, des règles
métier explicites et des tests traçables avant d'être déclarée terminée. Le code ne décide pas des
règles métier à la place du responsable : une règle absente est une question à consigner dans
`docs/project/decisions.md`, pas une hypothèse à coder. Les specs versionnées dans `specs/` font foi.

### II. Simplicité et réversibilité

L'architecture DOIT rester proportionnée à une dizaine d'utilisateurs : monolithe modulaire,
composants maintenus, frontières de domaine et contrats documentés. Pas d'architecture distribuée ni
de multi-entreprise sans besoin établi. Les choix coûteux ou difficiles à renverser DOIVENT faire
l'objet d'un ADR validé. Pour les utilisateurs, la simplicité est une exigence : le moins
d'opérations possible et l'automatisation de ce qui peut l'être.

### III. Sécurité et confidentialité par conception

Moindre privilège, authentification obligatoire et HTTPS. Les autorisations DOIVENT être vérifiées
côté serveur et par objet, jamais par le seul masquage de l'interface (exemple : un technicien
n'accède qu'à ses interventions, jamais aux prix ni à la facturation). Environnements et données
séparés, secrets hors de Git, threat model proportionné. Aucune donnée réelle (clients, locataires,
employés) dans Git, les tests, les captures, les journaux ou un outil d'IA non approuvé. Les
permissions des agents sont un sujet de sécurité.

### IV. Tests et CI comme garde-fous

Toute PR, y compris celles des bots, DOIT exécuter les contrôles applicables : qualité, tests
unitaires et d'intégration sur services réels éphémères, E2E des parcours critiques et des cas
d'erreur, tests négatifs de droits, scans. Le gate « CI Success » échoue si un job requis manque,
échoue, est ignoré ou annulé. On ne supprime ni n'affaiblit une protection pour faire passer le
build ; toute exception est justifiée, datée, approuvée et expirante.

### V. Chaîne de production sûre

Versions stables maintenues, fichiers de verrouillage, builds reproductibles, dépendances et images
auditées (SCA, SAST, détection de secrets, scan d'image, SBOM), actions CI épinglées par SHA et
permissions minimales. La CI produit un artefact immuable unique et c'est lui qui est déployé. Pas
de déploiement automatique en production : la promotion est une décision humaine.

### VI. Exploitation et durabilité des données

Un responsable de maintenance est identifié. Journalisation sans données sensibles, alertes,
préproduction avant la production, retour arrière testé, veille de vulnérabilités sur la version
réellement déployée. Les données saisies sur le dev partagé sont réelles et DOIVENT être traitées
comme durables dès le premier jour :

- base et fichiers sur des volumes persistants indépendants des déploiements ;
- jamais de remise à zéro, de suppression de volume ni d'injection de données de démonstration,
  avec des garde-fous testés dans le code et les scripts ;
- sauvegardes automatiques hors du serveur, restauration réellement vérifiée, sauvegarde vérifiée
  avant tout déploiement ou migration ;
- migrations versionnées et non destructives ; une suppression ou transformation irréversible se
  fait en deux temps, avec accord explicite.

Les déploiements et retours arrière NE DOIVENT PAS interrompre le travail des utilisateurs (D-071) :
la nouvelle version démarre et se montre saine avant l'arrêt de l'ancienne, et chaque migration
reste compatible avec la version encore en service ; tant que ce n'est pas en place, on déploie
hors des heures de travail.

Un correctif n'est terminé que lorsque l'instance concernée est mise à jour et vérifiée.

### VII. Responsabilité humaine

L'IA propose, implémente, teste, documente et aide à la revue. Le responsable (JP pour la technique,
le client pour le métier) décide des risques acceptés, de l'architecture structurante, des données
sensibles, des changements irréversibles et de la mise en production. Une validation humaine n'est
jamais remplie par un agent.

### VIII. Connaissances versionnées et preuves

AGENTS.md reste une carte courte ; specs, ADR, plans, décisions et preuves évoluent avec le code. On
distingue configuré, exécuté, bloquant et non vérifié, et une source non consultée n'est jamais
présentée comme lue. GStack et Spec Kit sont complémentaires : Spec Kit possède constitution, specs,
plans et tâches ; les conclusions des revues GStack y sont intégrées.

## Contraintes propres à Fildeau

- Interface, documentation utilisateur et messages en français simple, utilisables au bureau et sur
  téléphone ; identifiants de code en anglais.
- bexio reste l'outil des devis et des factures ; Fildeau ne recrée pas la facturation sans décision
  explicite.
- Les sources brutes de la discovery et toute donnée réelle restent dans `.local/` (ignoré par Git)
  ou sur les serveurs, jamais dans le dépôt.
- La stack technique n'est pas fixée par cette constitution : elle relève d'ADR validés (D-002).

## Cycle de développement et portes qualité (profil Production)

- Fonctionnalité significative : `/speckit-specify` → `/speckit-clarify` → `/speckit-plan` avec une
  revue de plan GStack → `/speckit-checklist` → `/speckit-tasks` → `/speckit-analyze` →
  implémentation par petites tranches → `/speckit-converge` (détail : `docs/engineering/workflow.md`).
- Chaque changement significatif DOIT recevoir une revue indépendante de son auteur (GStack `review`
  ou agent reviewer en lecture seule) et une QA réelle des parcours touchés ; revue sécurité dédiée
  si le risque le justifie (droits, données, migrations, secrets, exposition réseau).
- Petite modification sans risque : flux réduit, mêmes protections CI ; aucune exception pour
  l'authentification, l'intégrité des données, la CI, les permissions et les secrets.
- Références : `docs/quality/definition-of-done.md`, `docs/quality/release-checklist.md`,
  `docs/engineering/ci-contract.md`.
- Usage proportionné des outils agentiques (coût) : une revue de plan par incrément, une revue par
  PR, une QA aux jalons.

## Governance

Cette constitution prime sur les pratiques ad hoc. Les adaptations explicites du profil Production
prévalent sur les exigences Entreprise non pertinentes, jamais sur la sécurité minimale ni sur les
approbations humaines. Toute modification passe par `/speckit-constitution`, une PR revue et
l'accord de JP ; une exception DOIT être approuvée, datée, limitée et accompagnée d'un contrôle
compensatoire. Versionnage sémantique : MAJEUR pour le retrait ou la redéfinition d'un principe,
MINEUR pour un principe ou une section ajouté ou nettement étendu, CORRECTIF pour une
clarification. Chaque revue de PR vérifie la conformité et la complexité doit être justifiée. Guide
d'exécution pour les agents : `AGENTS.md` et `CLAUDE.md`.

**Version**: 1.1.0 | **Ratified**: 2026-12-11 (accord de JP en session) | **Last Amended**: 2026-12-13 (D-071, demande de JP en session)
