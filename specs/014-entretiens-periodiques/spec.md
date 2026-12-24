# Feature Specification: Entretiens périodiques

**Feature Branch**: `f14-entretiens-periodiques` (lot F14 du programme complet ; dossier `specs/014-entretiens-periodiques/`)

**Created**: 2026-12-19

**Status**: Clarifiée le 19.12.2026 (cinq questions, D-250 à D-254). Rédigée en autonomie sur consigne de la session principale du 19.12.2026 (choix recommandés, consignés comme décisions « proposé (agent), à valider au premier usage »).

**Input**: Lot F14 du programme (`docs/plans/backlog.md`, section « F14 — Entretiens périodiques ») : ne plus oublier les entretiens réguliers (D-111). Règles par lieu, fréquence entièrement réglable, demande créée 30 jours avant l'échéance dans « À planifier », marquée « Entretien » ; suspension, arrêt, historique ; tâche quotidienne du serveur. Besoin B-10 de la discovery : « Pour les interventions récurrentes, je choisis : répétition entièrement personnalisable » [F50].

Contexte : rien dans Fildeau ne rappelle aujourd'hui un entretien qui revient (par exemple le détartrage d'un chauffe-eau chaque année ou le contrôle d'un adoucisseur tous les 6 mois). Le bureau saisit chaque demande à la main, dans le formulaire de la V1, et la retrouve dans « À planifier ». Les notifications existent depuis F2 (spécification 004). Les pastilles « Dépannage » (V1) et « Chantier » (F5) disent la nature d'une intervention sur les écrans. Décisions de ce lot : D-250 à D-259 (`docs/project/decisions.md`) ; menaces : TM-050 à TM-054.

Vocabulaire : « entretien » = la règle que le bureau enregistre pour un lieu (quoi faire, pour qui, à quel rythme) ; « échéance » = le jour où l'entretien est dû ; « demande d'entretien » = la demande d'intervention que Fildeau crée pour une échéance ; « délai d'avance » = le nombre de jours entre la création de la demande et l'échéance ; « bureau » = les comptes Direction et Bureau ; « tâche quotidienne » = le travail que le serveur fait chaque jour pour créer les demandes dues.

## Clarifications

### Session 2026-12-19

Consigne de la session principale du 19.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est consigné comme décision « proposé (agent), à valider au premier usage ».

- Q: Comment le bureau fixe-t-il le départ du rythme ? → A: Par la prochaine échéance, aujourd'hui ou plus tard ; toute la série se calcule depuis elle, au même jour du mois ou au dernier jour du mois quand ce jour n'existe pas (D-250).
- Q: Quand le délai d'avance est plus long que le rythme, combien de demandes d'avance Fildeau crée-t-il ? → A: Une seule : la demande d'une échéance n'est jamais créée avant l'échéance précédente (D-251).
- Q: Après une reprise ou un changement de rythme, Fildeau rattrape-t-il les échéances passées entre-temps ? → A: Non : le décompte repart du jour même ; l'arrêt est définitif et un entretien ne se supprime pas (D-252).
- Q: Le rythme change et personne ne touche « Prochaine échéance » : quand vient la visite suivante ? → A: Comptée au nouveau rythme depuis la dernière échéance servie, jamais avant aujourd'hui ; une date écrite à la main vaut toujours (D-776, recette du 22.12.2026).
- Q: Qui apparaît comme auteur d'une demande créée par Fildeau ? → A: La personne qui a enregistré l'entretien ; le journal de la demande dit qu'elle a été créée par l'entretien périodique (D-253). Aucun écran ne montre ce nom : la fiche dit « Créée automatiquement le … pour l'échéance du … » (D-779, recette du 22.12.2026).
- Q: Qui l'ouvrier appelle-t-il sur place ? → A: L'occupant du jour du logement, ou le concierge pour une partie commune, lu le jour où la demande se crée (D-779, recette du 22.12.2026).
- Q: Que devient une demande restée sans rendez-vous après son échéance ? → A: Elle passe en tête d'« À planifier » après les urgences, avec « Échéance dépassée : … » en orange, et compte parmi les échéances du tableau de bord ; aucune alerte de plus (D-780, recette du 22.12.2026).
- Q: Qui est prévenu quand Fildeau crée des demandes d'entretien, et avec combien de notifications ? → A: Chaque compte actif du bureau et de la Direction, une notification par passage de la tâche (« Entretien à planifier avant le … », ou « 3 entretiens à planifier, le premier avant le … » : D-779), « Entretien à planifier » seulement vers l'appareil, jamais aux techniciens, comme le bon reçu (D-239, D-254).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Enregistrer un entretien pour un lieu (Priority: P1)

Depuis la fiche d'un lieu du répertoire, ou depuis la liste « Entretiens », le bureau enregistre un entretien : le lieu, le demandeur (la régie, le propriétaire ou le client qui le commande), un objet court et une description, le rythme (tous les N jours, semaines, mois ou années), la prochaine échéance, une fin facultative, le délai d'avance (30 jours si rien n'est changé) et, s'il le veut, les intervenants habituels. Avant d'enregistrer, il lit le rythme en toutes lettres et les prochaines échéances.

**Why this priority**: sans entretien enregistré, rien d'autre n'existe ; c'est la « répétition entièrement personnalisable » demandée par le client [F50].

**Independent Test**: un compte du bureau fictif enregistre « Détartrage du chauffe-eau », tous les 6 mois, prochaine échéance le 31.08.2027, pour un lieu fictif ; l'entretien apparaît dans la liste avec sa prochaine échéance et le jour où la demande sera créée ; un technicien reçoit 403 en ouvrant son adresse.

**Acceptance Scenarios**:

1. **Given** un compte du bureau et un lieu du répertoire, **When** il enregistre un entretien « tous les 6 mois » dont la prochaine échéance est le 31.08.2027, **Then** la fiche de l'entretien affiche « Tous les 6 mois », les échéances 31.08.2027, 29.02.2028 et 31.08.2028, et « Demande prévue le 01.08.2027 ».
2. **Given** le formulaire d'un nouvel entretien, **When** le bureau saisit un rythme de 0, une prochaine échéance passée, une fin avant la prochaine échéance ou un délai d'avance de 400 jours, **Then** l'entretien n'est pas enregistré et chaque erreur est dite en français simple, à côté du champ concerné.
3. **Given** un technicien connecté, **When** il ouvre la liste, la fiche, le formulaire ou une action d'un entretien, **Then** il reçoit un refus (403) et ne voit rien de l'entretien.

---

### User Story 2 - Recevoir la demande à temps, une seule fois (Priority: P1)

Chaque jour, le serveur regarde les entretiens. Quand le jour de création d'une échéance arrive (30 jours avant, par défaut), Fildeau crée la demande, exactement comme si le bureau l'avait saisie : même numérotation, mêmes contrôles, même journal. Elle arrive dans « À planifier », marquée « Entretien », avec son échéance, et le bureau est prévenu par une notification « Entretien à planifier ».

**Why this priority**: c'est le but du lot (ne plus oublier un entretien) et son critère d'acceptation : une seule demande par échéance, au bon jour, même si la tâche tourne deux fois, et des échéances qui ne glissent pas.

**Independent Test**: sur un calendrier simulé de trois ans, la tâche tourne deux fois chaque jour pour un entretien « tous les 6 mois » depuis le 31.08.2027 ; elle crée exactement six demandes, chacune 30 jours avant les échéances 31.08, 29.02 (année bissextile) ou 28.02, puis 31.08, et aucune en double.

**Acceptance Scenarios**:

1. **Given** un entretien actif dont l'échéance est le 31.08.2027 avec un délai de 30 jours, **When** la tâche tourne le 01.08.2027, **Then** une demande « À planifier », marquée « Entretien », avec l'objet, la description, le lieu et le demandeur de l'entretien et l'échéance 31.08.2027, est créée, et le bureau reçoit « Entretien à planifier ».
2. **Given** la même journée, **When** la tâche tourne une deuxième fois, ou deux fois en même temps, **Then** aucune autre demande n'est créée et aucune autre notification n'est envoyée.
3. **Given** un entretien « tous les mois » dont la prochaine échéance est le 31.01.2027, **When** les demandes des échéances suivantes sont créées, **Then** les échéances sont 28.02, 31.03, 30.04 et 31.05.2027 : chacune se calcule depuis la première échéance, jamais depuis une échéance déjà raccourcie.
4. **Given** un entretien « tous les ans » dont la prochaine échéance est le 29.02.2028, **When** les échéances suivantes arrivent, **Then** elles tombent le 28.02.2029, 28.02.2030, 28.02.2031 puis le 29.02.2032.
5. **Given** un serveur arrêté du 30.07 au 03.08.2027, **When** la tâche tourne le 04.08.2027, **Then** la demande de l'échéance du 31.08.2027 est créée ce jour-là, une seule fois.

---

### User Story 3 - Suspendre, reprendre, modifier ou arrêter un entretien (Priority: P2)

Le bureau suspend un entretien (par exemple pendant des travaux dans l'immeuble) : aucune demande n'est créée tant qu'il est suspendu. Il le reprend : le décompte repart du jour de la reprise, sans rattraper les échéances passées pendant la suspension. Il modifie un entretien (texte, demandeur, rythme, prochaine échéance, fin, délai, intervenants) : les demandes déjà créées ne changent pas. Il arrête un entretien pour de bon : plus aucune demande, l'entretien reste lisible avec son historique.

**Why this priority**: un entretien change dans la vie d'un immeuble (contrat repris, appareil remplacé) ; sans ces actions, le bureau devrait laisser filer de fausses demandes.

**Independent Test**: un entretien suspendu ne crée rien les jours où son échéance arrive ; repris, il crée la demande de l'échéance suivante seulement ; arrêté, il ne crée plus rien et ses boutons d'action disparaissent.

**Acceptance Scenarios**:

1. **Given** un entretien actif suspendu le 10.07.2027 dont l'échéance est le 31.08.2027, **When** la tâche tourne du 10.07 au 15.09.2027, **Then** aucune demande n'est créée.
2. **Given** cet entretien repris le 15.09.2027, **When** la tâche tourne ensuite, **Then** la demande de l'échéance du 29.02.2028 est créée le 30.01.2028, et aucune pour le 31.08.2027.
3. **Given** un entretien dont la demande de l'échéance du 31.08.2027 existe déjà, **When** le bureau change le rythme en « tous les 3 mois » avec la prochaine échéance au 30.11.2027, **Then** la demande existante ne change pas et la suivante est créée pour le 30.11.2027.
4. **Given** un entretien actif, **When** un compte du bureau l'arrête après confirmation, **Then** il passe « Arrêté », ne crée plus aucune demande, ne peut plus être modifié ni repris, et les demandes déjà créées restent telles quelles.

---

### User Story 4 - Retrouver l'historique (Priority: P2)

La fiche d'un entretien montre les demandes créées (échéance, jour de création, numéro avec un lien, statut actuel) et le journal de l'entretien : création, modifications (champs changés), suspensions, reprises, arrêt, avec qui et quand. La fiche d'une demande d'entretien, au bureau, rappelle l'entretien et l'échéance, avec un lien vers l'entretien.

**Why this priority**: le bureau doit pouvoir répondre à « l'entretien de cet immeuble a-t-il été fait, et quand ? » sans chercher.

**Independent Test**: après deux demandes créées, une modification et une suspension, la fiche de l'entretien montre deux demandes et trois lignes de journal en plus de la création, dans l'ordre, avec leurs auteurs.

**Acceptance Scenarios**:

1. **Given** un entretien dont deux demandes ont été créées, **When** le bureau ouvre sa fiche, **Then** il voit les deux demandes, la plus récente en premier, avec leur échéance, leur jour de création, leur numéro (lien vers la demande) et leur statut actuel.
2. **Given** une demande d'entretien, **When** le bureau ouvre sa fiche, **Then** il lit « Entretien périodique », l'objet de l'entretien, l'échéance et un lien vers l'entretien.

---

### User Story 5 - Reconnaître un entretien sur tous les écrans (Priority: P2)

Une demande d'entretien porte la pastille « Entretien », dans la même famille que « Dépannage » et « Chantier » : au tableau de bord, dans « À planifier », au planning, à l'accueil du téléphone et sur la fiche du terrain. Le technicien voit « Entretien » sur ses interventions planifiées, jamais un prix, une facturation ni « à facturer », et jamais les pages des entretiens.

**Why this priority**: le bureau et le terrain doivent savoir d'un coup d'œil qu'il s'agit d'un entretien prévu, pas d'un dépannage.

**Independent Test**: une demande d'entretien planifiée pour un technicien montre « Entretien » sur les cinq écrans, de 320 px à l'écran du bureau ; la page du technicien ne contient ni « CHF », ni « Prix », ni « factur ».

**Acceptance Scenarios**:

1. **Given** une demande d'entretien « À planifier », **When** le bureau ouvre le tableau de bord ou « À planifier », **Then** elle porte « Entretien » à la place de « Dépannage ».
2. **Given** une demande d'entretien planifiée pour Lou F., **When** Lou ouvre l'accueil du téléphone, son planning ou la fiche, **Then** la carte et la fiche disent « Entretien » ; aucun prix ni mot de facturation n'apparaît, à 320 px comme sur un grand écran.

---

### User Story 6 - Voir tous les entretiens (Priority: P3)

Le bureau ouvre « Entretiens » dans la rubrique « Demandes » : une rangée par entretien (objet, lieu, rythme, prochaine échéance ou état), triées par prochaine échéance, avec un filtre « Actifs », « Suspendus », « Arrêtés et terminés ». La fiche d'un lieu du répertoire montre ses entretiens et le bouton « Ajouter un entretien ».

**Why this priority**: utile dès qu'il y a plusieurs entretiens, mais les histoires 1 à 5 suffisent pour en enregistrer et en recevoir.

**Independent Test**: avec trois entretiens (un actif, un suspendu, un arrêté), la liste montre l'actif par défaut, chaque filtre montre le sien, et la fiche du lieu montre ceux du lieu.

**Acceptance Scenarios**:

1. **Given** trois entretiens dans trois états, **When** le bureau ouvre « Entretiens », **Then** il voit les entretiens actifs, la prochaine échéance la plus proche en premier, et chaque filtre montre les entretiens de son état.
2. **Given** un lieu qui a deux entretiens, **When** le bureau ouvre sa fiche dans le répertoire, **Then** il voit les deux entretiens et « Ajouter un entretien », qui ouvre le formulaire avec ce lieu déjà choisi.

---

### Edge Cases

- Prochaine échéance proche : si le jour de création est déjà passé quand le bureau enregistre l'entretien (par exemple échéance dans 10 jours), la demande est créée par la tâche suivante, avec son échéance réelle.
- Délai d'avance plus long que le rythme (par exemple toutes les 2 semaines avec 30 jours) : la demande d'une échéance n'est jamais créée avant l'échéance précédente ; il n'y a donc jamais plus d'une demande d'avance pour un entretien.
- Fin facultative : aucune demande pour une échéance après la fin ; quand la dernière échéance est servie, l'entretien s'affiche « Terminé ».
- Demande d'entretien annulée, ou planifiée puis terminée : l'échéance reste servie, aucune nouvelle demande n'est créée pour elle ; l'échéance suivante suit son cours.
- Demande qui ne peut pas être créée (erreur inattendue au moment de la création ; un lieu ou un demandeur liés à un entretien ne peuvent pas être retirés du répertoire) : l'entretien le note dans son journal, le bureau est prévenu une fois et la tâche réessaie le lendemain ; les autres entretiens ne sont pas touchés.
- Personne qui a enregistré l'entretien désactivée depuis : les demandes continuent d'être créées.
- Modification ou suspension pendant que la tâche tourne : l'une passe avant l'autre, jamais un mélange ; une échéance n'a jamais deux demandes.
- Une erreur sur un entretien n'empêche pas les autres ; la tâche le signale dans le journal du serveur et il est repris le lendemain.
- Tâche lancée à une autre heure, ou au changement d'heure : seul le jour calendaire suisse compte.
- Technicien ou compte non connecté : aucune page, aucune action des entretiens.
- Deux personnes du bureau modifient ou suspendent le même entretien en même temps : la seconde est prévenue que l'entretien vient de changer et rien n'est écrasé.
- Page de maintenance du serveur à l'heure de la tâche (intervention prévue hors des heures de travail) : le passage est sauté ; les demandes dues sont créées au passage du lendemain.
- Retour arrière vers une version d'avant ce lot : rien n'est perdu ; le temps du retour, les demandes d'entretien s'affichent « Dépannage », les notifications des nouveaux types « Notification » sans lien, et la tâche du serveur répond « absent » sans rien créer (aucun geste de plus) ; les demandes dues sont créées au premier passage après la remise en ligne.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Le bureau DOIT pouvoir enregistrer un entretien avec : un lieu du répertoire et un demandeur (obligatoires), un objet court et une description (obligatoires, mêmes limites que la demande de la V1), un rythme (un nombre de 1 à 999 et une unité : jours, semaines, mois ou années), une prochaine échéance (aujourd'hui ou plus tard), une fin facultative (pas avant la prochaine échéance), un délai d'avance de 0 à 365 jours (30 par défaut ; à l'écran « Créer la demande combien de jours avant ? », relecture du vrai Safari d'iPhone R-94, 22.12.2026) et des intervenants habituels facultatifs.
- **FR-002**: Le formulaire et la fiche DOIVENT montrer le rythme en toutes lettres (par exemple « Tous les 6 mois », « Toutes les 2 semaines », « Tous les ans »), les trois prochaines échéances et le jour de création de la prochaine demande.
- **FR-003**: Chaque échéance DOIT se calculer depuis la première échéance de la série, en ajoutant k fois le rythme ; pour les mois et les années, au même jour du mois, ou au dernier jour du mois quand ce jour n'existe pas (31 → 30, 29 ou 28 ; 29 février → 28 février les années non bissextiles), sans jamais partir d'une échéance déjà raccourcie.
- **FR-004**: La demande d'une échéance DOIT être créée le jour « échéance moins délai d'avance », mais jamais avant l'échéance précédente de la série.
- **FR-005**: Chaque jour, la tâche DOIT créer, pour chaque entretien actif, une demande pour chaque échéance dont le jour de création est arrivé, qui n'est pas avant le jour où l'entretien a commencé ou repris son décompte, qui n'est pas après la fin, et qui n'a pas encore de demande. Une échéance DOIT recevoir au plus une demande, même si la tâche tourne plusieurs fois ou en même temps ; une échéance en retard (tâche arrêtée quelques jours) reçoit sa demande au passage suivant. Un passage crée au plus 50 demandes pour un même entretien ; le reste attend le passage suivant.
- **FR-006**: La demande DOIT être créée par le même service que celle saisie par le bureau (mêmes contrôles, même numérotation, même journal), au statut « À planifier », de priorité normale, de nature « Entretien », avec l'objet, la description, le lieu et le demandeur de l'entretien au moment de la création, et son échéance ; son contact sur place est l'occupant du jour du logement (D-777), ou le concierge de l'immeuble pour une partie commune, s'ils sont connus, et le formulaire de l'entretien le dit sous « Lieu » (D-779). Son auteur est la personne qui a enregistré l'entretien, même désactivée depuis, mais la fiche dit « Créée automatiquement le … pour l'échéance du … » et le journal « Système », jamais ce nom ; le journal de la demande dit qu'elle a été créée par l'entretien périodique. Modifier l'entretien ensuite ne change pas les demandes déjà créées.
- **FR-007**: Chaque passage de la tâche qui crée au moins une demande DOIT prévenir chaque compte actif du bureau et de la Direction par une seule notification « Entretien à planifier » : « Entretien à planifier avant le <échéance> », sous l'objet de la demande et avec un lien vers elle, quand il y en a une ; « n entretiens à planifier, le premier avant le <échéance> » avec un lien vers « À planifier » sinon (D-779) ; dans la cloche et sur les appareils selon les réglages de chacun, l'appareil ne recevant que « Entretien à planifier » (ni objet, ni lieu). Un technicien ne la reçoit jamais.
- **FR-008**: Le bureau DOIT pouvoir suspendre un entretien actif et reprendre un entretien suspendu ; pendant la suspension, aucune demande n'est créée ; à la reprise, le décompte repart du jour de la reprise, sans rattraper les échéances passées.
- **FR-009**: Le bureau DOIT pouvoir modifier un entretien actif ou suspendu ; changer le rythme ou la prochaine échéance demande une prochaine échéance d'aujourd'hui ou plus tard (une date passée est refusée avec la même phrase dans l'aperçu et sous le champ, D-776), et le décompte repart du jour de la modification ; quand le rythme change et que la prochaine échéance n'a pas été changée à la main, elle se recompte depuis la dernière échéance servie (10.01.2027 et « tous les 3 mois » : 10.04.2027), jamais avant aujourd'hui, dans le champ et dans l'aperçu pendant la frappe, et l'enregistrement la dit (D-776) ; les demandes déjà créées ne changent pas.
- **FR-010**: Le bureau DOIT pouvoir arrêter un entretien, après confirmation ; un entretien arrêté ne crée plus de demande, ne se modifie plus, ne se reprend plus, et reste lisible avec son historique. Un entretien ne se supprime pas.
- **FR-011**: La fiche d'un entretien DOIT montrer les demandes créées (échéance, jour de création, numéro avec un lien, statut actuel, la plus récente en premier) et le journal de l'entretien (création, modifications avec les champs changés, suspension, reprise, arrêt, demande non créée), avec l'auteur et l'heure.
- **FR-012**: La fiche d'une demande d'entretien DOIT montrer au bureau « Entretien périodique », l'objet de l'entretien, l'échéance (« Échéance le 31.08.2027 ») et un lien vers l'entretien.
- **FR-013**: Une demande d'entretien DOIT porter la pastille « Entretien », dans la même famille que « Dépannage » et « Chantier », partout où la nature d'une intervention s'affiche : tableau de bord, « À planifier », liste des demandes, fiche, planning, accueil du téléphone et fiche du terrain. Dans « À planifier », la rangée d'une demande d'entretien dit aussi son échéance (« Échéance le 31.08.2027 »). Une fois l'échéance passée sans rendez-vous, la rangée et la fiche disent « Échéance dépassée : 31.08.2027 » en orange, la rangée passe après les urgences et avant toutes les autres, et le tableau de bord la compte parmi ses échéances ; « Planifier » montre l'échéance au-dessus des jours et dit quand le jour choisi est après, sans rien empêcher (D-780).
- **FR-014**: La liste « Entretiens » DOIT montrer au bureau une rangée par entretien (objet, lieu, rythme, prochaine échéance ou état), triée par prochaine échéance, filtrable par état (actifs par défaut, suspendus, arrêtés) ; un entretien « Terminé » (plus d'échéance avant sa fin) DOIT être compté et listé avec les arrêtés, plus parmi les actifs (D-776) ; un entretien actif dont la demande n'a pas pu être créée, ou dont le jour de création est passé d'au moins un jour sans demande, y est signalé « Demande en retard » ; elle DOIT être accessible depuis la rubrique « Demandes » ; la fiche d'un lieu DOIT montrer ses entretiens et « Ajouter un entretien ».
- **FR-015**: Toutes les pages et actions des entretiens DOIVENT être réservées au bureau (Direction et Bureau), contrôlées par le serveur : un technicien reçoit un refus (403), un visiteur non connecté est renvoyé à la connexion. Aucun écran du technicien ne montre de prix, de facturation ni « à facturer », y compris pour une demande d'entretien.
- **FR-016**: Les intervenants habituels d'un entretien DOIVENT être proposés, déjà cochés, quand le bureau planifie une demande de cet entretien qui n'a encore aucun intervenant ; seuls les comptes actifs du terrain sont proposés ; le bureau reste libre de les changer.
- **FR-017**: La tâche DOIT écrire un résumé d'une ligne dans le journal du serveur, avec des nombres seulement (demandes créées, échéances reportées au passage suivant, entretiens en erreur), sans objet, lieu, demandeur ni description ; elle DOIT finir en échec quand un entretien n'a pas pu être traité, et la surveillance du serveur DOIT alerter quand la dernière passe compte une erreur ou date de plus de 26 heures ; une erreur sur un entretien ne bloque pas les autres.
- **FR-018**: Une demande qui ne peut pas être créée (erreur au moment de la création) DOIT être notée dans le journal de l'entretien, une fois par échéance, et signalée au bureau par une seule notification par passage pour les nouveaux échecs (« Entretien non créé : <objet> », ou « n entretiens non créés », lien vers la liste des entretiens, où chacun est signalé « Demande en retard » ; « Entretien non créé » seulement vers l'appareil) ; la tâche réessaie chaque jour tant que l'échéance n'est pas servie.
- **FR-019**: Les écrans des entretiens DOIVENT être utilisables au clavier et avec un lecteur d'écran : chaque champ a son étiquette, chaque erreur est liée à son champ, l'aperçu du rythme est annoncé quand il change, la pastille « Entretien » et les états sont écrits en toutes lettres (jamais la couleur seule), de 320 px à l'écran du bureau.

### Key Entities *(include if feature involves data)*

- **Entretien** : ce que le bureau enregistre pour un lieu. Lieu, demandeur, objet, description, rythme (nombre et unité), première échéance de la série, fin facultative, délai d'avance, intervenants habituels, état (actif, suspendu, arrêté), jour à partir duquel le décompte compte, auteur, dates de création et de modification.
- **Échéance servie** : le lien entre un entretien, une échéance et la demande créée pour elle (avec le jour de création). Une échéance d'un entretien n'en a qu'une.
- **Journal de l'entretien** : les événements d'un entretien (création, modification et champs changés, suspension, reprise, arrêt, demande non créée), avec l'auteur et l'heure ; il ne se modifie pas.
- **Demande d'intervention** (existante, V1) : reçoit sa nature (« Dépannage » ou « Entretien ») et, pour un entretien, son échéance.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Sur un calendrier simulé de trois ans, avec la tâche lancée deux fois par jour, un entretien « tous les 6 mois » depuis le 31.08 crée exactement 6 demandes, chacune le jour prévu, avec des échéances qui ne glissent pas ; aucune demande en double (0 sur 6).
- **SC-002**: 100 % des adresses des entretiens refusent l'accès à un technicien (403), chaque adresse étant essayée par un test.
- **SC-003**: Un compte du bureau enregistre un entretien en moins de 2 minutes et voit ses trois prochaines échéances avant d'enregistrer.
- **SC-004**: Une demande d'entretien se reconnaît à sa pastille « Entretien » sur les 5 écrans visés (tableau de bord, « À planifier », planning, accueil du téléphone, fiche du terrain), de 320 px à l'écran du bureau.
- **SC-005**: La tâche quotidienne traite 500 entretiens actifs, dont 50 avec une demande à créer, en moins d'une minute sur la base de test.
- **SC-006**: Aucun écran du technicien ne contient de prix, de facturation ni « à facturer » pour une demande d'entretien (contrôles négatifs automatiques).
- **SC-007**: La mise en ligne et un retour arrière se font sans interrompre personne : la version précédente continue de fonctionner avec les nouvelles données.

## Assumptions

- Un lieu peut avoir plusieurs entretiens (par exemple le chauffe-eau et l'adoucisseur). Chaque entretien dit lui-même qui le commande (le demandeur) ; la facturation reste celle d'une demande ordinaire, au bureau.
- La demande créée n'a ni date ni intervenant : la planification reste au bureau, depuis « À planifier ». Elle n'a pas non plus de contact sur place, de destinataire de facture autre que le demandeur, ni de numéro de bon : le bureau les ajoute au besoin avec « Modifier », comme pour toute demande.
- Les entretiens, leurs échéances servies et leur journal sont gardés comme les demandes, sans effacement automatique.
- Tant que le minuteur n'est pas posé sur le serveur, aucune demande n'est créée ; la liste le montre par « Demande en retard » dès le lendemain du jour de création prévu.
- Pas de rattrapage : aucune demande pour une échéance d'avant l'enregistrement de l'entretien, d'avant une reprise ou d'avant un changement de rythme. Une prochaine échéance passée n'est pas acceptée.
- La tâche tourne une fois par jour, à 7 h, heure suisse ; elle peut tourner plus souvent sans effet de plus. Son minuteur sur le serveur est posé par la personne qui gère Fildeau (étape serveur).
- Aucun contrat d'entretien, aucun prix, aucune facturation automatique dans ce lot.
- Les notifications sont celles de F2 (cloche, appareils, réglages de chacun).
- Le look suit les maquettes : aucune maquette ne montre les entretiens ; les rangées suivent la liste « Employés » (s1-16), les cartes le style des cartes du téléphone, la pastille la famille « Dépannage » et « Chantier ».
- Les décisions D-250 à D-259 sont proposées par l'agent et à valider par le client au premier usage.

## Questions pour le client

- Le délai de 30 jours convient-il, ou faut-il un autre délai par défaut ?
- Faut-il des entretiens saisonniers (par exemple seulement en été) ou un nombre de fois plutôt qu'une date de fin ?
- Les contrats d'entretien ont-ils un prix fixe à reprendre plus tard dans la facturation (hors de ce lot) ?
