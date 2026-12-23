# Feature Specification: Chantiers

**Feature Branch**: `f5-chantiers` (lot F5 du programme complet ; dossier `specs/011-chantiers/`)

**Created**: 2026-12-19

**Status**: Spécifiée et clarifiée le 19.12.2026 (décisions D-220 à D-224) ; plan, liste de contrôle et tâches écrits le 19.12.2026 (D-225 à D-229, D-270).

**Input**: Lot F5 du programme (`docs/plans/backlog.md`, section « F5 — Chantiers ») : suivre un chantier de son devis accepté à sa fin, étape par étape, la même vue au bureau et au téléphone (D-101). Besoins B-50 (chantiers en étapes datées, photos par étape, documents choisis par le bureau sans prix, retards signalés), B-21 (plusieurs ouvriers), B-07 (jamais de prix ni de facturation pour les ouvriers), B-77 (rien n'est supprimé), B-81 (documents rangés avec le chantier) ; messages du client [F98] à [F146] (hors Git). Écrans : liste « Chantiers » au bureau (style de la maquette s1-16), fiche du chantier (maquette secondaire s1-10, dessinée comme la fiche de référence s1-08), onglet « Chantiers » du téléphone, planning (barres vertes de s1-13), tableau de bord (s1-13 : « Chantiers en cours », « Échéances chantiers »), accueil du technicien (s1-07 : compteur et carte « Chantier »), « À facturer ».

## Clarifications

### Session 2026-12-19

Session autonome (JP injoignable, consigne de la session principale du 19.12.2026) : chaque réponse est l'option recommandée par l'agent, consignée dans `docs/project/decisions.md` comme « Proposé (agent, 19.12.2026), à valider au premier usage ».

- Q: Où vont « À planifier » et « À reprogrammer » quand le deuxième compteur du tableau de bord devient « Chantiers en cours » ? → A: « À planifier » prend la troisième place, celle de « Documents récents » dans la maquette, jusqu'au lot F8 ; « À reprogrammer » devient un nombre rouge sur l'entrée « Interventions » du menu (comme le « 5 » de la maquette s1-13) et sur son onglet ; l'accueil du bureau au téléphone suit les mêmes compteurs (D-220).
- Q: Qui, sur le terrain, voit un chantier, et qui peut terminer ou rouvrir une étape ? → A: un technicien voit un chantier non annulé s'il en est le responsable, ou s'il est dans l'équipe par défaut ou dans l'équipe d'une étape ; il voit alors toutes les étapes ; seuls l'équipe de l'étape, le responsable et le bureau la terminent ou la rouvrent ; photos et observations : toute personne qui voit le chantier (D-221).
- Q: Comment les chantiers sont-ils numérotés ? → A: une série par année, distincte de celle des interventions, « CH-AAAA-NNN » (par exemple CH-2027-001), attribuée à la création et jamais réutilisée, même pour un chantier annulé (D-222).
- Q: Quand une étape est-elle en retard, et quand la Direction est-elle notifiée ? → A: en retard dès le lendemain de sa date de fin si elle n'est pas terminée (affichage immédiat) ; notification par la cloche et les appareils, non urgente, à chaque compte actif de la Direction, au premier contrôle d'un jour ouvré (jour d'ouverture de l'entreprise, du lundi au vendredi par défaut, hors jours fériés et fermetures) à partir de 7 h ; une seule par étape et par date de fin ; un seul message par chantier et par contrôle s'il a plusieurs étapes nouvellement en retard (D-223).
- Q: Que peut-on encore changer sur un chantier facturé, et qui peut annuler un chantier ? → A: un chantier facturé ne change plus d'étapes (ajout, dates, équipes, fin, réouverture, retrait) ; photos, observations, plans et documents restent possibles ; pour corriger, le bureau efface d'abord la référence de facture (au journal) ; le bureau annule un chantier non facturé et réactive un chantier annulé, tel qu'il était (D-224).

### Session 2026-12-22 (lot L5, demandes du client)

Demandes du client relevées par la relecture de couverture (rangs 10, 12 et 17, 22.12.2026) ; chaque réponse est l'option recommandée par l'agent, consignée dans `docs/project/decisions.md` comme « Proposé (agent, lot L5, 22.12.2026), à valider au premier usage ».

- Q: Où se règlent les étapes habituelles, qui les règle, et que devient une étape cochée sans dates ? → A: dans Paramètres, onglet « Chantiers » (D-718), par le bureau (Direction et Bureau ; le Bureau ne voit que cet onglet) ; une étape par ligne, 10 au plus ; tant que la liste n'a jamais été enregistrée, celle du client (« Dépose », « Colonnes et dérivations », « Appareillage ») ; à la création, une étape cochée demande son nom et ses dates, sinon rien n'est créé et la page le dit ligne par ligne (D-485). Précisé le 22.12.2026 (D-413) : plus de case à cocher ; une étape est créée quand elle a ses deux dates, une étape sans date ne l'est pas et ne bloque rien, une seule date refuse l'envoi avec le message sous celle qui manque.
- Q: D'où part l'itinéraire d'un chantier, et qui lit le contact sur place ? → A: de l'adresse du chantier, par le lien des interventions (Google Maps partout, iPhone et iPad compris : D-480, qui remplace le choix d'Apple Plans sur iPhone) ; le contact (nom, téléphone, facultatifs) est noté par le bureau et lu par toute l'équipe du chantier, sous-traitants compris, avec « Appeler » ; ni prix ni régie (D-487).
- Q: Qui, sur le terrain, ajoute un document à un chantier, et qui le voit ? → A: un membre de l'équipe d'une étape non retirée (technicien ou sous-traitant), par la tuile « Ajouter un document » de la fiche (s1-10), en choisissant une de ses étapes ; la chaîne des documents du bureau (PDF ou image de 20 Mo au plus) ; rangé dans « Documents », montré à l'équipe, jamais « Contient des prix » (le serveur ignore toute valeur envoyée) ; le bureau le cache, le marque, le reclasse ou le retire ; rien sur un chantier annulé ou facturé, ni, pour un sous-traitant, terminé (D-488).
- Q: Que montrent les fiches du répertoire d'un demandeur et d'un immeuble ? → A: la fiche d'un demandeur (régie, gérance, client) liste ses interventions, les 25 plus récentes d'abord avec leur nombre et le suivi filtré par son nom pour les autres ; celle d'un immeuble liste tous ses chantiers, annulés compris, avec leur état et leurs dates, jamais un prix ; le répertoire reste au bureau (D-490).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Le bureau crée un chantier et ses étapes (Priority: P1)

Quand un devis est accepté dans bexio, la Direction ou le Bureau crée le chantier dans Fildeau : nom, client, lieu, référence et montant du devis, responsable s'il y en a un, équipe par défaut, photo s'il le souhaite. Il ajoute ensuite les étapes numérotées et datées (par exemple : 1 dépose, 2 remplacement des colonnes et dérivations, 3 appareillage), chacune avec son équipe, reprise de l'équipe par défaut et modifiable. La liste « Chantiers » les retrouve par recherche et par état.

**Why this priority**: sans chantier ni étapes, rien d'autre n'existe ; c'est aussi la fin du tableau Excel de suivi des chantiers (B-50, B-55).

**Independent Test**: sur une instance locale fictive, le Bureau crée un chantier de trois étapes avec deux équipes ; la liste le montre « En préparation » puis « En cours » le jour de sa première étape ; la recherche le trouve par son nom, son numéro, son client ou sa rue ; un technicien reçoit 403 sur la création et la modification.

**Acceptance Scenarios**:

1. **Given** le Bureau connecté, **When** il crée un chantier avec un nom, un client et un lieu, **Then** le chantier reçoit un numéro, apparaît dans la liste « En préparation », sans dates (« Dates à fixer ») et à 0 %.
2. **Given** ce chantier, **When** le Bureau ajoute trois étapes datées, **Then** elles sont numérotées 1, 2, 3 dans l'ordre de leurs dates, chacune avec l'équipe par défaut, et le chantier prend pour dates le début de la première et la fin de la dernière.
3. **Given** l'étape 2, **When** le Bureau change son équipe ou ses dates, **Then** le changement est enregistré, au journal, et la numérotation suit l'ordre des nouvelles dates.
4. **Given** un technicien connecté, **When** il envoie un formulaire de création ou de modification du chantier, d'une étape, de ses dates ou de son équipe, **Then** il reçoit 403 et rien ne change.
5. **Given** plusieurs chantiers, **When** le Bureau cherche un mot du nom, le numéro, le client ou la rue, ou filtre par état, **Then** la liste ne montre que ceux qui correspondent.

---

### User Story 2 - L'équipe suit son chantier au téléphone (Priority: P1)

Chaque intervenant d'une équipe retrouve ses chantiers dans l'onglet « Chantiers » : la même fiche qu'au bureau (étapes 1, 2, 3, photos, plans et documents permis, avancement), sans prix ni facturation. Il marque une étape terminée (un rappel s'il n'a mis aucune photo, sans le bloquer), ajoute des photos à l'étape, écrit ou dicte une observation avec des photos ; il peut rouvrir une étape terminée par erreur. Le bureau voit la même chose, et l'historique de chaque étape.

**Why this priority**: c'est le travail de terrain demandé par le client ([F102], [F108], [F110], [F136] à [F146]) et le critère « l'onglet de chaque intervenant ».

**Independent Test**: un technicien de l'équipe ouvre l'onglet « Chantiers », ouvre le chantier, termine l'étape 1 sans photo (rappel, puis « Terminer quand même »), ajoute deux photos à l'étape 2, écrit une observation ; l'avancement passe à 33 % ; le bureau voit l'historique ; un technicien hors de l'équipe reçoit 404 sur ce chantier.

**Acceptance Scenarios**:

1. **Given** un technicien de l'équipe d'une étape, **When** il ouvre l'onglet « Chantiers », **Then** il voit ce chantier, et jamais un chantier où il n'est ni dans une équipe ni responsable.
2. **Given** l'étape 1 sans photo, **When** il la marque terminée, **Then** un rappel lui propose d'ajouter des photos ou de terminer quand même ; « Terminer quand même » la termine.
3. **Given** une étape terminée, **When** il la rouvre, **Then** elle redevient « En cours » ou « À venir » selon ses dates, et l'historique garde qui l'a terminée et rouverte, et quand.
4. **Given** la fiche du chantier, **When** il ajoute des photos à une étape ou une observation avec photos, **Then** elles apparaissent sous l'étape et dans l'onglet « Photos », sans notification à personne.
5. **Given** un technicien hors de l'équipe et non responsable, **When** il ouvre l'adresse du chantier, d'une photo ou d'un document, ou envoie un formulaire du chantier, **Then** il reçoit 404, et rien ne change.

---

### User Story 3 - Le chantier au planning et sur l'accueil (Priority: P1)

Les étapes des chantiers apparaissent au planning, en barres vertes sur la ligne de chaque intervenant de leur équipe (semaine du bureau et « Planning des équipes » du tableau de bord), dans le jour (« Sur chantier », jamais « Disponible »), dans le mois, dans la semaine du technicien et sur son accueil (compteur « Chantier », carte verte « Étape 2 sur 3 » et ses segments).

**Why this priority**: critère d'acceptation du lot (« apparaît au planning et dans l'onglet de chaque intervenant ») ; sans lui, le planning dit « Disponible » pour quelqu'un qui est sur un chantier.

**Independent Test**: un chantier fictif de trois étapes avec équipes ; la semaine du bureau montre une barre verte par intervenant et par étape ; le jour montre « Sur chantier » et aucun « Disponible » pour eux ; l'accueil d'un intervenant affiche « 1 Chantier » et la carte « Étape 2 sur 3 ».

**Acceptance Scenarios**:

1. **Given** une étape du 17 au 24 novembre avec deux intervenants, **When** le Bureau ouvre la semaine du 16 novembre, **Then** chaque intervenant a une barre verte « Chantier <nom> – <étape> » du mardi à la fin de la semaine, qui mène à la fiche du chantier.
2. **Given** le 18 novembre, **When** le Bureau ouvre le jour, **Then** ces intervenants ont la ligne « Sur chantier » et jamais « Disponible ».
3. **Given** le mois de novembre, **When** le Bureau l'ouvre, **Then** les jours de l'étape marquent ces intervenants comme sur chantier, et la phrase lue le dit.
4. **Given** un intervenant de l'équipe le 18 novembre, **When** il ouvre son accueil, **Then** il voit le compteur « Chantier » à 1 et, dans « Mes interventions du jour », la carte verte « Chantier » avec le libellé de l'étape, le lieu, « Étape 2 sur 3 » et trois segments.
5. **Given** un chantier annulé, **When** on ouvre le planning ou l'accueil, **Then** ses étapes n'y sont pas.

---

### User Story 4 - Retards signalés (Priority: P2)

Une étape qui n'est pas terminée après sa date de fin passe en rouge partout où elle se lit, et la Direction en est notifiée une seule fois par retard, par la cloche et ses appareils.

**Why this priority**: demandé par le client ([F132]) et critère du lot, mais il suppose les étapes (US1) et leur fin (US2).

**Independent Test**: une étape fictive finie la veille et non terminée ; le premier contrôle du jour ouvré à partir de 7 h crée une notification pour chaque compte actif de la Direction ; un contrôle suivant, le même jour ou le lendemain, n'en crée aucune ; l'étape est rouge sur la fiche, dans la liste, les échéances et le planning.

**Acceptance Scenarios**:

1. **Given** une étape non terminée dont la date de fin est passée, **When** on ouvre la fiche, la liste, le tableau de bord ou le planning, **Then** elle est marquée « En retard » (texte et couleur rouge).
2. **Given** ce retard, **When** le contrôle passe un jour ouvré à partir de 7 h, **Then** chaque compte actif de la Direction reçoit une notification ; aucune autre personne n'en reçoit.
3. **Given** cette notification envoyée, **When** le contrôle repasse (même jour, jours suivants), **Then** aucune nouvelle notification n'est créée pour ce retard.
4. **Given** le Bureau déplace la date de fin, **When** la nouvelle date passe à son tour sans que l'étape soit terminée, **Then** une nouvelle notification part, une seule fois.
5. **Given** une étape terminée, ou un chantier annulé, **When** le contrôle passe, **Then** rien n'est notifié.

---

### User Story 5 - Plans et documents, jamais de prix au terrain (Priority: P2)

Le bureau range les plans et documents du chantier (plan sanitaire, fiches techniques, devis accepté), marque ceux qui portent des prix et choisit ceux que l'équipe voit. Un technicien ne voit jamais le montant ni la référence du devis, ni un document marqué « avec prix », ni l'état de facturation.

**Why this priority**: exigence de confidentialité du client ([F114], [F116]) et critère du lot (tests négatifs) ; la fiche reste utile sans elle, d'où P2.

**Independent Test**: le Bureau ajoute un plan visible, un devis « avec prix » et une fiche technique non choisie ; le technicien de l'équipe voit le plan seul ; il reçoit 404 sur l'adresse des deux autres ; aucune page du technicien ne contient le montant ni la référence du devis.

**Acceptance Scenarios**:

1. **Given** le Bureau, **When** il ajoute un document en cochant « Contient des prix » et « Montré à l'équipe », **Then** l'enregistrement est refusé avec un message clair.
2. **Given** un plan « Montré à l'équipe », **When** le technicien ouvre l'onglet « Plans », **Then** il le voit et peut l'ouvrir.
3. **Given** un document « avec prix » ou non choisi, **When** le technicien ouvre son adresse directe, **Then** il reçoit 404.
4. **Given** n'importe quelle page ou réponse servie à un technicien, **When** on la lit, **Then** elle ne contient ni le montant ni la référence du devis, ni « À facturer », ni « Facturé ».

---

### User Story 6 - Tableau de bord du bureau (Priority: P2)

Le tableau de bord suit la maquette s1-13 : le deuxième compteur devient « Chantiers en cours » ; les blocs « Échéances chantiers » et « Chantiers en cours (n) » (photo, nom, barre d'avancement, pourcentage) remplacent leurs cadres « Bientôt » ; « Documents récents » attend le lot F8.

**Why this priority**: vue d'ensemble demandée par la maquette de référence ; elle se construit sur US1 à US4.

**Independent Test**: avec trois chantiers fictifs (en préparation, en cours, en retard), le tableau de bord compte 2 « Chantiers en cours », liste les prochaines échéances (le retard d'abord, en rouge) et montre les chantiers en cours avec leur avancement.

**Acceptance Scenarios**:

1. **Given** des chantiers en cours, **When** le Bureau ouvre le tableau de bord, **Then** le deuxième compteur dit « Chantiers en cours » avec leur nombre et mène à la liste filtrée.
2. **Given** des étapes à finir, **When** il lit « Échéances chantiers », **Then** il voit les étapes en retard d'abord puis les prochaines fins, avec le chantier, l'étape et la date.
3. **Given** des chantiers en cours, **When** il lit « Chantiers en cours (n) », **Then** chacun a sa photo (ou l'illustration), son nom, sa barre d'avancement et son pourcentage.

---

### User Story 7 - Fin du chantier et facturation (Priority: P3)

Un chantier dont toutes les étapes sont terminées est « Terminé » ; pour le bureau, il entre dans « À facturer » jusqu'à ce que sa référence de facture (bexio) soit saisie, puis il est « Facturé ». Le bureau peut aussi annuler un chantier, et le réactiver.

**Why this priority**: critère du lot (« un chantier terminé entre dans À facturer »), mais il vient en fin de parcours.

**Independent Test**: les trois étapes terminées, le chantier est « Terminé » et figure dans « À facturer » (et dans son compteur) ; la saisie de la référence le fait sortir de la liste ; le technicien voit seulement « Terminé ».

**Acceptance Scenarios**:

1. **Given** la dernière étape terminée, **When** le Bureau ouvre « À facturer », **Then** le chantier y figure, et le compteur « À facturer » le compte.
2. **Given** ce chantier, **When** le Bureau saisit sa référence de facture, **Then** il devient « Facturé », sort de « À facturer », au journal.
3. **Given** une étape rouverte d'un chantier terminé non facturé, **When** on ouvre « À facturer », **Then** il n'y est plus et redevient « En cours ».
4. **Given** le Bureau annule un chantier, **When** on ouvre la liste, le planning ou l'onglet du technicien, **Then** il n'apparaît plus que dans la liste filtrée « Annulés » ; réactivé, il revient tel quel.

---

### User Story 8 - Les étapes habituelles proposées à la création (Priority: P2)

Le bureau retape à chaque chantier les mêmes étapes : dépose, colonnes et dérivations, appareillage. « Nouveau chantier » les propose en rangées, nom modifiable, avec leurs dates sur le même écran ; celles qui ont leurs dates sont créées avec le chantier et son équipe par défaut, les autres restent proposées sur la fiche (le bureau crée souvent un chantier avant d'en connaître les dates, D-413). La liste se règle dans Paramètres.

**Why this priority**: demande du client (rang 10 de la relecture de couverture, 22.12.2026) ; elle épargne la saisie de trois étapes à chaque chantier, sans changer le reste du parcours.

**Independent Test**: le Bureau ouvre « Nouveau chantier », trouve les trois étapes, renomme la première, laisse la deuxième sans dates, donne les dates des deux autres et crée le chantier : il a deux étapes, avec l'équipe par défaut, et ses dates sont celles des étapes ; sur la fiche, « Ajouter une étape » propose la deuxième ; une étape avec une seule date refuse l'envoi, et rien n'est créé ; le Bureau change la liste dans Paramètres ; un technicien reçoit 403 sur le réglage.

**Acceptance Scenarios**:

1. **Given** le Bureau connecté et une liste jamais réglée, **When** il ouvre « Nouveau chantier », **Then** il voit « Dépose », « Colonnes et dérivations » et « Appareillage », chacune avec son nom modifiable, son début et sa fin, sans case à cocher ni date, et l'aide « Une étape est créée quand elle a ses dates. Les autres restent proposées sur la fiche. »
2. **Given** ces trois lignes, **When** il remplit les dates de la première et de la troisième, laisse la deuxième sans dates et crée le chantier, **Then** le chantier a deux étapes, avec ces noms et ces dates, et l'équipe par défaut dans chacune ; le message dit « créé avec 2 étapes » ; sur la fiche, « Ajouter une étape » propose « Colonnes et dérivations » (D-413).
3. **Given** une ligne avec une seule date, datée sans nom, ou dont la fin précède le début, **When** il crée le chantier, **Then** la page revient avec le message sous le champ en cause (la date qui manque, le nom ou la fin), ce qui était saisi est gardé, et rien n'est créé (ni chantier ni étape) ; des lignes sans dates ne bloquent rien.
4. **Given** le Bureau ou la Direction, **When** il ouvre Paramètres, « Chantiers », écrit une étape par ligne et enregistre, **Then** « Nouveau chantier » propose cette liste, dans cet ordre ; le changement est au journal ; une liste vide ne propose rien.
5. **Given** un technicien ou un sous-traitant, **When** il ouvre ou envoie le réglage, ou envoie « Nouveau chantier » avec des étapes, **Then** il reçoit 403, et rien ne change.

---

### User Story 9 - Aller au chantier et appeler le contact sur place (Priority: P2)

L'intervenant ouvre la fiche de son chantier : « Itinéraire » ouvre le service de cartes du téléphone sur l'adresse du chantier ; si le bureau a noté un contact sur place, son nom et son numéro sont là, avec « Appeler ».

**Why this priority**: demande du client (rang 12 de la relecture de couverture, 22.12.2026) ; même geste que sur la fiche d'une intervention (s1-08).

**Independent Test**: le bureau note « Camille Exemple, 022 000 00 00 » comme contact d'un chantier ; le technicien de l'équipe ouvre la fiche, voit le contact, « Appeler » compose le numéro, « Itinéraire » mène à l'adresse ; un technicien hors du chantier reçoit 404.

**Acceptance Scenarios**:

1. **Given** un chantier, **When** un membre de l'équipe ou le bureau ouvre sa fiche, **Then** « Itinéraire » mène au service de cartes sur l'adresse du chantier (Google Maps partout, iPhone et iPad compris : D-480, qui remplace le choix d'Apple Plans sur iPhone), dans un nouvel onglet.
2. **Given** « Nouveau chantier » ou la modification d'un chantier, **When** le bureau remplit « Contact sur place » et son « Téléphone » (facultatifs), **Then** ils sont enregistrés, et chaque changement passe au journal ; un numéro avec des lettres est refusé ; l'aide du champ demande un concierge ou un responsable et dit que toute l'équipe le lit, sous-traitants compris (D-563).
3. **Given** un contact avec un numéro, **When** un membre de l'équipe (sous-traitant d'une étape compris) ouvre la fiche, **Then** il lit le nom et le numéro, et « Appeler » compose ce numéro ; sans numéro, aucun bouton ; sans contact, rien n'est montré.
4. **Given** une fiche ouverte avant la mise en ligne (sans ces champs), **When** le bureau l'envoie, **Then** le contact déjà noté reste.

---

### User Story 10 - L'équipe ajoute un document à son chantier (Priority: P2)

Sur la fiche de son chantier, l'intervenant touche « Ajouter un document » (s1-10), choisit une de ses étapes et le fichier (un bon de livraison photographié, un relevé en PDF) : le document arrive dans « Documents », visible de toute l'équipe ; le bureau le relit et peut le cacher.

**Why this priority**: demande du client (rang 17 de la relecture de couverture, 22.12.2026) ; la quatrième tuile de la maquette s1-10.

**Independent Test**: le technicien de l'équipe de l'étape « Colonnes » envoie « releve.pdf » : il apparaît dans « Documents », sans prix, montré à l'équipe, au journal ; un technicien hors de l'équipe des étapes ne voit pas la tuile et reçoit 403, hors du chantier 404 ; un sous-traitant d'une autre étape ne peut pas choisir l'étape d'un autre.

**Acceptance Scenarios**:

1. **Given** un membre de l'équipe d'une étape, **When** il ouvre la fiche, **Then** la tuile « Ajouter un document » mène à une page qui propose ses étapes seulement, le fichier et un libellé facultatif, sans case de prix ni de visibilité.
2. **Given** un envoi valide, **When** le serveur l'enregistre, **Then** le document est rangé dans « Documents », lié à l'étape, montré à l'équipe, sans prix, quelles que soient les valeurs envoyées, et passe au journal avec son auteur.
3. **Given** un intervenant qui voit le chantier sans être dans l'équipe d'une étape, ou une étape retirée, **When** il ouvre la page ou l'envoie, **Then** il reçoit 403 et rien n'est ajouté ; hors du chantier ou sur un chantier annulé, 404 ; pour un sous-traitant, 403.
4. **Given** l'étape d'un autre (envoyée à la main), **When** le formulaire arrive, **Then** l'envoi est refusé avec un message, rien n'est ajouté ; le serveur relit l'équipe sous le verrou du chantier.
5. **Given** un chantier facturé, ou terminé pour un sous-traitant, **When** l'intervenant envoie un document, **Then** un message sans mot de la facturation le dit et rien n'est ajouté ; la tuile n'est pas montrée.
6. **Given** un fichier qui n'est ni un PDF, ni une image JPEG, PNG ou WebP, ni une vidéo MP4 ou MOV, ni un tableur .xlsx ou CSV (d'après son contenu), ou qui dépasse sa limite (20 Mo ; 50 Mo pour une vidéo), **When** le bureau l'envoie, **Then** il est refusé avec le même message que dans « Documents » (D-694).
7. **Given** un document envoyé par l'équipe, **When** le bureau le marque « Contient des prix » ou le rend « Bureau seulement », **Then** l'équipe ne le voit plus (liste et adresse directe, 404).

---

### User Story 11 - Les fiches du répertoire montrent les interventions et les chantiers (Priority: P3)

Le bureau ouvre la fiche d'une régie : il voit ses interventions, les plus récentes d'abord ; il ouvre la fiche d'un immeuble : il voit ses chantiers, en cours ou passés, sous l'historique des demandes.

**Why this priority**: demande du client (relecture de couverture, 22.12.2026) ; la recherche et les listes le permettent déjà, en plus de gestes.

**Independent Test**: une régie fictive a trois interventions : sa fiche les liste, la plus récente d'abord, avec leur nombre ; un immeuble a un chantier en cours et un chantier annulé : sa fiche les liste avec leur état ; un technicien reçoit 403 sur les deux fiches.

**Acceptance Scenarios**:

1. **Given** un demandeur, **When** le bureau ouvre sa fiche, **Then** le bloc « Interventions (n) » liste ses interventions dans les rangées de la liste des demandes (numéro, date de réception, lieu, demande, statut ; une carte par intervention au téléphone), la plus récente d'abord, 20 au plus, avec « Voir toutes » vers le suivi au-delà ; sans intervention, une phrase le dit.
2. **Given** un immeuble, **When** le bureau ouvre sa fiche, **Then** le bloc « Chantiers (n) » liste tous ses chantiers dans les rangées de la liste des chantiers (nom, numéro, dates, client, avancement, état), annulés compris, chacun menant à sa fiche, sans montant ; sans chantier, une phrase le dit ; la fiche d'un lieu n'a pas ce bloc.
3. **Given** le terrain, **When** il ouvre l'une de ces fiches, **Then** il reçoit 403 (le répertoire est au bureau).
4. **Given** un client ou une régie, **When** le bureau ouvre sa fiche, **Then** il la lit en cartes (nom en titre et type dessous ; coordonnées avec liens d'appel et d'e-mail, ou « Aucune coordonnée », que « Modifier » complète : D-615) puis « Interventions (n) », « Chantiers (n) » (ceux dont il est le client) et « Immeubles gérés (n) » en rangées ; « Modifier » ouvre sa page de correction, la fiche n'accepte plus d'envoi (405) (relecture C-G7).
5. **Given** un immeuble, **When** le bureau ouvre sa fiche, **Then** sa régie est dans une carte (« Aucune régie. » sinon) et ses lieux en rangées ; **Given** un logement, **Then** ses occupants sont dans une carte (relecture C-G7).
6. **Given** un immeuble ou un lieu avec plus de 20 demandes, **When** le bureau ouvre sa fiche, **Then** « Historique des demandes (n) » montre les 20 plus récentes dans les rangées de la liste des demandes (une carte par demande au téléphone, numéro jamais coupé), puis « Voir toutes » ouvre le suivi filtré exactement sur cet immeuble ou ce lieu, écrit au-dessus de la liste avec « Retirer ce filtre » (I-4, vu dans le vrai Safari d'iPhone : la fiche faisait 36 000 px).

---

### Edge Cases

- Chantier sans étape : « En préparation », « Dates à fixer », 0 %, absent du planning ; il ne peut pas être « Terminé ».
- Étape sur un jour fermé (jour férié, fermeture, week-end non travaillé) : une étape n'occupe que ses jours ouvrés (D-271) ; un jour fermé reste « Fermé », jamais « Sur chantier », au jour, au mois et sur le téléphone ; la barre de la semaine va de son premier à son dernier jour occupé montré ; une étape posée seulement sur des jours fermés ne se voit qu'à sa fiche, dans la liste et aux échéances.
- Étape sans personne dans son équipe : aucune barre ni carte ; elle reste sur la fiche, dans la liste et aux échéances, et son retard est signalé comme les autres.
- Aucun compte actif de la Direction au moment du contrôle : rien n'est marqué comme signalé ; le retard part au premier contrôle qui trouve un compte actif (D-274).
- Intervenant désactivé ou qui n'intervient plus sur le terrain : son nom reste dans l'historique et les équipes passées, il ne se propose plus pour une équipe et perd l'accès.
- Technicien retiré de toutes les équipes : il perd l'accès au chantier aussitôt (404) ; ses photos et observations restent.
- Deux personnes terminent la même étape en même temps : une seule fin est enregistrée ; l'autre voit l'étape déjà terminée, sans erreur.
- Chantier facturé : ses étapes ne changent plus (ajout, dates, équipes, fin, réouverture, retrait), pour personne ; le bureau efface d'abord la référence de facture (au journal), le chantier redevient « Terminé » et « À facturer », puis il corrige. Photos, observations, plans et documents restent possibles. Le numéro et le montant du devis et le budget d'heures ne changent plus non plus (D-674) ; le reste de la fiche (nom, contact, équipe, photo) se corrige encore.
- Annulation : refusée pour un chantier facturé ; un chantier annulé puis réactivé revient tel qu'il était (étapes, équipes, fins).
- Technicien dans l'équipe d'une autre étape que celle qu'il veut terminer : il voit l'étape, sans le bouton « Terminer » ; un envoi direct est refusé (403).
- Étape retirée : seulement par le bureau, et seulement sans photo ni observation (non retirées) et non terminée ; sinon elle reste.
- Dates d'une étape : la fin ne précède jamais le début ; une étape d'un seul jour est permise.
- Envoi de photos ou de documents trop gros, d'un format refusé ou abîmé : message clair, rien n'est enregistré.
- Photos, observation ou document de l'équipe envoyés deux fois par le même formulaire (réponse perdue, double appui) : enregistrés une seule fois ; le second envoi mène à la même page, qui montre ce qui est enregistré, avec « Déjà enregistré : votre premier envoi était bien arrivé. Si vous avez changé quelque chose depuis, vérifiez ici et ajoutez ce qui manque. » (D-562, D-566).
- Retour en arrière sur un formulaire déjà envoyé : un formulaire neuf ; une nouvelle saisie est enregistrée (D-566).
- Retard : une étape dont la date de fin est un vendredi est « En retard » dès le samedi ; la notification part le lundi à partir de 7 h (premier jour ouvré), sauf si l'étape a été terminée entre-temps. Tant que la Direction n'a pas choisi le canton, seuls les jours fermés par les horaires de l'entreprise (le samedi et le dimanche par défaut) comptent pour ce contrôle.
- Retard de plusieurs étapes d'un même chantier découvert au même contrôle : un seul message, qui donne les numéros des étapes.
- Étape terminée à temps puis rouverte après sa date de fin : elle est en retard, et la Direction est notifiée une fois (ce retard n'avait jamais été signalé).
- Personne du bureau qui intervient aussi sur le terrain : elle a la vue du bureau.
- Deux chantiers portant le même nom : permis ; le numéro les distingue.
- Deux personnes corrigent le même chantier, la même étape ou le même document : la deuxième n'écrase rien ; sa saisie reste à l'écran, le message nomme les champs changés entre-temps et mène à « Ouvrir la dernière version » (D-671).

## Requirements *(mandatory)*

### Functional Requirements

**Fiche, étapes et liste (US1)**

- **FR-001**: La rubrique « Chantiers » DOIT donner au bureau (Direction et Bureau) la liste des chantiers, avec une recherche (nom, numéro, client, adresse entière : rue, numéro, NPA, localité, dans n'importe quel ordre ; numéro du devis et référence de facture, D-678) et un filtre par état (En préparation, En cours, Terminés, Annulés ; par défaut, ceux qui ne sont ni terminés ni annulés), au style de la liste de référence (s1-16) : photo, nom, numéro, client, lieu, dates, avancement, état.
- **FR-002**: Le bureau DOIT pouvoir créer et modifier un chantier : nom (obligatoire), client (un demandeur du répertoire, trouvé ou créé comme pour une demande), lieu (un immeuble du répertoire : rue, numéro, NPA, localité), référence et montant du devis bexio (facultatifs), responsable (facultatif, un compte actif), équipe par défaut (des intervenants actifs du terrain), photo (facultative). Un numéro unique « CH-AAAA-NNN » (une série par année, distincte de celle des interventions) est attribué à la création et n'est jamais réutilisé.
- **FR-003**: Les dates d'un chantier DOIVENT être le début de sa première étape et la fin de sa dernière ; sans étape : « Dates à fixer ».
- **FR-004**: L'état d'un chantier DOIT être : « Annulé » s'il est annulé par le bureau ; sinon « Terminé » si toutes ses étapes (au moins une) sont terminées ; sinon « En cours » si une étape est terminée ou a commencé ; sinon « En préparation ».
- **FR-005**: Le bureau DOIT pouvoir ajouter, modifier et retirer des étapes : libellé (obligatoire), date de début et date de fin (la fin pas avant le début), équipe (l'équipe par défaut du chantier à l'ajout, modifiable). Les étapes DOIVENT être numérotées dans l'ordre de leurs dates. Le retrait d'une étape n'est permis que sans photo, sans observation et si elle n'est pas terminée.
- **FR-006**: Seuls la Direction et le Bureau DOIVENT pouvoir changer la fiche, les étapes, leurs dates et leurs équipes (contrôle côté serveur ; 403 pour un technicien).
- **FR-007**: L'avancement DOIT être le nombre d'étapes terminées sur le nombre total, en barre et en pourcentage entier (0 % sans étape).
- **FR-008**: Chaque changement important DOIT passer au journal : création et changements de la fiche, étapes ajoutées, changées ou retirées, fins et réouvertures, photos, documents, observations, annulation, réactivation, référence de facture.

**Terrain (US2)**

- **FR-010**: Un technicien DOIT voir les chantiers non annulés dont il est responsable, ou membre de l'équipe par défaut ou de l'équipe d'une étape, dans l'onglet « Chantiers » du téléphone et dans le menu ; tout autre chantier, et ses fichiers, lui répondent 404. Sa recherche ne lit ni le client, ni le devis, ni la facture : un de ces numéros ne trouve rien, comme un numéro qui n'existe pas (D-221, D-678).
- **FR-011**: La fiche d'un chantier DOIT être la même au bureau et au téléphone ([F110]) : en-tête (retour, « Chantier », état), carte (photo, nom, lieu, dates, avancement), onglets Étapes, Photos (n), Plans (n), Documents (n), étapes en frise (numéro, libellé, dates, état : Terminée, En cours, À venir, En retard ; deux vignettes et « +n »), actions « Ajouter des photos » et « Observation / Remarque » ; le bureau a en plus les informations et actions qui lui sont réservées.
- **FR-012**: Seuls un membre de l'équipe de l'étape, le responsable du chantier et le bureau DOIVENT pouvoir marquer l'étape terminée (refus côté serveur pour les autres, même s'ils voient le chantier) ; sans photo de cette étape, un rappel DOIT proposer d'en ajouter ou de terminer quand même, sans jamais bloquer.
- **FR-013**: Les mêmes personnes DOIVENT pouvoir rouvrir une étape terminée ; l'historique de l'étape DOIT garder chaque fin et chaque réouverture (qui, quand) et le bureau le lit sur la fiche. Les étapes d'un chantier facturé ne se terminent ni ne se rouvrent plus (voir FR-061).
- **FR-014**: Toute personne qui voit le chantier, technicien compris, DOIT pouvoir ajouter des photos à une étape (plusieurs à la fois, mêmes formats, limites et réduction que les photos des interventions) ; l'auteur ou le bureau peut retirer une photo, au journal.
- **FR-015**: Toute personne qui voit le chantier DOIT pouvoir écrire une observation (texte, dictée du clavier du téléphone comprise) liée à une étape ou au chantier, avec des photos facultatives ; aucune notification ([F146]) ; l'auteur ou le bureau peut la retirer, au journal.

**Planning et accueil (US3)**

- **FR-020**: La semaine du bureau et le « Planning des équipes » du tableau de bord DOIVENT montrer chaque étape non annulée en barre verte sur la ligne de chaque intervenant de son équipe, de son premier à son dernier jour occupé montré (une étape occupe ses jours ouvrés, D-271, et n'ajoute jamais la colonne d'un jour fermé, samedi ou dimanche compris), avec le libellé « Chantier <nom> – <étape> » et un lien vers la fiche ; si elle est en retard, la barre reste verte, bordée de rouge, avec le triangle d'alerte et « En retard » écrit (info-bulle, lecteurs d'écran, sous la barre au téléphone) : le rouge plein est réservé aux urgences (D-453, 22.12.2026 ; barre entièrement rouge avant).
- **FR-021**: Le jour du planning DOIT donner à chaque intervenant d'une étape qui occupe ce jour (jour ouvré, D-271) la ligne « Sur chantier » (nom et étape) et ne jamais le dire « Disponible » ce jour-là ; ses lignes d'absence et d'intervention du même jour restent affichées ; un jour férié ou fermé reste « Fermé ».
- **FR-022**: Le mois du planning DOIT marquer les intervenants sur chantier chaque jour occupé de leurs étapes (D-271), et la phrase lue par les lecteurs d'écran DOIT le dire.
- **FR-023**: La semaine du technicien et son accueil DOIVENT montrer ses étapes comme des cartes vertes « Chantier » (libellé de l'étape, lieu, « Étape n sur N » et N segments) ; le compteur « Chantier » (nombre de chantiers distincts dont une étape de son équipe occupe aujourd'hui, D-271) DOIT remplacer « À venir » ; « Aujourd'hui » montre d'abord son intervention en cours, sinon la prochaine à démarrer avec son bouton « Démarrer l'intervention », puis les étapes qui occupent aujourd'hui (elles n'ont pas d'heure), puis ses autres interventions par heure, comme la maquette s1-07 ; la rangée d'aujourd'hui de sa semaine suit le même ordre, les autres jours montrent les étapes puis les interventions par heure (D-359, 22.12.2026 : la maquette prime sur l'ordre « étapes d'abord » écrit avant) ; les segments d'une carte s'allument jusqu'à son étape, en contour tant qu'elle n'a pas commencé, et une étape en retard reste rouge (D-359) ; « À venir » montre les étapes qui n'occupent pas aujourd'hui, par leur prochain jour occupé, et les prochaines interventions, dans l'ordre des dates, une étape avant une intervention du même jour ; « Pas encore terminées » montre d'abord les étapes en retard des équipes dont il fait partie (cartes vertes avec « En retard » écrit, par date de fin), comptées dans « Pas terminées » (D-272).
- **FR-024**: Un chantier annulé NE DOIT apparaître ni au planning, ni sur l'accueil, ni dans l'onglet du technicien.
- **FR-025**: Sans chantier, le planning (semaine, jour, mois), le tableau de bord et l'accueil du technicien DOIVENT rester ceux du lot 002 et des lots suivants : mêmes barres, mêmes jours montrés, mêmes lignes « Disponible », mêmes phrases ; seuls les compteurs et blocs de D-220 changent.
- **FR-026**: Après « Planifier », le bureau DOIT être averti, sans blocage, pour chaque intervenant affecté qu'une étape occupe un jour du rendez-vous (jours occupés, D-271), comme il l'est pour une absence ou un jour fermé (D-275) ; pas pour un rendez-vous après l'heure de fin de l'entreprise, sauf étape à l'heure (recette R15-1, D-812).

**Retards (US4)**

- **FR-030**: Une étape non terminée après sa date de fin DOIT être « En retard » (mot et rouge, jamais la couleur seule) partout où elle se lit : fiche, liste, tableau de bord, planning, cartes du technicien (sur son accueil : « Pas encore terminées », D-272).
- **FR-031**: Le contrôle des retards, répété tout au long de chaque jour ouvré (jour d'ouverture de l'entreprise selon ses horaires, du lundi au vendredi par défaut, hors jours fériés et fermetures) à partir de 7 h (heure suisse), DOIT notifier chaque compte actif de la Direction des étapes nouvellement en retard, par la cloche et ses appareils (lot F2), sans priorité d'urgence, une seule fois par étape et par date de fin : un seul message par chantier et par contrôle, qui donne le numéro du chantier, les numéros des étapes et leur date de fin prévue, jamais un nom, une adresse ou un prix. Une nouvelle date de fin qui passe à son tour fait un nouveau retard ; une réouverture sans changement de date, non, sauf si ce retard n'avait jamais été signalé.
- **FR-032**: Un chantier annulé, une étape terminée ou un chantier facturé NE DOIVENT jamais être notifiés.
- **FR-033**: Un échec du contrôle des retards NE DOIT pas passer inaperçu : la surveillance du serveur le signale après 10 minutes sans contrôle réussi, comme une panne du contrôle des retards, distincte d'une panne des alertes d'urgence (D-273) ; rien n'est marqué comme signalé, et la passe suivante recommence ; les urgences du lot F2 de la même passe sont livrées avant le contrôle.

**Plans et documents (US5)**

- **FR-040**: Le bureau DOIT pouvoir ajouter des plans et des documents (les mêmes fichiers que dans « Documents » : PDF, images, vidéos de 50 Mo, tableurs, D-694 ; une vidéo ou un tableur n'est jamais un plan, un tableur reste « Bureau seulement » et se télécharge toujours ; une image est enregistrée sans la position ni les informations du téléphone, D-554), les classer « Plan » ou « Document », les marquer « Contient des prix » et choisir « Montré à l'équipe » (le mot de « Documents », lot L5, C-G2 ; un document à prix s'y lit « Bureau seulement » avec la marque « prix ») ; un document avec prix NE DOIT jamais être montré à l'équipe (refus du formulaire et contrôle du serveur).
- **FR-041**: Un technicien NE DOIT voir que les plans et documents visibles par l'équipe et sans prix ; tout autre fichier lui répond 404, même par son adresse directe ; aucune page, fichier ou notification qui lui est servi ne contient le montant ou la référence du devis, le nom ou le libellé d'un document qu'il ne peut pas ouvrir, l'état de facturation, ni le journal (infobulles et compteurs compris).
- **FR-042**: Le bureau DOIT pouvoir changer ces choix et retirer un plan ou un document, au journal.

**Tableau de bord (US6)**

- **FR-050**: Le tableau de bord DOIT montrer quatre compteurs : « Interventions du jour », « Chantiers en cours » (nombre, lien vers la liste filtrée), « À planifier » (à la place de « Documents récents » jusqu'au lot F8) et « À facturer » ; le nombre « À reprogrammer » DOIT figurer en rouge sur l'entrée « Interventions » du menu et sur son onglet, lu par les lecteurs d'écran (« n à reprogrammer »), et disparaître à zéro.
- **FR-051**: Le bloc « Échéances chantiers » DOIT lister les étapes à finir des chantiers ni annulés ni facturés : en retard d'abord (rouges), puis par date de fin, avec le chantier, l'étape et la date, trois au plus (comme la maquette s1-13 : D-207, qui remplace « cinq ») ; les entretiens restés sans rendez-vous après leur échéance y tiennent sur une seule ligne, comme un retard (D-780) ; deux lignes de plus quand l'écran a la hauteur (décision 30 de la recette finale, look-c n° 11 ; spécification 007, FR-049), et « Voir tout » vers la liste des chantiers.
- **FR-052**: Le bloc « Chantiers en cours (n) » DOIT montrer trois chantiers à l'état « En cours » au plus (n les compte tous, retards compris), ceux dont la fin prévue est la plus proche : photo (ou l'illustration), nom, barre d'avancement et pourcentage ; deux lignes de plus quand l'écran a la hauteur (décision 30 de la recette finale, look-c n° 11 ; spécification 007, FR-049), et « Voir tout » vers la liste filtrée « En cours ».
- **FR-053**: L'accueil du bureau au téléphone DOIT reprendre les mêmes quatre compteurs que le tableau de bord ; le nombre « À reprogrammer » y figure sur l'entrée « Interventions » du menu.

**Fin et facturation (US7)**

- **FR-060**: Un chantier terminé sans référence de facture DOIT figurer dans « À facturer » (avec les interventions) jusqu'à la saisie de sa référence ; le compteur « À facturer » additionne les interventions terminées et ces chantiers.
- **FR-061**: Le bureau DOIT pouvoir saisir, corriger ou effacer la référence de facture d'un chantier terminé, sur la fiche : saisie, il devient « Facturé » ; effacée, il redevient « À facturer » ; chaque changement au journal ; le technicien ne voit que « Terminé ». Les étapes d'un chantier facturé NE DOIVENT plus changer (ajout, dates, équipes, fin, réouverture, retrait), pour personne, ni son devis et son budget d'heures (D-674) ; photos, observations, plans, documents et le reste de la fiche restent possibles.
- **FR-062**: Le bureau DOIT pouvoir annuler un chantier non facturé et réactiver un chantier annulé, tel qu'il était, au journal ; un chantier annulé garde toutes ses données (B-77).

**Étapes habituelles (US8, lot L5, D-485)**

- **FR-080**: « Nouveau chantier » DOIT proposer les étapes habituelles, une rangée chacune, avec son nom modifiable, sa date de début et sa date de fin, sur le même écran que la fiche ; chaque étape qui a ses deux dates DOIT être créée avec le chantier, avec l'équipe par défaut choisie ; une étape sans date n'est ni créée ni contrôlée, et « Ajouter une étape » de la fiche DOIT proposer les noms habituels qu'aucune étape du chantier ne porte encore (D-413). La modification d'un chantier ne les propose pas.
- **FR-081**: Une étape avec une seule date, datée sans nom, ou dont la fin précède le début, DOIT refuser l'envoi avec un message sous le champ en cause ; rien n'est alors créé (ni chantier ni étape), et la saisie revient telle quelle. Dix étapes au plus à la création ; un envoi sans les lignes des étapes (page ouverte avant la mise en ligne, D-071) crée le chantier seul, comme avant, et la case « cochée » d'une page plus ancienne est ignorée : seules les dates comptent.
- **FR-082**: Le bureau (Direction et Bureau) DOIT régler la liste dans Paramètres, onglet « Chantiers » (D-718) : une étape par ligne, 120 caractères et 10 étapes au plus, dans l'ordre du chantier ; tant qu'elle n'a jamais été enregistrée, la liste du client est proposée (« Dépose », « Colonnes et dérivations », « Appareillage ») ; chaque changement passe au journal ; changer la liste ne touche aucune étape déjà créée. Le Bureau ne voit, dans Paramètres, que cet onglet ; le terrain reçoit 403.

**Itinéraire et contact sur place (US9, lot L5, D-487)**

- **FR-083**: La fiche d'un chantier DOIT proposer « Itinéraire », qui ouvre le service de cartes sur l'adresse du chantier avec le lien des interventions (``route_url`` : Google Maps partout, iPhone et iPad compris, D-480), à toute personne qui ouvre la fiche.
- **FR-084**: Le bureau DOIT pouvoir noter, à la création et à la modification, un contact sur place facultatif : nom (120 caractères) et téléphone (30 caractères ; chiffres, espaces et « + ( ) - . » seulement) ; chaque changement passe au journal ; un envoi sans ces champs (page d'avant la mise en ligne) ne les change pas. L'aide du champ DOIT dire qui noter (concierge ou responsable, jamais un occupant) et qui le lit (l'équipe du chantier, sous-traitants compris) (D-563).
- **FR-085**: Toute personne qui ouvre la fiche DOIT lire le contact sur place, et « Appeler » (lien ``tel:``) quand il a un numéro ; le terrain ne le modifie jamais (403).

**Document ajouté par l'équipe (US10, lot L5, D-488, TM-102)**

- **FR-086**: Un membre de l'équipe d'une étape non retirée (technicien ou sous-traitant) DOIT pouvoir ajouter un document au chantier depuis la tuile « Ajouter un document » de la fiche, en choisissant une de ses étapes ; tout autre intervenant reçoit 403 (404 hors du chantier), et le bureau est mené à son propre formulaire.
- **FR-087**: Le document envoyé par l'équipe DOIT être un PDF ou une image (JPEG, PNG ou WebP reconnus sur leur contenu, 20 Mo au plus, nom généré, image enregistrée sans la position ni les informations du téléphone, D-554) ; il DOIT être rangé dans « Documents », lié à l'étape, montré à l'équipe et jamais « Contient des prix », quelles que soient les valeurs envoyées ; il passe au journal du chantier avec son auteur.
- **FR-088**: Le serveur DOIT relire, sous le verrou du chantier, l'étape (de ce chantier, non retirée), l'équipe de l'étape et l'état du chantier : rien sur un chantier annulé ou facturé, ni, pour un sous-traitant, terminé ; le message du terrain ne dit jamais la facturation.
- **FR-089**: Le bureau DOIT pouvoir cacher, marquer « Contient des prix », reclasser ou retirer un document envoyé par l'équipe (FR-042) ; l'équipe ne le voit alors plus (liste et adresse directe).

**Fiches du répertoire (US11, lot L5, D-490)**

- **FR-090**: La fiche d'un demandeur DOIT lister ses interventions, la plus récente d'abord (20 au plus, leur nombre, et « Voir toutes » : le suivi filtré par son nom) ; le bloc vient de l'app des interventions par le registre du répertoire (`register_requester`), dans les droits de la personne.
- **FR-092** (relecture C-G7): Les fiches d'un client ou d'une régie, d'un immeuble et d'un lieu DOIVENT être en cartes, comme celle d'une entreprise ; la fiche d'un client DOIT montrer aussi ses chantiers (bloc de l'app des chantiers, `register_requester`) et ses immeubles en rangées ; sa correction DOIT avoir sa page (`directory:requester_update`, journal inchangé), la fiche étant en lecture seule.
- **FR-093** (I-4): L'historique des demandes d'un immeuble ou d'un lieu DOIT montrer les 20 plus récentes dans les rangées de la liste des demandes, avec leur nombre, puis « Voir toutes » vers le suivi (`/suivi/?etat=toutes&immeuble=…` ou `&lieu=…`) ; ce filtre est exact (le champ « Adresse » prend aussi les numéros voisins), gardé quand un autre filtre change et suivi par les exports ; un immeuble ou un lieu inconnu donne le message d'un filtre invalide, sans liste.
- **FR-094** (I-5): Les tuiles d'action de la fiche ne DOIVENT jamais couper un mot : deux par rangée au téléphone (une tuile seule prend la rangée), toutes sur une rangée sous les étapes jusqu'à 1024 px, puis, au bureau, une par rangée dans la colonne de droite ; sous 1024 px, la fiche n'a qu'une colonne *(D-610, 22.12.2026)*.
- **FR-095** (R31-9): Une correction (fiche, étape et son équipe, fin annoncée, document, étapes habituelles, coût horaire, référence de facture, acompte, classement d'un travail supplémentaire) NE DOIT jamais remplacer sans un mot ce que quelqu'un d'autre a enregistré depuis l'ouverture de la page : rien n'est enregistré, la saisie reste, le message dit ce qui a changé *(D-671, 22.12.2026)*.
- **FR-096** (R33-2 à R33-4): Une photo touchée DOIT s'ouvrir dans l'application, sur fond noir : la photo entière, « Fermer », « Précédente », « Suivante », son étape, qui et quand, avec ses voisines (celles de son étape, de son observation ou de son travail supplémentaire, sinon tout l'onglet « Photos ») ; « +4 » ouvre les photos de cette étape ; sans script, des liens ; mêmes droits que la photo, relus à chaque demande. L'onglet « Photos » DOIT être rangé par étape, dans l'ordre du chantier, la plus récente d'abord, « Sans étape » à la fin. La même page sert aux photos d'une intervention et d'un groupe *(D-679, D-680, 22.12.2026)*.
- **FR-097** (R33-11): « Ajouter des photos », « Observation » et « Travaux supplémentaires » DOIVENT proposer l'étape du bouton touché, sinon l'étape en cours de la personne (celle du chantier pour le bureau) ; elle se change avant l'envoi *(D-681, 22.12.2026)*.
- **FR-098** (R33-1, R33-5, R33-7, R35-4): Les photos choisies (« Ajouter des photos », « Observation », « Travaux supplémentaires ») DOIVENT se voir en petit avant l'envoi, chacune avec « Retirer » ; ce qui manque est dit avant l'envoi, sous son champ, et le message part une fois corrigé ; un envoi refusé NE DOIT perdre ni le texte ni les photos, et montre celle qui est refusée ; sur un chantier devenu fermé pour la personne, la page le dit et garde la saisie *(D-682, 22.12.2026)*.
- **FR-099** (R28-2, R46-2, R39-2, R40-4): Au choix de l'équipe d'une étape, chaque nom DOIT porter ce que la personne a déjà entre les deux dates (absence sans motif, jours non travaillés, travaux), les sous-traitants à part avec leur entreprise ; la liste suit les dates sans perdre les cases cochées. Une étape enregistrée DOIT dire au bureau, sans rien refuser ni alerter personne : jours tous fermés, absence d'un membre, personne qui n'y travaille aucun jour, accès d'un sous-traitant qui finit avant elle, avec « Prolonger l'accès ». La fiche garde les deux constats qui durent : « Tous ses jours sont fermés … : à déplacer. » pour tous ceux qui la voient, l'accès trop court pour le bureau *(D-684, 23.12.2026)*.
- **FR-100** (R32-1): Le bureau DOIT pouvoir décaler une étape et toutes les suivantes en un seul enregistrement (« Décaler la suite ») : même décalage en jours ouvrés, nombre de jours de travail, moment et équipe gardés, étapes terminées inchangées ; un aperçu des dates avant et après, des jours fermés sautés, des absences et des accès trop courts précède l'enregistrement, qui n'enregistre que l'aperçu montré ; chaque personne reçoit une seule alerte. Le terrain et les sous-traitants NE DOIVENT ni la voir ni l'ouvrir (403) *(D-801, 23.12.2026)*.
- **FR-101** (R39-3): Au terrain, la liste des chantiers DOIT dire l'étape de la personne et ses deux dates (« Votre étape : …, du 19.01 au 26.01 »), jamais celle d'une autre équipe comme si c'était la sienne ; la fiche marque « Votre étape » ; un accueil sans travail du jour montre sa prochaine étape avec son lien *(D-802, 23.12.2026)*.
- **FR-102** (R31-5, R31-8, R33-8, R38-7): La carte d'une étape DOIT être la même pour tous et sur tous les écrans : rang, nom, dates et état à gauche, deux photos à droite ; « Terminer » ou « Annoncer la fin » sur la seule étape où l'on travaille, tous les autres gestes permis dans « ⋯ » ; une étape terminée dit son jour, jamais une fin annoncée *(D-803, 23.12.2026)*.
- **FR-103** (R34-2): Un ouvrier DOIT pouvoir retirer, après une question, un document qu'il a lui-même envoyé, le jour même (jour suisse) et tant que le chantier n'est pas facturé : l'équipe ne le voit plus, le fichier n'est jamais effacé et le bureau lit qui l'a retiré et quand. Ensuite, la ligne dit « Demandez au bureau pour le retirer ». Personne d'autre au terrain, et jamais un sous-traitant *(D-804, 23.12.2026)*.
- **FR-104** (R34-3): Dans « Plans » et « Documents » d'un chantier, chaque ligne DOIT dire qui a ajouté le fichier, après sa date, comme la rubrique « Documents » et l'onglet « Photos » ; un sous-traitant avec son entreprise ; un document de l'immeuble aussi.
- **FR-105** (R35-5): Sur la fiche d'un chantier annulé, une étape non terminée DOIT se lire « Annulée », en gris : rien n'y est en cours ni en retard. Une étape terminée le reste ; réactivé, le chantier retrouve l'état de chaque étape.
- **FR-106** (D-803): La fiche d'un chantier imprimée DOIT garder entiers, sur une même feuille, une étape, un travail supplémentaire, un acompte, une photo avec sa légende, un document et une ligne de l'historique, et aucun titre seul en bas d'une feuille. L'état d'une étape s'y lit en mots, un nom de fichier en entier ; ni lien vers un geste, ni conseil pour l'écran.
- **FR-091**: La fiche d'un immeuble DOIT lister tous ses chantiers, annulés compris (nom, numéro, dates, client, avancement, état), sans prix ; le bloc vient de l'app des chantiers par le registre du répertoire (`register`) ; la fiche d'un lieu ne l'a pas.

**Transverse**

- **FR-070**: Chaque droit DOIT être contrôlé côté serveur, par objet, et couvert par des tests négatifs pour chaque rôle et chaque nouvelle adresse.
- **FR-071**: Rien NE DOIT être supprimé physiquement (B-77), sauf le fichier d'une photo ou d'un document retiré, comme pour les pièces jointes ; chantiers, étapes, observations et historique restent.
- **FR-072**: Les écrans DOIVENT être utilisables au téléphone (aucun défilement horizontal dès 320 px, cibles de 44 px), accessibles (contraste, lecteurs d'écran, jamais la couleur seule), sans élargir la politique de sécurité du contenu.
- **FR-073**: Le menu, l'onglet « Chantiers » du téléphone et les tuiles « Chantiers » de l'« Accès rapide » (bureau et technicien) DOIVENT mener à la rubrique ; la rubrique remplace la page « Bientôt » à la même adresse (D-144).
- **FR-074**: Des données fictives DOIVENT permettre les essais locaux (chantiers, étapes, équipes) ; jamais sur le dev partagé.
- **FR-075**: Les changements de la base DOIVENT rester compatibles avec la version en service (mise en ligne sans interruption, D-071), et un retour arrière NE DOIT casser aucune page : une donnée écrite par la nouvelle version (par exemple une notification d'un type nouveau) reste lisible par la précédente (D-270).
- **FR-076**: Au terrain, la rangée des ajouts (photos, document, observation, travaux supplémentaires) DOIT suivre directement les étapes, sur une seule colonne ; l'historique du bureau DOIT montrer dix lignes puis « Voir tout », sans les changements de photo ; « Annuler » ou « Réactiver le chantier » DOIT être tout en bas de la fiche, à l'écart ; les photos d'une étape sont à côté de son titre seulement *(lot « premiers pas » et relecture iOS, 22.12.2026)* (D-537, D-539).
- **FR-077**: Quand un sous-traitant annonce une fin qui dépasse la fin prévue de son étape, la frise DOIT écrire l'écart (« 3 jours après la fin prévue ») pour tous ceux qui voient la fiche *(lot « premiers pas » et relecture iOS, 22.12.2026)* (D-534).

### Key Entities *(include if feature involves data)*

- **Chantier** : un travail long chez un client, du devis accepté à sa fin ; numéro, nom, client (répertoire), lieu (immeuble du répertoire), référence et montant du devis (bureau), responsable facultatif, équipe par défaut, photo facultative, annulation, référence de facture ; ses dates, son état et son avancement se déduisent de ses étapes.
- **Étape** : une phase numérotée du chantier, avec son libellé, ses dates, son équipe et sa fin (qui, quand) ; son état (À venir, En cours, Terminée, En retard) se déduit de ses dates et de sa fin ; elle garde le dernier retard notifié.
- **Équipe** : les intervenants d'une étape (et ceux de l'équipe par défaut du chantier).
- **Photo de chantier** : une image réduite, rattachée à une étape (ou au chantier), avec son auteur et sa date, éventuellement à une observation.
- **Observation** : un texte daté d'une personne, rattaché au chantier ou à une étape, avec ses photos.
- **Plan ou document** : un fichier rangé avec le chantier ; nature (plan ou document), « contient des prix », « visible par l'équipe » ; envoyé par l'équipe (lot L5), l'étape de son auteur.
- **Historique** : les entrées du journal du chantier (fins, réouvertures, changements), lues sur la fiche par le bureau.
- **Étapes habituelles** (lot L5) : la liste proposée à « Nouveau chantier », une seule pour l'entreprise, réglée par le bureau ; son dernier réglage (qui, quand).
- **Contact sur place** (lot L5) : nom et téléphone facultatifs d'une personne à joindre sur le chantier, notés par le bureau, lus par toute l'équipe.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Le Bureau crée un chantier de trois étapes avec leurs équipes en moins de 3 minutes, sans aide.
- **SC-002**: Un technicien termine une étape en deux gestes depuis l'onglet « Chantiers » (trois avec le rappel des photos).
- **SC-003**: 100 % des tests négatifs passent : un technicien n'obtient jamais le montant ni la référence du devis, un document avec prix ou non choisi, l'état de facturation, ni un chantier qui n'est pas le sien.
- **SC-004**: Un retard donne exactement une notification par compte actif de la Direction, vérifié sur deux contrôles le même jour et le lendemain.
- **SC-005**: Un chantier de trois étapes avec équipes apparaît dans la semaine, le jour et le mois du bureau et dans la semaine, l'accueil et l'onglet de chaque intervenant (parcours de bout en bout).
- **SC-006**: Aucune page du lot ne défile horizontalement à 320 px, et toutes passent le contrôle d'accessibilité automatique au téléphone (390 × 844) et au bureau (1280 × 800).
- **SC-007**: Les planches côte à côte (s1-10, s1-13, s1-07, s1-16) montrent des écrans quasi identiques aux maquettes, chaque écart justifié par écrit.

## Assumptions

- Le chantier est créé à la main par le bureau quand le devis est accepté ; la proposition des devis acceptés de bexio attend le lot F13 (D-110).
- « Travaux supplémentaires », acomptes, budget d'heures et rentabilité sont au lot F7 ; le total des heures au lot F6 ; « Documents récents » et la recherche globale au lot F8 ; les sous-traitants au lot F11 ; la reprise des tableaux Excel au lot F15. Le bouton « Travaux supplémentaires » de la maquette s1-10 n'est donc pas affiché (jamais d'écran factice, D-091).
- Les équipes sont faites de comptes actifs qui « interviennent sur le terrain » ; le responsable peut être tout compte actif.
- Les heures sont celles de Genève (Europe/Zurich) ; une étape est « En cours » du jour de son début à celui de sa fin.
- Photos et documents suivent les règles des pièces jointes des interventions (formats, 20 Mo, photos réduites à 2048 px, vignettes du serveur).
- Conservation : comme les interventions (B-77, D-199), le dossier du chantier reste, sans tâche d'effacement ; seuls les fichiers retirés sont effacés.
- Pas de mode hors ligne.
- Le bureau qui consulte au téléphone utilise les mêmes pages.
