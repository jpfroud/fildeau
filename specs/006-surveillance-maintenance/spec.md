# Feature Specification: Surveillance et maintenance

**Feature Branch**: `t3-surveillance` (lot T3 du programme complet ; dossier `specs/006-surveillance-maintenance/`)

**Created**: 2026-12-18

**Status**: Construite sur la branche du lot. Ce qui reste après la fusion est listé dans « Suites ».

**Input**: Lot T3 du programme (`docs/plans/backlog.md`, section « T3 — Surveillance et maintenance ») : « être prévenu avant une panne ; un bilan mensuel lisible (D-115) ».

Contexte : depuis la V1 (FR-054), le serveur envoie chaque minute un signal au contrôle « Fildeau application » du service de surveillance externe, si `/healthz` répond vu de l'extérieur. Sans signal pendant 5 minutes, ce service envoie un e-mail. Le contrôle « Fildeau sauvegarde » reçoit le résultat des sauvegardes. Jusqu'ici, rien ne prévenait d'un disque presque plein, d'un certificat qui ne se renouvelle plus, d'erreurs à répétition (tant que `/healthz` répond) ou d'un contrôle de sécurité quotidien qui ne passe plus.

Ce lot ne touche aucune application Django. Il modifie `deploy/`, `scripts/`, `.github/` et la documentation d'exploitation. Décisions : D-120 à D-126 (`docs/project/decisions.md`).

## Clarifications

### Session 2026-12-18

Consigne de JP du 18.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est à revoir au premier usage.

- Q: Que veut dire « erreurs du serveur répétées » ? → A: 3 erreurs ou plus sur les 5 dernières minutes. Une erreur, c'est une réponse 500 journalisée par Django, ou une requête abandonnée par gunicorn (délai dépassé).
- Q: Quel disque surveiller ? → A: Chaque système de fichiers qui porte Fildeau : le dossier de l'application, les données de Docker et la racine. L'alerte part dès 85 % et cesse sous 83 %, pour éviter une alerte à chaque minute autour du seuil.
- Q: Quand le scan quotidien « manque-t-il un jour » ? → A: Quand aucun scan planifié n'a réussi ni hier ni aujourd'hui (jours UTC, ceux de GitHub). L'alerte part dès minuit et cesse au premier scan réussi. Un scan en échec (faille trouvée dans l'image en service) compte comme manquant.
- Q: Comment l'alerte arrive-t-elle ? → A: Par l'e-mail « DOWN » du contrôle « Fildeau application », avec les motifs en français dans le corps, puis « UP » quand plus rien ne cloche. Le service n'écrit qu'aux changements d'état : un seul e-mail tant que l'alerte dure ; le motif à jour se lit sur son tableau de bord.
- Q: Où tourne le bilan mensuel ? → A: Dans une tâche planifiée du cloud de Claude, pour ne pas dépendre du poste de JP (sa demande). Elle ajoute le bilan à la fin de la fiche « Exploitation » du Drive privé. Elle est créée avec l'accord de JP ; un repli sur son poste est préparé, sans être installé.
- Q: Faut-il nettoyer les anciennes images du registre ? → A: Non. GitHub annonce un stockage gratuit et un préavis d'au moins un mois avant tout changement (vérifié le 18.12.2026). Rien n'est supprimé ; le bilan mensuel revérifie cette annonce.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Être prévenu avant une panne (Priority: P1)

JP reçoit un e-mail quand le disque du serveur se remplit, quand le certificat HTTPS approche de son expiration sans se renouveler, ou quand l'application renvoie des erreurs à répétition alors qu'elle répond encore. Le message dit en français ce qui cloche et renvoie au runbook.

**Why this priority**: une panne de disque ou de certificat coupe l'application pour tout le monde ; on la voit venir des jours à l'avance.

**Independent Test**: sur le dev partagé, `fildeau watch --essai` provoque chaque motif sans rien changer au serveur : l'e-mail « DOWN » arrive avec le motif, puis « UP » dans la minute.

**Acceptance Scenarios**:

1. **Given** un disque rempli à 86 %, **When** la surveillance tourne, **Then** le contrôle de l'application reçoit un signal d'échec dont le corps dit « Disque … rempli à 86 % (alerte dès 85 %) ».
2. **Given** l'alerte du disque en cours, **When** le disque redescend à 84 %, **Then** l'alerte continue ; à 82 %, un signal de réussite part et l'e-mail « UP » suit.
3. **Given** un certificat qui expire dans 10 jours, **When** la surveillance tourne, **Then** le motif « Certificat du site valable encore 10 jours (alerte sous 14 jours) » part.
4. **Given** 3 erreurs du serveur dans les 5 dernières minutes, **When** la surveillance tourne, **Then** le motif part, avec le nombre d'erreurs et sans aucun détail des requêtes.
5. **Given** l'application injoignable, **When** la surveillance tourne, **Then** aucun signal ne part (comportement de la V1 : alerte après 5 minutes).
6. **Given** une mesure impossible (Docker ou réseau indisponible), **When** la surveillance tourne, **Then** aucun motif n'est inventé et le journal le dit, une fois.

---

### User Story 2 - Savoir que le contrôle de sécurité quotidien passe (Priority: P1)

Chaque jour, la CI planifiée cherche de nouvelles failles dans l'image en service. Si elle ne passe plus (retard de GitHub, panne, faille trouvée), JP est prévenu le jour même.

**Why this priority**: les retards du scan planifié sont fréquents (jusqu'à 20 heures en décembre 2026) ; un scan qui ne passe plus doit se voir.

**Independent Test**: un essai (`--essai scan`) lit le vrai dernier scan réussi et envoie le motif avec sa date.

**Acceptance Scenarios**:

1. **Given** un scan réussi hier, **When** la surveillance tourne, **Then** aucun motif.
2. **Given** aucun scan réussi ni hier ni aujourd'hui, **When** la surveillance tourne après minuit, **Then** le motif « Aucun contrôle de sécurité quotidien réussi depuis le … » part ; il cesse au premier scan réussi.
3. **Given** GitHub injoignable ou qui limite les appels, **When** la surveillance tourne, **Then** l'état précédent est gardé (ni fausse alerte, ni alerte effacée).

---

### User Story 3 - Analyse du code par CodeQL (Priority: P2)

Chaque PR et chaque push sur `main` passent par CodeQL (Python et workflows GitHub). L'analyse ne bloque rien tant qu'elle n'a pas tourné sur une PR de Dependabot ; ensuite elle entre dans `CI Success`.

**Independent Test**: la PR du lot montre les deux analyses (python, actions), avec leur seuil « aucune alerte ».

**Acceptance Scenarios**:

1. **Given** une PR, **When** la CI tourne, **Then** les analyses CodeQL tournent et publient leurs résultats dans l'onglet Security.
2. **Given** une alerte CodeQL, **When** la CI tourne, **Then** l'analyse échoue (seuil : aucune alerte), sans bloquer la fusion ni la mise en ligne automatique, tant qu'elle n'est pas dans `CI Success`.
3. **Given** une PR de Dependabot, **When** la CI tourne, **Then** l'analyse se termine avec les mêmes droits explicites ; ce n'est qu'après cette preuve que l'analyse devient requise.

---

### User Story 4 - Bilan mensuel lisible (Priority: P2)

Le 1er de chaque mois, un bilan en français simple s'ajoute à la fiche « Exploitation » du Drive privé : alertes reçues, mises en ligne, contrôles de sécurité quotidiens, mises à jour de dépendances, état du registre d'images, et ce qui demande une action.

**Independent Test**: un bilan d'essai est écrit sur la fiche « Exploitation ».

**Acceptance Scenarios**:

1. **Given** la tâche planifiée créée, **When** le 1er du mois arrive, **Then** une section « Bilan de <mois> » s'ajoute à la fin de la fiche, sans toucher au reste.
2. **Given** le bilan, **Then** il ne contient ni adresse du serveur, ni secret, ni donnée de client, et rien n'en va dans le dépôt public (ni ticket, ni résumé de run).

---

### User Story 5 - Déployer sans attendre l'empreinte des pièces jointes (Priority: P3)

Quand l'empreinte complète des pièces jointes devient lente (plus de 20 secondes), un déploiement ou un retour arrière se contente du chemin et de la taille de chaque fichier. La sauvegarde de chaque nuit garde l'empreinte complète.

**Independent Test**: tests de la commande serveur avec une empreinte simulée lente.

**Acceptance Scenarios**:

1. **Given** une dernière empreinte complète de 25 s, **When** un déploiement sauvegarde, **Then** l'empreinte des fichiers est légère (chemin et taille) et le journal le dit.
2. **Given** une sauvegarde de nuit, **Then** l'empreinte est toujours complète, et sa durée est retenue pour le déploiement suivant.
3. **Given** un instantané à empreinte légère, **When** le test de restauration tourne, **Then** il compare des empreintes légères.

---

### User Story 6 - Registre d'images sans coût (Priority: P3)

Les anciennes images restent dans le registre tant qu'il est gratuit. Si GitHub annonce une facturation, une procédure écrite permet de les nettoyer, avec l'accord de JP, en gardant les versions récentes et celles du retour arrière.

**Acceptance Scenarios**:

1. **Given** l'annonce actuelle de GitHub (gratuit, préavis d'un mois), **Then** rien n'est supprimé et le runbook le dit.

### Edge Cases

- Alerte déjà en cours : un nouveau motif n'envoie pas de nouvel e-mail (limite du service) ; il est visible sur son tableau de bord et dans le bilan mensuel.
- Essai pendant une vraie alerte : le corps de l'essai contient aussi les vrais motifs ; l'alerte reste en cours.
- Surveillance redémarrée : l'alerte du disque se réévalue au seuil de 85 %.
- Bascule d'un déploiement : les erreurs de la copie `app-next` comptent aussi.
- Aucun scan planifié réussi parmi les dix derniers : motif « aucun contrôle réussi récemment ».
- Le scan est en retard sans manquer un jour (par exemple fait à 3 h un jour et à 23 h le lendemain) : aucune alerte. Un jour manquant entre deux scans très tardifs peut passer inaperçu si GitHub rattrape avant minuit.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: La surveillance DOIT signaler, dans le signal du contrôle existant « Fildeau application », un disque rempli à 85 % ou plus. L'alerte DOIT cesser sous 83 %.
- **FR-002**: Elle DOIT signaler un certificat HTTPS du site qui expire dans moins de 14 jours.
- **FR-003**: Elle DOIT signaler 3 erreurs du serveur ou plus sur les 5 dernières minutes. Elle compte les lignes du journal des conteneurs `app` et `app-next`, sans jamais les afficher ni les transmettre.
- **FR-004**: Elle DOIT signaler l'absence de scan planifié réussi (job `build` de la CI) hier et aujourd'hui (jours UTC). Elle lit l'API publique de GitHub au plus une fois par heure, sans secret.
- **FR-005**: Avec au moins un motif, le signal DOIT être un échec (`/fail`) dont le corps liste les motifs en français. Sans motif, c'est un signal de réussite. Si l'application est injoignable, aucun signal ne part (inchangé).
- **FR-006**: Une mesure impossible NE DOIT PAS créer de motif ; elle est journalisée à chaque changement.
- **FR-007**: `fildeau watch --essai <motif>…` DOIT faire la vraie mesure avec un seuil d'essai, envoyer le signal d'échec avec un corps marqué « ESSAI (aucune panne) » et dire si le service l'a accepté. Elle ne modifie rien sur le serveur.
- **FR-008**: Le corps des signaux NE DOIT contenir ni nom du serveur, ni adresse, ni donnée de client.
- **FR-009**: La CI DOIT lancer CodeQL (Python et workflows) sur chaque PR, chaque push sur `main` et chaque jour. Le seuil est « aucune alerte ». L'analyse reste hors de `CI Success` et non bloquante jusqu'à sa vérification sur une PR de Dependabot.
- **FR-010**: Pendant un déploiement, un retour arrière ou un déploiement avec maintenance, l'empreinte des fichiers DOIT se limiter au chemin et à la taille si la dernière empreinte complète a pris plus de 20 s. La sauvegarde de nuit DOIT rester complète.
- **FR-011**: Le test de restauration et le déploiement avec maintenance DOIVENT comparer des empreintes de même nature.
- **FR-012**: Aucune image du registre NE DOIT être supprimée sans l'annonce d'une facturation par GitHub et l'accord de JP.
- **FR-013**: Le bilan mensuel DOIT s'écrire à la fin de la fiche « Exploitation » du Drive privé, en français simple, sans rien publier dans le dépôt.

### Key Entities

- **Motif d'alerte** : un constat (disque, certificat, erreurs, scan), sa mesure, son seuil et une phrase en français.
- **Empreinte légère** : nombre de fichiers et empreinte de la liste « chemin, taille », marquée `light`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Chaque nouveau motif, provoqué sans risque sur le dev partagé, part et le service d'alerte l'accepte (réponse « OK ») ; les e-mails « DOWN » puis « UP » arrivent.
- **SC-002**: CodeQL tourne sur la PR du lot, puis sur une PR de Dependabot, avant d'entrer dans `CI Success`.
- **SC-003**: Un bilan d'essai est écrit sur la fiche « Exploitation » du Drive privé.
- **SC-004**: Aucun détail d'infrastructure dans Git (Gitleaks et relecture du diff).
- **SC-005**: Le runbook décrit chaque motif, l'essai, CodeQL, le registre et le bilan mensuel.

## Assumptions

- Le service de surveillance est Healthchecks.io (offre gratuite, D-030 et FR-054). Un signal `/fail` avec un corps est accepté ; le corps figure dans l'e-mail d'alerte.
- Le dépôt est public : l'API de GitHub se lit sans jeton (60 appels par heure et par adresse ; la surveillance en fait au plus une dizaine).
- Les journaux de l'application suivent le format `asctime levelname name message` (`config/settings.py`) ; gunicorn écrit « WORKER TIMEOUT » quand il abandonne une requête.
- Les tâches planifiées du cloud de Claude peuvent utiliser les connecteurs Gmail et Google Docs du compte, sans cloner le dépôt.

## Plan

Proportionné (`docs/engineering/workflow.md`) : un seul fichier de spécification, sans modèle de données ni contrat d'API nouveau.

- **Commande serveur** (`deploy/bin/fildeau.py`, bibliothèque standard) : mesures et motifs dans `watch`, option `--essai`, empreinte légère dans `backup` et ses appelants. La classe `System` gagne les appels réels : envoi d'un corps, échéance du certificat, place sur le disque, lecture JSON, heure UTC. Elle est simulée dans `tests/ops/fakes.py`.
- **CI** (`.github/workflows/ci.yml`) : job `codeql` (matrice python et actions), `continue-on-error`, hors de `needs`, pour ne jamais bloquer la mise en ligne (`deploy.yml` ne part qu'après une CI réussie). Seuil par `scripts/codeql_threshold.py` sur les fichiers SARIF. Configuration dans `.github/codeql/codeql-config.yml`.
- **Bilan mensuel** : consigne de la tâche dans `docs/operations/bilan-mensuel.md` (sans identifiant), création par la tâche planifiée du cloud de Claude avec l'accord de JP.
- **Documentation** : runbook, `docs/security/controls.md` (SEC-02, SEC-08, SEC-12), contrat `ops.md` de la V1, décisions D-120 à D-126, `current.md`, backlog.

## Tâches

- [x] T001 Spécification et décisions (D-120 à D-126).
- [x] T002 Motifs disque, certificat, erreurs et scan dans `fildeau watch`, avec tests.
- [x] T003 Option `--essai`, avec tests.
- [x] T004 Empreinte légère des fichiers (D19), avec tests (déploiement, nuit, restauration, maintenance).
- [x] T005 Job CodeQL non bloquant et seuil « aucune alerte », avec tests du seuil.
- [x] T006 Essai de chaque motif sur le dev partagé ; e-mails « DOWN » et « UP » vérifiés (18.12.2026, code de la branche lancé sans l'installer : signal accepté, DOWN puis UP reçus).
- [x] T007 Consigne du bilan mensuel, bilan d'essai sur le Drive, repli préparé (`docs/operations/bilan-mensuel.md` ; bilan d'essai du 18.12.2026 dans la fiche « Exploitation », onglet « Bilans mensuels »).
- [x] T008 Runbook, contrôles de sécurité, contrat `ops.md`, `current.md`, backlog.
- [ ] T009 Revue GStack, PR, fusion automatique.

## Suites

- Installer la nouvelle commande sur le serveur (étape « fichiers » du runbook) après la fusion, puis vérifier que la surveillance tourne.
- Mettre CodeQL dans `CI Success` après une PR de Dependabot réussie (D17).
- Tâche planifiée du bilan mensuel : non créée. JP a répondu le 18.12.2026 « Tu peux créer la tâche si tu veux, mais il y a peu de chances que je la consulte. » La consigne reste prête dans `docs/operations/bilan-mensuel.md` (D-126).
- Relever le premier passage de CodeQL sur la PR du lot (« CodeQL tourne sur une PR »).
