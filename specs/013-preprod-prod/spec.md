# Feature Specification: Préproduction et mise en production

**Feature Branch**: `t4-preprod-prod` (lot T4 du programme complet ; dossier `specs/013-preprod-prod/`)

**Created**: 2026-12-19

**Status**: Clarifiée le 19.12.2026 (cinq choix), avant le plan.

**Input**: Lot T4 du programme (`docs/plans/backlog.md`, section « T4 — Préproduction et mise en production ») : « essayer chaque version avant le client, puis passer en production (D-116) ». Décisions D-240 à D-249 ; menaces TM-040 à TM-044.

Contexte : depuis le 14.12.2026 (D-078, ADR-0005), chaque fusion sur `main` part toute seule sur le dev partagé, après une CI verte, sans coupure (D-071, ADR-0004) : sauvegarde vérifiée, répétition de la migration sur une copie de la base, migration, remplacement progressif, sonde extérieure. Mais une version n'est jamais essayée ailleurs avant d'arriver sur les données réelles : la répétition prouve la migration, pas que les écrans marchent avec la configuration du serveur. D-116 propose une préproduction sur le même serveur, avec des données fictives, par laquelle passe chaque version avant la production. Le dev partagé devient la production : ses données restent, il prend le domaine du client quand JP l'y fait pointer.

Ce lot touche `deploy/`, `scripts/`, `.github/workflows/`, la documentation d'exploitation, un ADR, et une commande de l'application pour les parcours essentiels. Il ne change aucun écran.

Trois lots fusionnent et se mettent en ligne pendant ce lot : le chemin actuel de mise en ligne doit marcher à chaque fusion, jusqu'à la bascule. La bascule est une étape à part, préparée ici et faite par la session principale, hors des heures de travail.

## Clarifications

### Session 2026-12-19

Consigne de JP du 18.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est à revoir au premier usage.

- Q: Une fois la préproduction réussie, comment la mise en production est-elle déclenchée ? → A: Automatiquement, comme aujourd'hui (D-078, D-116), jusqu'à la mise en production officielle. L'étape de la production est à part : un simple réglage de GitHub (approbation requise sur l'environnement de la production) peut la faire attendre l'accord d'une personne, sans changer le code. JP choisit au moment de la mise en production (constitution, principe V).
- Q: Que deviennent les données fictives de la préproduction d'une version à l'autre ? → A: Elles restent et chaque déploiement les migre, comme en production. Les parcours créent ce dont ils ont besoin. Une commande du runbook remet la préproduction à neuf (base recréée, données fictives rechargées), à la main seulement.
- Q: Après l'échec d'un parcours, la préproduction revient-elle à sa version précédente ? → A: Non. Elle garde la version en échec, pour qu'on voie le problème par le tunnel. La production n'est pas touchée, et la version suivante (le correctif) s'installe par-dessus. Un retour arrière de la préproduction reste possible par le bouton.
- Q: La préproduction fonctionne-t-elle dès le départ avec les deux rôles de base (propriétaire pour les migrations, exécution pour l'application) ? → A: Oui. Elle est installée avec les deux rôles et le journal protégé (droits et déclencheur). La production garde son rôle unique jusqu'à l'accord de JP. La commande de déploiement suit le mode de chaque instance, écrit dans sa configuration. Le passage en deux temps prévu pour la production s'essaie sur une instance jetable, qui part d'un rôle unique comme la production.
- Q: Le bouton peut-il mettre une version en production sans passer par la préproduction, en urgence ? → A: Non, aucune option du bouton ne contourne la préproduction. En urgence, avec l'accord de JP, on la désactive par le réglage du dépôt (chemin direct d'aujourd'hui) le temps d'un déploiement, puis on la réactive. Le relevé le dit.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Chaque version passe par la préproduction avant la production (Priority: P1)

Après une fusion, la même image (même digest) est d'abord installée en préproduction, par la procédure complète de la production : sauvegarde vérifiée, répétition, migration, remplacement progressif. Puis les parcours essentiels de chaque rôle y passent. Seulement si tout passe, la même image part en production, sans coupure et avec les preuves habituelles. Le résumé du run montre les deux étapes.

**Why this priority**: c'est le but du lot. Une version qui casse un écran, une migration ou la configuration du serveur est arrêtée avant les utilisateurs.

**Independent Test**: avec la préproduction installée sur une instance jetable, un run de mise en ligne d'une version saine passe par la préproduction puis la production ; le même run avec une version qui casse un parcours s'arrête après la préproduction, sans toucher à la production.

**Acceptance Scenarios**:

1. **Given** la préproduction en service et une fusion dont la CI de `main` est verte, **When** la mise en ligne automatique part, **Then** la préproduction reçoit l'image par son digest, son déploiement réussit, les parcours essentiels réussissent, puis la production reçoit le même digest ; la sonde ne voit aucune coupure et les contrôles sont conformes ; le résumé donne les lignes `RESULT` de la préproduction et de la production, le résultat des parcours et les preuves de la production.
2. **Given** un déploiement qui échoue en préproduction (migration, démarrage, bascule), **When** la mise en ligne part, **Then** la production n'est pas touchée et garde sa version ; la préproduction garde ou reprend sa version précédente ; le résumé dit à quelle étape et pourquoi, sans donnée.
3. **Given** un parcours essentiel qui échoue en préproduction (page en erreur, refus attendu absent, connexion impossible), **When** la mise en ligne part, **Then** la production n'est pas touchée ; la préproduction garde la version en échec, pour le diagnostic ; le résumé nomme l'étape du parcours en échec, sans contenu des pages.
4. **Given** une migration incompatible avec la version en service, **When** la mise en ligne part, **Then** la préproduction la refuse (code 10), la production n'est pas essayée et le résumé le dit en clair, comme aujourd'hui.
5. **Given** la préproduction pas encore activée (avant la bascule), **When** une fusion part en ligne, **Then** la production est déployée exactement comme aujourd'hui, sans étape de préproduction.
6. **Given** `main` déjà avancé, ou la version déjà en service en production, **When** la mise en ligne automatique part, **Then** « Rien à faire », comme aujourd'hui, sans toucher à la préproduction.
7. **Given** la procédure « Installer la préproduction » du runbook, **When** la session principale la suit sur le serveur, **Then** aucun service de la production n'est recréé ni arrêté, la sonde ne voit aucune coupure de la production, et la préproduction répond par le tunnel ; la bascule (activation du réglage) se défait par le même réglage.

---

### User Story 2 - Aucune donnée réelle en préproduction (Priority: P1)

La préproduction a sa base, ses fichiers, ses sauvegardes, ses secrets et son réseau à elle. Elle ne contient que des données fictives, créées par les commandes de démonstration. Elle ne peut ni lire les données de la production, ni relever la boîte des bons, ni copier ses sauvegardes hors du serveur. Elle n'est joignable que par un tunnel SSH, depuis le poste de JP ou d'un agent qui a son accord.

**Why this priority**: la préproduction est moins surveillée et moins protégée que la production ; une donnée réelle n'a rien à y faire (constitution III, VI).

**Independent Test**: sur une instance jetable, contrôler que les dossiers, la base, les secrets, le dépôt de sauvegarde et le réseau de la préproduction sont distincts de ceux de la production, que les commandes qui feraient entrer des données réelles sont refusées en préproduction, et que la préproduction n'écoute que sur l'interface locale du serveur.

**Acceptance Scenarios**:

1. **Given** la préproduction installée, **When** on compare ses chemins, sa base, ses secrets, son dépôt de sauvegarde et son réseau à ceux de la production, **Then** aucun n'est partagé.
2. **Given** la préproduction, **When** quelqu'un y lance la relève des bons, la copie hors du serveur ou la restauration depuis la copie hors du serveur, **Then** la commande est refusée (code 2) sans rien changer.
3. **Given** une base de préproduction où un testeur a ajouté des comptes, **When** un déploiement ou les parcours essentiels y partent, **Then** ils passent et tout ce que le testeur a saisi reste (D-869, qui remplace le refus d'avant).
4. **Given** les dossiers des deux instances, **When** une commande vise l'une d'elles, **Then** elle refuse d'agir si la marque du dossier ne correspond pas : la production exige la marque des données réelles et refuse celle des données fictives ; la préproduction, l'inverse.
5. **Given** Internet, **When** on interroge les ports publics du serveur, **Then** la préproduction ne répond sur aucun ; **Given** un tunnel SSH ouvert par JP, **When** il ouvre l'adresse locale indiquée dans le runbook, **Then** il voit la préproduction et peut s'y connecter avec un compte fictif.

---

### User Story 3 - Retour arrière exercé (Priority: P2)

Le bouton « Déployer » garde `rollback` et `deploy-maintenance`. Il permet aussi de viser la préproduction seule : y essayer une version ou un retour arrière sans toucher à la production. Le retour arrière par le bouton est exercé une fois en préproduction, puis une fois en production hors des heures de travail, avec les preuves de D-071, et consigné.

**Why this priority**: le retour arrière est la mesure de secours de chaque mise en ligne ; il n'a jamais été fait par le bouton sur le serveur (runbook : « à essayer une fois »).

**Independent Test**: en préproduction, le bouton lance `rollback`, puis `deploy` de la version en service : chaque fois, `RESULT … ok`, version attendue, préproduction saine.

**Acceptance Scenarios**:

1. **Given** la préproduction active, **When** le bouton lance un retour arrière sur la préproduction, **Then** elle revient à sa version précédente après une sauvegarde vérifiée, sans toucher à la production ; un déploiement remet ensuite la version la plus récente.
2. **Given** la production, **When** la session principale lance par le bouton un retour arrière hors des heures de travail, puis le déploiement de la version en service, **Then** la sonde ne voit aucune coupure, la version change puis revient, et le relevé est écrit dans `docs/plans/current.md`.
3. **Given** une version remplacée par une migration incompatible, **When** on demande un retour vers elle, **Then** il est refusé, comme aujourd'hui, dans les deux instances.

---

### User Story 4 - Ce qui attend JP est prêt (Priority: P2)

Ce que le lot ne peut pas faire seul (accord, coût, compte de JP) est préparé jusqu'au dernier geste et listé « Pour JP » : rôle de la base en deux temps (D-070, EXC-01), verrouillage des copies de sauvegarde, domaine du client, restauration sur un serveur temporaire, choix de garder la mise en ligne automatique après la mise en production (constitution, principe V), et un serveur plus grand seulement si la mémoire relevée l'exige. Aucun coût n'est engagé, rien n'est changé sur la base réelle.

**Why this priority**: ces points conditionnent la mise en production (D-063, D-070, D-116) ; JP est rarement joignable et doit pouvoir dire oui ou non sur une procédure prête.

**Independent Test**: le rôle de base en deux temps s'applique et se défait sur une instance jetable puis en préproduction, applications en marche ; chaque autre point a sa procédure dans le runbook, avec son coût et son retour en arrière.

**Acceptance Scenarios**:

1. **Given** une instance jetable qui part d'un rôle unique, comme la production, **When** le rôle de base passe en deux temps, application en marche (premier temps : l'application se connecte avec un rôle d'exécution qui n'est pas propriétaire des tables ; second temps : ce rôle ne peut plus modifier ni effacer le journal, et un déclencheur l'interdit à tous), **Then** l'application répond sans interruption, une modification ou un effacement du journal par l'application est refusé par la base, les migrations passent toujours (rôle propriétaire), un retour arrière marche encore et chaque temps se défait.
2. **Given** la préproduction, installée avec les deux rôles, **When** une version s'y déploie, **Then** les parcours essentiels passent et une modification du journal par l'application est refusée par la base.
3. **Given** la production, **When** rien n'a été approuvé par JP, **Then** sa base n'est pas touchée ; le runbook donne les deux temps, la sauvegarde vérifiée d'abord, les contrôles et le retour en arrière de chacun.
4. **Given** le domaine du client, **When** JP le fait pointer vers le serveur, **Then** la procédure prête l'ajoute hors des heures de travail (l'aiguillage est recréé, D-071), vérifie le certificat du nouveau nom avant de l'annoncer, garde l'ancien nom joignable jusqu'à ce que JP le retire et adapte la sonde de la mise en ligne.
5. **Given** le verrouillage des copies, **When** JP choisit une option, **Then** la procédure dit ce qu'elle protège, ce qu'elle coûte, ce qu'elle change aux sauvegardes de la nuit et comment l'essayer.
6. **Given** la restauration sur un serveur temporaire, **When** JP accepte le coût, **Then** la procédure dit comment créer le serveur, restaurer depuis la copie hors du serveur, vérifier, chronométrer, puis supprimer le serveur.

---

### User Story 5 - Liste de l'effacement de la nuit à jour (Priority: P3)

La section « Effacement de la nuit » du runbook dit aussi ce que la purge efface pour les bons reçus (F3) : les bons classés sans suite depuis plus de 90 jours, avec leurs fichiers, et les fichiers restés sans bon.

**Why this priority**: signalé par le lot T2 ; une règle d'effacement doit être écrite là où JP la cherche.

**Independent Test**: la liste du runbook correspond à ce que fait la purge de nuit (code de `purge_expired` et des crochets des applications).

**Acceptance Scenarios**:

1. **Given** le runbook, **When** JP lit « Effacement de la nuit », **Then** il y trouve les bons reçus, avec leur durée (90 jours après le classement sans suite) et la ligne du journal qui en donne le nombre.

---

### Edge Cases

- Préproduction en panne (base arrêtée, disque plein) : chaque mise en ligne s'arrête avant la production. Réparer la préproduction ; en urgence, avec l'accord de JP, revenir au chemin direct le temps d'un déploiement (runbook), puis le remettre.
- Production en échec après une préproduction réussie : la production garde ou reprend sa version (comme aujourd'hui) ; la préproduction a alors une version d'avance ; le run échoue et le dit ; la fusion suivante repasse par les deux.
- Deux fusions rapprochées : un seul déploiement à la fois ; « Rien à faire » si `main` a avancé (jamais une version plus ancienne par-dessus une plus récente), en préproduction comme en production. Opération déjà en cours sur le serveur (restauration d'essai de la nuit, commande lancée à la main) : la mise en ligne s'arrête avant de rien changer (une seule opération de ce genre à la fois sur le serveur), et le run le dit ; on la relance par le bouton, ou la fusion suivante repasse par les deux étapes. Une restauration d'essai (minuterie de la nuit, personne pour la relancer) attend la fin de l'opération en cours, au plus 30 minutes ; si elle n'a pas pu commencer, elle échoue de même, alerte, et se refait (à la main, ou la semaine suivante) : revue de sécurité du lot T4.
- Retour arrière en production : la préproduction garde sa version ; le déploiement suivant remet les deux au même niveau.
- `deploy-maintenance` (migration incompatible, accord de JP) : la préproduction passe d'abord, à toute heure (aucun utilisateur) ; la production reste refusée pendant les heures de travail.
- Mémoire du serveur : la préproduction tourne avec des limites plus basses ; jamais deux remplacements en même temps ; mesure après l'installation, et serveur plus grand seulement si JP accepte le coût.
- Données fictives qui vieillissent (dates passées) : les parcours ne dépendent pas des dates ; ils créent ce dont ils ont besoin.
- Double authentification obligatoire au bureau : les parcours des rôles Direction et Bureau passent par le vrai second facteur, sans secret écrit dans le dépôt. Depuis D-863 (24.12.2026), aucun code n'est demandé en préproduction ; le second facteur est couvert par la CI.
- Journal public de GitHub : aucune adresse, aucun nom d'hôte, aucune donnée ; seulement des étapes, des nombres et des versions.
- Préproduction pas encore activée et bouton qui la vise : refus clair, rien n'est envoyé.

## Requirements *(mandatory)*

### Functional Requirements

**Préproduction (instance)**

- **FR-001**: Le serveur DOIT pouvoir porter une seconde instance de Fildeau, la préproduction, avec ses propres dossiers, base, fichiers, secrets, dépôt de sauvegarde (sur le serveur seulement), aiguillage et réseau, sans rien partager avec la production.
- **FR-002**: La préproduction DOIT n'écouter que sur l'interface locale du serveur ; elle DOIT être joignable par un tunnel SSH et par aucun port public ; elle n'a ni domaine ni certificat public.
- **FR-003**: La préproduction DOIT être déployée par la même commande et la même procédure que la production (sauvegarde vérifiée, répétition, migration, remplacement progressif, retour arrière), à partir de la même image désignée par son digest.
- **FR-004**: En préproduction, la relève de la boîte des bons, la copie hors du serveur, la restauration depuis la copie hors du serveur et la surveillance externe DOIVENT être refusées ou absentes (code 2 pour une commande refusée), sans rien changer.
- **FR-005**: Le dossier de chaque instance DOIT porter une marque qui dit ce qu'elle contient (données réelles ou fictives) ; toute commande DOIT refuser d'agir sur une instance dont la marque ne correspond pas. En préproduction, les comptes ajoutés par les testeurs NE DOIVENT bloquer ni un déploiement ni les parcours (D-869) ; seule la remise à neuf vérifie que ses comptes sont tous fictifs ; ce contrôle se fait par comptage, sans rien afficher ni écrire dans la base de la production.
- **FR-006**: La préproduction DOIT être remplie uniquement par les commandes de données fictives du dépôt ; ses comptes fictifs (tous reconnaissables à leur nom) ont des mots de passe et des seconds facteurs tirés au hasard sur le serveur, jamais écrits dans le dépôt ni dans un journal public. Ces données restent d'une version à l'autre et chaque déploiement les migre, comme en production ; seule une commande lancée à la main remet la préproduction à neuf.
- **FR-007**: La somme des limites de mémoire de ce qui peut tourner en même temps (production en plein remplacement, préproduction au repos) DOIT laisser au moins 1 Go au système du serveur ; un remplacement en préproduction et un remplacement en production ne DOIVENT jamais tourner en même temps.

**Mise en ligne en deux étapes**

- **FR-008**: Une fois la préproduction activée, chaque mise en ligne d'une version (automatique après la CI de `main`, ou par le bouton `deploy` / `deploy-maintenance`) DOIT la déployer d'abord en préproduction, puis lancer les parcours essentiels, puis seulement la déployer en production avec le même digest, sans geste humain tant que JP n'exige pas d'approbation (FR-024).
- **FR-009**: Un échec en préproduction (refus, déploiement, parcours) DOIT empêcher la mise en production de cette version et faire échouer le run avec un motif clair, sans donnée ni adresse.
- **FR-010**: Avant l'activation de la préproduction, la mise en ligne DOIT se comporter exactement comme aujourd'hui ; l'activation et la désactivation se font par un seul réglage du dépôt, sans changer de code.
- **FR-011**: Le bouton DOIT permettre de viser la préproduction seule (`deploy`, `deploy-maintenance` ou `rollback`), sans toucher à la production ; `rollback` sans cible vise la production, comme aujourd'hui ; viser la préproduction avant son activation est refusé sans rien envoyer ; aucune option ne met une version en production sans passer par la préproduction activée.
- **FR-012**: Le résumé du run DOIT donner, pour la préproduction, la ligne `RESULT` du déploiement et le résultat des parcours (étapes réussies, étape en échec), puis, pour la production, les preuves actuelles (ligne `RESULT`, sonde extérieure, contrôles).
- **FR-013**: Les règles actuelles restent : un seul déploiement à la fois ; jamais une version plus ancienne par-dessus une plus récente ; jamais de `deploy-maintenance` ni de `rollback` automatique ; migration incompatible refusée (code 10) sauf `deploy-maintenance` par le bouton ; en production, `deploy-maintenance` seulement hors des heures de travail ; en préproduction, à toute heure.

**Parcours essentiels**

- **FR-014**: Les parcours essentiels DOIVENT couvrir chaque rôle (Direction, Bureau, Technicien) : connexion réelle (sans second facteur en préproduction depuis D-863), page d'accueil du rôle, chaque lien du menu principal du rôle et les feuilles de style et scripts que ces pages chargent, au moins une écriture fictive relue ensuite, un refus attendu (un technicien n'atteint pas une page du bureau), déconnexion. Un écran ajouté au menu par un lot futur est ainsi essayé sans changer les parcours.
- **FR-015**: Les parcours DOIVENT passer par la même entrée que les utilisateurs (proxy et application de la préproduction), ne lire aucune donnée réelle et ne rien écrire dans un journal public d'autre que des noms d'étapes, des codes et des nombres.
- **FR-016**: Les parcours DOIVENT être refusés sur une instance qui contient des données réelles, quelle que soit la façon de les lancer.

**Retour arrière**

- **FR-017**: Le retour arrière par le bouton DOIT être exercé une fois en préproduction et une fois en production (hors des heures de travail, par la session principale), avec ses preuves, et consigné dans `docs/plans/current.md`.

**Ce qui attend JP**

- **FR-018**: Le passage du rôle de la base en deux temps (D-070, EXC-01) DOIT être prêt : outillage et procédure, appliqué et défait sur une instance jetable qui part d'un rôle unique ; la préproduction fonctionne avec les deux rôles dès son installation, et la commande de déploiement suit le mode écrit dans la configuration de chaque instance ; sur la base réelle seulement avec l'accord de JP, après une sauvegarde vérifiée, en deux temps, chacun avec ses contrôles et son retour en arrière, sans coupure.
- **FR-019**: Le verrouillage des copies de sauvegarde, le passage au domaine du client et la restauration sur un serveur temporaire DOIVENT avoir une procédure prête dans le runbook, avec ce qu'elle protège ou permet, son coût estimé et son retour en arrière ; rien n'est engagé sans l'accord de JP.
- **FR-020**: Le compte rendu du lot DOIT lister « Pour JP » chaque décision ou geste qui l'attend, chacun en une question à laquelle il répond par oui ou non : le domaine du client (DNS, coût) ; le rôle de la base en deux temps sur la production (D-070), qui met fin à l'exception EXC-01 (sans lui, EXC-01 reste à approuver, avec une date de réexamen) ; le verrouillage des copies de sauvegarde (D-063, coût) ; la restauration sur un serveur temporaire (coût) ; la mise en ligne automatique après la mise en production, ou l'approbation de la production (constitution, principe V ; FR-024) ; un serveur plus grand, seulement si la mémoire relevée l'exige (coût).

**Bascule et exploitation**

- **FR-021**: L'installation de la préproduction et la bascule DOIVENT être des étapes du serveur décrites dans le runbook (commandes, contrôles, retour en arrière), envoyées à la session principale par une note de relais, sans recréer de service de la production.
- **FR-022**: Le runbook DOIT dire comment ouvrir la préproduction par un tunnel SSH, comment la remettre à neuf avec des données fictives (à la main seulement), et que faire si elle bloque les mises en ligne (désactivation par le réglage du dépôt, avec l'accord de JP, le temps d'un déploiement).
- **FR-023**: La section « Effacement de la nuit » du runbook DOIT lister les bons reçus de F3 (classés sans suite depuis plus de 90 jours, avec leurs fichiers ; fichiers restés sans bon).
- **FR-024**: L'étape de la production DOIT pouvoir attendre l'approbation d'une personne désignée, par un simple réglage du dépôt, sans changer le code ; l'étape de la préproduction ne l'attend jamais. Le réglage reste éteint tant que JP ne le demande pas.

### Key Entities

- **Instance** : production (le dev partagé, données réelles) ou préproduction (données fictives) ; chacune a ses dossiers, sa base, ses secrets, son dépôt de sauvegarde, son aiguillage, son réseau et sa marque.
- **Marque de l'instance** : ce que l'instance contient (données réelles ou fictives), posée dans son dossier sur le serveur ; vérifiée par chaque commande. En préproduction, s'y ajoute, après une remise à neuf seulement, le comptage des comptes qui ne sont pas fictifs (zéro attendu).
- **Version** : une image de la CI, désignée par son digest et rattachée à un commit de `main` ; la même passe en préproduction puis en production.
- **Run de mise en ligne** : un déploiement par le bouton ou automatique, avec son résumé (préproduction, parcours, production).
- **Parcours essentiel** : une suite d'étapes par rôle (connexion, pages, écriture, refus, déconnexion), avec son résultat par étape.
- **Rôles de la base** : un rôle propriétaire (migrations, commande de déploiement) et un rôle d'exécution (application), après le passage en deux temps.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Après la bascule, 100 % des versions mises en production l'ont été après un déploiement et des parcours essentiels réussis en préproduction, avec la même version à l'identique (vérifiable dans chaque résumé de run). Seules exceptions, chacune relevée : un retour arrière par le bouton (vers la version qui était en service avant) et le chemin direct d'urgence approuvé par JP (clarification 5).
- **SC-002**: Dans 100 % des cas d'échec essayés (refus, déploiement, parcours), la production n'est pas touchée et le run le dit.
- **SC-003**: Les mises en production restent sans coupure visible : la sonde extérieure ne voit aucune erreur pendant l'opération, comme depuis D-071.
- **SC-004**: La préproduction ajoute au plus 5 minutes entre la fin de la CI de `main` et la mise en production (durée du job de la préproduction, lue dans le run).
- **SC-005**: Aucune donnée réelle en préproduction : tous les contrôles d'isolement (dossiers, base, secrets, sauvegardes, réseau, commandes refusées, marque) passent, et aucun port public ne mène à la préproduction.
- **SC-006**: Le retour arrière par le bouton a été fait au moins une fois en préproduction et une fois en production, sans coupure en production, et chaque fois relevé.
- **SC-007**: Avant la bascule, 100 % des fusions des autres lots se mettent en ligne comme aujourd'hui (aucune régression du chemin actuel).
- **SC-008**: Chaque point « Pour JP » a une procédure prête et un coût estimé ; JP peut répondre par oui ou non sans autre recherche.

## Assumptions

- Le serveur actuel (8 Go de mémoire) porte la préproduction avec des limites plus basses ; la mémoire est mesurée après l'installation. Un serveur plus grand ne serait proposé qu'avec un coût accepté par JP.
- La préproduction s'ouvre par un tunnel SSH du compte d'administration existant : aucun nouveau compte ni aucune nouvelle clé d'administration n'est créé pour y entrer. Les clés de la CI restent limitées à leur commande forcée.
- Les navigateurs utilisés (Chromium, Firefox, Edge) acceptent les cookies sécurisés de l'adresse locale ouverte par le tunnel ; à vérifier à l'installation. Un navigateur qui les refuserait ne permettrait pas d'entrer : on en prend un autre.
- Les données fictives viennent des commandes de démonstration existantes (comptes, planning, employés), complétées si un parcours en a besoin.
- La préproduction a sa propre clé de déploiement, limitée à ses commandes, et son propre environnement GitHub : elle ne peut ni toucher la production, ni contourner une approbation de la production (FR-024). La porte d'entrée du serveur accepte pour elle une commande de plus, celle des parcours.
- Jusqu'à la mise en production (décision de JP), la production reste « le dev partagé » et sa mise en ligne reste automatique (D-078). Après, la constitution (principe V : « pas de déploiement automatique en production ») demande une décision de JP : garder l'automatique après la préproduction (D-116, en modifiant la constitution) ou exiger son approbation (FR-024, un réglage).
- L'application du rôle de base en deux temps sur la base réelle, le verrouillage des copies, le domaine du client et le serveur temporaire attendent JP ; le lot les prépare et s'arrête là.
- La bascule se fait hors des heures de travail par la session principale, même si elle ne recrée aucun service de la production.
- Hors du lot : les scénarios de recette dans un navigateur, en préproduction, relèvent du lot R (T4 fournit l'instance, ses données fictives et le moyen d'y entrer) ; la mise en production elle-même (le jour où le client s'en sert comme outil officiel) est une décision de JP.
- L'horloge du serveur est à l'heure, comme l'exigent déjà les codes à usage unique des utilisateurs ; un code refusé arrête les parcours à l'étape du code, sans nouvel essai, et la production attend.
