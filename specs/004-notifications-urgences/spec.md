# Feature Specification: Notifications et urgences

**Feature Branch**: `programme-complet` (branche du programme complet ; la fonctionnalité sera construite sur la branche de son lot, F2 ; dossier `specs/004-notifications-urgences/`)

**Created**: 2026-12-18

**Status**: Brouillon, prêt pour le plan. Rédigée en autonomie sur consigne de JP du 18.12.2026 (construire toute l'application sans attendre de réponses, avec le choix recommandé à chaque question). Les choix appliqués sont listés dans « Clarifications », « Assumptions » et « Questions pour le client » ; ils reprennent les décisions D-095 et D-096, à valider au premier usage.

**Input**: User description : « Lot F2 du programme complet (`docs/plans/backlog.md`) : prévenir chacun de ce qui le concerne, sans le déranger pour rien, et traiter une urgence en quelques minutes. Une cloche avec les notifications dans l'application ; les notifications du téléphone ; les changements importants du planning envoyés aux intervenants ; les urgences envoyées à un intervenant choisi par le bureau ou proposées à l'équipe, avec « J'ai pris connaissance » visible dans le planning et une alerte au bureau quand personne ne répond. »

Contexte : depuis la V1, une demande peut être marquée « Urgente » (badge, en tête de liste, B-80), sans aucun envoi ; personne n'est averti de rien, sinon par téléphone ou par une messagerie personnelle. Le bureau planifie, déplace, retire des intervenants, annule et rouvre (D-032, D-033, D-043, D-044, D-046) ; le technicien le découvre en ouvrant « Mon planning ». Le client veut une notification seulement pour les changements importants [F56] ; pour une urgence, c'est lui qui choisit l'ouvrier le plus rapide et lui envoie une notification [F52], avec un bouton « J'ai pris connaissance » et une confirmation visible dans l'agenda [F54] ; dans l'entretien, il décrit au contraire l'urgence mise au planning et prise par le premier qui clique [E] (B-42, contradiction 2 de la discovery, D-015 resté ouvert). Les maquettes montrent une cloche avec une pastille, en haut, au bureau comme au téléphone, et un bloc « Interventions urgentes » au tableau de bord. L'application est une application web ajoutée à l'écran d'accueil ; elle n'envoie aujourd'hui ni e-mail ni SMS aux utilisateurs. Provenance : voir l'en-tête des décisions D-090 et suivantes.

Vocabulaire repris de la V1 : « intervenant » = compte qui intervient sur le terrain ou affecté à l'intervention ; « bureau » = rôles Bureau et Direction ; « technicien » = le rôle et ses restrictions. Nouveau : une **notification** est un message de Fildeau à une personne, toujours visible dans la cloche, et aussi affiché par le téléphone ou l'ordinateur sur les appareils où la personne l'a activé ; un **envoi d'urgence** est l'action du bureau qui confie une intervention, tout de suite, à un intervenant désigné ou au premier volontaire de l'équipe.

## Clarifications

### Session 2026-12-18

Réponses par défaut : l'option recommandée est appliquée sans attendre (consigne de JP du 18.12.2026). Chacune est à revoir au premier usage.

- Q: Urgence : le bureau choisit l'intervenant, ou le premier volontaire la prend ? → A: Les deux, au choix du bureau à chaque envoi : « Envoyer à un intervenant » ou « Proposer à l'équipe » (le premier qui touche « Je la prends » l'obtient). Cela tranche D-015.
- Q: Par quels canaux ? → A: La cloche dans l'application, et les notifications du téléphone ou de l'ordinateur, activées par chacun sur son appareil. Ni SMS ni e-mail (coût, données personnelles chez un tiers).
- Q: Quels changements du planning sont « importants » ? → A: Pour l'intervenant concerné : être affecté, être retiré, un changement de jour ou d'heure, une annulation, une réouverture par le bureau. Rien pour une description, une pièce jointe, une correction d'heures ou un statut de facturation (les heures corrigées préviennent la personne depuis le lot L6, 22.12.2026 : 015, FR-041).
- Q: Que contient le message affiché sur l'écran verrouillé ? → A: Le type et le numéro seulement (« Urgence n° 2026-0142 ») : ni nom, ni adresse, ni objet, ni prix. Le détail s'ouvre dans l'application, après connexion.
- Q: Combien de temps attendre une réponse avant d'alerter le bureau ? → A: 10 minutes par défaut, réglables par la Direction de 5 à 60 minutes ; une seule alerte par envoi.
- Q: Que fait « Je ne peux pas » ? → A: La réponse et l'heure sont enregistrées, le bureau est alerté aussitôt ; le planning ne change pas tant que le bureau n'a pas choisi quelqu'un d'autre.
- Q: Combien de temps garder les notifications ? → A: 90 jours, puis effacement automatique.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Envoyer une urgence à un intervenant choisi (Priority: P1)

Une régie appelle pour une fuite. Le patron crée la demande, puis touche « Envoyer en urgence ». Il voit, pour chaque intervenant, s'il est absent, ce qu'il a au planning maintenant, et si son téléphone reçoit les notifications ; il choisit le plus proche, garde l'heure de début proposée (maintenant) et la durée estimée (1 h), ajoute au besoin un court message (« couper l'eau au sous-sol »), et envoie. L'intervention passe « Planifiée » pour aujourd'hui avec cet intervenant. Son téléphone affiche « Urgence n° … » ; il ouvre la fiche et touche « J'ai pris connaissance ». Le patron le voit aussitôt sur la fiche, au planning et au tableau de bord, avec l'heure.

**Why this priority**: c'est le fonctionnement décrit par le client [F52] [F54] ; l'activité de dépannage d'urgence en dépend.

**Independent Test**: avec des données fictives, un compte du bureau envoie une urgence à un technicien dont le navigateur a activé les notifications ; la notification arrive ; la réponse « J'ai pris connaissance » apparaît sur la fiche, au planning du jour et au tableau de bord.

**Acceptance Scenarios**:

1. **Given** une demande « À planifier », **When** le bureau l'envoie en urgence à un intervenant avec début maintenant et durée 1 h, **Then** elle passe « Planifiée » pour aujourd'hui avec ces heures et cet intervenant, sa priorité devient « Urgente », et l'intervenant reçoit une notification « Urgence n° … ».
2. **Given** cette urgence, **When** l'intervenant touche « J'ai pris connaissance », **Then** la fiche, le planning et le tableau de bord montrent « Prise en compte par <nom> à <heure> », et la personne du bureau qui l'a envoyée reçoit une notification.
3. **Given** cette urgence, **When** l'intervenant touche « Je ne peux pas » (raison facultative), **Then** la réponse s'affiche partout, tout le bureau reçoit une notification, et la fiche propose « Envoyer à quelqu'un d'autre ».
4. **Given** un intervenant absent ce jour-là ou déjà en intervention à cette heure, **When** le bureau le choisit, **Then** un avertissement le dit sans bloquer.
5. **Given** un intervenant dont aucun appareil ne reçoit les notifications, **When** le bureau le choisit, **Then** l'écran le signale et propose de l'appeler ; l'envoi reste possible (la cloche le montrera).
6. **Given** une intervention « Planifiée » avec d'autres intervenants, **When** le bureau l'envoie en urgence à un nouvel intervenant, **Then** le rendez-vous et les intervenants sont remplacés, et chaque intervenant retiré reçoit la notification de retrait.

---

### User Story 2 - Proposer l'urgence à l'équipe (Priority: P1)

Le patron ne sait pas qui est libre : il touche « Proposer à l'équipe ». Chaque intervenant actif qui n'est pas absent reçoit la notification. Le premier qui touche « Je la prends » l'obtient : l'intervention est planifiée pour lui, maintenant ; les autres voient qu'elle est prise et par qui.

**Why this priority**: c'est le fonctionnement décrit par le client dans l'entretien [E] ; utile quand le bureau ne sait pas qui est disponible.

**Independent Test**: trois techniciens fictifs reçoivent la proposition ; deux touchent « Je la prends » presque en même temps ; un seul l'obtient, l'autre voit « Déjà prise par <nom> ».

**Acceptance Scenarios**:

1. **Given** une demande « À planifier » proposée à l'équipe, **When** un intervenant touche « Je la prends », **Then** elle passe « Planifiée » pour aujourd'hui avec lui (début : l'heure de sa réponse, durée estimée de l'envoi), le bureau qui l'a proposée est notifié, et la proposition se ferme pour les autres.
2. **Given** deux réponses « Je la prends » au même moment, **When** le système les traite, **Then** une seule est retenue ; l'autre intervenant voit « Déjà prise par <nom> » et n'est pas affecté.
3. **Given** une proposition ouverte, **When** le bureau la retire, l'annule ou l'envoie à un intervenant désigné, **Then** la proposition se ferme et ceux qui l'ouvrent voient qu'elle n'est plus proposée.
4. **Given** aucun intervenant actif qui ne soit absent, **When** le bureau veut la proposer à l'équipe, **Then** l'envoi est refusé avec un message clair.

---

### User Story 3 - Alerter le bureau quand personne ne répond (Priority: P1)

Dix minutes après l'envoi, si l'intervenant désigné n'a pas répondu, ou si personne n'a pris la proposition, toute la Direction et tout le Bureau reçoivent « Urgence n° … sans réponse ». Le tableau de bord la met en rouge en tête du bloc « Interventions urgentes ».

**Why this priority**: une notification peut ne pas arriver (téléphone éteint, réseau) ; sans cette alerte, une urgence peut rester sans personne.

**Independent Test**: envoyer une urgence et ne pas répondre ; une seule alerte part au bureau après le délai, et aucune si une réponse arrive avant.

**Acceptance Scenarios**:

1. **Given** une urgence envoyée à 10:00 sans réponse, **When** il est 10:10, **Then** chaque compte du bureau reçoit une seule alerte et le tableau de bord la montre « Sans réponse » en rouge.
2. **Given** une réponse « J'ai pris connaissance » à 10:05, **When** il est 10:10, **Then** aucune alerte ne part.
3. **Given** la Direction qui règle le délai à 20 minutes, **When** une nouvelle urgence est envoyée, **Then** l'alerte part après 20 minutes ; les envois en cours gardent leur délai.

---

### User Story 4 - Prévenir l'intervenant des changements importants (Priority: P1)

Le bureau affecte un intervenant, le retire, déplace un rendez-vous, annule une demande ou rouvre une intervention : l'intervenant concerné reçoit une notification ; rien pour les autres changements.

**Why this priority**: le client veut être notifié seulement des changements importants [F56] ; c'est aussi ce qui évite les déplacements inutiles.

**Independent Test**: pour chaque type de changement, sur des données fictives, vérifier qu'une seule notification part, vers les seuls intervenants concernés, et qu'aucune ne part pour un changement de description.

**Acceptance Scenarios**:

1. **Given** un technicien affecté à une intervention de demain, **When** le bureau la déplace à après-demain, **Then** il reçoit « Intervention n° … déplacée », et la cloche donne le nouveau jour et l'heure.
2. **Given** deux intervenants, **When** le bureau en retire un, **Then** celui-ci reçoit « Retiré de l'intervention n° … » (sans lien vers une fiche qu'il ne peut plus ouvrir) ; l'autre ne reçoit rien.
3. **Given** une intervention annulée par le bureau, **When** l'annulation est enregistrée, **Then** chaque intervenant affecté reçoit « Intervention n° … annulée », sans le motif.
4. **Given** une modification de la description, une pièce jointe ajoutée ou un passage à « Facturée », **When** le bureau l'enregistre, **Then** aucune notification ne part.
5. **Given** une personne du bureau qui intervient aussi sur le terrain, **When** elle s'affecte elle-même, **Then** elle ne reçoit pas de notification pour son propre geste.

---

### User Story 5 - La cloche (Priority: P2)

En haut de chaque page, la cloche montre le nombre de notifications non lues. Elle ouvre la liste, des plus récentes aux plus anciennes : type, numéro, objet, adresse courte, heure ; toucher une notification la marque lue et ouvre la page concernée ; « Tout marquer comme lu ».

**Why this priority**: c'est la référence quand une notification du téléphone n'est pas arrivée ; elle sert aussi à qui n'active pas les notifications de son appareil.

**Independent Test**: créer trois notifications fictives pour un compte : la pastille dit 3 ; en ouvrir une : 2 ; « Tout marquer comme lu » : la pastille disparaît.

**Acceptance Scenarios**:

1. **Given** trois notifications non lues, **When** la personne ouvre n'importe quelle page, **Then** la cloche montre 3, et un lecteur d'écran annonce « 3 notifications non lues ».
2. **Given** une notification sur une intervention qui n'est plus visible par cette personne (retrait, annulation), **When** elle la touche, **Then** la notification s'affiche sans lien ni erreur.
3. **Given** une notification vieille de plus de 90 jours, **When** l'effacement automatique passe, **Then** elle disparaît.

---

### User Story 6 - Activer les notifications sur son appareil (Priority: P2)

Dans Profil, chacun active les notifications de l'appareil qu'il tient : le navigateur demande l'autorisation, puis une notification d'essai confirme. Sur iPhone, l'écran explique qu'il faut d'abord ajouter Fildeau à l'écran d'accueil. Chacun voit la liste de ses appareils et peut en retirer un.

**Why this priority**: sans cette étape, seules la cloche et l'alerte au bureau fonctionnent ; elle est faite une fois par appareil.

**Independent Test**: dans un navigateur de test, activer les notifications : l'appareil apparaît dans la liste et la notification d'essai part ; le retirer : plus aucun envoi vers lui.

**Acceptance Scenarios**:

1. **Given** un navigateur qui permet les notifications, **When** la personne touche « Activer sur cet appareil » et accepte, **Then** l'appareil apparaît dans sa liste avec un nom lisible et une notification d'essai part.
2. **Given** une autorisation refusée dans le navigateur, **When** la personne revient sur Profil, **Then** l'écran explique comment la redonner dans les réglages du téléphone.
3. **Given** un iPhone où Fildeau n'est pas ajouté à l'écran d'accueil, **When** la personne ouvre Profil, **Then** l'écran explique l'ajout à l'écran d'accueil au lieu d'un bouton qui ne marcherait pas.
4. **Given** un compte désactivé, **When** la désactivation est enregistrée, **Then** tous ses appareils sont retirés et plus rien ne lui est envoyé.

---

### User Story 7 - Voir l'état des urgences au planning et au tableau de bord (Priority: P2)

Le bloc « Interventions urgentes » du tableau de bord liste les urgences ouvertes avec leur état : envoyée ou proposée (heure), prise en compte ou prise (qui, quand), refusée, sans réponse. Au planning (jour, semaine, mois), une intervention urgente porte une marque d'état lisible sans couleur.

**Why this priority**: le client veut la confirmation visible dans l'agenda [F54] ; le bloc vient de la maquette du tableau de bord.

**Independent Test**: trois urgences fictives dans trois états : le bloc les montre dans l'ordre (sans réponse, en attente, prises) et le planning du jour porte la bonne marque sur chacune.

**Acceptance Scenarios**:

1. **Given** trois urgences ouvertes (sans réponse, en attente, prise en compte), **When** le bureau ouvre le tableau de bord, **Then** le bloc les montre dans cet ordre, chacune avec son état et son heure.
2. **Given** une urgence terminée ou annulée, **When** le tableau de bord s'affiche, **Then** elle n'est plus dans le bloc.
3. **Given** un technicien, **When** il ouvre une adresse du bureau (tableau de bord, envoi d'urgence), **Then** l'accès est refusé.

---

### Edge Cases

- Deux personnes du bureau envoient en même temps la même urgence : une seule action est retenue (contrôle de version de la V1) ; l'autre voit l'état à jour.
- L'intervenant a deux appareils actifs : les deux reçoivent la notification ; une réponse depuis l'un met l'autre à jour à son prochain affichage.
- Le service de notification d'un appareil répond que l'abonnement n'existe plus : l'appareil est retiré de la liste, sans erreur pour l'utilisateur.
- Notification envoyée pendant que la personne a l'application ouverte : elle s'affiche aussi par le téléphone, et la pastille se met à jour au plus tard 60 secondes après, ou à la page suivante.
- Urgence envoyée la nuit ou un jour fermé : permise ; l'alerte au bureau suit le même délai.
- Intervenant désigné dont le compte est désactivé avant sa réponse : le bureau est alerté aussitôt (« compte désactivé »).
- Intervention annulée pendant une proposition à l'équipe : la proposition se ferme ; aucune alerte « sans réponse » ne part ensuite.
- « Je la prends » après la fermeture de la proposition (prise, retirée, annulée) : refusé avec le motif, sans affectation.
- Intervention « En cours », « Terminée », « Facturée », « Non facturable » ou « Annulée » : « Envoyer en urgence » n'est pas proposé.
- « Proposer à l'équipe » sur une intervention « Planifiée » : non proposé (elle a déjà ses intervenants ; « Envoyer à un intervenant » les remplace).
- Urgence envoyée tard le soir : les heures d'un rendez-vous valent dans un même jour (D-032), donc la fin proposée s'arrête à 23:55 et l'écran le dit ; les heures réellement faites après minuit se saisissent sur le jour suivant, comme en V1.
- Plusieurs changements enregistrés d'un coup (jour et intervenants) : une seule notification par intervenant concerné, qui les résume.
- Navigateur sans notifications (ancien téléphone) : la cloche fonctionne ; Profil explique pourquoi l'activation n'est pas possible.
- Délai réglé hors de 5 à 60 minutes : refusé.
- Serveur arrêté ou redémarré au moment où le délai expire : l'alerte part dès son retour, une seule fois ; une réponse arrivée entre-temps l'annule.

## Requirements *(mandatory)*

### Functional Requirements

**Notifications : la cloche et les appareils (US5, US6)**

- **FR-001**: Le système DOIT créer, pour chaque événement prévu par cette spécification, une notification par destinataire : type, intervention liée, texte court, date et heure de création, état lu ou non lu.
- **FR-002**: Chaque page d'un utilisateur connecté DOIT montrer la cloche avec le nombre de notifications non lues (« 9+ » au-delà de 9), annoncé aux lecteurs d'écran ; le nombre se met à jour à chaque page et au plus tard toutes les 60 secondes sur une page ouverte.
- **FR-003**: La liste des notifications DOIT montrer les plus récentes d'abord, avec le type, le numéro, l'objet (ou son remplaçant), l'adresse courte et l'heure ; toucher une notification la marque lue et ouvre la page concernée si la personne y a encore accès, sinon l'affiche sans lien ; « Tout marquer comme lu » existe. Sur un même travail (intervention, rendez-vous simple, ou chantier annulé ou réactivé), une alerte plus récente DOIT faire passer en « lue », dans le même enregistrement, les précédentes de la même personne : l'ancienne date n'est plus en gras et le nombre de la cloche suit ; rien ne s'efface, et une alerte d'un autre travail, d'une autre étape, d'une autre personne ou du bureau ne bouge pas (recette du 23.12.2026, constat R60-6).
- **FR-004**: Chaque personne DOIT pouvoir activer les notifications de l'appareil qu'elle utilise depuis Profil (autorisation du navigateur, puis notification d'essai), voir la liste de ses appareils (nom lisible, date d'activation) et en retirer un.
- **FR-005**: Profil DOIT expliquer quand l'activation n'est pas possible : autorisation refusée (comment la redonner), iPhone sans ajout à l'écran d'accueil (comment l'ajouter), navigateur incapable. En haut de l'accueil de qui intervient, un téléphone ou une tablette qui ne reçoit pas les alertes (jamais activées, refusées, ou appareil retiré par la Direction) DOIT le dire en une ligne, « Les alertes n'arrivent pas sur ce téléphone. », avec « Activer » vers cette page et « Fermer », qui la cache sur cet appareil ; jamais sur un ordinateur, ni pour le bureau seul (constat R48-5, D-644).
- **FR-006**: Une notification active sur un appareil DOIT aussi être affichée par cet appareil ; le texte transmis au service de notification du téléphone ou du navigateur NE DOIT contenir que le type et le numéro (ni nom, ni adresse, ni objet, ni description, ni prix).
- **FR-007**: Un appareil que le service de notification déclare inconnu ou expiré DOIT être retiré automatiquement ; tous les appareils d'un compte désactivé DOIVENT être retirés, et depuis le lot L6 (D-541) tous ceux d'un compte dont la Direction ferme les sessions, change le mot de passe ou réinitialise la double authentification : le téléphone a pu être perdu.
- **FR-008**: Les notifications DOIVENT être effacées automatiquement 90 jours après leur création.
- **FR-009**: Une personne NE DOIT jamais recevoir de notification pour son propre geste.

**Changements importants du planning (US4)**

- **FR-010**: L'intervenant concerné DOIT recevoir une notification quand le bureau : l'affecte à une intervention ; le retire d'une intervention ; change le jour, le créneau ou les heures d'une intervention qui lui est affectée ; change le lieu d'une intervention planifiée ou en cours qui lui est affectée (« déplacée », avec le nouveau lieu ; constat R27-2, même règle que D-600, D-622) ; annule une intervention qui lui est affectée (sans le motif) ; rouvre une intervention qui lui est affectée. « Réactiver » une intervention annulée la remet « À planifier », dans la journée de personne : aucune notification ; planifiée de nouveau, chacun de ses intervenants reçoit « Nouvelle intervention », même s'il y était déjà, à la même heure (constat R27-4, D-623).
- **FR-011**: Un enregistrement qui comporte plusieurs de ces changements DOIT donner une seule notification par intervenant concerné, qui les résume.
- **FR-012**: Aucune notification NE DOIT partir pour : description, objet, contact, personne à facturer, pièces jointes, corrections de matériel ou de compte rendu (une correction d'heures prévient la personne depuis le lot L6 : 015, FR-041), statuts « Terminée », « Facturée » ou « Non facturable », référence de facture.
- **FR-013**: La notification de retrait ou d'annulation NE DOIT pas mener à une fiche que l'intervenant ne peut plus ouvrir (règles D-033 et D-046). Elle DOIT garder et dire ce qu'il savait à l'envoi : l'objet, le jour, le moment et la rue (« Retiré de l'intervention n° … : lundi 21.12, le matin ») ; la page de l'alerte les montre, et les alertes plus anciennes gardent aussi les leurs (D-625, recette du 22.12.2026).

**Envoi d'urgence (US1, US2)**

- **FR-014**: Le bureau DOIT pouvoir « Envoyer en urgence » une intervention « À planifier » ou « À poursuivre » à un intervenant désigné ou à l'équipe, et une intervention « Planifiée » à un intervenant désigné seulement ; ni « En cours », ni après.
- **FR-015**: Le formulaire d'envoi DOIT proposer : le mode, l'intervenant (pour un envoi désigné), l'heure de début (maintenant par défaut, arrondie aux 5 minutes ; l'aide le dit par un exemple, « 10:07 devient 10:05 », relecture du vrai Safari d'iPhone R-34 ; les noms des deux modes restent ceux de D-204), la durée estimée (1 h par défaut) et un message facultatif de 200 caractères au plus (visible dans l'application seulement) ; pour chaque intervenant, il montre ses absences du jour, ses interventions à cette heure et si au moins un de ses appareils reçoit les notifications, avec un lien d'appel. Si l'intervention a déjà un rendez-vous ou des intervenants, le formulaire les rappelle et dit qu'ils seront remplacés. Lot L4b (N-G1, D-484) : sous le nom de chacun, sa journée en mots courts : « 10:00–11:30, Rue … » ou « Matin, Rue … » par rendez-vous du jour, dans l'ordre de l'heure ; « Congé » ou « Absent » avec son moment, jamais le motif ; l'étape de chantier du jour ; sinon « Rien de planifié », jamais « Disponible » deviné (D-077) ; « Ne reçoit pas les notifications » quand aucun de ses appareils n'est inscrit ; son numéro professionnel en lien d'appel. Rien n'empêche de le choisir (D-032). Lot L4b (relecture de l'iPhone du groupe 2, R-134, B-G14) : au téléphone, « Envoyer l'urgence » reste en bas de l'écran, au-dessus des onglets, comme la grande action du terrain : visible dès l'arrivée et après le choix d'une personne, sans descendre la liste ; la ligne sous chaque nom va à la ligne, « (absent maintenant) » n'est jamais coupé. Recette du 22.12.2026 (P43-14) : le nom se lit en entier et la pastille d'état tient sur deux lignes au plus, sans mot coupé, de 320 à 1440 px ; quand un seul mode est possible (intervention déjà planifiée, D-631), une phrase remplace le sélecteur ; le rendez-vous remplacé est dit avant l'envoi : « Son rendez-vous actuel (mardi 01.12.2026, le matin, avec …) est remplacé. »
- **FR-016**: Un envoi désigné DOIT, en une seule action : mettre la priorité « Urgente », planifier l'intervention aujourd'hui avec ces heures et ce seul intervenant (les intervenants remplacés reçoivent la notification de retrait), la passer « Planifiée », journaliser, et notifier l'intervenant (« Urgence n° … »). Après l'envoi, la confirmation DOIT s'afficher avant les avertissements (recette R15-1, D-812).
- **FR-017**: Une proposition à l'équipe DOIT mettre la priorité « Urgente », laisser l'intervention dans son statut (« À planifier » ou « À poursuivre ») sans toucher à son rendez-vous ni à ses intervenants jusqu'à la prise, et notifier chaque intervenant actif qui n'a pas d'absence couvrant l'heure de début ; s'il n'y en a aucun, elle est refusée.
- **FR-018**: Le premier « Je la prends » d'une proposition ouverte DOIT planifier l'intervention aujourd'hui avec ce seul intervenant (début : l'heure de sa réponse, arrondie aux 5 minutes ; durée : celle de l'envoi ; les intervenants remplacés reçoivent la notification de retrait), la passer « Planifiée », fermer la proposition et notifier la personne du bureau qui l'a proposée ; toute autre réponse est refusée avec « Déjà prise par <nom> », même quand deux réponses arrivent en même temps.
- **FR-019**: L'intervenant désigné DOIT pouvoir répondre une fois « J'ai pris connaissance » ou « Je ne peux pas » (raison facultative, 200 caractères au plus), depuis la notification ouverte, sa fiche ou « Mon planning » ; la réponse et son heure sont enregistrées. « J'ai pris connaissance » notifie la personne du bureau qui a envoyé ; « Je ne peux pas » notifie tout le bureau. « Démarrer », des heures notées ou la visite enregistrée par l'intervenant désigné valent « J'ai pris connaissance » (même notification, une fois) ; une urgence d'une intervention terminée ou annulée n'est jamais à traiter (constat R16-4, D-645).
- **FR-020**: Le bureau DOIT pouvoir, sur une urgence ouverte : renvoyer la notification, l'envoyer à quelqu'un d'autre, la proposer à l'équipe (si FR-014 le permet) ou retirer la proposition ; chaque action est journalisée ; un renvoi, comme un nouvel envoi, relance le délai d'alerte.
- **FR-021**: Sans « J'ai pris connaissance » (envoi désigné) ou sans preneur (proposition) après le délai, le système DOIT notifier une seule fois par envoi ou renvoi chaque compte actif du bureau (« Urgence n° … sans réponse »), y compris la nuit et les jours fermés ; le délai est de 10 minutes par défaut, réglable par la Direction de 5 à 60 minutes dans Paramètres, et un envoi garde le délai en vigueur à son départ.
- **FR-022**: Un intervenant désigné dont le compte est désactivé avant sa réponse DOIT déclencher l'alerte au bureau aussitôt.

**État visible (US7)**

- **FR-023**: La fiche, le planning (jour, semaine, mois, et « Mon planning » de l'intervenant concerné) et le tableau de bord DOIVENT montrer l'état d'une urgence ouverte : « Envoyée à <nom> », « Proposée à l'équipe », « Prise en compte par <nom> à <heure> », « Prise par <nom> à <heure> », « Refusée par <nom> », « Sans réponse », par un texte ou une marque lisible sans couleur.
- **FR-024**: Le tableau de bord du bureau DOIT avoir un bloc « Interventions urgentes » : les urgences ouvertes (ni terminées ni annulées), « Sans réponse » et « Refusée » d'abord, puis en attente, puis prises, chacune avec son état, son heure et un lien vers la fiche.
- **FR-025**: Un intervenant qui reçoit une proposition DOIT voir, après la fermeture, si elle a été prise et par qui, ou qu'elle n'est plus proposée.

**Droits et qualité**

- **FR-026**: Seuls le Bureau et la Direction DOIVENT pouvoir envoyer, renvoyer ou retirer une urgence, voir le bloc du tableau de bord et régler le délai (Direction) ; un intervenant ne peut répondre qu'à une urgence qui lui est envoyée ou proposée. Une proposition ouverte élargit la règle « un technicien ne voit que ses interventions », pour ceux qui l'ont reçue et jusqu'à sa fermeture seulement : ils en voient une fiche réduite (numéro, objet, adresse, description, heure de début, durée estimée, message), sans prix, facturation, contacts, pièces jointes ni historique, depuis la notification, la cloche ou le haut de « Mon planning » ; après la fermeture, ils ne voient plus que « Prise par <nom> » ou « n'est plus proposée ». La personne à qui l'urgence est envoyée, ou qui l'a prise, voit déjà la fiche de l'intervention : tant que l'intervention est à elle, sa fiche d'urgence montre aussi le contact sur place et « Appeler » (D-203). Le contrôle est fait par le serveur, et couvert par des tests négatifs.
- **FR-027**: Aucune notification NE DOIT contenir de prix, de donnée de facturation, de motif d'annulation ou d'« À poursuivre » ; les notifications d'un technicien ne portent que sur ses interventions et les propositions qu'il reçoit.
- **FR-028**: Les nouveaux écrans DOIVENT rester utilisables au téléphone (aucun défilement horizontal, cibles de 44 px), au style du lot look, et accessibles (la cloche et l'état des urgences sont lisibles sans couleur et par les lecteurs d'écran).
- **FR-029**: La mise à jour NE DOIT ni interrompre le travail ni modifier les données existantes (D-071) ; les clés nécessaires aux notifications des appareils DOIVENT être créées sur le serveur, hors du dépôt, sans action de JP.
- **FR-030**: Les données fictives locales DOIVENT couvrir ces parcours (urgences dans chaque état, notifications, appareils de test).
- **FR-031** (lot L6, 22.12.2026, D-549): Quand un compte quitte la Direction ou le Bureau, les lignes de sa cloche réservées à ce rôle DOIVENT s'effacer dans le même enregistrement. Pour la Direction : congés demandés ou annulés, demandes de correction des heures, chantiers en retard, dépôt, échéances des véhicules. Pour le Bureau et la Direction : réponses et alertes des urgences, bons reçus, entretiens. Celles qui s'adressent à la personne restent. Un type ajouté DOIT dire à qui il s'adresse.
- **FR-032** (recette finale, look-c n° 6 ; N-G8, N-F12, B-G12) : dès 1280 px, envoyée à un intervenant, la page d'envoi DOIT montrer les personnes à gauche et l'heure de début, la durée et le message à droite (proposée à l'équipe, la seule carte qui reste garde la largeur d'un formulaire) ; la phrase sous le formulaire DOIT dire le vrai délai réglé par la Direction, « Sans réponse après 10 minutes, tout le bureau est alerté », et la pastille de chacun l'état du moment de la liste « Employés » (FR-003 de la spécification 010).
- **FR-033** (recette finale, look-c n° 9 ; décision 7) : une carte des « Urgences à traiter » du technicien DOIT donner le travail en titre (deux lignes au plus, « Urgent » au-dessus), puis la rue, puis ce qu'il faut faire et le numéro en petit (« À confirmer · n° 2026-0002 », « À prendre » pour une proposition à l'équipe).
- **FR-034** (recette finale, look-c n° 18 ; B-F14, T-A27) : « Tout marquer comme lu » DOIT être un petit lien au-dessus de la liste, aligné à droite, plus un bouton ; le titre reste seul dans la barre du haut du bureau.
- **FR-035** (recette finale, look-c n° 19 ; décision 4) : sur l'urgence reçue, le motif du refus DOIT passer par le gabarit commun des champs : « Pourquoi (facultatif) », sans deux-points ni « Je ne peux pas » répété ; le champ et le bouton « Je ne peux pas » restent sur une ligne quand la place le permet.

### Key Entities *(include if feature involves data)*

- **Notification** : destinataire, type, intervention liée, texte court, créée le, lue le ; effacée après 90 jours.
- **Appareil** : un appareil où une personne a activé les notifications ; compte, nom lisible, activé le, dernier envoi réussi ; retiré quand le service le déclare expiré ou quand le compte est désactivé.
- **Envoi d'urgence** : intervention, mode (désigné ou équipe), envoyé par, envoyé le, intervenant désigné, heure de début, durée estimée, message, délai d'alerte, état (envoyée, proposée, prise en compte, prise, refusée, sans réponse, retirée, fermée), réponses (qui, quoi, raison, quand), alerte envoyée le. Gardé avec l'intervention, jamais effacé.
- **Réglage du délai d'alerte** : un nombre de minutes (5 à 60), dans les réglages de l'entreprise.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Depuis la fiche d'une demande, le bureau envoie une urgence désignée en trois gestes au plus et en moins de 30 secondes ; la notification part du serveur moins de 5 secondes après l'envoi.
- **SC-002**: Sur 20 réponses « Je la prends » simultanées à une même proposition, exactement une est retenue (tests de concurrence).
- **SC-003**: 100 % des urgences sans réponse après le délai donnent exactement une alerte à chaque compte du bureau, et aucune quand une réponse arrive avant (tests avec horloge simulée).
- **SC-004**: Aucun texte transmis aux services de notification des appareils ne contient de nom, d'adresse, d'objet, de description ou de prix (tests sur le contenu envoyé).
- **SC-005**: Chaque type de changement important donne une seule notification à chaque intervenant concerné, et aucun autre changement n'en donne (un test par type).
- **SC-006**: Un technicien reçoit 403 sur 100 % des nouvelles adresses du bureau, ne peut répondre à aucune urgence qui ne lui est ni envoyée ni proposée, et n'ouvre la fiche réduite ni d'une proposition qu'il n'a pas reçue ni d'une proposition fermée (tests négatifs).
- **SC-007**: Les notifications de plus de 90 jours sont effacées, et les appareils d'un compte désactivé retirés (tests).
- **SC-008**: La cloche et les écrans des urgences s'affichent en moins de 2 s dans le profil « 4G lente » de la V1 (D-042) ; aucune violation d'accessibilité détectée.

## Assumptions

- Les notifications des appareils passent par les services standard des navigateurs (gratuits) ; elles ne sont pas garanties (téléphone éteint, économie d'énergie, mode silencieux) : la cloche est la référence et l'alerte au bureau couvre le cas d'une urgence sans réponse.
- Sur iPhone, les notifications demandent un système récent et Fildeau ajouté à l'écran d'accueil ; sur Android et sur ordinateur, le navigateur suffit.
- Pas d'heures de silence : une urgence de nuit sonne ; les réglages « Ne pas déranger » du téléphone s'appliquent.
- « Le bureau » = tous les comptes actifs de la Direction et du Bureau ; un compte du bureau qui intervient sur le terrain reçoit aussi ce qui concerne ses interventions.
- La proposition à l'équipe va à tous les intervenants actifs qui ne sont pas absents (absences de la spécification 002) ; aucun service de piquet n'est géré.
- L'objet de l'intervention (spécification 003) titre les notifications dans l'application quand il existe.
- Les envois d'urgence restent attachés à l'intervention, comme le reste du dossier (B-77) ; seules les notifications sont effacées après 90 jours.
- Les lots suivants ajoutent leurs propres notifications (congés, chantiers, dépôt, groupes) sur le même modèle.
- Fuseau de Zurich ; français seulement.

## Questions pour le client

À poser sans bloquer ; la réponse recommandée est appliquée en attendant.

1. **Urgence : choisir l'ouvrier, ou laisser le premier qui clique la prendre ?** Répondu par le client (recette finale, relevé des demandes, B26 ; 22.12.2026) : les deux. C'est ce que fait l'application, au choix à chaque envoi ; ce n'est plus une question.
2. **Combien de temps attendre une réponse avant de vous alerter ?** Appliqué : 10 minutes, réglable.
3. **La nuit, une urgence proposée à l'équipe doit-elle sonner chez tout le monde ?** Appliqué : oui, chez tous ceux qui ne sont pas absents ; un tour de garde (piquet) pourra suivre si vous en avez un.
4. **Quels changements du planning doivent prévenir l'ouvrier ?** Appliqué : affectation, retrait, nouveau jour ou nouvelle heure, annulation, réouverture.
5. **L'adresse dans l'alerte d'urgence ?** Répondu par le client (recette finale, relevé des demandes, B26 ; 22.12.2026) : oui, l'alerte doit dire où aller. Ce n'est plus une question, mais sa réponse contredit une décision de sécurité écrite (D-095 : n'importe qui peut lire un écran verrouillé ; le numéro seulement sur l'écran, l'adresse s'ouvre en touchant l'alerte). L'application garde D-095 jusqu'à l'accord de JP, à qui ce choix est à montrer avec le client.
6. **Les patrons veulent-ils être notifiés de chaque « J'ai pris connaissance » ?** Appliqué : seulement la personne qui a envoyé l'urgence ; le planning le montre à tous.
