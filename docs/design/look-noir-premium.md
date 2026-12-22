# Look « Noir Premium » : spécification du système de design

Rédigée le 18.12.2026 pour le lot « look identique aux maquettes » (demande de JP du même jour : une interface quasi identique aux maquettes du client dès le début de la période de test). Elle remplace l'approche « inspirée » de D-014 (PR 15) par une reproduction fidèle : couleurs, halos, traînées lumineuses, formes et proportions. Seuls les noms des rubriques s'adaptent à ce qui existe. Décisions : D-079 à D-086 (`docs/project/decisions.md`).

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
  - **bureau** : M4 représente un écran de **1280 × 720 px CSS** rendu à 1,306 (1280 → 1672 px) ; le menu y fait 16,5 px, le titre 28 px. M5 est plus « zoomée » (environ 1,3 fois M4) : on garde l'échelle de M4 pour tout le bureau (densité des listes et du planning) ;
  - **téléphone** : l'écran du téléphone fait 793 px de large dans M1 et M2 ; il représente un téléphone de **390 px CSS** (rapport 0,492).
- **Recette visuelle** : chaque écran est capturé à la taille de sa maquette (bureau : 1280 × 720 à l'échelle 1,306 ; téléphone : 390 × 844 à l'échelle 2,03, puis le même cadrage), avec des données de démonstration neutres, et comparé côte à côte dans `.local/recette-look/` (hors Git).

## Couleurs

Mesures (bureau : M4 et M5 ; téléphone : M1 et M2) et jetons retenus (`:root` de `apps/core/static/core/site.css`).

| Rôle | Mesuré | Jeton |
|---|---|---|
| Fond le plus profond (champs, recherche) | `#000a12` | `--bg-deep: #010a12` |
| Fond de page, haut | `#010d17` | `--bg: #020e18` |
| Fond de page, bas (plus bleu) | `#021320` | dégradé vers `#03182a` |
| Menu latéral | `#000e19` | `--sidebar: #010d17` |
| Carte, ligne de liste (bureau) | `#071823` | `--surface: #081a26` |
| Carte (téléphone, plus graphite) | `#11181e` | `--surface` au téléphone : `#10191f` |
| Carte au survol, en-têtes de tableau | — | `--surface-2: #0d2333` |
| Bordure de carte | `#7495a3` à 1 px en haut, sinon `#2a4250` | `--edge: rgba(126, 170, 196, 0.26)`, reflet haut `rgba(170, 205, 225, 0.38)` |
| Trait séparant le menu | `#0b6c88` | `--divider: rgba(34, 170, 210, 0.35)` |
| Texte | blanc | `--text: #f2f7fb` (18:1) |
| Texte secondaire | gris clair | `--muted: #b4c4d2` (10,9:1) |
| Étiquettes (« Contact locataire ») | `#bcd3ea` | `--label: #9cc4ea` (9,7:1) |
| Bouton principal, haut → bas | `#0065cb` → `#00499c` (bureau), `#0177df` (téléphone) | `#1373e0` → `#0a52bd`, texte blanc 5,4:1 au centre |
| Bordure et halo du bouton principal | `#00a5fe`, cœur presque blanc | `--primary-edge: #45b6ff`, `--primary-glow: rgba(0, 140, 255, 0.55)` |
| Rubrique active : fond | `#00264d` → `#003a73` | dégradé `#003064` → `#002247` |
| Rubrique active : bordure, halo | `#0197fb`, cœur `#86fbff` | `--active-edge: #1e9bff`, halo `rgba(0, 150, 255, 0.6)` |
| Cyan des icônes et tuiles | `#00ecff` | `--cyan: #22d3f5` (9,9:1 sur carte) |
| Pastille rouge (nombre) | `#f80c11` | `--red: #d81f2a`, chiffre blanc 5,1:1 |
| Vert d'état (point, bordure) | `#01f309` | `--green: #34e24a` ; fond `#062a0c` ; texte `#7dff8a` (12:1) |
| Vert « Appeler » | `#94f702` | `--lime: #9af02a` ; fond `#0c2c05` (10,8:1) |
| Jaune d'état | `#f7c403` | `--amber: #f5c400` ; fond `#2a1f04` ; texte `#ffd85a` (11,7:1) |
| Bleu d'état (« À réaliser ») | `#0dc5ee`, fond `#01375e` | `--sky: #2bc8f2` ; fond `#05304f` ; texte `#62d6ff` (8,2:1) |
| Pastille d'utilisateur | `#025af9` | `--avatar: #0b63f6`, initiales blanches 5,1:1 |
| Barre « dépannage » du planning | bleu `#0b52c7` bordé `#2f8bff` | texte blanc 6,9:1 |
| Barre « chantier » du planning | vert `#2a8f24` bordé `#57d63a` | texte blanc 5,4:1 |
| Focus clavier | — | `--focus: #ffbf47` (11,9:1), visible sur tous les fonds |

Bordure des champs : `--line: #2f86a3` (4,3 à 4,8:1, au-dessus de 3:1 requis). Les repères colorés des intervenants (`.chip--*`, D-073) gardent leurs couleurs et leur test de contraste.

## Lumière : dégradés, halos, traînées

- **Fond** : dégradé vertical `--bg` → `#03182a`, plus deux lueurs radiales très faibles (bleu en haut à droite, cyan en bas à gauche), fixées à la page.
- **Traînées lumineuses** : courbes fines bleu électrique `#0a6cff` → cyan `#00c4ff` → vert néon `#72fd02` → `#c9fb20`, avec un halo flou ; elles s'effacent aux deux bouts. Dessinées en SVG dans la feuille de style (images `data:`), donc rastérisées une fois, sans calcul à chaque image :
  - au bureau, sous l'en-tête de page (de la droite du titre jusqu'au bord) ;
  - au bureau, en bas du menu latéral (arc qui monte vers la droite) ;
  - au téléphone, sous l'en-tête (vague : bleu à gauche, vert à droite).
- **Halos** : ombres portées colorées (`box-shadow`), jamais animées : bouton principal (bleu, 18 px), rubrique active (bleu, 14 px), pastilles d'état (couleur de l'état, 8 px), tuiles cyan (10 px), onglet actif du téléphone (cyan, 14 px).
- **Cartes translucides** : fond `--surface` à 92 %, dégradé léger du haut vers le bas, bordure fine `--edge`, reflet de 1 px en haut, ombre noire douce. Pas de `backdrop-filter` (coûteux sur un téléphone modeste).

## Formes et espacements

| Élément | Bureau (px CSS) | Téléphone (px CSS) |
|---|---|---|
| Menu latéral | 248 de large | menu en tiroir |
| Rubrique du menu | 42 de haut, icône 24, texte 17 (600) | 48 de haut dans le tiroir, icône 22 |
| Carte | rayon 14, marge intérieure 16 à 20 | rayon 14, marge 14 à 16 |
| Tuile de chiffre clé | 70 de haut, carré d'icône 46 (rayon 10), libellé 17 (400), nombre 28 (700) | 2 par ligne |
| Bouton principal | 44 à 48 de haut, rayon 12, texte 16 (700) | pilule de 52, texte 19 (700) |
| Bouton « Appeler » | contour vert, pilule | 44 de haut (32 sur la maquette : relevé à 44 pour le pouce) |
| Pastille d'état | 30 de haut, point de 10, texte 15 (700) | 30 de haut |
| Champ | 46 de haut, rayon 12 | 48 de haut (16 px : pas de zoom iOS) |
| Ligne de liste (M5) | 64 de haut, rayon 12, chevron à droite | 64 |
| Barre d'onglets | — | 66 + zone sûre, icône 24, libellé 13 ; onglet actif en carré lumineux |
| Bouton retour | — | 44 × 44, rayon 12 (35 sur la maquette) |
| Tuile photo | — | 123 × 84, rayon 10 ; « Ajouter une photo » en contour |

Grille de 4 px ; espacements usuels 8, 12, 16, 20, 24, 32.

## Texte

Polices du système (aucun fichier de police, D-085) : SF Pro sur iPhone, Roboto sur Android, Segoe UI sous Windows ; elles ressemblent à la police des maquettes (linéale géométrique).

| Rôle | Bureau | Téléphone |
|---|---|---|
| Titre de page (h1) | 28 / 700 | 22 / 700 |
| Date sous le titre | 17 / 600 | 15 / 600 |
| Titre de carte (h2) | 20 / 700 | 18 / 700 |
| Titre fort d'une fiche (« Recherche de fuite ») | 22 / 700 | 22 / 700 |
| Texte | 16 / 400 | 16 / 400 |
| Étiquette | 14 / 600, `--label` | 14 / 600 |
| Menu | 17 / 600 | 17 / 600 |
| Onglets du téléphone | — | 13 / 600 |

Graisse 700 au plus : Segoe UI n'a pas de 800 et l'affiche en « Black », bien plus épais que les maquettes.

## Icônes

Icônes au trait (24 × 24, trait de 2 px, bouts ronds), dessinées pour Fildeau et servies dans la feuille de style (masques `data:`, couleur par `background-color`) : accueil, clé (interventions), casque (chantiers, à venir), calendrier, personnes, épingle, bulles, graphique, engrenage, presse-papiers, dossier, carton, camion, cloche, loupe, chevrons, plus, téléphone, horloge, appareil photo, image, crayon, micro, corbeille, avion en papier, lecture, coche, alerte, utilisateur, déconnexion. Souvent posées dans un **carré bleu arrondi** (fond `#06325f` → `#0a4a8a`, bordure `#2a9dff`, halo léger) ou en **cyan lumineux** (titres de cartes, tuiles d'accès).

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
| Page « Profil », connexion et double authentification (L6) | `.profile-head`, `.avatar--lg`, `.rows--links`, `.profile-card`, `.tf-card`, `.page.signed-out` | onglet « Profil » du téléphone ; les cartes du profil, des appareils et de la double authentification ont la largeur des formulaires (46rem) ; hors connexion, la page est déjà la carte : son formulaire n'en dessine pas une seconde (D-368) ; une adresse e-mail s'écrit avec le filtre `mail_link` (`texts`), qui la coupe avant « @ » |
| Titre de page | `h1`, `.page-date`, `.page-head` (titre et action), `.back` (retour) | en-tête de page ; traînée lumineuse dessous |
| Carte | `.card`, `.card-head` (icône, titre, `.see-all`) | toute section ; `section`, `fieldset.section` et `dl.details` sont des cartes |
| Carré d'icône | `.icon-box.i-*` | devant un titre ou dans une tuile |
| Tuile de chiffre clé | `.summary .tile` (`.count`, `.label`) | accueil du bureau ; l'icône suit le lien de la tuile |
| Tuile d'accès | `.quick-tiles a.quick-tile.i-*` | raccourcis (icône cyan et libellé) |
| Ligne de liste | `.rows > li`, `.row-link.i-*` | lignes à chevron, au style de la rubrique Employés |
| Pastille d'état | `.status.status--ok`, `--warn`, `--late`, `--live`, `--off` | point de couleur et libellé ; la teinte d'un statut vient des filtres `status_class` (bureau) et `field_status_class` (terrain, facturation vue comme « Terminée ») de `{% load intervention_ui %}` (D-087) |
| Badge | `.badge.urgent` | « Urgent » rouge (l'état est toujours une pastille `.status`) |
| Boutons | `.button` (principal), `.secondary`, `.call` (vert), `.danger`, `.cta` (pilule pleine largeur) | une seule action principale par écran |
| Champs | `input`, `select`, `textarea` | fond profond, bordure cyan, 48 px |
| Tableau | `.table-wrap > table` | en-têtes discrets, lignes séparées |
| Onglets de page | `.tabs` (`aria-current`) ; `.section-tabs` pour les sous-pages d'une rubrique | Mois, Semaine, Jour, Absences, en sélecteur arrondi (D-134) ; au téléphone, les onglets d'une rubrique défilent de côté et une lueur au bord dit qu'il en reste (L6, D-428) |
| Planning | `table.planning` ; mois et jour : `.entry` | barres bleues ; cartes au téléphone |
| Messages | `ul.messages`, `.notice`, `div.errors`, `.send-error` | retours après envoi |
| Carte d'un travail (M1) | `.job-card`, `.job-title` (carré d'icône, titre, badge), `.job-meta` (pastille, `.slot`), `.job-note`, `.job-people`, `.route-row.i-pin` | en tête d'une fiche ; l'adresse est une ligne à chevron qui ouvre l'itinéraire |
| Carte d'information | `section.info-card.i-*`, `.info-body`, `h2.info-label` | contact (avec `.button.call`), description : icône à gauche, étiquette, texte |
| Tuiles de documents | `.media-tiles > li > a.media-tile.i-image` (ou `.i-file`), `.media-name`, `.media-tile--add.i-plus-circle` | photos et documents d'une fiche, trois par ligne au téléphone ; tuile d'ajout en contour (D-088 : icône, pas de vignette) |
| Chiffres du jour (téléphone) | `ul.mini-tiles > li.mini-tile.i-*` (`.count`, `.label`), `.is-on` | quatre petites tuiles de l'accueil du technicien ; la première allumée |
| Récapitulatif (M2) | `section.recap-card`, `.recap-place`, `.recap-title`, `.recap-address`, `.duration` (`.duration-label`, `.duration-value`), `.report-box`, `h2.card-title.i-*` | fin d'intervention : lieu, durée saisie, texte du compte rendu |
| Barre d'action du téléphone | `div.field-actions` avec un `.cta.i-*` | bouton principal collé au-dessus des onglets |
| Titre avec icône | `.page-head` (`.back`, `h1.i-*`) | pages de saisie du terrain |
| Tableau de bord (M4) | `.dashboard`, `.dash-tiles`, `.dash-planning` (requête de conteneur ; hauteur tirée de celle de l'écran), `.dash-side` (`contain: size`), titres `h2.dash-title` et `.dash-title-words` (une ligne, mots coupés, jamais le nombre), `.dash-urgent` (`.dash-see-all`), `.dash-today`, `.dash-rows`, `a.dash-row` (`--urgent`), `.state-dot--done`, `--urgent`, `--live`, `--later`, `--todo` | accueil du bureau (D-131) ; la pastille d'état porte le statut en toutes lettres pour les lecteurs d'écran ; la colonne de droite a la hauteur du planning, sans jamais l'agrandir, et le titre des urgentes coupe ses mots, jamais son nombre (D-207) |
| Rangées de liste (M5) | `table.row-table` (`td.number`, `.row-lead`, `.row-name`, `.row-place`, `.row-street`, `.clamp-2`, `td.row-end`, `td.row-action`, `td.row-when`), `.row-icon.i-*`, `a.row-go` ; `ul.row-list a.row-card` | listes du bureau (D-132) ; le chevron ne sert qu'à la souris ; inclusions `_row_icon.html` et `_row_go.html` |
| En-tête de liste | `.list-bar` (`.list-bar--phone` : au téléphone seulement), `.list-head`, `form.filters`, `.list-search` | actions, compte et filtres au-dessus d'une liste |
| Navigation de période | `.week-head`, `nav.week-nav`, `.week-step.i-chevron-left` / `-right`, `.week-title` (`.week-title-lead`), `.segmented`, `.today-link` | semaine, mois et jour (D-134) |
| Barres du planning | `td.lane.days-N.today-K`, `ul.bars > li.bar.at-N.span-N` (`--before`, `--after`, `--urgent`), `a.bar-link`, `.bar-place`, `.bar-meta`, `.planning--compact` | planning de la semaine, page et tableau de bord (D-130) |
| Carte d'erreur | `.card.notice-card` avec `.row-icon.i-*` | pages d'erreur (D-133) |
| Fiche d'un employé (F4, L6) | `.emp-head` (`.emp-portrait`, `.emp-identity`, `.emp-job`, `.emp-phone.i-phone`, `.emp-email.i-mail`, `.emp-state`), `dl.emp-facts`, `.emp-missing`, `.emp-panels`, `.emp-links`, `.person-avatar.emp-avatar--photo` avec `img.emp-photo` | en-tête de la fiche (s1-14 simplifiée, D-187 : nom, fonction, téléphone et e-mail sur une ligne chacun ; un nom long passe à la ligne), puis les cartes de la colonne de droite de s1-14, dans le même ordre (`.emp-panels`, sous les tuiles, D-424) ; ce qui manque est dit en clair, souligné quand la Direction peut le compléter ; la barre du haut porte la recherche des employés, comme s1-14 ; photo ronde dans la liste « Employés » (`.staff-list`, `.staff-tiles` de C1) |
| Liste, ajout et comptes (L6, D-427) | `.emp-list-bar`, `.emp-list-page` ; `.emp-two`, `.emp-intro`, `dl.emp-access`, `.emp-access-acts` ; `div.choice-row.emp-colors` avec `.chip`, `.emp-photo-now`, `.emp-photo-preview`, `.emp-account-link` | au téléphone, les quatre tuiles avant la liste (sauf pendant une recherche) et la recherche sur toute la largeur ; deux cartes de même rang côte à côte dès 1024 px (« Compte et accès », « Jours de travail ») ; une information par ligne sous son mot, puis les gestes de même largeur ; les douze couleurs du planning avec le repère de la personne ; la photo actuelle et « Retirer » à côté d'elle, dans le seul formulaire de la fiche |
| Encore à son nom (L6, D-540, D-549) | `ul.rows.emp-open` (`.row-link`, `.row-label` avec son nombre en gras et son `.hint`), `.emp-open-card`, `.emp-open-group` ; les groupes de discussion en `ul.emp-lines` | ce qu'un compte laisse : une rangée par sorte de choses, dans la confirmation de départ, en tête de la page d'un compte désactivé et sur sa propre page, deux par rangée à l'ordinateur ; un groupe par ligne, « Retirer » à droite |
| Pastille d'initiales (L6, D-547) | `.person-avatar`, `.emp-portrait`, balise `{% person_initials x %}` (`people`) | la même pour une personne sur toutes les pages, distincte dans l'équipe ; écrite plus petit dès quatre signes ; la sienne, en haut de l'écran et dans « Profil » : `user\|initials` |
| Durée et plage horaire (L6, D-545, D-548) | `.duration-fields` (`core/_duration.html`), `.hour-pair` | une durée en deux petites cases, « h » et « min », les mêmes sur tous les écrans ; le début et la fin d'une demi-journée côte à côte, leur erreur dessous sur la largeur des deux |
| Documents d'un employé (L6) | `.emp-docs-page`, `.emp-docs-who`, `li.emp-doc` avec `a.doc-row` (rangée de la rubrique « Documents »), `.emp-doc-remove` (`.emp-doc-remove-word`), `.emp-no-health`, `.emp-doc-named` ; `.emp-email.i-mail` | onglet « Documents » de la fiche (s1-14) et « Mes documents » du profil : la sorte en titre, le nom du fichier, puis qui et quand ; « Retirer » réduit à sa corbeille au téléphone ; la phrase sur les documents de santé juste au-dessus du bouton |
| Absent sous son nom (L6) | `.worker-away` | tableau de bord : « En congé jusqu'au 24.12 » sous le nom de l'ouvrier dans « Planning des équipes », même texte que la liste (D-421) |
| Congés (F4, L6) | `.emp-balance` (`.emp-balance-cell`, `.emp-balance-label`, `.emp-taken`, `.emp-left`), `ul.emp-leaves > li.emp-leave` (`.emp-leave-head`, `.emp-leave-name`, `.emp-leave-kind`, `.emp-leave-text`, `.emp-days`, `.emp-after`), `.emp-decide` avec `.emp-accept` et `details.remove`, `.emp-aid` (`.emp-aid-years`), `.emp-year-head`, `table.emp-balances` et `table.emp-rights` (`.emp-who`, `.emp-num`, `.emp-cell-label`) dans une carte `.emp-balances-card` ou `.emp-rights-card` | solde en trois chiffres comme la carte « Congés / Vacances » de s1-14 (Solde annuel, Pris, Restant) ; sous chaque demande et à côté des formulaires, ce qu'il restera après (D-426, ambre s'il manque des jours) ; « Accepter » vert et « Refuser » à cadre rouge, de même largeur ; dans un encadré de confirmation étroit, les deux boutons se partagent la rangée ; un solde par ligne, la rangée entière ouvre les congés de la personne ; sous 640 px de large (la carte, pas l'écran), les chiffres passent sous le nom, chacun sous son mot |
| Jours fermés (F4) | `th.emp-closed`, `.emp-closed-label`, `.emp-holiday` | jour férié ou fermeture : en-tête de la semaine, case du mois (« Fermé · Ascension », deux lignes au plus) |
| Absences, jours fériés, horaires et phrases types (L6, D-428, D-429) | `ul.emp-lines > li.emp-line` (`.emp-line-text`, `.emp-line-name`, `.emp-line-when`, `.emp-line-moment`, `.emp-line-note`, `.emp-line-act` ; `.emp-lines--own`, `.emp-line--past`) ; `.emp-holidays` (`.emp-feast`, `.emp-day`, `.emp-feast--weekend`), `.emp-years-head`, `.emp-years`, `.emp-canton`, `.emp-short-form` ; `.other-days summary .hours` ; `ul.phrase-list` (`a.phrase-open`, `.phrase-text`, `.phrase-edit`, `.phrase-moves`, `.phrase-move`) | une absence ou une fermeture par ligne, le geste à droite, sa confirmation dessous ; jours fériés sur une à trois colonnes, dates alignées, week-ends en gris, les deux années voisines sur une rangée ; à droite de chaque jour, les horaires qu'il suit ; une phrase type par ligne, ses deux flèches de 44 px toujours à la même place ; dans les formulaires des congés, absences et fermetures, les deux dates sur une ligne même au téléphone (`.field-row.aligned.pair`, règles de D-468) et les choix courts à la suite (`.radios.inline`) |
| Chantiers : fiche (F5) | `.ws-head` (`.ws-title`, `.ws-title-icon`, `.ws-state`), `.ws-card` (`.ws-card-top`, `.ws-photo`, `.ws-number`, `.ws-line`, `.ws-overall`, `.ws-late-note`), `.ws-progress` (`--late`), `.ws-percent`, `.ws-tabs > .ws-tab`, `.ws-actions > .ws-action` ; variables `--ws-tube`, `--ws-edge`, `--ws-glow`, `--ws-check` | fiche de s1-10 dessinée comme s1-08 (D-229) : retour, casque cyan et « Chantier », état écrit avec son icône à droite (il passe dessous à 320 px) ; carte du chantier (photo, nom, numéro, lieu, dates, avancement global, retard écrit) ; onglets Étapes, Photos, Plans, Documents ; gros boutons « Ajouter des photos » (bleu) et « Observation / Remarque » (vert) |
| Chantiers : étapes (F5) | `.ws-steps-block`, `.ws-step` (`--current`, `--late`, `--done`), `.ws-step-mark`, `.ws-step-body`, `.ws-step-title` (`.ws-step-rank`, `.ws-step-label`), `.ws-step-state`, `.ws-step-actions`, `button.ws-done`, `.ws-step-photos`, `.ws-thumb`, `.ws-more`, `.ws-notes > .ws-note`, `.ws-inline-form`, `.ws-add-step`, `.ws-reminder` | frise des étapes : rond coché lime (terminée), rond cyan (en cours), rond rouge (en retard), trait vertical ; photos de l'étape à droite du texte, gestes et observations dessous ; au terrain, seule l'étape en cours ou en retard garde sa rangée de gestes, une étape terminée ou à venir n'a que « Rouvrir » ou « Terminer » en lien souligné à côté de son état (D-276) ; « Retirer » en lien souligné ; page de rappel sans photo |
| Chantiers : photos, plans et documents (F5) | `.ws-gallery`, `.ws-docs > .ws-doc` (`.ws-doc-link`, `.ws-doc-title`, `.ws-doc-flags`, `.ws-doc-actions`) | galerie des photos ; un fichier par ligne (icône, titre, date et nom dessous au téléphone, à droite sur grand écran) ; au bureau, « Contient des prix », « Visible par l'équipe » ou « Bureau seulement » écrits |
| Chantiers : bureau (F5) | `.ws-facts`, `.ws-invoice`, `.ws-office-actions`, `.ws-history` | panneau du bureau sous la fiche : client, devis, responsable, équipe par défaut, référence de facture, annulation, historique |
| Chantiers : liste (F5) | `.ws-row` (photo, nom, numéro et lieu, dates, `.ws-row-client`, `.ws-progress`, pourcentage, état, chevron) | liste au style de s1-16 (M5) : une rangée par chantier, état écrit dans une colonne de largeur fixe (barres alignées) ; au bureau seulement, le client à la suite des dates, coupé avant elles ; au téléphone, le client passe sur sa propre ligne sous les dates (aucun défilement en largeur à 320 px), l'avancement et l'état passent sous le nom |
| Chantiers : tableau de bord (F5) | `.summary a.ws-tile`, `.ws-running` (`.ws-running-row`, `.ws-running-name`, `.ws-running-title`), `.ws-deadline-rows > .dash-row.ws-deadline` (`--late`, `.ws-deadline-icon`, `.ws-deadline-end`), `.section-tabs .nav-badge` | s1-13 : tuile « Chantiers en cours » (casque vert), bloc « Chantiers en cours (n) » (photo, nom coupé au besoin mais jamais « En retard », barre, %), « Échéances chantiers » (une ligne serrée par étape, date à droite, « En retard » écrit sous la date ; « Voir tout » réduit à son chevron `.ws-see-all` pour garder le titre sur une ligne, comme la maquette) ; texte caché d'un titre coupé gardé dans son cadre (`.dash-row-title` en `position: relative`), sinon la page défile en largeur ; pastille rouge « À reprogrammer » sur l'onglet (D-220) ; le planning des équipes remplit sa carte, à la hauteur de la colonne de droite |
| Chantiers : planning et terrain (F5) | `.ws-bar` (`--late`), `table.month .chip.ws-chip`, `.availability .ws-site`, `.ws-job` (`.ws-job-steps`, `.ws-job-rank`, `.ws-segments > .ws-segment--done`, `--current`, `--late`) | barres vertes des étapes (tube vert, contour lime ; en retard : rouges avec le triangle d'alerte des urgences, jamais la couleur seule, « En retard » dans l'info-bulle, pour les lecteurs d'écran et sous la barre au téléphone) dans la semaine et le tableau de bord ; pastilles vertes du mois ; « Sur chantier » du jour ; carte verte « Chantier » de l'accueil du technicien avec « Étape 2 sur 3 » et ses segments (s1-07 ; leurs nombres lus par les lecteurs d'écran), plan d'étage estompé à droite |
| Chantiers : suivi financier (F7) | `.ws-action--extra` et l'icône `i-plus-square` (quatrième tuile, bleue comme « Ajouter des photos »), `.ws-extras > .ws-note.ws-extra` (`.ws-extra-actions`) ; au bureau seulement, classes `fin-` : `.fin-extra-state`, `.fin-classify`, `.fin-frozen`, carte `.fin-card` (`.fin-quote`, `.fin-deposits > .fin-deposit`, `.fin-balance`, `.fin-excess`, `.fin-extra-more`, `.fin-counts`, `.fin-budget` et `--over`, `progress.fin-budget-bar`, `.fin-over`, `.fin-profit` et `--loss`, `.fin-loss`, `.fin-direction`, `.fin-missing`, `.fin-rate-link`), récapitulatif `.fin-recap-*` (`.fin-works > .fin-work`, `@media print`), « À facturer » `.fin-line` (`.fin-line-extras`, `.fin-recap-link`, `.fin-late-title`), onglet `.fin-cost-now` | s1-10 : quatre tuiles au bureau (photos, document, observation, travaux supplémentaires), sur une seule rangée dès 360 px comme la maquette (texte et icône plus petits, césure française ; deux par rangée en dessous), trois au terrain ; liste « Travaux supplémentaires (n) » de l'onglet « Étapes », du plus récent au plus ancien, filet bleu comme les observations ; au bureau, pastilles d'état (« À classer » orange, « À facturer » vert, « Non facturable » gris) et boutons de classement ; carte « Suivi financier » du panneau du bureau, au style des écrans déjà faits (aucune maquette) : excédent, dépassement et perte écrits en mots avec le triangle d'alerte, jamais la couleur seule ; le préfixe `fin-` n'est jamais servi au terrain (tests de fuite) |
| Entretiens périodiques (F14) | `.rule-row` (`.rule-icon`, objet, lieu, rythme et échéance, pastille d'état), `.rule-states`, `h1.rule-heading`, `.rule-preview` (`.preview-steps`), `.rule-steps`, `.rule-requests`, `.rule-journal`, `.rule-box`, `.rule-block`, `.place-list` (`.place-building`, `a.suggestion`) | liste au style de s1-16 (M5) : une rangée par entretien ; fiche, aperçu du rythme pendant la saisie, choix du lieu, encadré « Entretien périodique » de la fiche d'une demande, bloc « Entretiens » de la fiche d'un lieu |
| Pastille « Entretien » (F14) | `.job-kind--maintenance`, `.field-list > li.job.is-maintenance`, `.icon-box--maintenance`, `.bar--maintenance`, `.due-hint` (`.due-date`) | violette, flèches du cycle (`i-refresh`), famille de « Dépannage » (bleu) et « Chantier » (vert) : cartes et fiche du téléphone, barres du planning et du tableau de bord, « À planifier » (« Échéance le … »), listes et fiches des demandes |
| Documents : liste (F8) | `.doc-list > .doc-row` (`.doc-tile` `--document`, `--photo`, `--bon` ; `.doc-row-main`, `.doc-row-title`, `.doc-row-sub`, état, chevron), `.doc-list-bar`, `.doc-filters` (`.doc-filter`, `.doc-filters-clear`), `.doc-count`, `.doc-box` | liste au style de s1-16 (M5) : une rangée par fichier, quelle qu'en soit la sorte (document rouge marqué pour un PDF, image bleue) ; même rangée dans les blocs « Documents » des fiches |
| Documents : fiche et formulaire (F8) | `.doc-head`, `.doc-card` (`.icon-box.doc-box--document`), `.doc-file-name`, `.doc-preview` (`.doc-video`, `.doc-image`, `.doc-preview-actions`), `.doc-actions`, `.field.check` | fiche en cartes C2, la nature en titre comme s1-08 ; vidéo lue sur place ; cases à cocher sur des rangées de 44 px, dans tout formulaire (D-208) |
| Documents récents (F8) | `.summary a.docs-tile`, `.doc-recent-rows > .doc-recent-row` (`.doc-recent-icon`, `--pdf`, `.doc-recent-text`, `.doc-recent-title`, `.doc-recent-when`) | troisième tuile et bloc du tableau de bord comme s1-13 : PDF en document rouge marqué « PDF », image ou vidéo en dessin bleu lumineux |
| Recherche globale (F8) | `.top-search` (champ de l'en-tête, bureau), `.search-link` (loupe de 44 px au téléphone), `.search-field`, `.search-group` (`.search-group-title`, `.search-group-name`, `.search-count`, rangées `.row-card`), `.search-empty`, `.nav-badge--neutral` | une carte par groupe, rangées au style de s1-16 ; pastille neutre « n à planifier » sur « Planning » et sur le bouton « À planifier » de la semaine (D-282) |
| Heures : semaine de tous (F6, L6) | `.ts-week-head`, `.ts-everyone`, `table.ts-people` avec un `tbody.ts-row` par personne (`.ts-who` avec `a.ts-person` et `.ts-asks`, sept `.ts-strip-day` avec `.ts-strip-name` et `.ts-strip-value`, `.ts-total`, `.ts-extra`, `.ts-state`, `.ts-do`, `.ts-row-note` ; `.ts-row--waits`, `.ts-people--valid`), `.ts-validate-all`, `.ts-waiting`, `.ts-refusal` | un tableau, une ligne par personne (D-425) : photo ou initiales et nom comme « Employés », les sept jours, le total, « en plus », l'état ; « Valider » toujours dans la dernière colonne ; « Valider la semaine pour tous (n) » sous la liste, avec sa confirmation ; au téléphone, une carte courte par personne |
| Heures : semaine d'une personne (F6, L6) | `.ts-week`, `table.ts-days` avec une ligne `.ts-day` par jour (`.ts-day-name`, `.ts-day-kind`, `.ts-day-base`, `.ts-day-items`, `.ts-day-extra`, `.ts-day-total`, `.ts-day-ask` ; `.ts-day--sum`, `.ts-days--ask`), `.ts-head-full`, `.ts-head-short`, `.ts-day-line`, `.ts-day-request`, `.ts-items` (`.ts-item-number`, `.ts-item-text`), `.ts-week-state`, `.ts-columns > .ts-column`, `.ts-counted`, `.ts-plus`, `.ts-surplus`, `.ts-off`, `.ts-card-title` | « Mes heures » et fiche des heures : un seul tableau de sept lignes et son total (D-425) ; dès que la carte a la place (640 px), une colonne par information, sinon le jour et son total sur une ligne, le reste dessous ; « + 1 h 30 » en vert comme s1-14 ; à côté d'une demande ou d'un formulaire, ce qui est compté ce jour-là (`.ts-counted`) ; le filtre `unbroken` (`texts`) garde une durée et la ponctuation qui la suit sur la même ligne |
| Heures : validation et mois (F6) | `.ts-week-state`, `.ts-state-detail`, `.ts-history`, `.ts-confirm`, `.ts-differs`, `.ts-month` (`.ts-month-head`, `.ts-month-figures`, `.ts-month-export`), `.ts-month-card` et `.ts-month-rows` | état et historique de la semaine (« Validée le … par … »), écart avec le calcul du moment ; carte « Heures – <mois> » et ses deux exports (« Exporter vers Excel », « Exporter en CSV ») sur la fiche des heures ; sur la fiche d'un employé, la même carte comme s1-14 : une ligne par chiffre, libellé à gauche, valeur à droite, heures en plus en vert |
| Heures supplémentaires, demandes, jours de travail (F6) | `.ts-overtime` (`.ts-overtime-list`, `.ts-overtime-text`), `.ts-request-list > .ts-request` (`.ts-request-head`, `.ts-request-title`, `.ts-request-line`, `.ts-request-message`, `.ts-request-answer`, `.ts-request-actions`, `.ts-request-link`), `.ts-schedule` (`.ts-schedule-list`, `.ts-schedule-day`, `.ts-schedule-text`, `.ts-schedule-history`), `table.ts-halves-table` (`.ts-halves`, `.ts-half`) | cartes C2 ; demandes en rangées avec pastille d'état ; jours de travail en tableau de quatorze cases (matin et après-midi de chaque jour), cases de 44 px sur la même ligne que leur jour |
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
- **s1-14** → fiche d'un employé (lot F4, D-187), en plus simple que la maquette (jugée trop chargée par le client) : en-tête (photo, fonction, téléphone, état, taux d'activité, entrée en fonction), puis les quatre tuiles de s1-16, une page chacune ; le solde des congés reprend les trois chiffres de la carte « Congés / Vacances ». Depuis le lot L6 (D-420 à D-422) : l'e-mail professionnel sous le téléphone, avec une enveloppe et un lien pour écrire ; l'état dit jusqu'à quand (« En congé jusqu'au 24.12 ») ; une cinquième tuile « Documents », pour la Direction seulement. Toujours pas de planning dans la fiche.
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

- Contraste AA calculé pour chaque couple (tableau ci-dessus) ; focus jaune de 3 px partout ; zones tactiles d'au moins 44 px au téléphone, y compris quand la maquette est plus petite.
- `prefers-reduced-motion` : aucune transition ni animation.
- Couleurs forcées (Windows) : icônes à la couleur du texte, bordures visibles.
- Fluidité sur un téléphone modeste : pas de `backdrop-filter`, aucun halo animé, traînées en images fixes, ombres fixes ; pas de police téléchargée.
- Impression : fond blanc, texte noir, sans menu ni lumière.

## Logo

Le logo est celui des « Réglages » (FR-052), affiché tel quel sur le fond sombre, sans pastille blanche. Fichier à téléverser : **PNG à fond transparent**, lettres claires ou colorées lisibles sur du bleu nuit, environ 600 × 200 px (plus large que haut). Un logo à fond blanc reste lisible mais apparaît dans un rectangle blanc. Sans logo, le nom de l'entreprise s'affiche en lettres capitales avec une goutte. Consigne pour la Direction : guide du client, section « Logo ».
