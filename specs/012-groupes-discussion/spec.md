# Feature Specification: Groupes de discussion

**Feature Branch**: `f10-groupes-discussion` (lot F10 du programme complet ; dossier `specs/012-groupes-discussion/`)

**Created**: 2026-12-19

**Status**: Clarifiée le 19.12.2026 (cinq questions, D-230 à D-238) ; plan, tâches et analyse faits ; revue technique du plan faite (R1 à R10) et liste de contrôle « sécurité et fiabilité » relue. Rédigée en autonomie sur consigne de la session principale du 19.12.2026 (choix recommandés, consignés comme décisions « proposé (agent), à valider au premier usage »).

**Input**: Lot F10 du programme (`docs/plans/backlog.md`, section « F10 — Groupes de discussion ») : remplacer les groupes de messagerie, dans l'application (D-107). Groupes et membres choisis par le Bureau ou la Direction ; messages texte, photos et documents ; notification à chaque message, coupée par groupe au choix de chacun ; nombre de non-lus au menu et sur la tuile de l'« Accès rapide » du téléphone (D-119) ; message retiré par son auteur ; groupe archivé par la Direction ; conversation ouverte rafraîchie toutes les 15 s environ. Besoin B-54 de la discovery : « Rajoute Groupe Discutions » [F220] ; « pour tout ce qui est discussion dans les groupes, j'aimerais qu'on reçoive des notifications à chaque fois » [F227] ; dans l'entretien [E], le groupe « secrétariat » sert aussi de classeur (plans, photos) et de pense-bête.

Contexte : aujourd'hui, l'entreprise échange dans des groupes WhatsApp personnels (secrétariat, bons de travaux, chantiers, sous-traitants). Le menu final de la maquette approuvée (s1-16) contient « Groupes de discussion » ; depuis C1, cette rubrique ouvre une page « Bientôt » (D-144), au menu du bureau comme à celui du téléphone, et dans l'« Accès rapide » du téléphone. Les notifications existent depuis F2 (spécification 004) : cloche, notifications des appareils, une seule façon de créer une notification. Décisions de ce lot : D-230 à D-239 (`docs/project/decisions.md`) ; menaces : TM-035 à TM-039.

Vocabulaire : « groupe » = un groupe de discussion ; « membre » = une personne qui en fait partie ; « bureau » = les comptes Direction et Bureau ; « message » = ce qu'un membre écrit ou envoie (texte, photos, documents) ; « ligne d'information » = ce que Fildeau écrit lui-même dans la conversation (par exemple « Camille R. a ajouté Lou F. »).

## Clarifications

### Session 2026-12-19

Consigne de la session principale du 19.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est consigné comme décision « proposé (agent), à valider au premier usage ».

- Q: La Direction voit-elle les groupes dont elle n'est pas membre ? → A: Elle voit la liste de tous les groupes (nom, membres, date du dernier message, jamais les messages) et peut s'y ajouter ou en gérer les membres ; son ajout s'écrit dans la conversation, comme tout changement de membres. Pour lire et écrire, il faut être membre, Direction comprise (D-230).
- Q: Un nouveau membre voit-il les messages écrits avant son arrivée ? → A: Oui, toute la conversation (le groupe sert aussi de classeur : plans, photos [E]) ; les messages d'avant son arrivée ne comptent pas comme non lus (D-230).
- Q: Jusqu'à quand l'auteur peut-il retirer un message ? → A: À tout moment, tant que le groupe est actif (D-107) ; texte et fichiers sont effacés pour de bon ; personne d'autre, Direction comprise, ne retire le message d'un autre (D-232).
- Q: Combien de lignes un groupe met-il dans la cloche ? → A: Une seule par groupe tant qu'elle n'est pas lue (« n nouveaux messages »), remise en haut à chaque message ; l'appareil, lui, est prévenu à chaque message (D-235).
- Q: Que montre la notification sur l'écran du téléphone ? → A: « Nouveau message » seulement : ni nom du groupe (il peut contenir une adresse), ni auteur, ni texte, comme la règle de F2 (le type seulement) ; le toucher ouvre la conversation. À revoir avec le client (« Questions pour le client ») (D-235).

### Session 2026-12-22 (lot L6)

- Q: Que deviennent les groupes d'un compte qui quitte le Bureau ou la Direction ? → A: La Direction décide, groupe par groupe, dès qu'elle enregistre le nouveau rôle : Fildeau ne sait pas quels groupes concernent encore la personne, et la retirer de tous lui ferait perdre ceux de son équipe (FR-031, D-549).

### Session 2026-12-22 (lot L7)

Demandes du client relevées par la recette finale (`couverture-demandes.md`, K4 et K5 ; plan des manques, rang 19) : elles tranchent la question « Faut-il pouvoir envoyer des vidéos ? » et lèvent l'exclusion des réactions (D-107). L'agent du lot L7 applique l'option recommandée sans attendre ; chaque choix est consigné comme décision « proposé (agent), à valider au premier usage ».

- Q: Quelles vidéos un membre peut-il envoyer ? → A: Celles de la rubrique « Documents » : MP4 et MOV, 50 Mo au plus chacune, structure vérifiée sans rien décoder, extension conforme au contenu ; toujours 10 fichiers au plus par message, et 200 Mo au plus par envoi ; la vidéo est gardée telle quelle et se lit dans la conversation (D-510).
- Q: Qui met un pouce, et sur quoi ? → A: Un membre, un seul pouce par message d'un autre membre, qu'il retire d'un second appui ; ni sur ses propres messages, ni sur une ligne d'information, ni sur un message retiré ; un groupe archivé reste en lecture seule ; chacun voit le nombre de pouces et qui les a mis (D-511).
- Q: Un pouce prévient-il quelqu'un ? → A: Non : ni notification, ni non-lu, ni ligne au journal, et l'ordre des groupes ne change pas ; les autres membres le voient au rafraîchissement suivant de leur conversation (D-511).
- Q: Que charge le navigateur avant qu'on lance une vidéo, et que voit-on d'un pouce au téléphone ? → A: Revue technique du 22.12.2026 (plan-eng-review ; décisions automatiques de la revue, à valider au premier usage) : rien n'est chargé avant la lecture (D-515) ; les tailles sont vérifiées par la page avant l'envoi (D-516) ; sous la bulle, deux noms au plus sont écrits, un pouce qui échoue ne ferme jamais la conversation et un rafraîchissement plus ancien qu'un appui ne le défait pas (D-517) ; une seule règle des vidéos, dans le socle, pour « Documents » et les groupes (D-518).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Créer un groupe et choisir ses membres (Priority: P1)

Le bureau crée un groupe (par exemple « Secrétariat », « Bons de travaux », un chantier), lui donne un nom et choisit ses membres parmi les comptes actifs. Il peut ensuite le renommer, ajouter ou retirer des membres. Chaque changement de membres s'écrit dans la conversation, pour que tout le monde le voie.

**Why this priority**: sans groupe, rien d'autre n'existe ; c'est le bureau qui organise les échanges aujourd'hui dans WhatsApp [E].

**Independent Test**: un compte du bureau fictif crée « Secrétariat » avec deux techniciens ; ils le voient dans leur liste ; un troisième technicien ne le voit pas et reçoit 403 en ouvrant son adresse.

**Acceptance Scenarios**:

1. **Given** un compte du bureau, **When** il crée le groupe « Secrétariat » avec Lou et Noé, **Then** le groupe apparaît dans la liste des trois personnes, et la conversation commence par « Camille R. a créé le groupe ».
2. **Given** un groupe actif, **When** un membre du bureau ajoute Sami, **Then** Sami voit le groupe et ses messages passés, reçoit une notification « Ajout à un groupe », et la conversation montre « Camille R. a ajouté Sami E. ».
3. **Given** un groupe actif, **When** un membre du bureau retire Lou, **Then** Lou ne voit plus le groupe et reçoit 403 sur toutes ses adresses ; la conversation montre « Camille R. a retiré Lou F. ».
4. **Given** un technicien, **When** il ouvre la page de création d'un groupe ou celle de ses membres, **Then** il reçoit 403.
5. **Given** un nom déjà pris par un autre groupe actif, **When** le bureau l'utilise, **Then** Fildeau le refuse avec un message clair.
6. **Given** la Direction, qui n'est pas membre du groupe « Bons de travaux », **When** elle ouvre « Tous les groupes », **Then** elle voit son nom et ses membres, sans aucun message ; la conversation lui répond 403 ; quand elle s'ajoute, la conversation montre « Camille R. a rejoint le groupe » et elle peut lire et écrire.

---

### User Story 2 - Écrire et lire dans un groupe (Priority: P1)

Chaque membre lit la conversation et y écrit : du texte, des photos prises avec le téléphone, des documents (PDF). La conversation ouverte se met à jour toute seule, sans recharger la page.

**Why this priority**: c'est l'usage quotidien qui remplace WhatsApp ; le classeur de plans et de photos du secrétariat en dépend [E].

**Independent Test**: deux navigateurs fictifs ouvrent le même groupe ; l'un envoie un texte puis une photo ; l'autre les voit apparaître en moins de 20 s sans rien toucher.

**Acceptance Scenarios**:

1. **Given** un membre dans la conversation, **When** il écrit un texte et touche « Envoyer », **Then** son message apparaît aussitôt en bas, avec l'heure.
2. **Given** un membre au téléphone, **When** il ajoute trois photos et un PDF avec ou sans texte, **Then** le message montre les photos en vignettes (ouvertes en grand au toucher) et le PDF avec son nom et sa taille.
3. **Given** un fichier refusé (type inconnu, trop gros, photo HEIC), **When** il l'envoie, **Then** rien n'est envoyé, un message en français explique quoi faire et le texte saisi reste dans le champ.
4. **Given** deux membres sur la conversation ouverte, **When** l'un envoie un message, **Then** l'autre le voit apparaître en 20 s au plus, sans rechargement et sans perdre ce qu'il est en train d'écrire.
5. **Given** un groupe de 1 000 messages, **When** un membre l'ouvre, **Then** les derniers messages s'affichent rapidement et « Messages précédents » charge les plus anciens par paquets.
6. **Given** un texte qui contient une adresse web, **When** il s'affiche, **Then** l'adresse est un lien ; tout autre code (balises, script) s'affiche comme du texte.
7. **Given** trois photos choisies au téléphone, **When** le membre regarde avant d'envoyer, **Then** il voit chaque photo en vignette et peut en retirer une seule, sans perdre son texte ni les autres (R53-3, D-703).
8. **Given** dix messages non lus, **When** le membre ouvre la conversation, **Then** il arrive sous une ligne « Nouveaux messages », posée devant le premier d'entre eux (R40-2, D-706).

---

### User Story 3 - Être prévenu de chaque message (Priority: P1)

Chaque membre est prévenu de chaque nouveau message (cloche et notification de l'appareil), sauf pour les groupes dont il a coupé les notifications. Le nombre de messages non lus se voit au menu, sur la tuile « Groupes de discussion » de l'accueil du téléphone et sur chaque groupe de la liste.

**Why this priority**: demandé explicitement par le client [F227] ; c'est ce qui permet d'abandonner WhatsApp.

**Independent Test**: un message envoyé dans un groupe de trois membres crée une notification pour chacun des deux autres et met « 1 » sur leur menu ; un membre qui a coupé les notifications du groupe n'en reçoit pas, mais voit « 1 » au menu.

**Acceptance Scenarios**:

1. **Given** un groupe de trois membres, **When** Lou envoie un message, **Then** les deux autres reçoivent une notification (cloche et appareil), Lou non.
2. **Given** plusieurs messages non lus dans un même groupe, **When** la cloche s'ouvre, **Then** elle montre une seule ligne pour ce groupe (« 3 nouveaux messages »), qui ouvre la conversation.
3. **Given** un membre qui a coupé les notifications du groupe, **When** un message arrive, **Then** il ne reçoit aucune notification, mais le nombre de non-lus augmente au menu et sur le groupe.
4. **Given** un membre qui a la conversation ouverte à l'écran, **When** un message arrive, **Then** il le voit apparaître, sans notification, et rien ne reste « non lu ».
5. **Given** des messages non lus, **When** le membre ouvre la conversation, **Then** la pastille du menu, celle de la tuile et celle du groupe baissent d'autant, et sa ligne de cloche pour ce groupe passe en « lue ».

---

### User Story 4 - Retirer son message (Priority: P2)

L'auteur d'un message peut le retirer s'il s'est trompé (mauvais groupe, mauvaise photo) ; les autres voient « Message retiré ».

**Why this priority**: une photo envoyée par erreur doit pouvoir disparaître ; utile mais moins fréquent.

**Independent Test**: un membre retire son message avec une photo ; tous voient « Message retiré » à sa place ; la photo n'est plus servie (404) et son fichier n'existe plus.

**Acceptance Scenarios**:

1. **Given** son propre message dans un groupe actif, **When** l'auteur touche « Retirer » et confirme, **Then** le message devient « Message retiré » pour tous (au plus tard au rafraîchissement suivant), son texte et ses fichiers sont effacés.
2. **Given** le message d'un autre, **When** un membre tente de le retirer, **Then** il reçoit 403.

---

### User Story 5 - Archiver un groupe (Priority: P2)

La Direction archive un groupe qui ne sert plus (un chantier terminé) : il reste lisible par ses membres, mais plus personne n'y écrit. Elle peut le réactiver.

**Why this priority**: évite l'accumulation de groupes actifs sans rien effacer.

**Independent Test**: la Direction archive un groupe ; ses membres le voient sous « Groupes archivés », sans zone d'écriture ; un envoi forcé est refusé.

**Acceptance Scenarios**:

1. **Given** un groupe actif, **When** la Direction l'archive, **Then** il passe sous « Groupes archivés » pour ses membres, en lecture seule, et ses messages non lus ne comptent plus au menu.
2. **Given** un groupe archivé, **When** un membre tente d'écrire, de retirer un message ou de changer les membres, **Then** Fildeau le refuse.
3. **Given** un compte Bureau, **When** il tente d'archiver, **Then** il reçoit 403.
4. **Given** un groupe archivé, **When** la Direction le réactive, **Then** on peut de nouveau y écrire.

### User Story 6 - Envoyer une vidéo (Priority: P2)

Un membre filme une fuite au téléphone et l'envoie dans le groupe ; les autres la regardent dans la conversation, au téléphone comme au bureau.

**Why this priority**: demande du client (K4) ; une vidéo montre mieux une fuite ou un bruit qu'une photo.

**Independent Test**: un membre envoie une vidéo MP4 de 30 Mo : elle s'affiche dans la conversation avec ses contrôles et se lit sur l'iPhone ; une vidéo de 60 Mo est refusée avec un message.

**Acceptance Scenarios**:

1. **Given** un membre d'un groupe actif, **When** il envoie une vidéo MP4 ou MOV de 50 Mo au plus, **Then** elle s'affiche dans la conversation (lecteur avec ses contrôles, nom et taille) chez tous les membres, et « Vidéo » dans la liste des groupes.
2. **Given** une vidéo de plus de 50 Mo, un fichier dont le contenu n'est pas une vidéo MP4 ou MOV, ou un nom qui ne correspond pas au contenu, **When** il l'envoie, **Then** Fildeau la refuse avec le message de « Documents », sans rien écrire, et le texte saisi reste.
3. **Given** plusieurs fichiers qui pèsent plus de 200 Mo en tout, **When** il les envoie, **Then** Fildeau refuse l'envoi et propose de les envoyer en plusieurs messages.
4. **Given** une personne qui n'est pas membre (ou un sous-traitant arrivé dans le groupe après le message), **When** elle demande la vidéo, **Then** 403, comme pour une photo.

---

### User Story 7 - Mettre un pouce (Priority: P3)

Un membre approuve le message d'un collègue d'un pouce, au lieu d'écrire « ok ».

**Why this priority**: demande du client (K5) ; évite les messages « ok » qui préviennent tout le groupe.

**Independent Test**: un membre met un pouce sur le message d'un autre : le compteur passe à 1 avec son nom ; l'autre membre le voit à son rafraîchissement suivant sans être prévenu ; un second appui le retire.

**Acceptance Scenarios**:

1. **Given** le message d'un autre membre dans un groupe actif, **When** un membre appuie sur le pouce, **Then** le pouce est compté (nombre, et qui l'a mis) chez tous les membres, sans notification ni non-lu, sans changer l'ordre des groupes.
2. **Given** son pouce déjà mis, **When** il appuie de nouveau, **Then** son pouce est retiré ; deux appuis rapides ou un envoi répété ne comptent jamais deux pouces.
3. **Given** son propre message, une ligne d'information, un message retiré ou un groupe archivé, **Then** aucun pouce ne peut être mis (aucun bouton ; une demande forcée est refusée).
4. **Given** un message retiré par son auteur, **Then** ses pouces disparaissent avec lui.

### Edge Cases

- Un compte change de rôle : il reste membre de ses groupes tant que la Direction ne l'en retire pas. Un groupe n'est jamais réservé à un rôle, seulement à ses membres (FR-031).
- Deux membres envoient un message au même instant : les deux s'affichent chez tous, dans le même ordre, sans doublon ni oubli au rafraîchissement.
- Le même message part deux fois (réseau faible, nouvel essai, même au même instant) : un seul message est créé, sans erreur.
- Deux personnes créent un groupe du même nom au même instant : un seul est créé ; l'autre voit « Ce nom est déjà pris par un groupe actif ».
- La Direction réactive un groupe dont le nom a été repris entre-temps par un groupe actif : la réactivation est refusée avec le même message ; il faut d'abord renommer le groupe actif.
- La conversation reste ouverte et visible sur un poste sans personne devant (aucune interaction depuis 2 minutes) : les messages qui arrivent ne sont pas marqués lus, et ses membres sont notifiés.
- Le groupe est archivé pendant qu'un membre écrit : l'envoi est refusé avec un message ; le texte saisi n'est pas perdu.
- Un membre est retiré pendant qu'il a la conversation ouverte : le rafraîchissement suivant et tout envoi reçoivent 403 ; la page le dit.
- Un compte désactivé : il ne reçoit plus rien ; ses messages restent, à son nom ; il reste dans la liste des membres, marqué « Accès terminé » pour tous (D-704). S'il est réactivé, il retrouve ses groupes ; les messages arrivés entre-temps comptent comme non lus, sans notification après coup.
- Un sous-traitant dont l'accès est terminé (lendemain de sa date de fin, spéc. 013) reste membre et compté : le Bureau et la Direction lisent « Accès terminé » à côté de son nom et, au-dessus du champ, « Carlo C. ne lit plus ce groupe : son accès est terminé. » ; les autres membres ne voient rien de plus qu'avant (R40-3, D-704).
- Deux personnes renomment le même groupe : la deuxième est avertie, garde sa saisie et peut ouvrir la dernière version ; rien n'est écrit. Deux personnes ajoutent le même membre : il n'entre qu'une fois, et les autres personnes choisies entrent aussi (D-710).
- Un fichier choisi que le navigateur ne sait pas dessiner (une photo HEIC sur un poste) : sa case garde l'icône ; le refus, s'il y en a un, vient du serveur, comme avant (D-703).
- Une page de conversation ouverte avant une mise à jour : « Couper les notifications » et le renommage passent par l'ancien chemin, sans erreur (D-071).
- Une notification de la cloche d'un groupe dont la personne n'est plus membre : la ligne reste, sans nom de groupe ni lien.
- La session est terminée pendant que la conversation est ouverte : le rafraîchissement s'arrête sans afficher de page de connexion dans la conversation ; la page le dit et propose de se reconnecter.
- Un message contenant seulement des espaces, ou ni texte ni fichier : refusé.
- Une photo HEIC de l'iPhone : expliquée comme pour les pièces jointes de la V1 (D-038).
- Un groupe d'un seul membre (pense-bête) : permis ; personne n'est notifié.
- Le dernier membre du bureau se retire d'un groupe : permis ; la Direction peut toujours gérer les membres de tout groupe.
- La conversation ouverte est cachée (autre onglet, téléphone en veille) : le rafraîchissement s'arrête et reprend aussitôt au retour, avec tous les messages arrivés entre-temps ; tant qu'elle est cachée, la personne est notifiée comme si la conversation était fermée.
- Une vidéo MOV de l'iPhone que le navigateur du bureau ne sait pas lire : le lecteur reste vide ; le lien du nom ouvre ou télécharge le fichier.
- Deux membres mettent un pouce au même instant sur le même message : les deux comptent ; le même membre deux fois (double appui, réseau faible) : un seul.
- Un pouce demandé pendant que l'auteur retire son message : le retrait gagne ou le pouce passe avant et disparaît avec le message ; jamais d'erreur ni de pouce sur un message retiré : si le retrait passe avant, la réponse retire le message de l'écran, comme le rafraîchissement (D-517).
- Un membre retiré du groupe : ses pouces restent, comme ses messages.
- Un pouce qui n'aboutit pas (réseau faible, mise en ligne d'une nouvelle version) : la page dit « Le pouce n'a pas abouti : réessayez. », l'état d'avant revient et la conversation reste ouverte ; le rafraîchissement suivant dit si la personne est encore membre (D-517).
- Un rafraîchissement parti juste avant un appui revient après lui : il ne défait pas le pouce affiché (D-517).
- Une conversation laissée ouverte reçoit des vidéos : le navigateur n'en charge rien tant que personne ne lance la lecture ; la session n'est pas prolongée (FR-011, D-515).
- Une vidéo de plus de 50 Mo, un autre fichier de plus de 20 Mo ou plus de 200 Mo en tout, choisis au téléphone : refusés par la page avant l'envoi, avec le message du serveur ; rien ne part et le texte reste (D-516).
- La Direction membre d'aucun groupe, alors que des groupes existent (vrai Safari d'iPhone, R-5, 22.12.2026) : « Vous n'êtes dans aucun groupe pour l'instant. » et le lien « Voir tous les groupes », jamais « Aucun groupe pour l'instant ».
- Groupe d'un chantier (R-6, R-66) : le nom du chantier d'abord, le numéro en petit dessous, dans la liste, la conversation et les membres ; les initiales sont prises dans le nom, jamais dans le numéro.
- Groupe envoyé sans nom (vrai iPad, R-120) : le bandeau d'erreur commun « Le groupe n'est pas créé : corrigez les éléments signalés. » et « Donnez un nom au groupe. » sous le champ ; même phrase pour un renommage sans nom.
- « Ajouter des membres » (R-119) : deux colonnes dès que la place le permet (820 px), une seule au téléphone ; le sous-traitant dit au gestionnaire « il entre et sort tout seul, selon ses étapes » dans le groupe d'un chantier (la fin d'accès n'y change rien) et « il entre et sort tout seul, avec son compte » dans celui de son entreprise (R-67, R-68 ; D-574).

## Requirements *(mandatory)*

### Functional Requirements

**Groupes et membres (US1, US5)**

- **FR-001**: Un compte du bureau DOIT pouvoir créer un groupe : un nom (1 à 60 caractères, unique parmi les groupes actifs sans tenir compte des majuscules) et des membres choisis parmi les comptes actifs ; son auteur en DOIT être membre.
- **FR-002**: Un compte du bureau membre du groupe, et la Direction pour tout groupe, DOIVENT pouvoir renommer un groupe actif, y ajouter ou en retirer des membres ; chaque ajout, retrait, renommage et la création DOIVENT s'écrire dans la conversation comme ligne d'information et au journal. Un renommage NE DOIT PAS effacer sans le dire celui qu'une autre personne vient d'enregistrer (D-661, D-710).
- **FR-002a**: La Direction DOIT voir la liste de tous les groupes (« Tous les groupes » : nom, membres, date du dernier message, jamais le contenu d'un message) et pouvoir s'ajouter à un groupe ; cette liste et la page des membres (FR-020) sont ses seuls accès à un groupe dont elle n'est pas membre, jamais à ses messages.
- **FR-002b**: Un nouveau membre DOIT voir toute la conversation, messages d'avant son arrivée compris ; ceux-ci NE DOIVENT PAS compter comme non lus pour lui.
- **FR-003**: Un technicien NE DOIT NI créer, NI renommer un groupe, NI en changer les membres (403).
- **FR-004**: La Direction DOIT pouvoir archiver un groupe et le réactiver ; un groupe archivé DOIT rester lisible par ses membres et refuser tout envoi, tout retrait et tout changement de membres ou de nom, sauf le retrait d'une personne depuis son compte (FR-031) ; archivage et réactivation DOIVENT s'écrire dans la conversation et au journal.
- **FR-005**: Aucun groupe ni message NE DOIT être supprimé dans ce lot, sauf le retrait d'un message par son auteur (FR-012).
- **FR-031** (lot L6, 22.12.2026, D-549): Quand la Direction enregistre pour un compte un rôle qui a moins de droits (de la Direction au Bureau, de l'un des deux au terrain), l'écran DOIT aussitôt le dire et montrer les groupes dont ce compte est encore membre, archivés compris, avec leurs autres membres et « Retirer » pour chacun. Rien NE DOIT être retiré sans ce geste, réservé à la Direction ; il s'écrit dans la conversation et au journal comme tout retrait (FR-002). La même liste DOIT s'ouvrir depuis « Compte et accès », et se montrer avant et après une désactivation (010, FR-040).

**Lire et écrire (US2)**

- **FR-006**: La liste « Groupes de discussion » DOIT montrer les groupes dont la personne est membre, du plus récemment actif au plus ancien : nom, début du dernier message ou de la dernière ligne d'information (ou « Photo », « Vidéo », « Document », « Message retiré »), son heure et le nombre de non-lus ; les groupes archivés DOIVENT être à part, sous « Groupes archivés ».
- **FR-007**: La conversation DOIT afficher les 50 derniers messages, puis les précédents par paquets de 50 avec « Messages précédents » ; chaque message DOIT montrer son auteur (prénom et initiale, avec ses initiales en pastille), son heure, et un séparateur par jour ; ses propres messages à droite, ceux des autres à gauche. À l'ouverture, elle DOIT montrer le premier message non lu sous une ligne « Nouveaux messages », sinon le dernier message (D-706). Au bureau, l'en-tête DOIT rester en haut sur un fond plein de toute la largeur de la conversation : aucun message ne se lit à côté ni au-dessus (D-707).
- **FR-008**: Un membre DOIT pouvoir envoyer un texte (2 000 caractères au plus, retours à la ligne gardés) et jusqu'à 10 fichiers par message : photos (JPEG, PNG, WEBP) et documents PDF, avec exactement les contrôles des pièces jointes de la V1 (type reconnu sur le contenu, extension cohérente, taille, nom enregistré tiré au hasard, explication des photos HEIC), et vidéos MP4 et MOV avec les contrôles de la rubrique « Documents » (50 Mo au plus, structure vérifiée, extension conforme au contenu) ; 200 Mo au plus par envoi ; un message sans texte ni fichier DOIT être refusé. La page DOIT vérifier aussi ces tailles avant l'envoi, avec les messages du serveur (rien ne part), et montrer « Envoi en cours… » jusqu'à la réponse ; le serveur garde tous ses contrôles (D-516). Chaque fichier choisi DOIT se voir avant l'envoi (la photo en vignette, un autre fichier par son nom) et pouvoir se retirer seul, au doigt, au clavier et avec un lecteur d'écran, sans toucher au texte (D-703).
- **FR-009**: Au téléphone, les photos DOIVENT être préparées avant l'envoi comme celles des interventions (réduites, sans attente inutile) ; le serveur DOIT les réenregistrer comme les photos du terrain : tournées, 2048 px au plus, en JPEG, sans position GPS ni autre métadonnée (D-038).
- **FR-010**: Les adresses web d'un texte DOIVENT devenir des liens ; tout le reste, nom du groupe et nom de fichier compris, DOIT s'afficher comme du texte (aucun code interprété), partout où il paraît : conversation, rafraîchissement, liste des groupes, « Tous les groupes », cloche.
- **FR-011**: La conversation ouverte et visible DOIT se rafraîchir toute seule toutes les 15 s environ, et aussitôt quand la page redevient visible ; elle NE DOIT PAS se rafraîchir quand la page est cachée ; le rafraîchissement DOIT ajouter les nouveaux messages et montrer les retraits, sans doublon, sans oubli (même pour deux envois simultanés), sans toucher à la zone d'écriture, et NE DOIT jamais prolonger la session (R17 de F2).

**Retirer un message (US4)**

- **FR-012**: L'auteur d'un message DOIT pouvoir le retirer, après confirmation, à tout moment tant que le groupe est actif ; le message DOIT alors s'afficher « Message retiré » pour tous ; son texte et ses fichiers DOIVENT être effacés (fichiers supprimés du stockage) ; ils restent seulement dans les sauvegardes du serveur, hors de l'application, jusqu'à leur rotation (12 mois au plus) ; le journal note le retrait, sans le contenu. Personne d'autre, Direction comprise, NE DOIT pouvoir retirer un message ; aucun message NE DOIT pouvoir être modifié.

**Notifications et non-lus (US3)**

- **FR-013**: Chaque nouveau message DOIT notifier chaque autre membre au compte actif, sauf qui a coupé les notifications de ce groupe et qui a la conversation ouverte à l'écran à ce moment (page visible, utilisée dans les 2 dernières minutes) ; la notification DOIT passer par le point d'appel des notifications de F2 (cloche et appareils), sans que l'application des groupes connaisse les notifications.
- **FR-014**: La cloche DOIT garder une seule ligne par groupe tant qu'elle n'est pas lue (« Nouveau message », puis « n nouveaux messages »), remise en haut à chaque message, qui ouvre la conversation ; le nom du groupe NE DOIT s'y lire que si la personne en est encore membre ; l'appareil DOIT être prévenu à chaque message.
- **FR-015**: Le texte envoyé aux appareils DOIT être « Nouveau message » : ni nom de groupe, ni auteur, ni texte, ni fichier (comme F2 : le type seulement) ; le toucher DOIT ouvrir la conversation si la personne en est encore membre.
- **FR-016**: Chaque membre DOIT pouvoir couper ou rétablir les notifications d'un groupe, pour lui seul ; les non-lus DOIVENT continuer de compter. Le résultat DOIT se voir sans quitter l'endroit de la conversation où l'on est (D-702).
- **FR-017**: Une personne ajoutée à un groupe DOIT recevoir une notification « Ajout à un groupe ».
- **FR-018**: Le nombre de messages non lus des groupes actifs (les siens, les lignes d'information et les messages retirés exceptés) DOIT s'afficher en pastille rouge au menu « Groupes de discussion » (bureau et téléphone), sur la tuile « Groupes de discussion » de l'« Accès rapide » du téléphone et sur chaque groupe de la liste ; « 99+ » au-delà de 99.
- **FR-019**: Ouvrir la conversation DOIT marquer lus tous ses messages, et la ligne de cloche du groupe ; un message reçu pendant que la conversation est ouverte, visible et utilisée (une interaction dans les 2 dernières minutes, comme FR-013) DOIT être marqué lu ; une conversation laissée ouverte sans interaction NE DOIT rien marquer comme lu ; la ligne de cloche NE DOIT jamais être marquée lue pour un message que la page n'a pas montré.

**Droits et qualité**

- **FR-020**: Toute adresse d'un groupe (conversation, rafraîchissement, envoi, fichiers, retrait, notifications coupées) DOIT répondre 403 à qui n'en est pas membre, Direction comprise ; la page des membres DOIT répondre 403 à qui n'est ni membre du groupe ni de la Direction, et ses changements à qui n'est ni membre du bureau du groupe ni de la Direction ; un groupe inconnu : 404.
- **FR-021**: Toutes les nouvelles adresses DOIVENT déclarer leur politique d'accès ; les contrôles DOIVENT être faits par le serveur.
- **FR-022**: Aucun prix, aucune donnée de facturation, aucun texte de message NE DOIT apparaître dans un journal, une notification ou un texte envoyé à un appareil.
- **FR-023**: CSP stricte : aucun script ni style en ligne ; le rafraîchissement passe par un fichier de script.
- **FR-024**: Les migrations DOIVENT être additives et compatibles avec la version en service (D-071) ; nouvelle application `chat` ; seules les notifications reçoivent en plus leurs nouveaux types et le lien vers un groupe.
- **FR-025**: La rubrique « Groupes de discussion » du menu (bureau et téléphone) et la tuile de l'« Accès rapide » DOIVENT ouvrir la liste des groupes au lieu de la page « Bientôt ».
- **FR-026**: Les écrans DOIVENT suivre le style des maquettes (listes de s1-16 au bureau, écrans C2 au téléphone), en français simple, accessibles (axe sans violation, clavier ; nouveaux messages annoncés aux lecteurs d'écran sans déplacer le focus ; pastilles lues avec leur sens, par exemple « 3 non lus » ; menu d'un message nommé et utilisable au clavier), sans défilement de côté de 320 à 1440 px. Au doigt, chaque commande DOIT faire 44 px au moins et répondre seule sur toute sa surface (D-701, D-709) ; pendant qu'on écrit au téléphone, le champ DOIT toucher le clavier (D-709).

**Vidéos et pouce (US6, US7 ; 22.12.2026)**

- **FR-027**: Une vidéo DOIT s'afficher dans la conversation dans un lecteur (contrôles, lecture sur place au téléphone), avec son nom et sa taille dans un lien qui ouvre le fichier ; elle DOIT être servie par plages (réponse 206 pour une seule plage, l'iPhone l'exige) aux seuls membres (FR-020), avec le type reconnu à l'envoi, sans cache ; elle est gardée telle quelle (ni réduite ni convertie) et n'a pas de vignette. Le lecteur NE DOIT rien charger avant que la personne lance la lecture : une vidéo apportée par le rafraîchissement ne fait aucune demande et ne prolonge pas la session (FR-011, D-515).
- **FR-028**: Un membre DOIT pouvoir mettre un pouce sur le message d'un autre membre dans un groupe actif, et le retirer ; un seul par personne et par message ; ni sur ses propres messages, ni sur une ligne d'information, ni sur un message retiré, ni dans un groupe archivé (refusé par le serveur) ; la demande dit l'état voulu (mettre ou retirer) : la répéter ne change rien. Un pouce demandé sur un message retiré entre-temps ne compte pas : la réponse retire le message de l'écran, sans erreur ; un échec du pouce NE DOIT jamais fermer la conversation (D-517).
- **FR-029**: Chaque message DOIT montrer le nombre de ses pouces et qui les a mis : sous la bulle, l'icône, le nombre et deux noms au plus (« Lou F., Camille R. et 2 autres »), la liste complète au survol et pour les lecteurs d'écran, sur ses propres messages aussi (D-517) ; son propre pouce est marqué (bouton enfoncé) ; le rafraîchissement (FR-011) DOIT mettre à jour les pouces des messages affichés, sans horloge ni oubli, comme les retraits ; un rafraîchissement parti avant un appui ne défait pas l'état affiché (D-517).
- **FR-030**: Un pouce NE DOIT créer ni notification, ni non-lu, ni ligne au journal, ni changer l'ordre des groupes ; le retrait d'un message DOIT effacer ses pouces ; les pouces d'un message retiré ne sont jamais montrés ni comptés, même laissés en base par une version antérieure (retour arrière).
- **FR-032** (R33-2, 22.12.2026, D-679): Une photo touchée dans une conversation DOIT s'ouvrir en grand dans l'application, avec les autres photos du groupe que la personne peut lire (depuis son arrivée pour un sous-traitant, sans les messages retirés) ; « Fermer » DOIT revenir au message de la photo, même ancien, et le message commencé NE DOIT PAS se perdre.

### Key Entities *(include if feature involves data)*

- **Groupe** : nom, auteur et date de création, archivage (date et auteur).
- **Membre** : un groupe et un compte ; qui l'a ajouté et quand ; notifications coupées ou non ; dernier message lu ; dernière présence sur la conversation ouverte.
- **Message** : groupe, auteur, date, texte ; retiré (date) ; ou ligne d'information (création, ajout, retrait, renommage, archivage, réactivation, avec la personne concernée).
- **Fichier du message** : message, nom enregistré, nom d'origine, type (photo, PDF ou vidéo), taille, empreinte.
- **Pouce** : un message et un compte, à quel moment ; un seul par compte et par message.
- **Notification** (F2) : ses nouveaux types (« Nouveau message », « Ajout à un groupe ») et le lien vers le groupe.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Un message envoyé arrive chez chaque autre membre : notification créée pour chacun (sauf notifications coupées), et visible dans leur conversation ouverte en 20 s au plus (parcours E2E à deux navigateurs).
- **SC-002**: Un non-membre reçoit 403 sur chaque adresse du groupe, la Direction non membre et un membre retiré compris ; un technicien reçoit 403 sur la création et la gestion des membres (tests négatifs).
- **SC-003**: Avec 1 000 messages, la conversation s'ouvre en moins d'une seconde sur le serveur local, avec un nombre de lectures de la base fixe quel que soit le nombre de messages et de fichiers ; « Messages précédents » charge 50 messages en moins d'une seconde (tests).
- **SC-004**: Depuis la conversation ouverte, envoyer un texte demande deux gestes (écrire, « Envoyer ») ; envoyer une photo du téléphone, trois au plus (parcours E2E).
- **SC-005**: Les pastilles du menu, de la tuile et des groupes donnent le bon nombre après envoi, lecture, notifications coupées, retrait de membre et archivage (tests).
- **SC-006**: Un message retiré n'a plus ni texte ni fichier, ni dans la base, ni dans le stockage ; son fichier répond 404 (tests).
- **SC-007**: Rien d'un message (texte, nom de fichier, nom du groupe) n'apparaît dans le texte envoyé aux appareils ni au journal (tests).
- **SC-008**: Les écrans suivent le style des maquettes (planches côte à côte : liste au style de s1-16, téléphone au style C2, pastille rouge du menu comme s1-13 et s1-16).
- **SC-009**: Un pouce mis s'affiche chez un autre membre dont la conversation est ouverte en 20 s au plus, sans qu'aucune notification ne parte ; une vidéo MP4 de 50 Mo envoyée au téléphone se lit dans la conversation sur l'iPhone.

## Assumptions

- Les groupes remplacent les groupes WhatsApp de l'entreprise (D-107) ; si le client préfère garder WhatsApp, le lot se réduira à un lien vers ses groupes.
- Les sous-traitants n'ont pas de compte avant F11 : ce lot ne les concerne pas ; un groupe par sous-traitant viendra avec F11.
- Ni appel, ni message vocal, ni accusé de lecture par personne, ni réponse citée, ni autre réaction que le pouce, ni modification d'un message (D-107 ; vidéos et pouce ajoutés le 22.12.2026 à la demande du client, D-510 et D-511) ; la recherche dans les messages viendra avec la recherche globale (F8).
- Les messages sont gardés tant que le groupe existe ; la durée de conservation et la suppression d'un groupe sont à fixer avec le client.
- Une dizaine de comptes ; quelques dizaines de messages par jour ; des photos de téléphone préparées avant l'envoi. Petite équipe de comptes connus : aucune limite de fréquence d'envoi ; seuls la taille et le nombre des fichiers sont bornés (FR-008).

## Questions pour le client

- Combien de temps garder les messages et les fichiers d'un groupe (archivé ou non) ? Faut-il pouvoir supprimer un groupe ?
- Un message retiré disparaît de l'application, mais reste dans les sauvegardes du serveur jusqu'à 12 mois : est-ce acceptable ?
- Le nom du groupe doit-il s'afficher sur l'écran verrouillé du téléphone (aujourd'hui : « Nouveau message » seulement) ?
