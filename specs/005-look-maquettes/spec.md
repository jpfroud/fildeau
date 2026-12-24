# Feature Specification: Look identique aux maquettes « Noir Premium »

**Feature Branch**: `001-v1-intervention-complete` (lot « look » du programme complet ; dossier `specs/005-look-maquettes/`)

**Created**: 2026-12-18

**Status**: Partie B1 (système de design, enveloppe, écrans du technicien) fusionnée ; partie B2 (écrans du bureau) construite sur la branche du lot. Ce qui reste après la fusion est listé dans « Suites ».

**Input**: Demande de JP du 18.12.2026, relayée par la session principale : « quasi identique », « au pixel près presque » aux maquettes du client, dès la période de test ; seuls les noms des rubriques peuvent s'adapter. Les 4 maquettes que le client a partagées priment en cas d'écart (règle de JP).

Contexte : le client n'a pas le temps de tester des versions intermédiaires. L'interface doit donc être finale avant son essai, et l'agent la recette lui-même. Système de design et correspondance des écrans : `docs/design/look-noir-premium.md`. Décisions : D-079 à D-089 et D-130 à D-134 (`docs/project/decisions.md`). Maquettes, mesures et planches de comparaison restent hors Git (`.local/`), sur une instance locale aux données et au logo inventés.

## Clarifications

### Session 2026-12-18

Consigne de JP du 18.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est à revoir au premier usage.

- Q: Que faire des blocs de la maquette du tableau de bord qui n'ont pas encore de fonction (chantiers, documents récents, échéances) ? → A: Rien de factice (D-086) : leur place reste libre jusqu'au lot qui les apporte.
- Q: Le planning de la maquette montre de larges barres sur une semaine de cinq jours. Quels jours montrer ? → A: Les jours ouverts selon les horaires de l'entreprise (du lundi au vendredi tant qu'ils ne sont pas saisis), plus tout jour qui a un rendez-vous (D-130).
- Q: Une urgente se voit-elle seulement à sa couleur ? → A: Non : rouge, icône d'alerte et mot « Urgent », sur les barres comme dans les listes (jamais la couleur seule).
- Q: Le titre d'une page longue (« Suivi des interventions », « Réglages de l'entreprise ») passe sur deux lignes à côté de la barre du haut. → A: La page prend le nom du menu (« Suivi », « Réglages »), comme les maquettes (D-089).
- Q: Le chevron des rangées est-il un second lien pour tous ? → A: Seulement pour la souris : caché aux lecteurs d'écran et hors de la tabulation ; le numéro reste le lien (D-132).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Voir sa journée et sa semaine d'un coup d'œil (Priority: P1)

Le bureau ouvre Fildeau sur le tableau de bord de la maquette : titre et date, quatre chiffres réels, le planning des équipes de la semaine en barres, les interventions urgentes et celles du jour.

**Why this priority**: c'est l'écran que le client a validé en image ; il conditionne sa première impression à l'essai.

**Independent Test**: instance locale aux données fictives, capture à 1280 × 720 comparée côte à côte à la maquette du tableau de bord (planche `s1-13-bureau-accueil`).

**Acceptance Scenarios**:

1. **Given** des demandes à planifier, à reprogrammer et à facturer, **When** le bureau ouvre l'accueil, **Then** « Tableau de bord », la date du jour et quatre tuiles (Aujourd'hui, À planifier, À reprogrammer, À facturer) s'affichent, chacune vers sa liste.
2. **Given** une intervention sur deux jours, **When** le bureau regarde le planning des équipes, **Then** une seule barre couvre les deux jours, sur la ligne de chaque intervenant, et mène à la fiche.
3. **Given** cinq urgentes ouvertes, **When** le bureau ouvre l'accueil, **Then** la carte « Interventions urgentes (5) » en montre quatre, sans rendez-vous d'abord, et « Voir tout ».
4. **Given** un intervenant, **When** il ouvre l'accueil, **Then** il voit « Bonjour » et son planning, ni tableau de bord, ni « À facturer », ni statut de facturation, ni sa teinte.

### User Story 2 - Parcourir les listes comme dans la maquette Employés (Priority: P1)

Demandes, À planifier, À reprogrammer, À facturer, Suivi, Comptes et Répertoire s'affichent en rangées arrondies : icône ronde, informations, statut en pastille, chevron.

**Why this priority**: les listes sont le quotidien du bureau.

**Independent Test**: planches côte à côte avec la maquette Employés ; suite E2E (lignes lues par `tbody tr`, export du suivi comparé cellule par cellule).

**Acceptance Scenarios**:

1. **Given** une demande urgente, **When** le bureau ouvre « Demandes », **Then** sa rangée a l'icône d'alerte rouge, le badge « Urgent » et « Reçue le … » sous le numéro.
2. **Given** le suivi filtré, **When** le bureau exporte la liste, **Then** le fichier contient exactement les textes des cellules affichées.
3. **Given** un téléphone, **When** le bureau ouvre « Demandes », **Then** chaque rangée est une carte, sans défilement horizontal, et « Nouvelle demande » est sur la page.

### User Story 3 - Le reste du bureau dans le même style (Priority: P2)

Planning (mois, semaine, jour), fiche, contrôle et facturation, réglages, comptes, connexion et pages d'erreur gardent le même style : cartes, pastilles, flèches rondes, sélecteur d'onglets.

**Independent Test**: captures de chaque écran sur l'instance locale ; QA et accessibilité (axe) sur les parcours E2E.

**Acceptance Scenarios**:

1. **Given** une adresse inconnue, **When** une personne connectée l'ouvre, **Then** « Page introuvable » s'affiche en carte, dans l'enveloppe, avec « Retour à l'accueil ».
2. **Given** une erreur du serveur, **When** la page d'erreur s'affiche, **Then** elle a le style du site sans rien lire en base.

### Edge Cases

- Semaine où un rendez-vous tombe un samedi alors que l'entreprise est fermée : le samedi est montré.
- Intervention commencée la semaine précédente : la barre touche le bord gauche (`bar--before`).
- Plusieurs interventions le même jour pour un intervenant : barres empilées, dans l'ordre de la journée.
- Carte étroite du tableau de bord : « Semaine du » disparaît, les dates restent.
- Intervenant : aucun écran du bureau, aucune teinte de facturation (contrôlé côté serveur, tests négatifs).

## Requirements *(mandatory)*

- **FR-001** : le tableau de bord du bureau suit la maquette du tableau de bord (D-131) ; aucun bloc pour une fonction absente (D-086).
- **FR-002** : le planning de la semaine montre une barre par intervention et par intervenant, des jours montrés (D-130) ; toute la barre mène à la fiche ; une urgente le dit en mots.
- **FR-003** : les listes du bureau sont en rangées (D-132) ; les cellules du suivi gardent leur texte (export).
- **FR-004** : formulaires simples et pages d'erreur en cartes (D-133) ; onglets du planning en sélecteur, flèches rondes (D-134).
- **FR-005** : accessibilité inchangée ou meilleure : contraste AA, focus visible, cibles de 44 px au téléphone, aucun défilement horizontal, jamais la couleur seule ; politique de sécurité du contenu inchangée (aucun style en ligne).
- **FR-006** : un intervenant ne voit jamais de prix, de facturation ni le statut « à facturer », même par une couleur.
- **FR-007** : les écrans du téléphone suivent les maquettes à jour du client : en-tête et onglets (D-145), accueil (s1-07, D-146), fiche (s1-08) et rapport (s1-09) (D-148).
- **FR-008** : les photos du terrain se montrent en vignettes faites par le serveur, avec exactement les droits de la photo (D-147) ; aucune autre pièce jointe n'en a.

## Success Criteria *(mandatory)*

- **SC-001** : chaque écran du bureau et du téléphone a sa planche côte à côte avec la maquette de référence, sans écart de structure, de couleur ni de forme autre que les fonctions absentes (D-086) et les écarts justifiés des tableaux ci-dessous.
- **SC-002** : suite complète verte (couverture d'au moins 85 %), ruff, et tous les parcours E2E, avec le contrôle d'accessibilité (axe) de chaque écran visité.

## Partie C : écarts restants, écran par écran (bureau, 18.12.2026)

Demande de JP du 18.12.2026 : « Pas juste inspiré, mais quasi identique aux maquettes. » Méthode : maquette mesurée, capture à la même échelle (tableau de bord à 1280 × 720 px ; « Employés » à 1024 × 576 px), planche côte à côte regardée par l'agent. Les données sont inventées : les différences de contenu (noms, nombre de lignes, logo d'exemple) ne comptent pas. Les cadres des fonctions à venir existent désormais (D-144, D-138), ce qui remplace la réponse « leur place reste libre » ci-dessus.

**Enveloppe** (maquettes du tableau de bord et « Employés »)

| Écart | État | Pourquoi |
|---|---|---|
| Menu dans l'ordre et avec les rubriques de la maquette, pastille des demandes | Corrigé (D-144) | — |
| « Nouvelle demande » dans la barre du haut | Corrigé : dans la page des demandes | Comme « Ajouter un employé » |
| Logo, entrées, titre, cloche et compte aux mesures | Corrigé (D-136) | — |
| Texte du logo du client, mention « 24 / 24 » | Sans objet : c'est l'image téléversée dans « Réglages » | Zone du logo fixe (180,8 × 107 px à 1280 × 720, 180,8 × 70,4 px à 1024 × 576) : un logo large reste entier, dans ses proportions, et le menu ne bouge pas (logos fictifs de 2 : 1 à 11,6 : 1, vérifié le 18.12.2026) |
| Titre de « Employés » plus grand sur sa maquette (30 px contre 26 px) | Gardé | Une seule taille pour toutes les pages (D-136) |
| Point rouge de la cloche | Gardé sans point | Aucune notification n'existe encore (D-144) |
| Police plus large que celle des maquettes | Corrigé le 22.12.2026 (D-450 à D-452) : police servie par l'application, voir la partie H | D-085, D-142 jusque-là |

**Tableau de bord**

| Écart | État | Pourquoi |
|---|---|---|
| Tout sur un écran, planning aux deux tiers, colonne de droite, rangée du bas | Corrigé (D-138) | — |
| Tuiles « Chantiers en cours » et « Documents récents » | Remplacées par « À planifier » et « À reprogrammer » | Fonctions F5 et F8 pas faites : chiffres réels du même poids (D-138) |
| Échéances, chantiers en cours, documents récents | Cadres marqués « Bientôt », sans ligne | Rien de factice (D-086, D-144) |
| Barres longues « type – adresse », bleues | Corrigé (D-137) | Vert des chantiers avec F5 |
| Mois et jour (aucune maquette) : repères pastel et cartes | Corrigé : même barre que la semaine. Au mois, la couleur de la personne passe dans le rond des initiales ; au jour, une rangée par rendez-vous (heure, barre, état, intervenants) | Même composant partout (D-137) |
| Photos des personnes, point de présence | Initiales ; point vert depuis le 22.12.2026 (D-453), quand la personne est en poste ou en intervention | La présence est connue depuis le lot F4 (D-181) |

**Listes** (Demandes, À planifier, À reprogrammer, À facturer, Suivi, Répertoire)

| Écart | État | Pourquoi |
|---|---|---|
| Recherche à loupe et bouton principal en tête | Corrigé (D-140) | — |
| Onglets de la rubrique en tête | Ajouté | Les écrans sortis du menu restent à un clic (D-144) |
| Rangées de 58 px au lieu de 53 px, en-têtes de colonnes discrets | Gardé | Nos rangées portent lieu, demandeur, demande et date (D-140) |
| État et chevron hors de l'écran à 1024 px (relecture de C1) | Corrigé (D-149) : la date passe à la ligne, le demandeur s'efface sous 1152 px (il reste sur la fiche) | — |
| Texte d'aide de la recherche des « Demandes » coupé (« Rechercher une demande. ») : à 1024 px à la relecture après C2, de 1152 à 1159 px depuis les bons reçus (D-175) | Corrigé (D-200) : la croix d'effacement invisible ne garde plus sa place, onglets à la marge du sélecteur de la maquette s1-13 | — |

**Employés** (Direction)

| Écart | État | Pourquoi |
|---|---|---|
| Rangées, pastilles « En poste » / « En congé », chevron, tuiles | Corrigé (D-141) | — |
| Photos | Photo de la fiche, sinon initiales (lot F4, D-181) | Photo seulement avec l'accord de la personne |
| Identifiant, dernière connexion et double authentification dans la rangée (C1, T2, repris par F4) | Retirés (D-201) : la rangée est celle de la maquette, la pastille garde sa place ; ils sont dans « Compte et accès » | — |

**Paramètres, pages de détail, pages « bientôt »**

| Écart | État | Pourquoi |
|---|---|---|
| Traînée lumineuse qui barrait la ligne d'aide des réglages (B2) | Corrigé : onglets Entreprise et Horaires, aide sous la traînée | — |
| Badge « Urgent » collé au titre de la demande (B2) | Corrigé (D-143) | — |
| Titre de détail sur deux lignes sous la traînée | Corrigé : bouton retour à gauche, sans recherche générale (D-143) | — |

## Partie C2 : écarts restants, écrans du téléphone (18.12.2026)

Même méthode, au format des maquettes du téléphone : écran de 390 × 844 px capturé à 2,03 px par pixel, la mesure exacte des maquettes de la fiche et du rapport (887 × 1774 px, écran de 792 px). Règle de JP du 18.12.2026 : les quatre dernières maquettes partagées par le client (s1-08 fiche, s1-09 rapport, s1-13 tableau de bord, s1-16 « Employés ») priment ; s1-07 (accueil du technicien) seulement pour ce qu'elles ne montrent pas. Planches hors Git : `.local/recette-look/planches-c/3-telephone-accueil.jpg`, `4-telephone-fiche.jpg`, `5-telephone-rapport.jpg`.

**Enveloppe du téléphone** (s1-08, s1-09)

| Écart | État | Pourquoi |
|---|---|---|
| Grand logo au centre, cloche seule dans son carré, compte sous « Profil » | Corrigé (D-145) | — |
| Quatre onglets Accueil, Planning, Chantiers, Profil ; onglet ouvert en tuile au bas lumineux | Corrigé (D-145) ; « Chantiers » mène à sa page « bientôt » | Lot F5 pas fait (D-144) |
| Onglet « Rapports » de s1-07 | Pas repris | Absent des maquettes à jour, qui priment |
| Barre d'état du téléphone (heure, réseau) et mention « 24 / 24 » sous le logo | Sans objet | Dessinées par le téléphone ; le logo vient des réglages de l'entreprise |
| Point rouge de la cloche | Gardé sans point | Aucune notification n'existe encore (D-144) |

**Accueil du technicien** (s1-07)

| Écart | État | Pourquoi |
|---|---|---|
| « Bonjour <prénom> 👋 », la date, sélecteur « Aujourd'hui » / « À venir », titre à traînée verte | Corrigé (D-146) | — |
| Tuiles « Chantier » et « À reprogrammer » | Remplacées par « À venir » et « Pas terminées » | F5 pas fait ; « À reprogrammer » est une liste du bureau, « Pas terminées » le travail du technicien (D-146, D-205) |
| Cartes : nature, créneau, objet court, rue et ville, chevron, « Démarrer l'intervention » vert | Corrigé (D-146) | — |
| Photos d'illustration dans les cartes | Robinet dessiné au trait | Aucune image de stock |
| Texte sur le dessin quand le créneau (plusieurs jours) ou l'objet est long (QA du 18.12.2026) | Corrigé : le créneau passe à la ligne entre les mots, jamais au milieu des heures ; l'objet s'arrête au bord du dessin | — |
| Carte « Chantier » avec « Étape 2 sur 3 » | Absente | Lot F5 ; « Urgent » et l'état prennent cette dernière ligne |
| Section « Pas encore terminées » sous la liste du jour | Ajoutée | Rendez-vous passés à finir (données réelles) |
| Sélecteur et bouton vert à 44 px, plus hauts que la maquette | Gardé | FR-051 de la spécification 001 |

**Fiche** (s1-08)

| Écart | État | Pourquoi |
|---|---|---|
| « Dépannage » en titre, objet en titre de carte, « À réaliser », rue et ville | Corrigé (D-148) | — |
| Numéro de l'intervention en petit à droite du titre | Ajouté | Le bureau et le terrain s'en parlent par ce numéro |
| Lieu exact (logement, étage) sous la rue | Ajouté | Il faut trouver la porte |
| « Avec <collègues> » quand on est plusieurs | Ajouté, seulement alors | Données réelles (interventions à deux) |
| Badge « Urgent » à côté du titre | Gardé | Donnée réelle (FR-030 de la spécification 001) |
| Photos en vignettes | Corrigé (D-147) | — |
| Tuiles de saisie (heures, matériel, photos, compte rendu, fin) sous les documents | Gardées sous le bouton | Les saisies du terrain n'ont pas d'autre entrée ; le bouton reste visible sur un fond plein ; en fin de défilement, tout se voit au-dessus de lui (20 px de marge à 390 px, vérifié le 18.12.2026) |
| Contact « locataire » | Rôle réel du contact (« occupant », « concierge »…) | Données réelles |

**Rapport** (s1-09)

| Écart | État | Pourquoi |
|---|---|---|
| Titre, récapitulatif avec durée, « Travaux effectués », photos à corbeille, « Matériel utilisé », signature, « Terminer et envoyer le rapport » | Corrigé (D-147, D-148) | — |
| Micro de dictée | « Modifier » à sa place ; dictée par le micro du clavier, dit sous le champ | Reconnaissance vocale des navigateurs pas disponible partout (D-148) |
| Signature dessinée et sa corbeille | Cadre vide « Bientôt » | Lot F1 (bon de travail signé, spécification 003) |
| Objet sur deux lignes au plus, adresse sur deux lignes | Gardé | Données plus longues que la maquette ; l'objet entier est sur la fiche |
| Lignes du matériel à 44 px (30 px sur la maquette) | Gardé | FR-051 de la spécification 001 |
| Phrase « ensuite, plus rien ne se modifie » au-dessus du bouton | Ajoutée | Envoi définitif : le rapport est la relecture (WCAG 3.3.4) |
| « À poursuivre » sous le bouton | Gardé | Seule façon de dire qu'il faut revenir (scénario 9 de la user story 4, spécification 001) |

## Partie D : écrans des urgences (lot F2, 19.12.2026)

Relecture des planches de F2 par la session principale : le tableau de bord, la semaine et l'accueil du technicien sont bons ; trois écrans restaient loin de leur référence. Même méthode et mêmes formats que les parties C et C2. Planches hors Git : `.local/recette-look/planches-d/`.

**Fiche de l'urgence au téléphone** (s1-08 ; « Urgence » envoyée, « Proposée à l'équipe »)

| Écart | État | Pourquoi |
|---|---|---|
| Fiche en lignes (« Début », « Durée estimée », « Envoyée par ») et boutons verts | Corrigé (D-203) : cartes de la fiche, pastilles « Urgent » et créneau, adresse à chevron, « Description », grand bouton bleu | — |
| Pas de titre « Dépannage » ni de nature | « Urgence » en titre, le numéro à droite | La page répond à l'urgence ; la nature est sur la fiche |
| Carte « Contact » | Seulement pour la personne à qui l'urgence est envoyée ou qui l'a prise | FR-026 : une proposition ouverte ne montre pas les contacts à toute l'équipe |
| Documents et photos | Absents | FR-026 : la fiche réduite n'a pas de pièces jointes ; « Ouvrir la fiche de l'intervention » y mène |
| Bouton en bas de l'écran | Dans la page, après la description | On répond après avoir lu ; « Je ne peux pas » et son motif suivent |

**« Envoyer en urgence »** (s1-16, au style des employés)

| Écart | État | Pourquoi |
|---|---|---|
| Boutons radio du mode et des intervenants | Corrigé (D-204) : contrôle segmenté, rangées de la liste « Employés » (photo ou initiales, nom, fonction, pastille), rangée choisie allumée et cochée | — |
| Chevron des rangées | Rond à cocher à sa place | La rangée choisit, elle n'ouvre pas de page |
| Pastilles toutes « En intervention » sur la planche | Données de l'instance fictive | Chaque intervenant y a un rendez-vous ce jour-là ; même calcul que la liste « Employés » |
| Champs de l'heure, de la durée et du message | Gardés sous les rangées | Données de l'envoi (FR-015) ; aucune maquette de ce formulaire |

**Autres écrans**

| Écart | État | Pourquoi |
|---|---|---|
| Accueil du technicien : tuile « Pas terminées » au lieu de « À reprogrammer » | Gardé (D-205) | Pas le même chiffre : ses rendez-vous passés à finir, et non la liste du bureau |
| Fiche du technicien : « Urgent » deux fois, bouton vert dans l'encadré « Urgence » | Corrigé (D-206) | — |
| Paramètres, délai de l'alerte : « « » seul en fin de ligne, champ des minutes très large | Corrigé (D-206) | — |
| Notifications au téléphone et au bureau | Rien de net | — |
| Profil à 320 px : lignes hors de la carte | Corrigé (D-206) | Signalé par T2 |

## Partie E : tableau de bord sur un écran et cases à cocher (après F5 et F8, 19.12.2026)

Signalé à la convergence de F8 et repris par la session principale : avec les blocs des chantiers (F5) et des documents (F8), le tableau de bord du bureau défilait sur 1280 × 720 ; au téléphone, le formulaire de document d'un chantier gardait des cases à cocher de 24 px. Même méthode et mêmes formats que les parties C, C2 et D. Planches hors Git : `.local/recette-look/planches-e/`.

**Tableau de bord du bureau** (s1-13, 1280 × 720)

| Écart | État | Pourquoi |
|---|---|---|
| La page défilait (886 px de haut pour 720) | Corrigé (D-207) : tout tient sur 720 px, chaque bloc rempli à son nombre de lignes le plus grand ; le planning défile dans sa carte (depuis le 22.12.2026, il montre six employés en entier et grandit au-delà, D-454) | D-138 |
| Quatre urgentes au plus, « Voir tout » sous la liste | Deux, comme la maquette, « Voir tout » en chevron dans l'en-tête (D-207) | — |
| Cinq échéances en rangées de 36 px | Trois en rangées de 27 px, comme la maquette (D-207) | — |
| Chantiers en cours en rangées de 64 px | Rangées de 46 px, photo de 64 px de large, comme la maquette (D-207) | — |
| Chevrons « Voir tout » de la colonne de droite | 24 px de haut au lieu de 44 | Cible minimale des écrans d'ordinateur (WCAG 2.5.8) ; cette colonne n'existe qu'au-dessus de 1024 px, jamais au téléphone |
| Titres des cartes (« Interventions urgentes (N) », « Chantiers en cours (N) », etc.) | Sur une ligne ; avec une police plus large que celle de la maquette, leurs mots se coupent (…), jamais le nombre | Le nombre reste lisible, même à trois chiffres, à côté du chevron ; la carte garde sa hauteur |
| En-tête du planning sur deux lignes avec la police de la CI (DejaVu Sans, plus large), page de 758 px | La carte du planning garde sa hauteur, tirée de celle de l'écran : l'en-tête se prend sur le tableau, qui défile (D-207) | D-138 ; avec les polices du kit, rien ne change (mesures identiques au pixel près) |

**Formulaire de document d'un chantier au téléphone** (FR-025)

| Écart | État | Pourquoi |
|---|---|---|
| Cases « Contient des prix » et « Visible par l'équipe » de 24 px | Corrigé (D-208) : rangées de 44 px que tout le libellé coche, comme le formulaire de la rubrique « Documents » | — |

## Partie F : traînée du menu et loupe du téléphone (après F8, 19.12.2026)

Signalé par la session F6 sur ses planches (f6-1 à f6-4) et repris par la session principale : depuis l'entrée « Documents » du menu (lot F8), la traînée du bas du menu couvrait « Paramètres » sur la plupart des écrans d'ordinateur ; au téléphone, côté bureau, la loupe de la recherche chevauchait la goutte du logo. Même méthode et mêmes formats que les parties précédentes ; planches avant et après hors Git : `.local/recette-look/planches-look-f/`.

**Menu du bureau** (s1-13, 1280 × 720 ; s1-16, 1024 × 576)

| Écart | État | Pourquoi |
|---|---|---|
| Traînée sur « Paramètres » (1280 × 720 : 8 px ; 1024 × 600 et 1024 × 576 : en entier) et sur « Tableaux » du Bureau (1024 × 576) | Corrigé (D-209) : la traînée suit la dernière rubrique, jamais dessus ; le menu défile s'il ne tient pas | — |
| Rubriques au pas de 39 px et logo à 1,6 rem du menu sur 576 px de haut | Pas de 38 px et 0,9 rem sous 704 px de haut, comme s1-16 (D-209) | — |
| Traînée moins haute pour la Direction à 1024 × 576 (44 px au lieu de 70) | Gardé (D-209) | Une rubrique de plus que la maquette (« Documents », F8) : la traînée rétrécit pour rester entière sous « Paramètres » sans faire défiler le menu ; le Bureau, dix rubriques comme la maquette, garde celle de s1-16 |

**En-tête du téléphone, côté bureau** (s1-07, s1-08 : 390 px)

| Écart | État | Pourquoi |
|---|---|---|
| Loupe sur la goutte du logo ; à 320 px, loupe sur le nom de l'entreprise et cloche sur un logo large | Corrigé (D-209) : les deux colonnes de côté de l'en-tête prennent la largeur de la loupe et de la cloche ; le logo reste au milieu, comme sur s1-07, et rétrécit dans sa colonne au lieu d'en sortir | — |
| Logo du bureau plus petit que sur s1-07 (150 px de large à 390 px contre environ 170 ; 80 px à 320 px) | Gardé (D-209) | Loupe et cloche en carrés de 44 px (FR-025), plus larges que les deux icônes de la maquette : le logo rétrécit pour rester au milieu, comme elle, plutôt que d'être décalé vers la gauche ; le technicien, une seule cloche, garde son logo jusqu'à 200 px |

## Partie G : passe bureau et tablette (21.12.2026)

Demande de JP du 21.12.2026 : une passe sur la version de bureau, qu'il n'avait pas faite. Relevé avant toute correction, hors Git (notes de la session principale) : 7 383 pages contrôlées dans Chromium, Firefox et WebKit, de 768 × 1024 à 2560 × 1440, avec les données de démonstration et un pire cas fixe de noms longs ; aucun défaut bloquant, 7 gênants, 7 finitions. Sous 1024 px de large, l'application a la coque du téléphone, traitée dans une passe à part. Corrections par petites PR, chacune avec un essai de bout en bout écrit d'abord et qui échouait avant elle ; décisions D-360 à D-369 ; planches avant et après hors Git.

**En-tête des pages : lien de retour et titre** (`tests/e2e/test_desktop_titles.py`)

| Écart | État | Pourquoi |
|---|---|---|
| Lien de retour au nom long (adresse, chantier, article du dépôt) : titre sous la cloche ou en colonne de lettres, page qui défile de côté (fiche d'un lieu à 1024 px : 227 px, 507 px avec les polices de la CI) | Corrigé (D-360), puis remplacé par le bouton carré de D-365 (lot L2) : lien de retour de 18 rem au plus, coupé par des points de suspension ; titre de 12 rem au moins | D-143 |
| Titre d'un seul mot très long (raison sociale, article) : sous la cloche, page qui défile de côté (46 px à 1024 px) | Corrigé (D-360) : le mot se coupe dans le titre | — |
| Pages des véhicules : lien de retour souligné au-dessus du titre, recherche générale affichée | Corrigé (D-360) : en-tête commun des fiches | D-143 |
| Juste après un enregistrement, le message passe avant le lien de retour : ancienne disposition (lien souligné sur sa ligne, titre dessous, recherche générale) jusqu'à la page suivante | Corrigé (D-365) : le retour est dans l'en-tête, la recherche générale reste cachée même avec un message avant le titre | La place du message reste à trancher sur captures (E-G12, F8) |

**Listes et planning** (`tests/e2e/test_desktop_lists.py`)

| Écart | État | Pourquoi |
|---|---|---|
| « Rattacher à une demande » : toute la page défile de côté (235 px à 1024 px ; 330 px avec les polices de la CI) | Corrigé (D-361) : le cadre du choix ne dépasse plus la page | — |
| Listes de demandes (« À planifier », « Demandes », « Suivi », « À facturer », « À reprogrammer ») : une rue longue cache la dernière colonne (bouton « Planifier » : 351 px hors du cadre à 1024 px, 95 px à 1280 px) | Corrigé (D-361) : la rue passe à la ligne au besoin (jamais le numéro seul), dès 1280 px seulement au-delà de 14 rem ; sous 1280 px, marges réduites et icône de la rangée masquée dans les listes de sept colonnes et plus | — |
| « Demandes » de 1152 à 1279 px : la barre (cinq onglets, recherche, bouton) fait défiler la page (93 px à 1180 px avec les polices de la CI) | Corrigé (D-361) : la recherche passe sous les onglets | Trouvé pendant la correction (G8) |
| « Tableaux » à 1024 px : les sept onglets dépassent la page (112 px avec les polices de la CI) | Corrigé (D-361) : ils passent sur deux lignes | Trouvé pendant la correction (G9) |
| Planning (semaine, tableau de bord) : une barre étroite montre « Rue du Pla… », ou « R.. » au tableau de bord à 1024 px | Corrigé (D-362) : la rue sans son type de voie ni son article ; sous 90 px, plus d'icône, sauf l'alerte d'une urgence ou d'un chantier en retard | s1-13 |
| Planning du jour à 1024 px : pastille d'initiales réduite à « F… » quand le nom passe sur deux lignes | Corrigé (D-362) : la pastille garde sa taille, le nom passe à la ligne | — |

**Socle des formulaires et de l'en-tête, lot L2** (`tests/e2e/test_forms_frame.py`, `tests/e2e/test_desktop_titles.py` ; décisions 14 et 15 du plan commun du bureau et de la tablette)

| Écart | État | Pourquoi |
|---|---|---|
| Trois façons de revenir (bouton carré, lien « ← … » dans 49 gabarits, aucun retour sur sept pages) ; titres sans icône ou à deux tailles d'icône ; titre plus haut sans retour qu'avec | Corrigé (D-365) : un seul en-tête partout, bouton « ‹ » de 44 px dont le texte caché dit où il mène, icône de la rubrique, une seule taille d'icône (1,6 fois le titre, environ 2,6 rem au bureau), même hauteur avec ou sans retour | A-G9, B-G5, T-A6, E-G13, V-F1 |
| Le titre d'une page à onglets est tantôt la rubrique, tantôt l'onglet | Corrigé (D-365) : le nom de la rubrique du menu, l'onglet ouvert dit le reste | V-F2 |
| Recherche générale présente ou absente sans raison sur les fiches | Corrigé (D-365) : jamais sur une page avec « ‹ » ni sur une page qui a sa propre recherche | C-F7, E-F10 |
| Libellés avec deux-points, aide au-dessus ou collée au champ, erreurs avant le champ ; « (facultatif) » absent | Corrigé (D-364) : un seul gabarit de champ (libellé, champ, aide, erreur), « (facultatif) » après le libellé d'un champ facultatif | D-353 |
| Boutons principaux de trois dessins | Corrigé (D-366) : bouton principal à icône, pleine largeur au téléphone, largeur naturelle au bureau | C-F9 |
| Champ de fichier du navigateur (« Parcourir… ») | Corrigé (D-367) : tuile des photos et des fichiers comme s1-09, état choisi écrit dessous | s1-09 |
| Formulaires sans cadre ou dans deux cadres ; cartes et champs de quatre largeurs ; moitié droite vide au bureau ; champs inutiles affichés | Corrigé (D-368) : une carte, 46 rem pour un formulaire d'une partie, deux colonnes de parties dès 1280 px, champs courts pour date, heure, durée, nombre et code ; heures d'un rendez-vous seulement avec « Heures précises », champ de recherche d'un document seulement pour « Intervention, chantier ou immeuble » (D-692) | E-G14, N-F7, V-G17, TAB-F5 |
| Listes de personnes, photo affichée d'un chantier, étiquette d'une photo, matériel (quantité avant le nom) | Corrigé (D-369) : cases en liste, vignettes, boutons côte à côte, le nom de la pièce d'abord | T-A3, T-A28, B-G17 |
| Commandes à la taille de la souris sur une tablette couchée | Corrigé (D-395, décision 17) : 44 px pour chaque commande sur un écran tactile, quelle que soit sa largeur | TAB-G10 |
| Pages « Corriger … », « Statut », « Planifier » : rien ne dit de quelle intervention il s'agit | Corrigé (D-396) : ligne de contexte sous le titre (travail, rue, état ; l'état au bureau seulement) | N-G16 |
| Onglets de 40, 48 ou 52 px selon la page | Corrigé (D-397) : une seule taille au bureau, celle des listes | N-F9, E-F8 |
| Filtres d'état dessinés comme des onglets, sans leur nombre | Corrigé (D-399) : liens légers (ni cadre, ni halo), le choisi en cyan et souligné, chacun avec son nombre | Décision 16 |
| Bouton « Filtrer » des formulaires de filtres | Corrigé (D-399) : un choix met la liste à jour seul, le formulaire reste tel quel ; Entrée dans un champ applique | Décision 16 |
| Ce qui aide à décider sous le formulaire | Corrigé (D-368) : au-dessus au téléphone, à droite dès 1024 px (`form-with-aid`), d'abord au dépôt | Décision 14 |
| « Annuler » absent d'un formulaire sur deux ; quatre textes pour « Enregistrer » ; formulaire du véhicule dans un cadre de toute la largeur | Corrigé (D-368) : « Annuler » à droite du bouton principal, « Enregistrer » pour une modification, un seul cadre de 46 rem | C-F9, V-G17 |
| Message après un enregistrement avant l'en-tête, à côté de la barre du haut | Corrigé (D-365) : juste après l'en-tête, sur toute la largeur ; lien d'un message gardé, après tout l'en-tête d'une conversation, lu au téléphone sur l'accueil du bureau (revue du lot L2) | defauts.md F8, G12 |
| Titre long coupé au milieu d'un mot court (« Pe-tit ») | Corrigé (D-365), puis plus aucun mot coupé dans un titre (partie H, D-408) | Balayage L2 |
| Carré d'icône et pastille collés au bas de la carte d'en-tête (document, entreprise, sous-traitant) ; icône collée aux titres d'un chantier | Corrigé : même marge en bas qu'en haut ; icône centrée à 8 px du mot | C-F1, C-F2 |
| Recherche du répertoire avec un bouton « Rechercher » | Corrigé : la barre de recherche commune des listes, envoyée par Entrée | C-F13 |
| Heures du profil : carte plus large que son formulaire, date et durée l'une sous l'autre | Corrigé (D-368) : le formulaire est la carte, date et durée côte à côte | TAB-F5 |
| Urgence : le numéro au bord de la page, loin des cartes | Corrigé (D-365) : l'en-tête a la largeur des cartes | TAB-F10 |
| Deux titres de cartes côte à côte décalés de 10 px quand l'une a « Voir tout » (fiche d'un employé) | Corrigé (D-365) : le lien ne grandit plus l'en-tête de sa carte | TAB-F13 (DP037) |
| Cases à cocher de deux tailles sur un même formulaire (24 et 21 px) | Corrigé (D-364) : 24 px partout | TAB-F13 (TP et TL025) |
| Titre plus bas sans bouton de retour, icône du titre de deux tailles, titre des notifications et carte d'un chantier décalés | Déjà corrigé par le balayage L2 ; mesuré : titre au milieu à 28 px, contenu à 78 px, une seule icône de 1,6 fois le titre | E-G13, TAB-F13 (TL007, TL013) |
| Onglets de deux tailles (Absences contre Paramètres) | Déjà corrigé (D-397) ; mesuré : 40 px, texte de 15 px | E-F8 |
| « Notifications » : titre décalé, liste étroite, heure écrite autrement qu'à l'accueil | Corrigé (D-398) : en-tête commun, pleine largeur, « aujourd'hui – 14:23 » | N-F6 |
| Champ court (heure, durée) seul sur sa ligne : toute la largeur de la carte | Corrigé (D-368) : 13 rem au plus, comme dans une rangée de champs | N-F7 |

## Partie H : lumière et police (lot L8, 22.12.2026)

Demande de la session principale : à côté de sa maquette, le tableau de bord avait la bonne mise en page, mais ni les noirs, ni les bords lumineux, ni les icônes, ni les lettres. Même méthode que les parties C et C2 : maquette mesurée, capture à la même échelle, planches côte à côte hors Git ; ici, couleurs et épaisseurs relevées au pixel, zone par zone. Mise en page inchangée ; décisions D-450 à D-459.

**Partout**

| Écart | État | Pourquoi |
|---|---|---|
| Police de l'appareil, plus large que celle des maquettes et différente d'un appareil à l'autre | Corrigé (D-450, D-451) : « Fildeau Sans », tirée d'Inter, servie par l'application ; largeur normale au téléphone et pour les grands titres, 82 % pour les textes du bureau | — |
| Fonds trop clairs et trop bleus, bords unis | Corrigé (D-453, D-455, D-459) : presque noirs, éclairés par des bords qui s'allument et s'éteignent | — |
| Un bouton bleu ordinaire pour ajouter, supprimer et accepter | Corrigé (D-459) : une lumière par sorte, d'après s1-14 et s1-16 | — |
| Cadres des pages refaites par les lots L2 et L5 (faits d'un chantier, aide d'un formulaire, acompte, rentabilité, dates d'une étape, documents d'une fiche) encore unis | Corrigé (D-453) : le même cadre éclairé que les autres | — |
| Sur papier (page imprimée et rapport PDF), logo blanc sur blanc | Corrigé (D-459) : ses clairs et ses sombres s'inversent, ses couleurs restent | — |

**Bureau** (s1-13, s1-16, s1-14)

| Écart | État | Pourquoi |
|---|---|---|
| Tuiles, barres, rubrique ouverte et onglet du jour pleins de couleur | Corrigé (D-453) : sombres au centre, éclairés par leurs bords | — |
| Icônes du menu et des tuiles un tiers plus petites | Corrigé (D-453) : dessins et tailles de s1-13 | — |
| Disques pastel des intervenants, sans point vert | Corrigé (D-453) au tableau de bord et à la semaine : disque noir à anneau de leur couleur ; au tableau de bord, point vert quand c'est vrai | Aucune maquette du mois ni du jour : repères pastel gardés |
| Sixième ligne du planning coupée à 1280 × 720 | Corrigé (D-454) : six employés en entier ; au-delà, la carte grandit | — |
| Traînée derrière la ligne de contexte (« Planifier ») | Corrigé (D-458) : elle part après le texte, ou s'éteint | — |
| Barres du planning qui abrègent la rue dès 13 rem, et place comptée pour une police plus large | Corrigé (D-452) : place mesurée avec « Fildeau Sans » ; la rue entière reste jusqu'à 9,75 rem (14 rem si elle a plus de 20 caractères) | À 1024 px, un nom de rue composé reste coupé dans une barre de moins de 165 px |
| Titres des cartes de l'accueil coupés (« Interventions ur… », « Documents r… ») de 1024 à 1152 px, la largeur d'un iPad couché | Corrigé (D-452) : ils suivent la largeur, comme une maquette réduite ; au-delà de deux urgentes, le leur prend deux lignes sous 1264 px | — |
| Étage coupé sous la rue dans les listes (« Logement App. 21, é… »), même à 1440 px | Corrigé (D-452) : la colonne « Lieu » compte cette ligne ; un lieu plus long en prend deux, sur tablette aussi | — |
| Étape de chantier en retard en rouge plein, comme une urgence (B-G2) | Corrigé (D-453) : barre verte bordée de rouge, triangle d'alerte | Aucune maquette ne montre un chantier en retard au planning |
| Titre « Employés » plus grand sur s1-16 (32 px contre 28 px) | Gardé | Une seule taille pour toutes les pages ; s1-13 prime (D-136) |
| Menu plus gros que sur s1-16, qui poussait la traînée hors d'un écran de 576 px de haut (essai de bout en bout) | Corrigé (D-452) : 17 px sur un écran de 704 px de haut au plus, « Groupes de discussion » sur une ligne | — |
| « Groupes de discussion » sur deux lignes dans le menu d'un écran plus haut, ou suivi de sa pastille | Gardé | Rubrique absente de s1-13 ; à la taille de ses textes, elle ne tient pas sur une ligne |

**Téléphone et tablette** (s1-07 à s1-10)

| Écart | État | Pourquoi |
|---|---|---|
| Traînée fine, bouton principal terne, bords des cartes éteints, rubrique ouverte trop marquée | Corrigé (D-455) | — |
| Goutte d'un logo large contre la loupe | Corrigé (D-455) : 12 px à 320, 390 et 440 px, le logo toujours au milieu | Relevé dans le vrai Safari d'iOS (I-12) |
| Pastilles d'état, carré d'icône, bande des cartes, nature du travail en aplats | Corrigé (D-456, D-457) | — |
| Chantier : onglet ouvert, étape en cours, ronds, fil et tuiles d'ajout loin de s1-10 | Corrigé (D-457) ; le fil change de couleur au bord des cartes, au bureau aussi | — |
| Onglets d'« Interventions » à faire défiler à 390 px (I-17) | Corrigé (D-455, D-406) : marges resserrées, les trois tiennent dès 320 px, nombres compris | — |
| Recherche de « Chantiers » arrêtée 27 px avant le bord des cartes à 440 px (I-10) | Corrigé : elle va jusqu'au bord, comme les autres listes ; un essai le vérifie | Défaut déjà corrigé par le lot L2, ramené par une règle du lot L5 |
| Rapport : cartes à 16 px l'une de l'autre, contre 10 sur la fiche ; adresse sur deux lignes, les deux issues aussi | Corrigé (D-455) : le même écart que la fiche, l'adresse sur une ligne à 14 px, les issues sur une rangée ; la signature et « Terminer et envoyer le rapport » remontent d'environ 150 px à 390 px | À 360 px, une adresse longue passe encore à la ligne : à moins de 14 px, elle ne se lirait plus |
| Accueil du technicien : cartes plus hautes et plus espacées que sur s1-07, dessins au trait, dates d'un chantier sur leur propre rangée | Corrigé (D-457) : trois interventions et un chantier se voient en entier à 390 × 844 ; tuyau, robinet et plan en métal, faits maison ; période courte à la place des heures | — |
| Accueil du technicien : heures, adresses et « Étape 2 sur 3 » un quart plus grandes que sur s1-07 ; sélecteur et bouton vert plus hauts | Gardé | À la taille de s1-07, ces textes feraient 11 px ; cibles de 44 px (FR-051) |
| Boutons « ‹ », cloche et « Appeler » plus grands que sur s1-08 ; ronds des étapes plus grands que sur s1-10 | Gardé | Cibles de 44 px (FR-051) ; mise en page de D-229 |
| Ligne d'un pixel sous la barre du bas, où la page se devinait ; trait cyan de l'onglet ouvert confondu avec le bord de sa case | Corrigé (D-455) : un seul fond jusqu'au bas de l'écran, trait net sous le mot, comme s1-07 | La ligne ne paraissait que quand la hauteur n'est pas un nombre entier de pixels |

**Règles communes** (relevés du vrai Safari d'iPhone et d'iPad, et de la passe du bureau ; D-405 à D-409)

| Écart | État | Pourquoi |
|---|---|---|
| Environ 30 px vides au bas des cartes d'un formulaire ; sur tablette, carte arrêtée à 46 rem et vide à droite (I-24, R-76) | Corrigé (D-405) : espaces du haut et du bas égaux, toute la largeur sous 1024 px | — |
| Dix onglets de « Paramètres » qui défilent, « Répertoire » caché à droite de cinq onglets (I-22, R-10) | Corrigé (D-406) : toutes les pages d'une rubrique en vue, une ligne dépliante au téléphone au-delà de cinq | Dès 768 px, la même barre d'onglets partout plutôt qu'une liste à gauche, qui prendrait sa largeur aux tableaux |
| « · » seul au bout d'une ligne ou devant rien (I-20) | Corrigé (D-407) : un point dessiné sur l'espace, qui disparaît quand la ligne se coupe là | Les écrans des lots L4b et L7 suivront à leur fusion (liste `NEXT_LOTS` de l'essai) |
| Titres coupés en plein mot, « 2026- » puis « 0308 » (R-3) | Corrigé (D-408) : passage à la ligne entre les mots, numéros entiers, pastilles dessous au besoin | — |
| Flèche d'une liste posée sur la fin du texte (R-2) | Corrigé (D-409) : sa place est gardée sur toutes les rangées | — |
| Ordre des filtres, « Annuler », « (facultatif) », textes des tuiles de fichiers, journal, barre du bas du bureau, cibles et champs sur un iPad (I-23, R-48, R-63, R-69 à R-71, R-75, R-95, R-104, R-105, R-114, R-129, R-130) | Corrigé (D-409) | — |
| Troisième échéance de l'accueil coupée ; blanc peu lisible sur le rouge (I-18, I-19) | Corrigé (D-454, D-409) | — |
| « Corriger les heures » : « Corriger » et « Retirer » hors du cadre au téléphone, l'un sur l'autre à l'ordinateur | Corrigé : la même liste que « Corriger le matériel », une ligne par saisie, les deux gestes côte à côte | Signalé par le lot L6 |

**Contrôle de ce qui était décidé** (22.12.2026 ; D-604 à D-608)

| Écart | État | Pourquoi |
|---|---|---|
| « Mardi 17.11.2026 » sous le titre des accueils, en toutes lettres sur s1-07 et s1-13 | Corrigé (D-604) | Partout ailleurs, la date courte reste (D-393) |
| Apostrophe droite, courbe sur les maquettes | Corrigé (D-605) par la police, sans changer un texte | — |
| Point d'une date glissé sous le 7 : « 07.12.2026 » se lisait « 0712.2026 », alors que les points de s1-13 et s1-14 sont bien détachés | Corrigé (D-605) par la police | Vu en refaisant les planches |
| Phrase nue sur une page vide ; changement de page seulement en bas des listes (B-F13, C-F14, A-G23) | Corrigé (D-606) pour les employés et les heures ; la carte et le gabarit servent aux autres rubriques | Chaque lot les pose sur ses pages |
| Traînée du bureau large, qui commençait d'un coup, à deux bords clairs (E-F1) | Corrigé (D-607) : fine, née sous le titre sans bord, vive en son milieu, comme s1-13, s1-14 et s1-16 | — |
| Chevrons de cinq tailles, mots de 10 px à l'accueil du téléphone, aide collée au bloc suivant, bouton « + … » isolé à droite, survol qui reste après un toucher, rangées de 2300 px sur un écran de 2560 (T-A34, T-A35, A-F3, A-F5, I-F4, D-F1) | Corrigé (D-607) ; un essai garde le survol et les chevrons | Les petits textes du tableau de bord du bureau restent : ceux de s1-13 |
| « Employés » : les quatre tuiles sous l'écran dès neuf personnes ; ronds tous du même bleu, hors du planning (D-F4, B-F15) | Corrigé (D-608) | Au doigt, la page défile comme les autres |

## Suites

- Lots des fonctionnalités (programme, D-090 et suivantes) : chantiers (barres vertes, carte « Chantiers en cours », onglet et tuile du téléphone), documents récents, échéances, cloche des notifications, signature du client au rapport (F1), objet court dans les barres du planning du bureau (au téléphone : fait, D-146), vignettes des images jointes par le bureau (les photos du terrain en ont, D-147).
- Thème de couleurs : le client n'en a choisi aucun ; les variables de `:root` suffisent pour en changer.
