# Feature Specification: Intervention en une fois

**Feature Branch**: `l4a-interventions` (lot L4a du plan commun ; dossier `specs/023-intervention-en-une-fois/`)

**Created**: 2026-12-22

**Status**: Clarifiée le 22.12.2026 (cinq choix, D-460 à D-464). Rédigée en autonomie sur consigne de JP du 18.12.2026 : les choix recommandés sont pris sans question et consignés comme décisions « proposé (agent), à valider au premier usage ». Numéros réservés : D-460 à D-469, TM-095 à TM-097.

**Input**: Rang 3 de la répartition des manques du 22.12.2026, d'après les demandes A10 et B30 du client : tout saisir en une fois (type, priorité, régie, client, concierge, adresse, date, heures, employé) et créer l'intervention depuis le planning. « Nouvelle intervention » prend aussi un rendez-vous facultatif ; un seul envoi crée et planifie ; une case « Travail déjà fait » ; une adresse préremplie que le planning appelle (lot L4b). Décision 26 du plan commun : la journée de chacun à côté de son nom, avant d'enregistrer, sans jamais bloquer (D-032) ni deviner (D-077).

## Clarifications

### Session 2026-12-22

- Q: Pour un rendez-vous sur plusieurs jours, de quel jour la liste montre-t-elle la journée de chacun ? → A: Du premier jour seulement ; un chevauchement ou une absence des jours suivants est dit après l'enregistrement, comme sur « Planifier » (D-460).
- Q: Que demande et que fait « Travail déjà fait » ? → A: Un jour d'aujourd'hui ou d'avant et au moins un intervenant ; l'intervention passe « Terminée » dans le même envoi, sans notification et sans heure créée au nom de l'intervenant ; la durée comptée, si elle est saisie, sert à facturer (D-461).
- Q: La journée de chacun dit-elle le motif d'une absence ? → A: Non : « Absent » avec son moment seulement, comme la semaine et le tableau de bord (D-053) ; le motif reste dans la vue du jour et la page des absences (D-462).
- Q: Que se passe-t-il si le même formulaire est envoyé deux fois (double clic, réseau lent) ? → A: Il ne s'enregistre qu'une fois : le second envoi ouvre l'intervention déjà créée, avec le même message (D-463).
- Q: La liste des intervenants avec leur journée est-elle propre à « Nouvelle intervention » ? → A: Non : une seule liste, construite ici, sert aussi à « Planifier » ; le lot L4b la reprend pour « Envoyer en urgence » sans la refaire (D-464).

### Relecture de la PR 77 (22.12.2026, session principale)

- Q: La partie « Rendez-vous » se replie-t-elle ? → A: Non : toujours ouverte, au téléphone comme au bureau. Le client demande de tout saisir en une fois, date, heures et employé compris ; repliée, elle cachait justement ce qu'il réclame. Vide, elle ne change rien (FR-019). Une carte comme les autres, après la demande, avec la durée comptée et « Travail déjà fait » (D-467).
- Q: La page est trop longue (3 600 px à 1280 avec le rendez-vous, 6 250 px au téléphone) : comment la raccourcir ? → A: Deux colonnes dès 1024 px, l'ordre du téléphone gardé ; « Facture » repliée sous « Facturer à quelqu'un d'autre », « Pièces jointes » repliée au téléphone ; champs appariés sur une ligne ; journée de chacun plus courte ; aides sur toute la largeur de la carte ; « Enregistrer l'intervention » collé en bas de l'écran. Au plus 2 000 px à 1280 et 4 000 px à 390, avec dix intervenants (D-468).

### Demande A10 : concierge de l'immeuble (22.12.2026, session principale)

- Q: Où se note le concierge ? → A: Sur l'immeuble : écrit une fois, chaque intervention de cet immeuble le montre ; un lien facultatif vers une personne du répertoire (D-616).
- Q: Comment le bureau le choisit-il ? → A: Avec le sélecteur du contact sur place : une personne du répertoire, ou un nom et un téléphone écrits ; un nom déjà connu de l'immeuble est repris, sans doublon ; vidé, l'immeuble n'a plus de concierge (D-617).
- Q: Un bon qui nomme un locataire et un concierge ? → A: Les deux sont proposés, chacun avec son téléphone, jamais celui de l'autre (D-618).

## User Scenarios & Testing *(mandatory)*

Aujourd'hui, noter une intervention demande deux écrans et deux envois : « Nouvelle intervention », puis « Planifier » sur sa fiche pour le jour, le moment et les intervenants. La durée comptée se règle sur une troisième page, et un travail déjà fait demande encore « Marquer « Terminée » ». Le planning n'a aucun lien pour noter une intervention.

### User Story 1 - Saisir et planifier en un seul envoi (Priority: P1)

Le bureau reçoit un appel. Sur « Nouvelle intervention », il note la demande comme aujourd'hui, puis, sur le même écran, dans une partie « Rendez-vous », le jour, le moment et l'intervenant. Il enregistre une seule fois : l'intervention est « Planifiée », au planning, et l'intervenant est prévenu comme après « Planifier ».

**Why this priority**: c'est la demande la plus répétée du client ; elle supprime un écran et un envoi à chaque appel.

**Independent Test**: remplir la demande et la partie « Rendez-vous » (un jour, « Matin », un intervenant), enregistrer. Une seule intervention existe, « Planifiée » ce jour-là avec cet intervenant ; son journal a la création puis le rendez-vous ; l'intervenant a sa notification.

**Acceptance Scenarios**:

1. **Given** le bureau sur « Nouvelle intervention », **When** il remplit la demande et la partie « Rendez-vous » (jour, moment, un intervenant) et enregistre, **Then** l'intervention est créée « Planifiée », sa fiche s'ouvre avec un message qui dit le jour, le moment et les intervenants, et elle paraît au planning.
2. **Given** un jour mais aucun intervenant, **When** il enregistre, **Then** l'intervention est créée « À planifier » avec son jour, comme « Planifier » le fait aujourd'hui.
3. **Given** une partie « Rendez-vous » vide, **When** il enregistre, **Then** tout se passe comme aujourd'hui : « À planifier », sans rendez-vous.
4. **Given** un intervenant absent ce jour-là ou déjà pris au même moment, **When** il enregistre, **Then** l'intervention est quand même planifiée et la fiche dit l'absence ou le chevauchement, comme après « Planifier ».
5. **Given** une erreur dans la demande ou dans le rendez-vous, **When** il enregistre, **Then** rien n'est créé ; la page revient avec tout ce qui était saisi et l'erreur sous son champ ; une partie repliée qui a une erreur ou une valeur revient ouverte (D-468).
6. **Given** un double clic sur « Enregistrer », **When** les deux envois arrivent, **Then** une seule intervention est créée et le second envoi ouvre sa fiche (D-463).

---

### User Story 2 - Voir la journée de chacun avant d'enregistrer (Priority: P1)

Dans la partie « Rendez-vous », à côté du nom de chaque intervenant, le bureau voit ce que la personne a déjà le jour choisi : une absence, des rendez-vous, ou des plages libres. Il choisit en connaissance de cause ; rien ne l'empêche d'enregistrer.

**Why this priority**: sans elle, on choisit au hasard parmi des cases toutes pareilles (relecture du bureau, G1). Elle ne bloque jamais (D-032) et ne devine jamais (D-077).

**Independent Test**: choisir un jour où un intervenant est absent le matin et un autre a un rendez-vous de 08:00 à 10:00 ; la liste le dit à côté de leur nom avant l'envoi. Un troisième, sans rien ce jour-là, est « Disponible » avec ses plages quand les horaires de l'entreprise sont saisis, et rien n'est dit de lui sinon.

**Acceptance Scenarios**:

1. **Given** un jour choisi, **When** la liste des intervenants s'affiche, **Then** chaque nom porte sa journée : « Absent le matin », « Absent l'après-midi » ou « Absent toute la journée », sans motif ; ses rendez-vous de ce jour, avec leur moment ou leurs heures ; ou « Disponible » avec ses plages libres, aux seules conditions de la vue du jour du planning (spéc. 002, FR-016 à FR-020) ; sinon rien.
2. **Given** un autre jour choisi ensuite, **When** le jour change, **Then** les journées se mettent à jour sans enregistrer et sans perdre la saisie.
3. **Given** aucun jour choisi, **Then** la liste montre les noms seuls.
4. **Given** la page « Planifier » d'une intervention, **Then** sa liste d'intervenants dit la même chose de la même façon : une seule liste pour les deux pages.

---

### User Story 3 - Noter un travail déjà fait (Priority: P1)

Un travail a été fait sans passer par l'application (dépannage du soir, travail dicté au téléphone). Le bureau coche « Travail déjà fait » : l'intervention est créée, datée et « Terminée » d'un coup, prête dans « À facturer », avec la durée comptée s'il la connaît.

**Why this priority**: aujourd'hui il faut trois écrans pour ce cas fréquent, et un oubli laisse le travail hors de « À facturer ».

**Independent Test**: cocher « Travail déjà fait » avec le jour d'hier, un intervenant et « 2 h 30 » en durée comptée ; enregistrer. L'intervention est « Terminée », dans « À facturer », avec cette durée ; personne n'est prévenu ; le journal a la création, le rendez-vous, la durée et le passage à « Terminée ».

**Acceptance Scenarios**:

1. **Given** la case cochée, un jour d'aujourd'hui ou d'avant et au moins un intervenant, **When** il enregistre, **Then** l'intervention est « Terminée » et paraît dans « À facturer », avec la durée comptée si elle est saisie, sans aucune notification.
2. **Given** la case cochée sans jour ou sans intervenant, **When** il enregistre, **Then** rien n'est créé et la page dit : « Pour un travail déjà fait, indiquez le jour et qui l'a fait. »
3. **Given** la case cochée et un jour après aujourd'hui, **When** il enregistre, **Then** rien n'est créé et la page dit : « Un travail déjà fait ne peut pas être daté après aujourd'hui. »
4. **Given** la case cochée, **Then** la page dit ce qui va se passer : l'intervention sera « Terminée » et ira dans « À facturer » ; l'intervenant n'est pas prévenu.

---

### User Story 4 - Ouvrir la saisie depuis le planning (Priority: P2)

Le planning (lot L4b) ouvre « Nouvelle intervention » depuis un bouton ou depuis une case vide, avec le jour, la personne et le moment déjà remplis.

**Why this priority**: c'est la seconde moitié de la demande B30 ; le planning pose ses liens dans son propre lot, cette page n'a qu'à les comprendre.

**Independent Test**: ouvrir `/interventions/nouvelle/?jour=2026-12-28&personne=<id>&moment=matin` : la partie « Rendez-vous » montre le 28.12.2026, « Matin » et la personne cochée, rien n'est enregistré.

**Acceptance Scenarios**:

1. **Given** une adresse avec `jour`, `personne` et `moment` valides, **When** la page s'ouvre, **Then** la partie « Rendez-vous », toujours ouverte (D-467), montre ce jour, ce moment et cette personne cochée ; rien n'est enregistré avant « Enregistrer ».
2. **Given** `moment=heure&debut=10:00&fin=15:30`, **Then** « Heures précises » est choisi avec ces heures.
3. **Given** plusieurs `personne`, **Then** chacune est cochée.
4. **Given** une valeur fausse (jour impossible ou hors des années du planning, personne inconnue, désactivée ou qui n'intervient pas sur le terrain, moment inconnu, heure mal écrite), **Then** elle est ignorée sans message ; les autres valeurs restent.
5. **Given** aucun paramètre, **Then** la partie « Rendez-vous » est ouverte et vide ; enregistrée ainsi, l'intervention reste « À planifier », comme avant (FR-019, D-467).

---

### User Story 5 - Réservé au bureau, sur tous les écrans (Priority: P1)

La page et son envoi restent au Bureau et à la Direction, au téléphone comme au bureau, au style des maquettes.

**Why this priority**: les techniciens et les sous-traitants ne voient jamais une régie, un prix ni la journée des autres ; le bureau saisit aussi depuis son téléphone.

**Independent Test**: un technicien et un sous-traitant ouvrent la page et envoient le formulaire, avec ou sans paramètres : refus à chaque fois et rien n'est créé. Le bureau saisit et planifie une intervention à 390 px de large.

**Acceptance Scenarios**:

1. **Given** un technicien ou un sous-traitant, **When** il ouvre la page ou envoie le formulaire, avec ou sans paramètres, **Then** l'accès est refusé et rien n'est créé.
2. **Given** le bureau à 390, 820, 1180, 1280 et 1440 px de large, **Then** aucune page ne défile de côté, chaque cible fait au moins 44 px au téléphone et « Enregistrer » reste atteignable.

---

### User Story 6 - Le concierge de l'immeuble, noté une fois (Priority: P2)

Le client énumère, pour une nouvelle intervention, « type, priorité, régie, client, concierge, adresse, date, heures, employé » (demande A10). Le concierge appartient à l'immeuble : le bureau l'écrit une fois, sur la fiche de l'immeuble ou en saisissant une intervention, et chaque intervention de cet immeuble le montre, avec « Appeler » pour l'ouvrier.

**Why this priority**: l'occupant et le concierge ne se notaient pas ensemble, et l'ouvrier n'avait pas de bouton pour appeler le second (constat R05-1 de l'essai de recette).

**Independent Test**: le bureau choisit un concierge sur la fiche d'un immeuble ; les fiches de l'immeuble et de la personne le disent ; un bon qui nomme un locataire et un concierge propose les deux ; une nouvelle intervention à cette adresse montre le concierge déjà rempli ; l'ouvrier affecté voit « Appeler » pour lui, un autre ouvrier ne le voit pas.

**Acceptance Scenarios**:

1. **Given** un immeuble sans concierge, **When** le bureau choisit une personne du répertoire, ou écrit un nom et un téléphone, dans « Modifier l'immeuble », **Then** la fiche de l'immeuble montre « Concierge » avec son nom et son téléphone, la fiche de la personne dit « Concierge de … », et le journal de l'immeuble garde le changement sans le téléphone.
2. **Given** un nom écrit qui est déjà le concierge ou un occupant de l'immeuble, **When** le bureau enregistre, **Then** cette personne est reprise (son téléphone complété s'il manquait), sans doublon dans le répertoire.
3. **Given** le sélecteur vidé, **When** le bureau enregistre, **Then** l'immeuble n'a plus de concierge et la personne reste dans le répertoire.
4. **Given** un bon reçu qui nomme un locataire (ou un contact sur place) et un concierge différent, **When** le bureau ouvre le bon, **Then** les deux sont proposés, chacun avec son téléphone lu près de son nom, jamais celui de l'autre ; deux concierges différents : aucun n'est proposé.
5. **Given** « Nouvelle intervention » ou sa modification, **When** le bureau choisit un immeuble qui a un concierge, **Then** « Concierge de l'immeuble » est déjà rempli sous le contact sur place ; écrit ou changé là, il devient celui de l'immeuble ; laissé vide, l'immeuble garde le sien (on le retire dans « Modifier l'immeuble », D-620) ; un contact enregistré avec le rôle « Concierge » le devient aussi si l'immeuble n'en a pas (jamais de double saisie) ; la saisie depuis le planning passe par le même formulaire ; une modification qui ne change que le concierge dit « enregistrée ».
6. **Given** la fiche d'une intervention, au bureau ou chez l'ouvrier, **Then** le concierge est montré sous le contact sur place, de la même façon (au bureau : nom et téléphone ; chez l'ouvrier : la carte du contact de la maquette s1-08, avec « Appeler »), jamais deux fois la même personne ; la carte d'urgence ne le montre que s'il n'y a pas de contact sur place.
7. **Given** un technicien, **Then** il ne lit le concierge que sur ses interventions, comme le contact ; un sous-traitant ne voit aucun dépannage ; le répertoire et ses fragments leur restent refusés (essais négatifs).

---

### Edge Cases

- Un intervenant désactivé entre l'ouverture de la page et l'envoi : refus comme sur « Planifier » (« … ne peut pas être affecté »), et rien n'est créé.
- Une absence saisie entre-temps : l'intervention est planifiée quand même et la fiche le dit.
- Un rendez-vous sur plusieurs jours : la journée de chacun est celle du premier jour ; un chevauchement ou une absence d'un autre jour est dit après l'enregistrement, comme sur « Planifier ».
- Priorité « Urgente » et rendez-vous aujourd'hui : planification ordinaire ; « Envoyer en urgence » (spéc. 004) reste sur la fiche pour proposer l'intervention à l'équipe.
- Rendez-vous rempli puis « Travail déjà fait » décoché : planification ordinaire, avec notification.
- Heures précises avec « Travail déjà fait » aujourd'hui : acceptées, même si l'heure de fin n'est pas encore passée ; seul le jour est contrôlé.
- Paramètre répété (`jour` deux fois) : la première valeur valide compte.
- Pièces jointes et erreur : le navigateur ne garde pas les fichiers choisis ; après une erreur, la page dit de les choisir à nouveau.
- Bureau au téléphone : la partie « Rendez-vous » reste ouverte et tient dans la largeur, la liste des intervenants comprise ; « Enregistrer l'intervention » reste visible au-dessus des onglets sans jamais cacher le champ en cours (D-467, D-468).
- Intervenant avec deux rendez-vous du même moment sans heure précise : une seule ligne « En intervention le matin » sous son nom (D-468).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: « Nouvelle intervention » DOIT proposer, après les champs de la demande, une partie facultative « Rendez-vous », toujours ouverte, au téléphone comme au bureau : une carte comme les autres, avec la durée comptée et « Travail déjà fait » (D-467). Vide, elle ne change rien (FR-019).
- **FR-002**: La partie « Rendez-vous » DOIT reprendre les champs et les contrôles de « Planifier » : premier jour, dernier jour (le premier par défaut), moment (matin, après-midi, toute la journée ou heures précises, avec début et fin pour les heures précises) et intervenants (comptes actifs qui interviennent sur le terrain).
- **FR-003**: La partie « Rendez-vous » DOIT proposer la durée comptée, facultative, déplacement compris, avec l'écriture et les contrôles de la fiche (D-262).
- **FR-004**: Un seul envoi DOIT créer l'intervention et enregistrer son rendez-vous, ses intervenants, sa durée comptée et, le cas échéant, son passage à « Terminée », tout ou rien : un refus à n'importe quelle étape ne laisse aucune intervention créée.
- **FR-005**: Le statut obtenu DOIT suivre les règles de « Planifier » : « Planifiée » avec un jour et au moins un intervenant ; « À planifier » sinon, y compris quand la partie « Rendez-vous » est vide.
- **FR-006**: Le journal DOIT garder, dans l'ordre, la création, le rendez-vous et les intervenants, la durée comptée, puis le passage à « Terminée », avec la même personne, comme si les écrans avaient été enchaînés.
- **FR-007**: Une intervention planifiée par cet envoi DOIT donner les mêmes notifications que « Planifier » ; un « Travail déjà fait » n'en donne aucune.
- **FR-008**: Un chevauchement ou une absence d'un intervenant DOIT être dit après l'enregistrement, comme sur « Planifier », sans jamais bloquer l'envoi (D-032).
- **FR-009**: À côté du nom de chaque intervenant proposé, la page DOIT dire sa journée du premier jour choisi : absence avec son moment et sans motif, rendez-vous avec leur moment ou leurs heures, ou « Disponible » avec ses plages libres aux seules conditions de la vue du jour (spéc. 002, FR-016 à FR-020) ; rien quand rien n'est connu (D-077). Pour un rendez-vous sur plusieurs jours, c'est la journée du premier jour (D-460) ; une absence est dite sans son motif (D-462).
- **FR-010**: La journée de chacun DOIT se mettre à jour quand le premier jour change, sans enregistrer et sans perdre la saisie ; sans jour choisi, la liste montre les noms seuls.
- **FR-011**: La liste des intervenants avec leur journée DOIT être la même sur « Planifier » : une seule liste pour les deux pages, que le lot L4b reprend pour « Envoyer en urgence » (D-464).
- **FR-012**: La case « Travail déjà fait » DOIT, cochée, exiger un jour d'aujourd'hui ou d'avant (heure de Genève) et au moins un intervenant, puis mettre l'intervention « Terminée » dans le même envoi, prête dans « À facturer », sans notification ni heure créée au nom de l'intervenant (D-461). La page DOIT dire ce qui va se passer quand la case est cochée, heures comprises ; après l'enregistrement, la fiche DOIT proposer « Ajouter ses heures » tant qu'aucune heure n'est saisie (cahier de recette, V3, 22.12.2026).
- **FR-013**: La page DOIT comprendre les paramètres d'adresse `jour` (AAAA-MM-JJ), `personne` (identifiant d'un compte, répétable), `moment` (`matin`, `apres_midi`, `journee`, `heure`), `debut` et `fin` (HH:MM, avec `moment=heure`), et ne remplir avec eux que la partie « Rendez-vous ». Une valeur fausse DOIT être ignorée sans message. L'ouverture de la page n'enregistre jamais rien.
- **FR-014**: Après l'envoi, la fiche de l'intervention DOIT s'ouvrir avec un message qui dit ce qui a été fait : enregistrée seulement, enregistrée et planifiée (jour, moment, intervenants), ou enregistrée et terminée (dans « À facturer »).
- **FR-015**: Une erreur DOIT garder tout ce qui a été saisi, sauf les fichiers joints que le navigateur ne garde pas (la page le dit), et mettre chaque erreur sous son champ.
- **FR-016**: Un même formulaire envoyé deux fois NE DOIT s'enregistrer qu'une fois : le second envoi ouvre l'intervention déjà créée, avec le même message (D-463).
- **FR-017**: La page, son envoi et la journée de chacun DOIVENT être refusés par le serveur à tout compte hors du Bureau et de la Direction, avec ou sans paramètres.
- **FR-018**: La page DOIT rester utilisable de 390 à 1440 px : aucun défilement horizontal, cibles de 44 px au téléphone, en-tête, champs et bouton principal communs à l'application, au style des maquettes.
- **FR-019**: Sans partie « Rendez-vous » remplie ni paramètre, « Nouvelle intervention » DOIT se comporter exactement comme avant cette spécification.
- **FR-020**: « Nouvelle intervention » DOIT se ranger sur deux colonnes dès 1024 px, l'ordre de lecture du téléphone gardé : à gauche Demandeur, Lieu, Contact sur place, puis Pièces jointes et Facture ; à droite Demande, puis Rendez-vous, sur la hauteur des deux groupes de gauche ; dès 1280 px, la colonne de droite un peu plus large (D-468).
- **FR-021**: La page DOIT être courte sur tous les écrans : « Facture » repliée sous « Facturer à quelqu'un d'autre » et, au téléphone, « Pièces jointes » repliée, chacune ouverte si elle a une valeur ou une erreur ; au téléphone, Rue et N°, NPA et Localité, Premier et Dernier jour sur une même ligne, les rôles du contact à la suite et les moments sur deux colonnes ; la journée de chacun en mots courts (« En intervention le matin », sans « heure non précisée »), ses rendez-vous du jour sur une ligne où chaque moment n'est dit qu'une fois (« En intervention le matin, l'après-midi ») et deux lignes identiques n'en faisant qu'une, sur « Planifier » aussi ; les aides sur toute la largeur de la carte. Pour tenir la cible (SC-008), aussi : Nom et Téléphone du contact, Étage et désignation du logement sur une ligne ; Type et Téléphone du demandeur côte à côte ; Priorité et Référence du bon côte à côte quand la carte a la place ; liste des intervenants serrée, sur deux colonnes quand elles tiennent (D-468) ; dans la demande, le rendez-vous et les pièces jointes, l'aide d'un groupe de choix à côté de son titre, et la durée comptée à côté de « Travail déjà fait » quand la carte a la place (D-792).
- **FR-022**: « Enregistrer l'intervention » DOIT rester visible, collé en bas de la fenêtre (au-dessus des onglets au téléphone), sans jamais cacher le champ qui a le focus (D-468).
- **FR-023**: Un immeuble DOIT pouvoir garder un concierge (une personne du répertoire, facultatif), réglé dans « Modifier l'immeuble » avec le sélecteur du contact sur place et montré sur la fiche de l'immeuble (nom, téléphone) et sur celle de la personne (« Concierge de … ») ; un nom écrit reprend le concierge ou un occupant de l'immeuble au même nom, sinon crée la personne ; chaque changement va au journal de l'immeuble, sans téléphone (D-616, D-617, D-027).
- **FR-024**: La lecture d'un bon DOIT proposer le concierge en plus du contact quand le bon nomme deux personnes différentes, avec sa provenance ; le téléphone de chacun est lu près de son nom, jamais celui de l'autre ; deux concierges différents : aucun ; ces propositions s'effacent au traitement comme celles du contact (D-618, D-446).
- **FR-025**: « Nouvelle intervention » et sa modification DOIVENT montrer, sous le contact sur place, « Concierge de l'immeuble » (nom, téléphone, facultatif) avec le même sélecteur, déjà rempli par l'immeuble choisi ou par le bon ; une saisie là devient le concierge de l'immeuble, comme un contact enregistré avec le rôle « Concierge » si l'immeuble n'en a pas ; un champ laissé vide ne retire rien (D-620).
- **FR-026**: Les fiches d'une intervention (bureau, technicien) DOIVENT montrer le concierge sous le contact sur place, de la même façon que lui (nom, téléphone ; au téléphone, carte avec « Appeler » comme la maquette s1-08), jamais deux fois la même personne ; la carte d'urgence ne le montre que sans contact sur place. Un sous-traitant ne voit aucun dépannage, donc aucun concierge.
- **FR-027**: Technicien et sous-traitant NE DOIVENT lire le concierge que sur leurs interventions, comme le contact ; le répertoire et ses fragments leur restent refusés par le serveur (essais négatifs).
- **FR-028**: « Contact sur place » DOIT proposer la case « C'est le demandeur (nom, téléphone) », qui suit le demandeur choisi ou écrit : cochée d'avance pour un particulier sans contact déjà écrit, décochée pour les autres types, jamais cochée d'office dans la modification ; cochée, elle cache les champs du contact et les remplace. Vaut pour « Nouvelle intervention », « Travail déjà fait » et un bon reçu (R05-5, R05-6, D-735).
- **FR-029**: Sans contact sur place ni concierge, la fiche du bureau DOIT dire en jaune « Le technicien ne verra ni nom ni téléphone. », avec « Ajouter un contact », tant que le travail reste à faire, et une fois à l'enregistrement d'un travail déjà fait ; jamais pour un entretien ; rien n'est bloqué. Le terrain NE DOIT lire que ce contact : ni une régie, ni la personne à facturer (essais négatifs, D-735).
- **FR-030**: « Étage » et « N° ou nom du logement » DOIVENT être facultatifs, avec « Une maison : laissez vide. » dessous ; vides, le lieu est l'adresse seule (« Nouvelle intervention », sa modification, un bon reçu, un entretien). « Emplacement » reste demandé pour une partie commune (R05-2, D-737).
- **FR-031**: Dans un champ à propositions, les flèches DOIVENT aller dans la liste, Entrée prendre la ligne choisie sans jamais envoyer la page, Échap fermer ; la liste se ferme quand un autre champ est atteint et revient avec le sien (P43-3, R05-7, R05-8, D-740).
- **FR-032**: Une proposition DOIT dire qui et où : chaque lieu connu d'un immeuble avec son occupant du jour, une personne avec sa rue puis son logement, un ancien occupant et un futur avec leur date. Ouverte depuis un logement, la page DOIT remplir l'occupant du jour ; la régie de l'immeuble DOIT être proposée sous « Demandeur » vide, jamais choisie d'office (D-740).
- **FR-033** (D-872, demande du client du 30.12.2026) : « Contact sur place » DOIT accepter cinq contacts au plus, chacun avec nom, téléphone et rôle (« Autre » d'avance à partir du deuxième, qui n'habite donc pas là d'office). Un seul au départ, le suivant derrière « Ajouter un contact » ; ceux déjà remplis s'affichent. Chacun a les propositions et les règles du premier (FR-025, FR-031, FR-032). « Retirer » cache un contact, l'enregistrement l'oublie ; sans premier contact, le suivant prend sa place. Utilisable sans script. Vaut pour « Nouvelle intervention », sa modification et un bon reçu ; ni un chantier ni un entretien ne changent.
- **FR-034** : La même personne NE DOIT PAS être deux fois contact d'une intervention : la même fiche, ou un nom écrit déjà présent (le répertoire reprendrait la même fiche et perdrait le second numéro), est refusée sous son champ. Deux fiches de même nom, choisies au répertoire, restent permises.
- **FR-035** : Les fiches du bureau et du technicien et la carte d'urgence DOIVENT montrer chaque contact avec son rôle et son téléphone, avec un « Appeler » par contact sur le terrain, aux conditions du premier (FR-027 ; rien dans une proposition encore ouverte) ; « À planifier » montre le premier et « + 2 ». La recherche, la fiche d'une personne, le journal (noms et rôles, jamais un numéro), l'effacement des coordonnées, la suppression d'une fiche et la question sur l'occupant encore noté (D-782) DOIVENT compter tous les contacts. Le concierge de l'immeuble ne s'affiche jamais une seconde fois (FR-026). Le rapport PDF et les exports ne nomment aucun contact, comme avant.
- **FR-036** : Un bon rattaché qui nomme un des contacts NE DOIT rien changer ; sinon il remplace le premier après la question habituelle (D-747), les suivants restent. « Détacher » remet le premier d'avant ou, s'il n'y en avait pas, le suivant.

### Key Entities

- **Intervention** (existante) : la demande numérotée et son statut (« À planifier », « Planifiée », « Terminée »…).
- **Rendez-vous** (existant) : premier et dernier jour, moment ou heures précises.
- **Affectation** (existante) : un intervenant sur une intervention.
- **Durée comptée** (existante, D-262) : temps à facturer, déplacement compris.
- **Journée d'un intervenant** (lue, jamais enregistrée) : ses absences, ses rendez-vous et ses plages libres d'un jour, comme dans la vue du jour du planning.

- **Immeuble** (existant) : gagne un concierge facultatif, une personne du répertoire (D-616).
- **Bon reçu** (existant) : gagne le concierge proposé (nom, téléphone, provenance), effacé au traitement (D-618).

- **Contact sur place suivant** (nouveau, D-872) : une personne du répertoire, son rôle et son ordre sur une intervention ; le premier contact reste dans l'intervention.

Hors du concierge (FR-023, FR-024) et des contacts suivants (FR-033), cette spécification n'enregistre aucune donnée nouvelle.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Une intervention et son rendez-vous se notent sur un seul écran, en un seul envoi, au lieu de deux écrans et deux envois.
- **SC-002**: Un travail déjà fait arrive dans « À facturer », avec sa durée comptée, en un seul envoi, au lieu de trois écrans.
- **SC-003**: Ouverte depuis une adresse aux paramètres valides, la page est préremplie dans 100 % des cas ; une valeur fausse ne produit jamais d'erreur ni d'enregistrement.
- **SC-004**: Aucun envoi refusé ne laisse d'intervention créée, et un double envoi n'en crée qu'une (vérifié par des essais).
- **SC-005**: Avec 10 intervenants, la journée de chacun s'affiche en moins d'une seconde après le choix du jour.
- **SC-006**: Technicien et sous-traitant : 100 % des ouvertures et des envois refusés, rien n'est créé.
- **SC-007**: À 390, 820, 1180, 1280 et 1440 px, aucune page ne défile de côté et « Enregistrer » est atteignable.
- **SC-008**: Avec dix intervenants et un jour choisi, « Nouvelle intervention » mesure au plus 2 000 px de haut à 1280 px et au plus 4 000 px à 390 px (mesures de la PR 77 : 3 600 et 6 250 px).
- **SC-009**: Le concierge d'un immeuble se note une seule fois : les interventions suivantes de cet immeuble le montrent sans nouvelle saisie (vérifié par des essais).

## Assumptions

- Mêmes règles que « Planifier » (spéc. 001, D-032, D-033, D-043) : cette spécification n'ajoute aucune règle de planification.
- « Aujourd'hui » se lit à l'heure de Genève.
- « Travail déjà fait » ne crée aucune heure au nom de l'intervenant : la durée comptée sert à facturer ; laissée vide, elle se règle plus tard sur la fiche, comme aujourd'hui.
- La journée de chacun est celle du premier jour du rendez-vous, sans motif d'absence (comme la semaine et le tableau de bord, D-053).
- Les boutons et les cases vides du planning qui ouvrent cette page sont posés par le lot L4b ; cette spécification ne change pas le planning.
- Aucune migration, hors deux ajouts pour le concierge (répertoire 0002, bons reçus 0004), compatibles avec la version en service (D-071).

## Dependencies

- Spécification 001 (demande, planification, statuts), 002 (planning, absences, horaires, disponibilité), 004 (notifications de planification, envoi d'urgence), lot F6 (durée comptée, D-262).
- Balayage des gabarits du lot L2 (en-tête, champ et bouton principal communs), déjà fusionné dans la branche.
- Lot L4b (autre session) : le planning ouvre cette page avec les paramètres de FR-013, communiqués le 22.12.2026 ; il reprend la liste des intervenants avec leur journée pour l'envoi d'urgence.
