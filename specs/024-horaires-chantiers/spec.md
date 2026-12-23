# Feature Specification: Moment des étapes de chantier et ouvriers prévenus

**Feature Branch**: `024-horaires-chantiers` (dossier `specs/024-horaires-chantiers/`)

**Created**: 2026-12-22

**Status**: Spécifiée et clarifiée le 22.12.2026 (décisions D-492 à D-496, proposées par l'agent, à valider au premier usage ; D-497 à D-499 et TM-104 consignées par le plan le même jour).

**Input**: Rangs 4 et 5 de la relecture des demandes du client (notes `recette-finale/plan-manques.md` et `couverture-demandes.md`, constats C3 et C6). Un ouvrier doit pouvoir être mis sur un chantier le matin seulement, l'après-midi ou de 10 h à 15 h 30 (maquettes s1-07 et s1-13 ; aujourd'hui, une étape occupe toujours des journées entières, D-271). Il doit être prévenu des changements de ses chantiers, comme il l'est déjà pour ses dépannages (D-095 ; aujourd'hui, rien pour les chantiers). Complète les spécifications 011 (chantiers), 015 (heures, D-264), 004 (notifications) et 018 (sous-traitants) ; pour une étape qui a un moment, elle remplace la règle des journées entières de la spécification 011 (FR-020 à FR-023) et de D-271 ; une étape « Toute la journée » garde exactement leur comportement.

## Clarifications

### Session 2026-12-22

Session autonome (JP injoignable) : pour chaque question, l'option recommandée est retenue et consignée dans `docs/project/decisions.md` (D-492 à D-496, « Proposé (agent, 22.12.2026), à valider au premier usage ») ; D-497 à D-499 restent aux choix techniques du plan, TM-104 à sa menace.

- Q: Que dit le message d'un chantier dans la cloche, et que dit la notification de l'appareil ? → A: l'appareil ne dit que le type et le numéro du chantier (« Ajout à une étape, chantier n° … », « Retrait d'une étape, chantier n° … », « Étape déplacée, chantier n° … », « Chantier annulé n° … », « Chantier réactivé n° … ») ; la cloche, lue dans l'application par une personne qui voit déjà ces étapes, ajoute chaque étape concernée (numéro et libellé), ses dates et son moment ; jamais le nom du chantier, une adresse, un nom ni un prix (D-095, D-495). Recette du 22.12.2026 (D-625) : la cloche, et elle seule, met en titre le nom du chantier et sa rue tels que la personne les connaissait à l'envoi ; l'appareil ne change pas.
- Q: Quand un même enregistrement change plusieurs choses pour une personne, quel type porte son message unique ? → A: le plus fort, dans cet ordre : chantier annulé, chantier réactivé, retrait, ajout, étape déplacée ; la cloche liste chaque changement (D-494).
- Q: Quand une étape est-elle trop ancienne pour prévenir son équipe ? → A: quand elle est terminée au moment du geste, ou quand sa fin est avant aujourd'hui avant comme après le changement ; une étape passée remise dans l'avenir, ou une étape à venir mise dans le passé, prévient (D-496).
- Q: Quand le bureau change le moment d'une étape déjà commencée, que deviennent ses jours passés ? → A: le moment vaut pour tous les jours de l'étape, passés compris, comme son équipe aujourd'hui (heures calculées à la lecture, D-264) ; une aide sous le champ le dit dès que l'étape a commencé et propose de la finir la veille puis d'ajouter la suite avec le nouveau moment (D-492).
- Q: L'avertissement donné à « Planifier » un dépannage pendant une étape de chantier (D-275) suit-il le moment de l'étape ? → A: oui : il ne paraît que si le moment de l'étape et le rendez-vous se chevauchent ce jour-là, et il dit le moment de l'étape (FR-024 ; D-493, dont le contexte disait à tort qu'aucun avertissement n'existait).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Le bureau met une étape le matin, l'après-midi ou à des heures précises (Priority: P1)

À la création d'un chantier ou en modifiant une étape, la Direction ou le Bureau choisit le moment de l'étape : « Toute la journée » (le choix proposé), « Matin », « Après-midi » ou « Heures précises » (par exemple de 10:00 à 15:30). Le moment vaut pour tous les jours de l'étape.

**Why this priority**: c'est la demande du client (C3) ; sans elle, un ouvrier mis sur un chantier le matin est montré occupé toute la journée et ne peut pas recevoir de dépannage l'après-midi.

**Independent Test**: avec un chantier fictif, régler une étape « Matin », une autre « Heures précises » de 10:00 à 15:30 ; la fiche, le planning et l'accueil de l'ouvrier montrent ces moments ; une étape sans réglage reste « Toute la journée ».

**Acceptance Scenarios**:

1. **Given** le formulaire d'une étape, **When** le Bureau choisit « Matin » et enregistre, **Then** l'étape est « Matin » sur chacun de ses jours et la fiche du chantier l'écrit à côté de ses dates.
2. **Given** « Heures précises », **When** le Bureau saisit une fin avant le début, **Then** rien n'est enregistré et l'erreur est écrite sous le champ de la fin.
3. **Given** « Nouveau chantier » avec ses étapes, **When** le Bureau règle le moment de chaque étape sur le même écran, **Then** chaque étape est créée avec son moment.
4. **Given** une étape créée avant cette fonction, **When** on l'affiche, **Then** elle est « Toute la journée » et rien ne change pour elle (planning, disponibilité, heures).
5. **Given** un technicien ou un sous-traitant, **When** il envoie un moment pour une étape, **Then** le serveur refuse et rien ne change.

---

### User Story 2 - Le planning du bureau montre la partie du jour occupée et ce qui reste libre (Priority: P1)

Dans le planning de la semaine, la barre d'une étape du matin n'occupe que la moitié gauche de chaque jour, celle d'une étape de l'après-midi la moitié droite (maquette s1-13) ; une étape à heures précises écrit ses heures. Dans la vue du jour, l'ouvrier est « Sur chantier » pendant le moment de l'étape et peut être « Disponible » pendant le reste du jour, avec ses plages libres.

**Why this priority**: le bureau choisit qui envoie en dépannage en regardant qui est libre ; aujourd'hui, une personne sur un chantier n'est jamais « Disponible » ce jour-là, même si elle n'y va que le matin.

**Independent Test**: un technicien fictif sur une étape « Matin » un mardi ; au planning de la semaine, sa barre ne couvre que le matin ; dans la vue du jour, il est « Sur chantier » le matin et « Disponible » l'après-midi ; le mois montre le même moment.

**Acceptance Scenarios**:

1. **Given** une étape « Matin » du lundi au mercredi, **When** le Bureau ouvre la semaine, **Then** la barre de l'étape couvre le matin de ces trois jours, et l'après-midi de ces jours reste libre pour l'équipe.
2. **Given** une étape de 10:00 à 15:30, **When** le Bureau ouvre la semaine ou le jour, **Then** l'étape écrit « 10:00 – 15:30 » et la personne reste libre avant 10:00 et après 15:30.
3. **Given** un technicien sur une étape « Matin », un jour aux horaires saisis et aux absences confirmées, sans autre rendez-vous, **When** le Bureau ouvre la vue du jour, **Then** le technicien est « Sur chantier » le matin et « Disponible » avec la plage de l'après-midi ; avec une étape « Toute la journée », il n'est jamais « Disponible » ce jour-là, comme aujourd'hui.
4. **Given** une étape « Après-midi » un jour où l'entreprise n'est ouverte que le matin, **When** le planning se calcule, **Then** ce jour n'est pas occupé par l'étape.
5. **Given** un technicien sur une étape « Matin » le mardi, **When** le Bureau planifie pour lui un dépannage le mardi après-midi, **Then** aucun avertissement de chantier ne paraît ; pour un dépannage le mardi matin, l'avertissement d'aujourd'hui (D-275) paraît, sans bloquer, et dit « le matin ».

---

### User Story 3 - Le technicien et le sous-traitant voient l'heure de leur chantier (Priority: P1)

Sur son accueil et dans son planning, l'ouvrier voit chaque étape du jour avec son moment : « 10:00 – 15:30 » comme la maquette s1-07, ou « Matin », rangée avec ses dépannages dans l'ordre de la journée.

**Why this priority**: l'ouvrier doit savoir quand se rendre au chantier ; sans le moment, il ne sait pas qu'il est libre l'après-midi.

**Independent Test**: un technicien et un sous-traitant fictifs sur des étapes « Matin » et de 13:30 à 16:00 ; leur accueil et leur planning montrent ces moments, dans l'ordre de la journée, sans prix, facturation ni nom de régie.

**Acceptance Scenarios**:

1. **Given** un technicien avec un dépannage à 14:00 et une étape « Matin » le même jour, **When** il ouvre son accueil, **Then** il voit l'étape « Matin » d'abord, puis le dépannage de 14:00.
2. **Given** un sous-traitant sur une étape de 13:30 à 16:00, **When** il ouvre son accueil, **Then** il voit « 13:30 – 16:00 » pour cette étape, et rien d'une étape d'une autre équipe.

---

### User Story 4 - Les heures du chantier suivent le moment de l'étape (Priority: P2)

Le total des heures d'un chantier (lot F6, D-264) ne compte, pour chaque jour, que la partie de la journée de base de chaque ouvrier qui tombe dans le moment de l'étape.

**Why this priority**: sans cela, une étape du matin compterait une journée entière au chantier et fausserait le budget d'heures et la rentabilité (lot F7) ; mais les heures servent après la planification.

**Independent Test**: un ouvrier fictif sur une étape « Matin » un jour passé, avec une journée de base de 7:30 à 12:00 et de 13:00 à 16:30 ; le chantier reçoit 4 h 30 ce jour-là, et un second chantier « Après-midi » le même jour reçoit 3 h 30.

**Acceptance Scenarios**:

1. **Given** une étape « Matin » et une journée de base de 7:30 à 12:00 et de 13:00 à 16:30, **When** les heures du chantier se calculent, **Then** ce jour compte 4 h 30 pour cet ouvrier.
2. **Given** le même jour, une seconde étape « Après-midi » sur un autre chantier, **When** les heures se calculent, **Then** chaque chantier reçoit sa propre partie (4 h 30 et 3 h 30), sans partage à parts égales.
3. **Given** une étape « Toute la journée », **When** les heures se calculent, **Then** le résultat est identique à aujourd'hui.

---

### User Story 5 - L'ouvrier est prévenu des changements de ses chantiers (Priority: P1)

Un technicien ou un sous-traitant est prévenu, par la cloche et par la notification de son appareil s'il l'a activée, quand il est mis sur une étape, quand il en est retiré, quand les dates ou le moment de son étape changent, et quand le chantier est annulé ou réactivé. Un seul message regroupe ce qu'un même enregistrement change pour lui.

**Why this priority**: c'est la demande du client (C6) ; aujourd'hui, l'ouvrier ne l'apprend que s'il ouvre son planning, alors qu'il est prévenu pour ses dépannages.

**Independent Test**: avec un chantier fictif à trois étapes, ajouter un technicien à deux étapes en un seul enregistrement : il reçoit un seul message ; décaler une étape : son équipe est prévenue ; corriger une étape terminée : personne n'est prévenu ; aucun texte ne contient d'adresse, de nom de client ou de régie, ni de prix.

**Acceptance Scenarios**:

1. **Given** un technicien ajouté à l'équipe d'une étape à venir, **When** le Bureau enregistre, **Then** sa cloche reçoit un message qui nomme le chantier par son numéro, l'étape, ses dates et son moment, et son appareil (s'il l'a activé) un texte qui ne dit que le type et le numéro du chantier ; toucher le message ouvre la fiche du chantier.
2. **Given** un enregistrement qui ajoute la même personne à deux étapes d'un chantier, **When** il est fait, **Then** elle reçoit un seul message qui nomme les deux étapes (ou leur nombre).
3. **Given** une étape dont les dates ou le moment changent, **When** le Bureau enregistre, **Then** chaque personne de son équipe est prévenue, sauf celle qui a fait le changement.
4. **Given** un chantier annulé, puis réactivé, **When** chaque geste est enregistré, **Then** les équipes des étapes à venir ou en cours sont prévenues une fois par geste.
5. **Given** une étape terminée, ou dont la fin est passée et le reste après la correction, **When** son équipe ou ses dates sont corrigées, **Then** personne n'est prévenu.
6. **Given** le libellé, une photo, une observation ou un document d'une étape qui change, **When** c'est enregistré, **Then** personne n'est prévenu.
7. **Given** un sous-traitant, **When** une étape d'une autre équipe change, **Then** il n'est pas prévenu.

---

### Edge Cases

- Étape « Heures précises » en dehors des horaires de l'entreprise (par exemple de 18:00 à 20:00) : l'étape occupe ses jours ouverts et occupe la personne pendant ces heures ; les heures du chantier ne comptent que la partie comprise dans sa journée de base (rien ici), les heures supplémentaires se notent comme aujourd'hui.
- Horaires de l'entreprise pas encore saisis : l'étape occupe ses jours comme aujourd'hui ; le matin et l'après-midi se séparent à midi, comme pour les rendez-vous de dépannage.
- Une personne de l'équipe ne travaille que le matin (temps partiel, réglage de ses demi-journées) et l'étape est « Après-midi » : le planning montre l'étape et l'absence de la personne comme aujourd'hui pour une journée entière ; les heures ne comptent rien pour elle ce jour-là.
- Deux étapes du même ouvrier le même jour à des moments qui se chevauchent (deux « Toute la journée », ou « Matin » et « Toute la journée ») : la partie commune se partage à parts égales entre les chantiers, comme aujourd'hui.
- Jour férié ou fermeture : un jour fermé reste « Fermé » et n'est pas occupé, quel que soit le moment (D-271).
- Une étape commence aujourd'hui : elle n'est pas passée, ses changements préviennent l'équipe.
- Le même enregistrement retire une personne d'une étape et l'ajoute à une autre : un seul message, du type le plus fort, qui dit les deux changements.
- Une personne retirée de toutes les étapes d'un chantier, ou dont le chantier est annulé, ne voit plus la fiche : son message reste lisible dans la cloche, sans lien, et ne mène jamais à une page refusée.
- Compte désactivé, ou sous-traitant dont l'accès est fermé : il n'est pas prévenu, comme pour les dépannages.
- La fin annoncée par l'équipe, une étape terminée ou rouverte, le responsable ou l'équipe par défaut du chantier qui changent : personne n'est prévenu (hors périmètre de ce lot).
- La personne qui fait le geste est dans l'équipe : elle ne reçoit rien.
- Un ouvrier n'a pas activé les notifications de son appareil : la cloche reçoit le message quand même.
- Un chantier facturé ou annulé ne se modifie pas (lot F7) : aucune notification de dates ou de moment ne peut en venir ; l'annulation et la réactivation préviennent.
- Changer l'équipe par défaut du chantier ne prévient personne tant qu'aucune étape ne change.
- Le moment d'une étape change alors qu'elle a commencé : il vaut pour tous ses jours, passés compris, et les heures du chantier se recalculent (calcul à la lecture, D-264) ; une aide sous le champ le dit et propose de finir l'étape la veille puis d'ajouter la suite.

## Requirements *(mandatory)*

### Functional Requirements

**Moment d'une étape**

- **FR-001**: Une étape DOIT avoir un moment parmi « Toute la journée », « Matin », « Après-midi » et « Heures précises » ; « Toute la journée » DOIT être proposé par défaut. Avec « Heures précises », l'étape DOIT avoir une heure de début et une heure de fin, la fin après le début, le même jour.
- **FR-002**: Le moment DOIT valoir pour tous les jours occupés de l'étape, passés compris ; les dates de l'étape et ses jours occupés (D-271) ne changent pas, sauf FR-008. Dès que l'étape a commencé, une aide sous le champ DOIT dire que le changement vaut aussi pour les jours passés et proposer de finir l'étape la veille puis d'ajouter la suite.
- **FR-003**: Seuls la Direction et le Bureau DOIVENT pouvoir régler le moment d'une étape : à sa création (fiche du chantier, « Nouveau chantier » et ses étapes proposées) et à sa modification. Un envoi d'un technicien ou d'un sous-traitant DOIT être refusé par le serveur, sans rien changer.
- **FR-004**: Une étape existante, ou créée sans précision, DOIT être « Toute la journée » et se comporter exactement comme aujourd'hui : planning, disponibilité, heures, pages et notifications existantes.
- **FR-005**: Le moment DOIT s'écrire avec les mots et la forme des rendez-vous de dépannage : « Matin », « Après-midi », « Toute la journée », ou les heures « 10:00 – 15:30 ».
- **FR-006**: Les erreurs de saisie (heures manquantes, fin avant le début) DOIVENT s'écrire sous le champ concerné, sans perdre le reste de la saisie.
- **FR-007**: Un changement de moment DOIT être écrit dans l'historique du chantier (« Moment de l'étape modifié »), avec la personne et la date, comme les autres changements d'une étape.

**Où le moment compte**

- **FR-008**: Un jour ouvert seulement le matin (ou seulement l'après-midi) selon les horaires de l'entreprise NE DOIT PAS être occupé par une étape « Après-midi » (ou « Matin ») ; une étape « Toute la journée » ou à heures précises occupe ses jours ouverts comme aujourd'hui (D-271).
- **FR-009**: Planning de la semaine du bureau : la barre d'une étape « Matin » ou « Après-midi » DOIT n'occuper que cette moitié de chaque jour occupé (maquette s1-13) ; une étape à heures précises DOIT écrire ses heures et occuper la ou les moitiés qu'elle touche ; « Toute la journée » reste comme aujourd'hui Réunion avec la spécification 025 (22.12.2026, demande de la session principale) : le nom du chantier d'une demi-barre passe dans une rallonge pâle sur la demi-journée libre d'à côté, comme le libellé d'un rendez-vous (décision 28) ; la rallonge n'est pas du temps pris, la moitié occupée reste seule en plein (RV1 tenu), et le texte entier reste dans l'infobulle et pour les lecteurs d'écran.
- **FR-010**: Planning du jour et du mois du bureau : l'étape DOIT être montrée à son moment, heures écrites, dans l'ordre de la journée avec les dépannages.
- **FR-011**: Disponibilité (vue du jour) : une personne de l'équipe d'une étape NE DOIT être occupée que pendant le moment de l'étape, retiré de ses plages libres comme un rendez-vous de dépannage du même moment ; la ligne « Sur chantier » DOIT écrire ce moment ; la personne PEUT être « Disponible » avec les plages qui restent, aux mêmes conditions qu'aujourd'hui (horaires saisis, absences confirmées) ; une étape « Toute la journée » la rend occupée tout le jour, comme aujourd'hui.
- **FR-012**: Accueil et planning du technicien et du sous-traitant : chaque étape du jour DOIT montrer son moment (« 10:00 – 15:30 » comme la maquette s1-07, « Matin »), rangée avec les dépannages dans l'ordre de la journée, selon les mêmes règles qu'un rendez-vous du même moment ; une étape « Toute la journée » reste en tête, comme aujourd'hui.
- **FR-013**: Fiche du chantier : la frise des étapes DOIT écrire le moment de chaque étape à côté de ses dates, pour tous ceux qui voient la fiche ; la liste des chantiers et l'étape à suivre (lot L5) gardent leurs dates.
- **FR-014**: Heures d'un chantier (D-264) : la part de la journée de base d'un ouvrier donnée au chantier DOIT être celle qui tombe dans le moment de l'étape (le matin, l'après-midi, ou la partie de sa journée de base comprise dans les heures précises), moins ses heures d'intervention pendant cette part ; « Toute la journée » DOIT donner le résultat d'aujourd'hui ; deux étapes du même jour à des moments séparés reçoivent chacune leur part ; la partie commune de moments qui se chevauchent DOIT se partager à parts égales entre les chantiers, comme aujourd'hui.
- **FR-024**: L'avertissement donné à « Planifier » un dépannage quand un intervenant est sur une étape de chantier un jour du rendez-vous (D-275, il ne bloque rien) DOIT suivre le moment de l'étape : il ne paraît que les jours où le moment de l'étape et celui du rendez-vous se chevauchent (une étape « Toute la journée » chevauche tout rendez-vous de ce jour, jusqu'à l'heure de fin de l'entreprise : après, une étape sans heure précise n'avertit plus, recette R15-1, D-812) ; il DOIT dire le moment de l'étape quand ce n'est pas « Toute la journée » (« le matin », « de 10:00 à 15:30 »). Aucun autre avertissement n'est ajouté.

**Ouvriers prévenus**

- **FR-015**: Une personne de l'équipe d'une étape (technicien qui intervient encore sur le terrain, ou sous-traitant), au compte actif et, pour un sous-traitant, à l'accès ouvert, DOIT être prévenue, par la cloche et par la notification de son appareil si elle l'a activée (D-095), quand : elle est ajoutée à l'équipe de l'étape (ou l'étape est créée avec elle) ; elle en est retirée (ou l'étape est retirée) ; les dates ou le moment de l'étape changent ; le chantier est annulé ; le chantier est réactivé. Pour un sous-traitant, voir FR-020 (extension de la FR-022 de la spécification 018).
- **FR-016**: Un seul message DOIT partir par personne et par enregistrement : il regroupe les étapes du même chantier que cet enregistrement change pour elle et prend le type le plus fort, dans cet ordre : chantier annulé, chantier réactivé, retrait, ajout, étape déplacée ; la cloche liste chaque changement.
- **FR-017**: Personne NE DOIT être prévenu pour une étape terminée au moment du geste, ou dont la fin est avant aujourd'hui avant comme après le changement (une étape passée remise dans l'avenir, ou à venir mise dans le passé, prévient), ni pour l'auteur du geste, ni pour les autres changements (libellé, fin annoncée par l'équipe, étape terminée ou rouverte, responsable ou équipe par défaut du chantier, photos, observations, documents, travaux supplémentaires, acomptes, montants).
- **FR-018**: Le texte de la notification de l'appareil DOIT se limiter au type et au numéro du chantier (D-095) : « Ajout à une étape, chantier n° … », « Retrait d'une étape, chantier n° … », « Étape déplacée, chantier n° … », « Chantier annulé n° … », « Chantier réactivé n° … » ; la cloche ajoute chaque étape concernée (numéro et libellé), ses dates et son moment, avec en titre le nom du chantier et en dessous sa rue, tels que la personne les connaissait à l'envoi (D-625). L'appareil NE DOIT JAMAIS contenir l'adresse ni le nom du chantier ; aucun des deux NE DOIT JAMAIS contenir le nom du client, d'une régie ou d'une personne, ni un prix.
- **FR-019**: Toucher le message DOIT ouvrir la fiche du chantier si la personne la voit encore ; sinon, le message reste lisible dans la cloche, sans lien, et ne mène jamais à une page refusée.
- **FR-020**: Un sous-traitant NE DOIT être prévenu que pour les étapes de son équipe ; un technicien, que pour ses étapes. Les messages s'effacent après 90 jours, comme les autres (D-095). Ces messages étendent la FR-022 de la spécification 018, qui limitait les notifications d'un sous-traitant à celles des groupes de ses chantiers ; elle le dit désormais (D-535).

**Transversal**

- **FR-021**: Les droits DOIVENT être contrôlés côté serveur ; technicien et sous-traitant ne voient jamais de prix, de facturation ni de nom de régie, ni dans les pages ni dans les notifications ; essais négatifs pour chacun.
- **FR-022**: Les écrans DOIVENT suivre le style des maquettes et le plan commun du bureau, à toutes les tailles d'écran (téléphone, tablette, bureau), aide et erreurs sous les champs, et tenir avec une police plus étroite sans réglage au pixel près.
- **FR-023**: Les changements de données DOIVENT être des ajouts compatibles avec la version en service (une étape sans moment reste valable).

### Key Entities *(include if feature involves data)*

- **Étape de chantier** (existante) : reçoit un moment (« Toute la journée », « Matin », « Après-midi », « Heures précises ») et, pour les heures précises, une heure de début et une heure de fin, communs à tous ses jours.
- **Notification** (existante) : reçoit les types des chantiers (ajouté à une étape, retiré, étape déplacée, chantier annulé, chantier réactivé), le chantier concerné et ses étapes, en plus des types des dépannages.
- **Horaires de l'entreprise** (existants, D-076) et **demi-journées d'une personne** (existantes, lot F4) : bornent le matin et l'après-midi de chaque jour.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Le Bureau règle le moment d'une étape en un seul choix dans le formulaire de l'étape, sans page de plus.
- **SC-002**: Avec une étape « Matin », la vue du jour montre la personne « Disponible » l'après-midi dans 100 % des cas d'essai où elle le serait sans l'étape ; avec une étape « Toute la journée », elle n'est « Disponible » dans aucun.
- **SC-003**: Pour les étapes sans moment, le planning, la disponibilité et les heures restent identiques à aujourd'hui sur 100 % des essais existants.
- **SC-004**: Chaque personne concernée reçoit exactement un message par enregistrement qui la concerne, dans la cloche dès l'enregistrement fait ; aucune personne non concernée n'en reçoit.
- **SC-005**: Aucun texte de notification d'un chantier ne contient une adresse, un nom de client, de régie ou de personne, ni un montant (contrôle automatique sur tous les types, sur tout ce que l'application compose ; le libellé d'une étape, écrit par le bureau, est repris tel quel dans la cloche seulement, et l'aide du champ « Libellé » rappelle qu'il est lu par l'équipe et dans ses messages).
- **SC-006**: Les écrans touchés se lisent sans débordement à 320, 390, 820, 1180, 1280 et 1440 px de large.

## Assumptions

- Le matin et l'après-midi d'un jour sont bornés par les horaires de l'entreprise de ce jour de la semaine (D-076, « Horaires de l'entreprise ») ; la journée de base d'un ouvrier et ses demi-journées travaillées (lot F4) s'appliquent comme aujourd'hui.
- Les heures précises d'une étape suivent les mêmes règles de saisie que celles d'un rendez-vous de dépannage (début avant la fin, le même jour) ; des heures hors des horaires de l'entreprise sont acceptées et occupent la personne pendant ces heures.
- Aujourd'hui, « Planifier » un dépannage avertit, sans bloquer, quand un intervenant est sur une étape de chantier un jour du rendez-vous (D-275), par journées entières ; ce lot lui fait suivre le moment de l'étape (FR-024) et n'ajoute aucun autre avertissement : la disponibilité de la vue du jour reste l'outil du bureau.
- Être nommé responsable du chantier ou mis dans son équipe par défaut ne prévient personne : seules les équipes des étapes comptent (rang 5).
- Un moment différent selon les jours d'une étape se fait avec deux étapes : hors périmètre.
- Des heures précises pour une seule personne de l'équipe, des notifications par SMS ou e-mail et l'alerte de retard de la Direction (D-101) sont hors périmètre.
- « Un même enregistrement » est un envoi de formulaire du bureau (une étape, le chantier avec ses étapes, l'annulation ou la réactivation).
- Les étapes proposées par « Nouveau chantier » (lot L5, rang 10) reçoivent aussi un moment, « Toute la journée » par défaut, quel que soit l'ordre de fusion des deux lots.
- Données fictives seulement ; aucun nom du client ni détail du serveur.
