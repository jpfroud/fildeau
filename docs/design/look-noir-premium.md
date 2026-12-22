# Look « Noir Premium » : spécification du système de design

Rédigée le 18.12.2026 pour le lot « look identique aux maquettes » (demande de JP du même jour : une interface quasi identique aux maquettes du client dès le début de la période de test). Elle remplace l'approche « inspirée » de D-014 (PR 15) par une reproduction fidèle : couleurs, halos, traînées lumineuses, formes et proportions. Seuls les noms des rubriques s'adaptent à ce qui existe. Décisions : D-079 à D-086, puis D-450 à D-459 pour la police et la lumière (lot L8, 22.12.2026 ; `docs/project/decisions.md`).

## Sources et méthode

- **Maquettes du client** (documents métier, avec son logo et son nom : jamais dans Git) : 21 images générées dans sa conversation ChatGPT (source S1 de l'inventaire des sources, dossier Drive privé), originales en pleine résolution dans `.local/discovery/maquettes-chatgpt/originales-s1/` (index `INDEX.md`). Règle de JP (18.12.2026) : les 4 dernières que le client a partagées font foi et l'emportent sur toute autre image en cas de différence :
  - **M1** (s1-08) fiche de dépannage au téléphone (887 × 1774) ;
  - **M2** (s1-09) rapport d'intervention au téléphone (887 × 1774) ;
  - **M4** (s1-13) tableau de bord au bureau (1672 × 941) ;
  - **M5** (s1-16) rubrique Employés au bureau, avec le **menu final** (1672 × 941).
- **Écrans que ces 4 ne montrent pas**, toujours dans leur style : s1-07, accueil du technicien au téléphone (le modèle « Noir Premium » choisi par le client) ; **M3** (s1-10), chantier au téléphone (fonction à venir) ; s1-14, fiche employé au bureau (jugée trop chargée par le client ; fonction à venir).
- Les cinq thèmes de couleurs proposés ensuite (s1-17 à s1-21) ne sont pas choisis : un seul thème, « Noir Premium », dont les couleurs restent des variables. Les autres images sont des versions remplacées : on ne s'en sert pas.
- **Mesures** : zones relevées sur les originales en pleine résolution (moyennes et médianes de zones, pixels les plus lumineux et les plus saturés pour les bordures et halos). Contrôle du 18.12.2026 avec Pillow, directement sur les originales (`.local/recette-look/mesures_originales.py`, hors Git, car il lit les maquettes) : les valeurs mesurées du tableau des couleurs sont celles des originales. Les 4 copies réduites du dossier parent s'en écartent (jusqu'à 85 sur 255 pour les bordures et les halos) : on ne mesure jamais sur elles. Tailles : hauteur des lignes de texte (hauteur de capitale et jambages), largeur des blocs, pas du menu.
- **Échelle** : une maquette est une image, pas un écran. On fixe la taille d'écran qu'elle représente :
  - **bureau** : M4 représente un écran de **1280 × 720 px CSS** rendu à 1,306 (1280 → 1672 px) ; le titre y fait 28 px, le menu 18 px en lettres resserrées (D-452). M5 est plus « zoomée » (environ 1,3 fois M4) : on garde l'échelle de M4 pour tout le bureau (densité des listes et du planning) ;
  - **téléphone** : l'écran du téléphone fait 793 px de large dans M1 et M2 ; il représente un téléphone de **390 px CSS** (rapport 0,492).
- **Recette visuelle** : chaque écran est capturé à la taille de sa maquette (bureau : 1280 × 720 à l'échelle 1,306 ; téléphone : 390 × 844 à l'échelle 2,03, puis le même cadrage), avec des données de démonstration neutres, et comparé côte à côte dans `.local/recette-look/` (hors Git).

## Couleurs

Mesures (bureau : M4 et M5 ; téléphone : M1 et M2) et jetons retenus (`:root` de `apps/core/static/core/site.css`). Le bureau est presque noir et bleuté, le téléphone et la tablette plus « graphite » : leurs jetons sont redits sous `@media (max-width: 63.99rem)`. Contrastes calculés sur le fond de la carte, au bureau puis au téléphone.

| Rôle | Mesuré | Jeton |
|---|---|---|
| Fond le plus profond (champs, recherche) | `#000a12` | `--bg-deep: #010a12` |
| Fond de page, haut | `#00060a` (bureau), `#020306` (téléphone) | `--bg: #01060b` ; téléphone `#03070a` |
| Fond de page, bas (plus bleu) | `#08151e` (bureau) | `--bg-low: #051019` ; téléphone `#050b10` |
| Menu latéral | `#000c12` | `--sidebar: #00090f` |
| Carte | `#020d16` (bureau), `#0e1419` (téléphone) | `--card` (fond et bord, voir « Lumière ») ; aplat `--surface: #061019` ; téléphone `#10191f` |
| Carte au survol, en-têtes de tableau | — | `--surface-2: #0a1a26` ; téléphone `#162229` |
| Rangée d'une liste (M5) | `#0e283a` → `#071722` | `--list` ; au téléphone, une carte |
| Trait fin, dans une carte | — | `--edge: rgba(126, 170, 196, 0.26)`, `--row-line` |
| Trait séparant le menu | `#0b6c88` | `--divider: rgba(34, 170, 210, 0.35)` |
| Texte | blanc | `--text: #f2f7fb` (17,8 puis 16,5:1) |
| Texte secondaire | gris clair | `--muted: #b4c4d2` (10,7 puis 10:1) |
| Étiquettes (« Contact locataire ») | `#bcd3ea` | `--label: #9cc4ea` ; téléphone `#bcd3ea` (10,5 puis 11,6:1) |
| Bouton principal (M5), en haut puis derrière le texte | `#03a8f9`, `#002754` | `--primary-fill`, texte blanc 14,8:1 au centre |
| Grosse pilule du téléphone (M1, M2) | bleu vif, bord cyan | `.cta`, texte blanc 4,8:1 au point le plus clair |
| Rubrique active | bord cyan à éclats blancs, bleu nuit au centre | au bureau `.nav-link[aria-current]` ; tiroir du téléphone `#053f7c` → `#02264d` |
| Cyan des icônes et tuiles | `#00ecff` | `--cyan: #08e2fa` ; téléphone `#22d3f5` (12,1 puis 9,9:1) |
| Pastille rouge (nombre) | `#f80c11` | menu du bureau `#de0405`, ailleurs `--red: #d81f2a` ; chiffre blanc 5,1:1 |
| État vert (« Terminée », « En poste ») | point `#01f309` | fond `#021b05`, bord `#93d40c` → `#4cc41c`, texte `#b6f83e` (14,2:1) ; au bureau `#f4fbe0`, point `#12ec18` |
| État bleu (« À réaliser ») | `#0dc5ee` | fond `#01263d`, bord `#10aacb` → `#22eaff`, texte `--sky-text` (9,3 puis 10:1) |
| État « En cours » | bleu vif, texte blanc | fond `#002033`, bord `#c6f8fd` → `#14e4fb` |
| État jaune | `#f7c403` | fond `#1c1603`, bord `#dcb90c` → `#b28404`, texte `#ffe96a` (14,7:1) |
| État rouge | — | fond `#210608`, bord `#ff6c62` → `#da2a30`, texte `#ff8a85` (8,4:1) |
| Vert « Appeler » | `#94f702` | texte `#8cf205` sur vert très sombre (10,3:1), bord `#86c40c` → `#a4e808` |
| Pastille d'utilisateur | `#025af9` | `--avatar: #0b63f6`, initiales blanches 5,1:1 |
| Barre « dépannage » du planning | bleu nuit au centre, bleu vif aux bords | `--bar-core`, `--bar-rim`, `--bar-near` ; texte blanc 13,9:1 au centre |
| Barre « chantier » du planning | vert sombre au centre, vert vif aux bords | les mêmes, aux couleurs de `.ws-bar` |
| Focus clavier | — | `--focus: #ffbf47` (11,7:1), visible sur tous les fonds |

Bordure des champs : `--line: #2f86a3` (4,3 à 4,8:1, au-dessus de 3:1 requis). Les repères colorés des intervenants (`.chip--*`, D-073) gardent leurs couleurs et leur test de contraste ; au bureau, au tableau de bord et à la semaine, la couleur fait le tour d'un disque noir (D-453).

## Lumière : dégradés, halos, traînées

- **Fond** : au bureau, presque noir entre les cartes, une lueur bleutée très faible sous l'en-tête et au bas de la page ; au téléphone, noir aux bords, un gris très sombre derrière le titre.
- **Éclairé par ses bords** (D-453, D-455) : c'est ce qui fait la maquette. Une carte, une tuile, une barre, un bouton ou une pastille est sombre en son milieu, derrière le texte, et la lumière vient de son bord. Jamais un aplat de couleur, jamais un bord uni.
- **Bord lumineux** : `border: … solid transparent`, puis deux familles de fonds dans la même règle : l'intérieur en `padding-box`, la lumière du trait en `border-box`, vue à travers la bordure. Le trait s'allume et s'éteint le long de son parcours. Quand le haut et le bas diffèrent des côtés, quatre morceaux (trait du haut, trait du bas, un dégradé vertical pour les côtés) : deux moitiés feraient une coupure de couleur au milieu des côtés. Un survol qui change `border-color` peint par-dessus.
- **Variables communes** : `--card` (`--card-fill` et `--card-light`) pour toute carte ; `--row-fill`, `--row-light` pour un cadre dans une carte ; `--frame` pour les réponses et la signature du rapport ; `--list`, `--cell-light` pour une rangée de liste ; `--tile` pour une tuile de rubrique ; `--bar-light` pour la barre du haut. Le téléphone ne redit que leurs valeurs.
- **Un dessin, des couleurs** : tuiles du tableau de bord (`--tile-near`, `--tile-core`, `--tile-rim`…), barres du planning (`--bar-core`, `--bar-rim`, `--bar-near`, `--bar-ink`), pastilles d'état (`--status-fill`, `--status-top`, `--status-low`, `--glow`), cartes du technicien (`--band…`), nature du travail (`--kind…`) : une nouvelle teinte ne donne que ses couleurs, jamais une copie du dessin.
- **Traînées lumineuses** : un ruban à deux fils, bleu électrique → cyan → vert néon, avec son halo ; il s'efface aux deux bouts. Dessinées en SVG dans la feuille de style (images `data:`), donc rastérisées une fois, sans calcul à chaque image :
  - au bureau, dans l'en-tête de page : elle part après la date ou la ligne de contexte, jamais derrière un texte ; s'il reste moins de 14 rem, elle s'éteint ; aucune sur une conversation (D-458) ;
  - au bureau, en bas du menu latéral (arc qui monte vers la droite) ;
  - au téléphone, à la tablette et à la connexion, sous l'en-tête : vague large et vive aux deux bouts (bleu à gauche, vert à droite), fine au milieu, son halo sur la page (D-455).
- **Halos** : ombres portées colorées (`box-shadow`), jamais animées : bouton principal 11 px, grosse pilule 12 et 30 px, rubrique active 13 px, pastilles d'état 8 px, carré d'icône 9 px, barres du planning 5 px. Une ombre intérieure floue éclaire le bord d'un bouton sans toucher au texte.
- Pas de `backdrop-filter` (coûteux sur un téléphone modeste), pas d'animation, pas de `color-mix`.
- **Sur papier**, aucune lumière (D-459) : une seule règle du bloc d'impression met tout texte en noir, sans fond, ombre ni halo, et les bords en gris. Un nouveau composant n'a rien à prévoir, sauf cacher ce qui ne sert qu'à toucher.

## Formes et espacements

| Élément | Bureau (px CSS) | Téléphone (px CSS) |
|---|---|---|
| Menu latéral | 224 de large (14 rem) | menu en tiroir |
| Rubrique du menu | 38 de haut, 42 ouverte, icône 26 | 48 de haut dans le tiroir, icône 22 |
| Carte | rayon 14 (12 au tableau de bord), marge intérieure 18 à 20 | rayon 14, marge 16 |
| Tuile de chiffre clé | 67 de haut, carré d'icône 46 (rayon 11) | 2 par ligne |
| Bouton principal | 46 de haut (40 dans la barre d'une liste), rayon 12 | pilule de 52 |
| Bouton « Appeler » | vert sombre à bord lumineux, pilule | 44 de haut (32 sur la maquette : relevé à 44 pour le pouce) |
| Pastille d'état | 30 de haut, point de 10 | 30 de haut |
| Champ | 48 de haut, rayon 12 | 48 de haut (16 px : pas de zoom iOS) |
| Rangée d'une liste (M5) | 53 de haut (Employés) ou plus selon le texte, rayon 14, chevron de 10 × 17,5 | carte |
| Barre d'onglets | — | 66 + zone sûre, icône 26, libellé 13 ; onglet ouvert en bleu lumineux, trait éclairé dessous |
| Bouton retour | — | 44 × 44, rayon 12 (35 sur la maquette) |
| Tuile photo | — | 123 × 84, rayon 10 ; « Ajouter une photo » en contour |

Grille de 4 px ; espacements usuels 8, 12, 16, 20, 24, 32.

## Texte

Une police, « Fildeau Sans », servie par l'application et la même sur tous les appareils (D-450) : Inter 4.1, réduite aux lettres utiles, deux fichiers de 28 Ko (`apps/core/static/core/fonts/`, licence à côté). Recette rejouable de zéro : `scripts/build_fonts.py` (`--check` compare sans rien écrire).

- **Deux largeurs**, choisies par `font-stretch` (D-451) : 100 % au téléphone, à la tablette et pour les grands titres du bureau ; 82 % pour les autres textes du bureau (règle du `body`, dès 64 rem). Un titre qui doit rester large au bureau porte `font-stretch: 100%`.
- **Graisses** 400 à 800 dans chaque fichier, avec toutes les valeurs entre deux ; l'épaisseur est réglée dans le fichier pour coller aux maquettes, sans rien compenser dans la feuille.
- **Chiffres de même largeur** (`tabular-nums`) là où ils s'alignent : tableaux, heures, montants, champs de date, d'heure et de nombre ; naturels dans les phrases et les numéros de téléphone.
- **Repli** : le temps que la police arrive, celle de l'appareil, réglée à la même largeur et aux mêmes hauteurs de ligne ; rien ne bouge. Une lettre hors du fichier (⋯, ☰, 👋) vient aussi de l'appareil.
- Les PDF gardent leur propre police (ADR-0003).

Tailles en px CSS et graisse. Au bureau, elles viennent des maquettes, mesurées sur la hauteur, l'épaisseur et la largeur de chaque texte (D-452) ; au téléphone, elles n'ont pas changé.

| Rôle | Bureau | Téléphone |
|---|---|---|
| Titre de page (h1) | 27,7 / 700, largeur 100 % | 22 / 700 |
| Date sous le titre | 18,2 / 600 | 15 / 600 |
| « Planning des équipes » (tableau de bord) | 21,8 / 600, largeur 100 % | — |
| Titre de carte (h2) | 20 / 700 ; 17,6 / 650 au tableau de bord | 18 / 700 |
| Titre fort d'une fiche (« Recherche de fuite ») | 22 / 700 | 22 / 700 |
| Tuile de chiffre clé : libellé, nombre | 17,4 / 500, 28,2 / 700 | 15,2 / 400, 24,8 / 700 |
| Nom d'une rangée, ligne dessous | 19,5 / 700, 15,2 / 400 | 18,4 / 700, 14 / 400 |
| Lignes du tableau de bord ; barres du planning | 14,2 / 420 ; 14,5 / 450 | — |
| Texte | 16 / 400 | 16 / 400 |
| Étiquette | 14 / 600, `--label` | 14 / 600 |
| Menu | 18 / 450, 500 pour la rubrique ouverte ; 17 sur un écran de 704 px de haut au plus (M5) | 17 / 600 |
| Onglets du téléphone | — | 13 / 500, 650 pour l'onglet ouvert |

## Icônes

Icônes au trait (24 × 24, trait de 2 px, bouts ronds), dessinées pour Fildeau et servies dans la feuille de style (masques `data:`, couleur par `background-color`) : accueil, clé (interventions), casque (chantiers), calendrier, personnes, épingle, bulles, graphique, engrenage, presse-papiers, dossier, carton, camion, cloche, loupe, chevrons, plus, téléphone, horloge, appareil photo, image, crayon, micro, corbeille, avion en papier, avion (congés), trousse (absences), étapes, plan roulé, document à ajouter, lecture, coche, alerte, utilisateur, déconnexion. Les dessins du menu, des tuiles et de la fiche d'un chantier suivent ceux de s1-13, s1-16 et s1-10.

Un seul dessin par icône, dans `--i-<nom>`, jamais une copie : ailleurs, `--icon: var(--i-<nom>)`. La barre du bas et les photos du téléphone, plus rondes sur s1-08, redisent quatre de ces variables sous `@media (max-width: 63.99rem)`. Souvent posées dans un **carré bleu arrondi** (`.icon-box` : bleu vif en haut, sombre au milieu, dessin et bord cyan, D-456) ou en **cyan lumineux** (titres de cartes, tuiles d'accès).

## Inventaire des composants (à réutiliser dans les lots suivants)

Icônes : une classe `.i-<nom>` sur un lien, un bouton ou un titre ajoute l'icône devant le texte (`--i-<nom>` dans `:root`, couleur du texte ou de la classe). Toutes les couleurs, rayons et lumières sont des variables de `:root` : un thème choisi plus tard ne change que leurs valeurs.

| Composant | Classe(s) | Usage |
|---|---|---|
| Enveloppe | `.page.signed-in`, `.site-header`, `.main-col`, `.topbar`, `.content` | au bureau, `.site-header` est le menu latéral (arc lumineux en bas) et `.topbar` flotte en haut à droite ; au téléphone, en-tête (traînée dessous), tiroir et onglets |
| Barre du haut (bureau) | `.top-search`, `.topbar .new-request` | recherche du « Suivi » (dès 1280 px de large) ; « Nouvelle demande » |
| Logo | `.brand`, `.brand-logo`, `.brand-name`, `.brand-mark` | logo des « Réglages » sur fond sombre, sans cadre, nom lu par les lecteurs d'écran ; sans logo, goutte et nom |
| Menu | `.site-nav`, `.nav-link.i-*`, `.nav-badge` | rubrique active par `aria-current` ; pastille rouge avec nombre |
| Tiroir (téléphone) | `#site-nav[popover]`, `.menu-button`, `.nav-close` | même menu, ouvert par le bouton ☰, fermé par la croix, Échap ou un toucher à côté ; sans popover (vieux navigateur), pastilles en ligne |
| Onglets du téléphone | `.tabbar`, `.tab.i-*` | Accueil, Demandes et Planning (bureau) ou Planning (intervenant), Profil |
| Menu du compte | `.account-menu`, `.account-chip`, `.avatar`, `.account-panel`, `.account-link` | profil, mot de passe, déconnexion ; nom et entreprise dès 1280 px |
| Page « Profil » | `.profile-head`, `.avatar--lg`, `.rows--links` | onglet « Profil » du téléphone |
| Titre de page | `h1`, `.page-date`, `.page-head` (titre et action), `.back` (retour) | en-tête de page ; au bureau, la traînée lumineuse suit la date ou la ligne de contexte (`.head-context`), sinon passe sous le titre (D-458) |
| Carte | `.card`, `.card-head` (icône, titre, `.see-all`) | toute section ; `section`, `fieldset.section` et `dl.details` sont des cartes |
| Carré d'icône | `.icon-box.i-*` | devant un titre ou dans une tuile |
| Tuile de chiffre clé | `.summary .tile` (`.count`, `.label`) | accueil du bureau ; l'icône suit le lien de la tuile |
| Tuile d'accès | `.quick-tiles a.quick-tile.i-*` | raccourcis (icône cyan et libellé) |
| Ligne de liste | `.rows > li`, `.row-link.i-*` | lignes à chevron, au style de la rubrique Employés |
| Pastille d'état | `.status.status--ok`, `--warn`, `--late`, `--live`, `--off` | point de couleur et libellé ; la teinte d'un statut vient des filtres `status_class` (bureau) et `field_status_class` (terrain, facturation vue comme « Terminée ») de `{% load intervention_ui %}` (D-087) ; même dessin pour l'état d'une urgence, `.urg-state` (D-456) |
| Badge | `.badge.urgent` | « Urgent » rouge (l'état est toujours une pastille `.status`) |
| Boutons | `.button` (principal), `.secondary`, `.secondary.i-plus` (ajouter dans une carte), `.danger`, `.i-check-circle` et `.ws-done` (accepter, terminer), `.call` (vert), `.cta` (grosse pilule) | une seule action principale par écran ; une lumière par sorte, la même à toutes les tailles (D-459) : bleu vif aux bords, presque noir à bord gris, bleu nuit à bord cyan, rouge sombre, vert sombre. L'icône suffit à choisir la sorte : un « plus » donne l'ajout, une coche la validation |
| Champs | `input`, `select`, `textarea` | fond profond, bordure cyan, 48 px |
| Tableau | `.table-wrap > table` | en-têtes discrets, lignes séparées |
| Onglets de page | `.tabs` (`aria-current`) | Mois, Semaine, Jour, Absences, en sélecteur arrondi (D-134) |
| Planning | `table.planning` ; mois et jour : `.entry` ; `.chip` (repère de la personne), `.presence-dot` | barres bleues, vertes (chantier), violettes (entretien), rouges (urgence) ; cartes au téléphone ; au bureau, à la semaine et au tableau de bord, disque noir à anneau de la couleur de la personne ; au tableau de bord, un point vert si elle est en poste ou en intervention, avec le mot pour les lecteurs d'écran (D-453) |
| Messages | `ul.messages`, `.notice`, `div.errors`, `.send-error` | retours après envoi |
| Carte d'un travail (M1) | `.job-card`, `.job-title` (carré d'icône, titre, badge), `.job-meta` (pastille, `.slot`), `.job-note`, `.job-people`, `.route-row.i-pin` | en tête d'une fiche ; l'adresse est une ligne à chevron qui ouvre l'itinéraire |
| Carte d'information | `section.info-card.i-*`, `.info-body`, `h2.info-label` | contact (avec `.button.call`), description : icône à gauche, étiquette, texte |
| Tuiles de documents | `.media-tiles > li > a.media-tile.i-image` (ou `.i-file`), `.media-name`, `.media-tile--add.i-plus-circle` | photos et documents d'une fiche, trois par ligne au téléphone ; tuile d'ajout en contour (D-088 : icône, pas de vignette) |
| Chiffres du jour (téléphone) | `ul.mini-tiles > li.mini-tile.i-*` (`.count`, `.label`), `.is-on` | quatre petites tuiles de l'accueil du technicien ; la première allumée |
| Récapitulatif (M2) | `section.recap-card`, `.recap-place`, `.recap-title`, `.recap-address`, `.duration` (`.duration-label`, `.duration-value`), `.report-box`, `h2.card-title.i-*` | fin d'intervention : lieu, durée saisie, texte du compte rendu |
| Barre d'action du téléphone | `div.field-actions` avec un `.cta.i-*` | bouton principal collé au-dessus des onglets |
| Titre avec icône | `.page-head` (`.back`, `h1.i-*`) | pages de saisie du terrain |
| Tableau de bord (M4) | `.dashboard`, `.dash-tiles`, `.dash-planning` (requête de conteneur ; hauteur de l'écran au moins, plus haute quand elle a plus de six lignes : aucune n'est coupée, D-454), `.dash-side` (`contain: size`), titres `h2.dash-title` et `.dash-title-words` (une ligne, mots coupés, jamais le nombre), `.dash-urgent` (`.dash-see-all`), `.dash-today`, `.dash-rows`, `a.dash-row` (`--urgent`), `.state-dot--done`, `--urgent`, `--live`, `--later`, `--todo` | accueil du bureau (D-131) ; la pastille d'état porte le statut en toutes lettres pour les lecteurs d'écran ; la colonne de droite a la hauteur du planning, sans jamais l'agrandir, et le titre des urgentes coupe ses mots, jamais son nombre (D-207) |
| Rangées de liste (M5) | `table.row-table` (`td.number`, `.row-lead`, `.row-name`, `.row-place`, `.row-street`, `.clamp-2`, `td.row-end`, `td.row-action`, `td.row-when`), `.row-icon.i-*`, `a.row-go` ; `ul.row-list a.row-card` | listes du bureau (D-132) ; le chevron ne sert qu'à la souris ; inclusions `_row_icon.html` et `_row_go.html` ; une rangée d'un seul bloc prend `background: var(--list)`, celle d'un tableau la peint cellule par cellule (`--list-fill`, `--cell-light`, D-459) |
| En-tête de liste | `.list-bar` (`.list-bar--phone` : au téléphone seulement), `.list-head`, `form.filters`, `.list-search` | actions, compte et filtres au-dessus d'une liste |
| Navigation de période | `.week-head`, `nav.week-nav`, `.week-step.i-chevron-left` / `-right`, `.week-title` (`.week-title-lead`), `.segmented`, `.today-link` | semaine, mois et jour (D-134) |
| Barres du planning | `td.lane.days-N.today-K`, `ul.bars > li.bar.at-N.span-N` (`--before`, `--after`, `--urgent`), `a.bar-link`, `.bar-place`, `.bar-meta`, `.planning--compact` | planning de la semaine, page et tableau de bord (D-130) |
| Carte d'erreur | `.card.notice-card` avec `.row-icon.i-*` | pages d'erreur (D-133) |
| Fiche d'un employé (F4) | `.emp-head` (`.emp-portrait`, `.emp-identity`, `.emp-job`, `.emp-phone.i-phone`, `.emp-state`), `dl.emp-facts`, `.emp-panels`, `.person-avatar.emp-avatar--photo` avec `img.emp-photo`, `.emp-photo-current`, `.emp-photo-preview` | en-tête de la fiche (s1-14 simplifiée, D-187 : nom, fonction et téléphone sur une ligne chacun), puis les cartes « Congés / Vacances » et « Demandes en attente » de la colonne de droite de s1-14 (`.emp-panels`, sous les tuiles) ; la barre du haut de la fiche porte la recherche des employés, comme s1-14 ; photo ronde dans la liste « Employés » (`.staff-list`, `.staff-tiles` de C1) |
| Congés (F4) | `.emp-balance` (`.emp-balance-cell`, `.emp-balance-label`, `.emp-taken`, `.emp-left`), `ul.emp-leaves > li.emp-leave` (`.emp-leave-head`, `.emp-leave-kind`), `form.emp-refuse`, `table.row-table.emp-balances` avec `.emp-cell-label` | solde en trois chiffres comme la carte « Congés / Vacances » de s1-14 (Solde annuel, Pris, Restant) ; demandes et décisions ; soldes de tous ; le libellé de cellule n'apparaît qu'au téléphone |
| Jours fermés (F4) | `th.emp-closed`, `.emp-closed-label`, `.emp-holiday` | jour férié ou fermeture : en-tête de la semaine, case du mois (« Fermé · Ascension », deux lignes au plus) |
| Chantiers : fiche (F5) | `.ws-head` (`.ws-title`, `.ws-title-icon`, `.ws-state`), `.ws-card` (`.ws-card-top`, `.ws-photo`, `.ws-number`, `.ws-line`, `.ws-overall`, `.ws-late-note`), `.ws-progress` (`--late`), `.ws-percent`, `.ws-tabs > .ws-tab`, `.ws-actions > .ws-action` ; variables `--ws-tube`, `--ws-edge`, `--ws-check` | fiche de s1-10 dessinée comme s1-08 (D-229) : retour, casque cyan et « Chantier », état écrit avec son icône à droite (il passe dessous à 320 px) ; carte du chantier (photo, nom, numéro, lieu, dates, avancement global, retard écrit) ; onglets Étapes, Photos, Plans, Documents ; gros boutons « Ajouter des photos » (bleu) et « Observation / Remarque » (vert) |
| Chantiers : étapes (F5) | `.ws-steps-block`, `.ws-step` (`--current`, `--late`, `--done`), `.ws-step-mark`, `.ws-step-body`, `.ws-step-title` (`.ws-step-rank`, `.ws-step-label`), `.ws-step-state`, `.ws-step-actions`, `button.ws-done`, `.ws-step-photos`, `.ws-thumb`, `.ws-more`, `.ws-notes > .ws-note`, `.ws-inline-form`, `.ws-add-step`, `.ws-reminder` | frise des étapes (D-457) : disque vert coché (terminée), sinon anneau blanc au cœur gris (à venir), bleu (en cours) ou rouge (en retard) ; fil vertical de 4 px, vert derrière les étapes terminées, qui passe d'une couleur à l'autre entre deux étapes ; l'étape en cours est un cadre éclairé en bleu ; photos de l'étape à droite du texte, gestes et observations dessous ; au terrain, seule l'étape en cours ou en retard garde sa rangée de gestes, une étape terminée ou à venir n'a que « Rouvrir » ou « Terminer » en lien souligné à côté de son état (D-276) ; « Retirer » en lien souligné ; page de rappel sans photo |
| Chantiers : photos, plans et documents (F5) | `.ws-gallery`, `.ws-docs > .ws-doc` (`.ws-doc-link`, `.ws-doc-title`, `.ws-doc-flags`, `.ws-doc-actions`) | galerie des photos ; un fichier par ligne (icône, titre, date et nom dessous au téléphone, à droite sur grand écran) ; au bureau, « Contient des prix », « Visible par l'équipe » ou « Bureau seulement » écrits |
| Chantiers : bureau (F5) | `.ws-facts`, `.ws-invoice`, `.ws-office-actions`, `.ws-history` | panneau du bureau sous la fiche : client, devis, responsable, équipe par défaut, référence de facture, annulation, historique |
| Chantiers : liste (F5) | `.ws-row` (photo, nom, numéro et lieu, dates, `.ws-row-client`, `.ws-progress`, pourcentage, état, chevron) | liste au style de s1-16 (M5) : une rangée par chantier, état écrit dans une colonne de largeur fixe (barres alignées) ; au bureau seulement, le client à la suite des dates, coupé avant elles ; au téléphone, le client passe sur sa propre ligne sous les dates (aucun défilement en largeur à 320 px), l'avancement et l'état passent sous le nom |
| Chantiers : tableau de bord (F5) | `.summary a.ws-tile`, `.ws-running` (`.ws-running-row`, `.ws-running-name`, `.ws-running-title`), `.ws-deadline-rows > .dash-row.ws-deadline` (`--late`, `.ws-deadline-icon`, `.ws-deadline-end`), `.section-tabs .nav-badge` | s1-13 : tuile « Chantiers en cours » (casque vert), bloc « Chantiers en cours (n) » (photo, nom coupé au besoin mais jamais « En retard », barre, %), « Échéances chantiers » (une ligne serrée par étape, date à droite, « En retard » écrit sous la date ; « Voir tout » réduit à son chevron `.ws-see-all` pour garder le titre sur une ligne, comme la maquette) ; texte caché d'un titre coupé gardé dans son cadre (`.dash-row-title` en `position: relative`), sinon la page défile en largeur ; pastille rouge « À reprogrammer » sur l'onglet (D-220) ; le planning des équipes remplit sa carte, à la hauteur de la colonne de droite |
| Chantiers : planning et terrain (F5) | `.ws-bar` (`--late`), `table.month .chip.ws-chip`, `.availability .ws-site`, `.ws-job` (`.ws-job-steps`, `.ws-job-rank`, `.ws-segments > .ws-segment--done`, `--current`, `--late`) | barres vertes des étapes (tube vert, contour lime ; en retard : rouges avec le triangle d'alerte des urgences, jamais la couleur seule, « En retard » dans l'info-bulle, pour les lecteurs d'écran et sous la barre au téléphone) dans la semaine et le tableau de bord ; pastilles vertes du mois ; « Sur chantier » du jour ; carte verte « Chantier » de l'accueil du technicien avec « Étape 2 sur 3 » et ses segments (s1-07 ; leurs nombres lus par les lecteurs d'écran), plan d'étage estompé à droite |
| Chantiers : suivi financier (F7) | `.ws-action--extra` et l'icône `i-plus-square` (quatrième tuile, bleue comme « Ajouter des photos »), `.ws-extras > .ws-note.ws-extra` (`.ws-extra-actions`) ; au bureau seulement, classes `fin-` : `.fin-extra-state`, `.fin-classify`, `.fin-frozen`, carte `.fin-card` (`.fin-quote`, `.fin-deposits > .fin-deposit`, `.fin-balance`, `.fin-excess`, `.fin-extra-more`, `.fin-counts`, `.fin-budget` et `--over`, `progress.fin-budget-bar`, `.fin-over`, `.fin-profit` et `--loss`, `.fin-loss`, `.fin-direction`, `.fin-missing`, `.fin-rate-link`), récapitulatif `.fin-recap-*` (`.fin-works > .fin-work`, `@media print`), « À facturer » `.fin-line` (`.fin-line-extras`, `.fin-recap-link`, `.fin-late-title`), onglet `.fin-cost-now` | s1-10 : quatre tuiles au bureau (photos, document, observation, travaux supplémentaires), trois au terrain ; au téléphone deux par rangée, une tuile seule sur la largeur, et dès la tablette une par rangée dans la colonne de droite : aucun mot coupé (lot L5, I-5, vu dans le vrai Safari d'iPhone ; la rangée unique de la maquette coupait « document » et « supplémentaires ») ; liste « Travaux supplémentaires (n) » de l'onglet « Étapes », du plus récent au plus ancien, filet bleu comme les observations ; au bureau, pastilles d'état (« À classer » orange, « À facturer » vert, « Non facturable » gris) et boutons de classement ; carte « Suivi financier » du panneau du bureau, au style des écrans déjà faits (aucune maquette) : excédent, dépassement et perte écrits en mots avec le triangle d'alerte, jamais la couleur seule ; le préfixe `fin-` n'est jamais servi au terrain (tests de fuite) |
| Entretiens périodiques (F14) | `.rule-row` (`.rule-icon`, objet, lieu, rythme et échéance, pastille d'état), `.rule-states`, `h1.rule-heading`, `.rule-preview` (`.preview-steps`), `.rule-steps`, `.rule-requests`, `.rule-journal`, `.rule-box`, `.rule-block`, `.place-list` (`.place-building`, `a.suggestion`) | liste au style de s1-16 (M5) : une rangée par entretien ; fiche, aperçu du rythme pendant la saisie, choix du lieu, encadré « Entretien périodique » de la fiche d'une demande, bloc « Entretiens » de la fiche d'un lieu |
| Pastille « Entretien » (F14) | `.job-kind--maintenance`, `.field-list > li.job.is-maintenance`, `.icon-box--maintenance`, `.bar--maintenance`, `.due-hint` (`.due-date`) | violette, flèches du cycle (`i-refresh`), famille de « Dépannage » (bleu) et « Chantier » (vert) : cartes et fiche du téléphone, barres du planning et du tableau de bord, « À planifier » (« Échéance le … »), listes et fiches des demandes |
| Documents : liste (F8) | `.doc-list > .doc-row` (`.doc-tile` `--document`, `--photo`, `--bon` ; `.doc-row-main`, `.doc-row-title`, `.doc-row-sub`, état, chevron), `.doc-list-bar`, `.doc-filters` (`.doc-filter`, `.doc-filters-clear`), `.doc-count`, `.doc-box` | liste au style de s1-16 (M5) : une rangée par fichier, quelle qu'en soit la sorte (document rouge marqué pour un PDF, image bleue) ; même rangée dans les blocs « Documents » des fiches |
| Documents : fiche et formulaire (F8) | `.doc-head`, `.doc-card` (`.icon-box.doc-box--document`), `.doc-file-name`, `.doc-preview` (`.doc-video`, `.doc-image`, `.doc-preview-actions`), `.doc-actions`, `.field.check` | fiche en cartes C2, la nature en titre comme s1-08 ; vidéo lue sur place ; cases à cocher sur des rangées de 44 px, dans tout formulaire (D-208) |
| Documents récents (F8) | `.summary a.docs-tile`, `.doc-recent-rows > .doc-recent-row` (`.doc-recent-icon`, `--pdf`, `.doc-recent-text`, `.doc-recent-title`, `.doc-recent-when`) | troisième tuile et bloc du tableau de bord comme s1-13 : PDF en document rouge marqué « PDF », image ou vidéo en dessin bleu lumineux |
| Recherche globale (F8) | `.top-search` (champ de l'en-tête, bureau), `.search-link` (loupe de 44 px au téléphone), `.search-field`, `.search-group` (`.search-group-title`, `.search-group-name`, `.search-count`, rangées `.row-card`), `.search-empty`, `.nav-badge--neutral` | une carte par groupe, rangées au style de s1-16 ; pastille neutre « n à planifier » sur « Planning » et sur le bouton « À planifier » de la semaine (D-282) |
| Heures : semaine de tous (F6) | `.ts-week-head`, `.ts-people > .ts-row` (rangée `.person` de s1-16, `.ts-strip` de sept `.ts-strip-day` avec `.ts-strip-name` et `.ts-strip-value`, `.ts-row-foot`), `.ts-validate-all`, `.ts-waiting`, `.ts-refusal` | une rangée par personne comme « Employés » (photo ou initiales, nom, total et « en plus » de la semaine, pastille d'état), les sept jours en bande dessous ; « Valider » et « Valider la semaine pour tous (n) » pour la Direction |
| Heures : semaine d'une personne (F6) | `.ts-grid > .ts-cell` (`.ts-cell-day`, `.ts-cell-value`), `.ts-days > .ts-day` (`.ts-day-head`, `.ts-day-name`, `.ts-day-kind`, `.ts-day-line`, `.ts-day-total`, `.ts-day-request`), `.ts-items` (`.ts-item-number`, `.ts-item-text`), `.ts-totals`, `.ts-plus`, `.ts-surplus`, `.ts-off`, `.ts-card-title` | « Mes heures » et fiche des heures : grille de sept cases égales (« Lu », « 8 h », « Férié »), puis une carte par jour (type, interventions, heures supplémentaires, total, en plus, au-delà de 16 h) ; « + 1 h 30 » en vert comme s1-14 |
| Heures : validation et mois (F6) | `.ts-validation`, `.ts-state-detail`, `.ts-history` (`.ts-history-title`), `.ts-differs`, `.ts-month` (`.ts-month-head`, `.ts-month-figures`, `.ts-month-export`), `.ts-month-card` et `.ts-month-rows` | état et historique de la semaine (« Validée le … par … »), écart avec le calcul du moment ; carte « Heures – <mois> » et ses deux exports sur la fiche des heures ; sur la fiche d'un employé, la même carte comme s1-14 : une ligne par chiffre, libellé à gauche, valeur à droite, heures en plus en vert, titre sur une ligne et « Voir tout » dessous s'il le faut |
| Heures supplémentaires, demandes, jours de travail (F6) | `.ts-overtime` (`.ts-overtime-list`, `.ts-overtime-text`), `.ts-overtime-form`, `.ts-request-list > .ts-request` (`.ts-request-head`, `.ts-request-title`, `.ts-request-line`, `.ts-request-message`, `.ts-request-answer`, `.ts-request-actions`, `.ts-request-link`), `.ts-request-form`, `.ts-answer-form`, `.ts-schedule` (`.ts-schedule-list`, `.ts-schedule-day`, `.ts-schedule-text`, `.ts-schedule-history`), `.ts-schedule-form` avec `table.ts-halves-table` (`.ts-halves`, `.ts-half`) | cartes C2 ; demandes en rangées avec pastille d'état ; jours de travail en tableau de quatorze cases (matin et après-midi de chaque jour), cases de 44 px |
| Heures au bureau (F6) | `dl.ts-billable`, `.ts-overrun`, `.ts-timer`, `td.ts-labelled` (`data-label`), `.ts-site-hours` (`.ts-site-total`, `.ts-site-people`, `.ts-site-name`, `.ts-site-value`) | durée comptée, heures facturables et dépassement (ambre) sur la fiche ; chronomètre qui tourne et son arrêt ; dans « À facturer » au téléphone, chaque chiffre dit sa colonne ; heures d'un chantier au panneau du bureau, le total en grand puis une ligne par personne |
| Dépôt : bureau (F9) | `.stock-row` (rangée-lien de s1-16 : `.stock-icon`, nom, famille · emplacement, `.stock-qty` dont `.is-negative`, pastille d'état), `.stock-family` et `.stock-family-title` (titre de famille sans carte), `.stock-filters` (filtres segmentés avec leur nombre), `.stock-family-row` et `.stock-family-actions`, `.stock-card-head`, `.stock-card-number`, `.stock-card-facts`, `.stock-actions`, `.stock-move`, `.stock-box-*` (encadré de la fiche d'un chantier), `h1.stock-title` | liste par famille au style de s1-16 (M5) avec les onglets « Articles, Familles, Mouvements » de la rubrique ; fiche d'un article en carte C2 (stock en grand, seuil, emplacement, Entrée, Inventaire, Modifier, Archiver) puis ses mouvements ; mouvements du plus récent au plus ancien ; aucun prix |
| Dépôt : téléphone (F9) | `.take-search` (`.take-search-row`, `.take-hint`), `.take-results` (`.take-item` : nom, famille · emplacement, « Reste … »), `.take-families` (`.take-family`), `.take-chosen` (`.job-title` avec le carré d'icône `i-box`), `.take-unit`, `fieldset.take-for` et `.take-choice` (cartes à cocher), `.take-today` (`.take-done`, `.take-cancel`, `.take-note`) ; tuile `i-box-out` « J'ai pris au dépôt » du menu de la fiche du terrain | écran « J'ai pris au dépôt » au style de s1-08 et s1-07 : recherche pendant la frappe, article en carte, quantité, « Pour » en cartes (intervention, chantier ou rien de précis), « Mes prises du jour » avec « Annuler » ; aucun prix |
| Tableaux, statistiques et import (F15) | `.tbl` dans `.table-wrap.tbl-frame` (région nommée, `tabindex="0"`), `td.tbl-text` et `td.tbl-link` (passent à la ligne, 9rem au moins), `.tbl-money`, `.tbl-int`, `.tbl-minutes`, `.tbl-days` (à droite, sur une ligne), `.tbl-date`, `a.tbl-sort` avec `th[aria-sort]`, `.tbl-filters` (`.tbl-check`), `.tbl-empty` ; statistiques : `.tbl-stat`, `figure.tbl-chart` (SVG `.tbl-chart-svg` : `.tbl-bar`, `.tbl-bar--neg`, hachures `.tbl-hatch-bg` et `.tbl-hatch-line`, `.tbl-value`, `.tbl-tick`, `.tbl-zero`, `.tbl-legend`) puis `table.tbl-figures` ; import : `.tbl-import-list` de `.tbl-import-card`, `.tbl-import-kinds`, `.tbl-import-form`, `.tbl-hint`, `.tbl-import-counts`, `table.tbl-import-errors` | un tableau large défile dans son cadre, jamais la page (320 px) ; ordre de tri annoncé (`aria-sort`, flèche sans texte lu) ; graphiques rendus par le serveur, sans JavaScript ni couleur nécessaire (valeurs écrites, hachures pour la seconde série), suivis du tableau de leurs chiffres |

Plus tard, avec leur lot : vraies vignettes de photos des interventions, signature.

## Écrans et maquettes

- **M1** → fiche du technicien (`field/detail`) : bouton retour et titre, carte du titre avec carré d'icône, pastille d'état, créneau, adresse et itinéraire, carte du contact avec « Appeler », description, photos, gros bouton « Démarrer l'intervention ».
- **M2** → fin d'intervention et compte rendu (`field/end`, `field/report`), autant que les fonctions actuelles le permettent (pas de dictée ni de signature en V1 : aucun bouton factice).
- **M4** → tableau de bord du bureau (D-131) : titre, date, quatre tuiles de chiffres réels, planning des équipes de la semaine en barres, interventions urgentes, interventions du jour ; aucune carte pour une fonction qui n'existe pas (documents ; les chantiers sont arrivés avec F5, voir s1-13). Les barres et le sélecteur de la maquette servent aussi à la page Planning (D-130, D-134).
- **M5** → menu final (ordre et icônes) et style de toutes les listes du bureau (D-132) : rangées arrondies, icône ronde, pastilles d'état, chevron ; formulaires et pages d'erreur en cartes (D-133).
- **s1-07** → accueil du technicien au téléphone, au style de M1 et M2 : chiffres du jour réels, « Aujourd'hui » et « À venir », interventions du jour en cartes avec heure et pastille d'état, onglets en bas.
- **M5** (s1-16) → aussi la liste « Employés » du lot F4 (D-187) : recherche, « Ajouter un employé », une rangée par employé (photo ou initiales, nom, fonction, état du jour), tuiles Planning, Heures, Congés / Vacances et Absences.
- **s1-14** → fiche d'un employé (lot F4, D-187), en plus simple que la maquette (jugée trop chargée par le client) : en-tête (photo, fonction, téléphone, état, taux d'activité, entrée en fonction), puis les quatre tuiles de s1-16, une page chacune ; le solde des congés reprend les trois chiffres de la carte « Congés / Vacances ». Pas d'onglet « Documents » ni de planning dans la fiche.
- **M3** (s1-10) → fiche d'un chantier (lot F5, D-229), dessinée comme la fiche de référence s1-08 (C2) : même fiche au bureau et au téléphone ; le bureau a en plus son panneau (client, devis, facture, historique). En cas de différence, s1-08 l'emporte.
- **s1-13** → tableau de bord du lot F5 (D-220) : 2e tuile « Chantiers en cours », blocs « Chantiers en cours (n) » et « Échéances chantiers », barres vertes des chantiers dans « Planning des équipes » ; « À planifier » à la place de « Documents récents » jusqu'au lot F8 ; « À reprogrammer » en pastille rouge sur « Interventions » et son onglet.
- **s1-07** → aussi, depuis F5 : compteur « Chantier » (« Chantiers » au pluriel) à la place de « À venir » (D-119) et carte verte « Chantier » avec « Étape n sur N » et ses segments.
- **s1-16** → aussi la liste des chantiers (lot F5) : recherche, filtres d'état, « Nouveau chantier », une rangée par chantier.
- **s1-16** → aussi la liste des entretiens périodiques (lot F14, D-256 ; aucune maquette d'entretiens parmi les 21) : filtres d'état, « Nouvel entretien », une rangée par entretien (icône du cycle, objet, lieu, rythme et prochaine échéance, pastille d'état).
- **s1-07**, **s1-08** et **s1-13** → aussi, depuis F14 : pastille, carte, tuile et barre violettes « Entretien », de la même famille que « Dépannage » (bleu) et « Chantier » (vert).
- **s1-13** → depuis F8 (D-281, D-282) : 3e tuile et bloc « Documents récents » à la place de « À planifier », qui devient une pastille neutre « n à planifier » sur « Planning » ; champ « Rechercher (intervention, chantier, document…) » de l'en-tête et entrée « Documents » du menu.
- **s1-16** → aussi la rubrique « Documents » et la page « Recherche » (lot F8 ; aucune maquette de ces écrans parmi les 21) : onglets, recherche et « Ajouter un document » sur une ligne, une rangée par fichier ; une carte par groupe de la recherche, avec son nombre et « Voir tout ».
- **s1-16** → aussi la rubrique « Dépôt » du bureau (lot F9, D-290 à D-299 ; aucune maquette du dépôt parmi les 21) : onglets « Articles, Familles, Mouvements », recherche et « Nouvel article » sur une ligne, filtres avec leur nombre (Tous, À racheter, Stock négatif, Archivés), articles groupés par famille, une rangée par article (icône, nom, famille et emplacement, quantité et unité, pastille « À racheter » ou « Stock négatif ») ; avec « Dépôt », le menu de la Direction compte douze rubriques : sur un écran de 44 rem de haut au plus, elles passent au pas de 35 px (38 px pour les menus plus courts, comme la maquette) pour que la traînée du menu tienne en entier sous « Paramètres » (D-209).
- **s1-08** et **s1-07** → aussi l'écran « J'ai pris au dépôt » du téléphone (lot F9) : titre avec retour, article choisi dans la grande carte avec son carré d'icône, champs et cartes à cocher de la même famille que la fiche du terrain ; tuile « J'ai pris au dépôt » (bac et flèche, distincte de la boîte de « Matériel ») dans le menu de la fiche ; encadré « Matériel pris au dépôt » sous les étapes de la fiche d'un chantier.
- **s1-08** → aussi la fiche d'un document (lot F8) : la nature en titre de page (« Vidéo », comme « Dépannage »), le nom dans la grande carte avec l'icône, puis les cartes du rattachement, de l'ajout, du fichier et de l'aperçu.
- **s1-16** → depuis F6 : tuile « Heures » de « Employés » vers la semaine de tous (aucune maquette des pages des heures parmi les 21 : style s1-16 et C2), état « Ne travaille pas » des temps partiels.
- **s1-14** → depuis F6 : tuile « Heures » de la fiche d'un employé vers sa fiche des heures, et carte « Heures – <mois> » (heures effectuées, heures en plus en vert).
- **s1-07** → depuis F6 : compteur « Heures du jour » branché sur les heures comptées jusqu'à l'instant, qui mène à « Mes heures » ; « Mes heures » aussi dans « Profil ».
- **s1-09** → depuis F6 : les cartes « Durée » et « Heures » du rapport restent les heures saisies, jamais la durée comptée.

## Accessibilité et fluidité

- Contraste AA calculé pour chaque couple (tableau ci-dessus) ; focus jaune de 3 px partout, sauf sur un champ de saisie actif au téléphone, au bord et au halo cyan (D-403) ; curseur cyan ; zones tactiles d'au moins 44 px au téléphone, y compris quand la maquette est plus petite.
- `prefers-reduced-motion` : aucune transition ni animation.
- Contraste d'un texte posé sur un dégradé : au point le plus défavorable, pas au centre (4,5:1 au moins) ; la lumière reste dans le bord, le milieu est sombre pour le texte.
- Couleurs forcées (Windows) : icônes à la couleur du texte, bordures visibles (un bord lumineux est une bordure transparente : elle y devient un trait), fond plein sous la barre du bas.
- Fluidité sur un téléphone modeste : pas de `backdrop-filter`, aucun halo animé, traînées en images fixes, ombres fixes ; un seul fichier de police au téléphone (28 Ko), préchargé, et le texte s'affiche sans l'attendre.
- Impression : fond blanc, texte noir, sans menu, onglets ni lumière ; cartes, boutons, tuiles et étapes en noir sur blanc à trait gris.

## Logo

Le logo est celui des « Réglages » (FR-052), affiché tel quel sur le fond sombre, sans pastille blanche. Fichier à téléverser : **PNG à fond transparent**, lettres claires ou colorées lisibles sur du bleu nuit, environ 600 × 200 px (plus large que haut). Un logo à fond blanc reste lisible mais apparaît dans un rectangle blanc. Sans logo, le nom de l'entreprise s'affiche en lettres capitales avec une goutte. Consigne pour la Direction : guide du client, section « Logo ».
