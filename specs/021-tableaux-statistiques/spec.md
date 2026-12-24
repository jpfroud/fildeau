# Feature Specification: Tableaux, statistiques et reprise des fichiers Excel

**Feature Branch**: `f15-tableaux` (lot F15 du programme complet ; dossier `specs/021-tableaux-statistiques/`)

**Created**: 2026-12-20

**Status**: Spécifiée et clarifiée le 20.12.2026 (décisions D-340 à D-344, proposées par l'agent, à valider au premier usage).

**Input**: Lot F15 du programme (`docs/plans/backlog.md`, section « F15 — Tableaux, statistiques et reprise des fichiers Excel ») : remplacer les fichiers Excel de suivi que le bureau tient aujourd'hui et donner des chiffres simples à la Direction (D-112). Besoins B-55 (tableaux, fichiers Excel), B-78 (intervention sans bon, tableau de suivi) et B-79 (vue de suivi globale du bureau). Deux fichiers Excel sont tenus aujourd'hui : les chantiers et les interventions sans bon. Statistiques comme la maquette du tableau de bord du bureau (03, une des quatre maquettes partagées par le client, qui priment).

## Clarifications

### Session 2026-12-22 (lot L7, rang 7 du plan des manques)

- Q: Que devient une ligne du tableau des interventions sans bon ? → A: Une intervention close du client déjà dans le répertoire, à l'immeuble repris ou créé : « Terminée » sans numéro de facture, « Facturée » avec ; la date d'intervention est son rendez-vous d'un jour, sans intervenant ; aucun bon joint (D-472).
- Q: À quoi reconnaît-on une intervention déjà présente ? → A: Même client, même immeuble, même date d'intervention et même travail, comparé sans majuscules ni accents (D-473).
- Q: Quelles dates refuser ? → A: Une date à venir (une intervention sans bon est déjà faite) et une date d'avant 2000 (D-474).
- Q: À quel lieu de l'immeuble se range une intervention importée ? → A: À la partie commune « Lieu non précisé » de l'immeuble, reprise ou créée une seule fois : le fichier du client n'a pas de colonne de lieu (D-475, revue technique du rang 7).
- Q: Quel numéro, quelle date de demande et quel journal pour une intervention importée ? → A: Le numéro de l'année de sa date d'intervention ; la date de la demande est le jour d'intervention ; une seule entrée de journal « Importée », avec son auteur et l'instant réel de l'import ; aucune notification (D-476).
- Q: Les interventions importées comptent-elles dans les statistiques ? → A: Oui, depuis la recette (R56-2, D-656, qui remplace D-477) : demandées et terminées le jour de leur travail, jamais dans les délais, faute de jour de demande connu.
- Q: Où va le travail, et quel numéro de facture est admis ? → A: Le travail va dans la description (5 000 caractères au plus) ; le numéro de facture suit la règle de la saisie au bureau : 40 caractères au plus, jamais « = », « + », « - » ou « @ » en tête (D-478, D-045).
- Q: Que dit l'aperçu en plus ? → A: Les lignes qui ressemblent à une intervention déjà dans Fildeau (même client, immeuble et jour, ou même numéro de facture), sans les refuser ; combien d'interventions entreront dans « À facturer » ; l'attente des créations à la main quand le fichier a des lignes de l'année en cours (D-479).

### Session 2026-12-20

- Q: Qui peut importer les fichiers actuels : la Direction seule, ou le Bureau aussi ? → A: La Direction seule ; le Bureau et le terrain sont refusés côté serveur (D-340).
- Q: Quels formats et quelles limites pour les exports et les fichiers importés ? → A: Export en fichier Excel (.xlsx) ou CSV, jusqu'à 10 000 lignes (au-delà, un message demande de filtrer) ; import d'un fichier Excel (.xlsx) ou CSV (UTF-8 ou Windows, séparateur « ; » ou « , »), au plus 5 Mo et 5 000 lignes (D-341).
- Q: Comment mesurer les délais des statistiques ? → A: Délai d'intervention : de la création de la demande au premier « Démarrer » noté ; délai de fin : de la création au premier passage à « Terminée » ; médiane en jours, au dixième, par mois de création, avec le nombre d'interventions comptées ; une intervention jamais démarrée ou pas terminée n'entre pas dans le délai concerné (D-342).
- Q: Que devient une ligne d'import qui existe déjà ? → A: Déjà dans Fildeau : ignorée et comptée (« déjà présentes : N »), jamais mise à jour, pas une erreur ; deux fois dans le même fichier : erreur sur la seconde ligne (D-343).
- Q: À quoi reconnaît-on qu'une ligne existe déjà ? → A: Aux mêmes règles que la saisie à la main : client par son nom, lieu par son adresse (mêmes clés normalisées que le répertoire), chantier par la référence du devis, sinon par son nom et son lieu, article par son nom dans sa famille (D-344).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Le bureau suit ses chantiers dans un tableau (Priority: P1)

Au lieu de tenir le fichier Excel des chantiers, une personne du bureau ouvre « Tableaux › Chantiers » : une ligne par chantier avec son état, l'avancement de ses étapes, sa prochaine échéance ou son retard, le devis, les acomptes, le reste à facturer, le budget d'heures et les heures du chantier, et le nombre de travaux supplémentaires à facturer. Elle filtre (état, responsable, en retard, reste à facturer), trie par colonne et exporte le tableau vers un tableur.

**Why this priority**: c'est le premier fichier Excel que le bureau veut quitter ; toutes les données existent déjà (lots F5, F6 et F7).

**Independent Test**: avec des chantiers fictifs dans des états variés, le tableau montre les bonnes valeurs, les filtres et le tri changent les lignes, et l'export contient exactement les lignes et colonnes affichées.

**Acceptance Scenarios**:

1. **Given** trois chantiers fictifs (en cours, en retard, terminé avec un reste à facturer), **When** le Bureau ouvre « Tableaux › Chantiers », **Then** chaque ligne montre état, avancement (étapes terminées sur le total), échéance ou retard, devis, acomptes, reste à facturer, budget d'heures, heures du chantier et travaux à facturer, comme la fiche du chantier.
2. **Given** le filtre « En retard », **When** il est appliqué, **Then** seul le chantier en retard reste et le nombre de lignes l'indique.
3. **Given** un tri par « Reste à facturer » décroissant, **When** le Bureau exporte, **Then** le fichier contient les mêmes lignes, dans le même ordre, avec les montants en nombres.
4. **Given** la Direction ouvre le même tableau, **Then** une colonne « Rentabilité » s'ajoute ; pour le Bureau, elle n'existe ni à l'écran ni dans l'export.

---

### User Story 2 - Le bureau suit les interventions sans bon reçu (Priority: P1)

Une intervention peut être faite avant que le bon de travail de la régie arrive (B-78). « Tableaux › Sans bon reçu » liste les interventions qui n'ont encore aucun bon de travail joint : date d'intervention, depuis quand, client, lieu, travail, état, intervenants, numéro de facture, avec un lien vers la fiche pour y joindre le bon. Par défaut, ni les particuliers, qui n'envoient jamais de bon, ni les interventions closes : deux filtres les font revoir (lot L7, D-470, D-471). Le bureau relance les régies à partir de ce tableau, qu'il peut filtrer, trier et exporter.

**Why this priority**: c'est le second fichier Excel tenu aujourd'hui ; un bon manquant retarde la facturation.

**Independent Test**: avec des interventions fictives avec et sans bon joint, seul le second groupe apparaît ; joindre un bon fait sortir la ligne.

**Acceptance Scenarios**:

1. **Given** une intervention sans bon créée il y a 12 jours et une autre avec son bon, **When** le Bureau ouvre le tableau, **Then** seule la première apparaît, avec « 12 jours ».
2. **Given** le filtre « Plus de 7 jours », **Then** seules les interventions sans bon depuis plus de 7 jours restent.
3. **Given** un bon joint à l'intervention depuis sa fiche, **When** le tableau est rechargé, **Then** elle n'y figure plus.

---

### User Story 3 - Heures par mois (Priority: P2)

« Tableaux › Heures par mois » montre, pour un mois choisi, une ligne par personne suivie : heures effectuées, heures en plus de la journée de base, semaines validées sur le nombre de semaines du mois ; un total en bas. Le bureau s'en sert pour la paie et le suivi, l'exporte et change de mois.

**Why this priority**: les heures existent depuis le lot F6 ; le tableau remplace un décompte fait à la main.

**Independent Test**: avec des heures fictives sur deux mois, chaque mois montre les bons totaux par personne et le total général.

**Acceptance Scenarios**:

1. **Given** des heures fictives pour deux personnes en novembre et en décembre, **When** le Bureau choisit novembre, **Then** chaque ligne montre les heures de novembre seulement et le total est la somme des lignes.
2. **Given** une semaine non validée, **Then** la ligne l'indique (« 3 semaines validées sur 4 »).

---

### User Story 4 - À facturer et entretiens à venir (Priority: P2)

« Tableaux › À facturer » reprend ce que montre la page « À facturer » (interventions terminées non facturées, chantiers terminés avec des travaux supplémentaires à facturer), avec filtres, tri et export. « Tableaux › Entretiens à venir » liste les prochaines échéances des entretiens périodiques (lot F14) : échéance, client, lieu, rythme, jour de création de la demande.

**Why this priority**: les données et les pages existent ; le tableau ajoute le tri, les filtres et l'export.

**Independent Test**: les deux tableaux montrent les mêmes éléments que les pages existantes, filtrés par période.

**Acceptance Scenarios**:

1. **Given** une intervention terminée non facturée et un chantier terminé avec un travail à facturer, **When** le Bureau ouvre « À facturer », **Then** les deux lignes apparaissent avec leur type et un lien vers leur fiche.
2. **Given** trois entretiens avec des échéances à 10, 40 et 100 jours, **When** le filtre « 60 prochains jours » est choisi, **Then** seuls les deux premiers apparaissent, triés par échéance.

---

### User Story 5 - Statistiques pour la Direction (Priority: P2)

La Direction ouvre « Tableaux › Statistiques » : interventions par mois (demandes et terminées), délais (de la demande à l'intervention et à la fin), heures par personne et rentabilité des chantiers terminés. Chaque graphique est simple, lisible sans couleur, et suivi de son tableau de chiffres pour un lecteur d'écran.

**Why this priority**: des chiffres simples pour la Direction, après les tableaux qui servent tous les jours.

**Independent Test**: avec des données fictives sur douze mois, chaque graphique montre les valeurs attendues, en texte aussi ; le Bureau et le terrain n'y ont pas accès.

**Acceptance Scenarios**:

1. **Given** 5 demandes en octobre et 8 en novembre (fictives), **When** la Direction ouvre les statistiques, **Then** les barres d'octobre et de novembre portent 5 et 8, et le tableau de chiffres les répète.
2. **Given** le Bureau ou un technicien ouvre l'adresse des statistiques, **Then** l'accès est refusé.
3. **Given** aucun coût horaire réglé, **Then** la rentabilité dit « Coût horaire pas encore réglé » au lieu d'un chiffre.

---

### User Story 6 - Reprise des fichiers Excel actuels (Priority: P2)

Le client reprend lui-même ses fichiers actuels : répertoire des clients et des lieux, chantiers en cours, articles du dépôt, interventions faites sans bon reçu (lot L7, D-472). Pour chaque sorte, il télécharge un modèle de fichier, le remplit (ou adapte le sien aux colonnes du modèle), l'envoie, voit un aperçu avec les erreurs ligne par ligne, corrige son fichier et recommence, puis importe. Rien n'est importé tant qu'une erreur reste.

**Why this priority**: indispensable au démarrage, mais une seule fois ; les tableaux servent tous les jours.

**Independent Test**: un fichier fictif avec deux erreurs n'importe rien et nomme les deux lignes ; corrigé, il importe tout, une seule fois.

**Acceptance Scenarios**:

1. **Given** un fichier fictif de 20 articles dont deux lignes fausses (quantité « abc », famille vide), **When** il est envoyé, **Then** l'aperçu nomme les lignes 7 et 15, la colonne et la raison, et le bouton « Importer » reste indisponible.
2. **Given** le fichier corrigé, **When** il est importé, **Then** les 20 articles existent avec leur stock de départ, et le résumé le dit.
3. **Given** le même fichier envoyé une seconde fois, **Then** l'aperçu dit « 20 déjà présents » et l'import n'ajoute rien.
4. **Given** un technicien ou une personne du Bureau ouvre l'adresse de l'import, **Then** l'accès est refusé (D-340).
5. **Given** un fichier fictif de 12 interventions sans bon de régies (client, adresse, travail, date d'intervention, numéro de facture pour 4 d'entre elles), dont une date à venir et un client absent du répertoire, **When** il est envoyé, **Then** l'aperçu nomme les deux lignes ; corrigé, l'aperçu annonce que 8 interventions entreront dans « À facturer » ; importé, les 12 interventions existent, closes (8 terminées, 4 facturées avec leur numéro), au lieu « Lieu non précisé » de leur immeuble, et « Sans bon reçu » montre les 8 terminées par défaut et les 4 facturées avec l'état « Toutes » ; renvoyé, l'aperçu dit « 12 déjà présentes » (D-472 à D-479).

### Edge Cases

- Tableau lu au téléphone (vrai Safari d'iPhone, R-16, R-17, 22.12.2026) : une carte par ligne, le nom ou le numéro en titre, puis chaque valeur précédée du titre de sa colonne, une valeur absente omise ; les filtres repliés derrière « Filtrer (n) », n filtres appliqués, comme « Suivi » et « Documents ». Le tri par les titres de colonne reste au bureau.
- Petits textes (R-87 à R-89) : le lien d'une rangée au niveau du reste de la rangée ; une case à cocher des filtres suit le champ d'au-dessus au téléphone ; « Sans bon depuis : N'importe quand » ; plus de 999 heures groupées par milliers (« 1'964 h 19 ») ; zéro jour se dit « Aujourd'hui » (déjà depuis F12).
- Tableau vide (aucun chantier, aucune intervention sans bon) : une phrase simple remplace le tableau ; l'export donne un fichier avec les seuls titres de colonnes. La phrase distingue « rien encore » (rien du tout, quels que soient les filtres : « Aucun chantier pour l'instant. ») de « rien pour ces filtres » (des lignes existent, les filtres les cachent) ; elle n'affirme jamais ce qu'elle ne sait pas (« Sans bon reçu » ne dit plus que tout a son bon quand il n'y a rien) (cahier de recette, 22.12.2026).
- Beaucoup de lignes : le tableau se lit par pages ; l'export prend toutes les lignes filtrées, jusqu'à une limite annoncée.
- Chantier annulé : absent par défaut, visible avec le filtre « Annulés » ; facturé : « Facturé » et plus de reste à facturer.
- Chantier sans montant de devis : devis, reste à facturer et rentabilité affichent « — » plutôt qu'un zéro trompeur.
- Heures du chantier pas disponibles (registre des heures du lot F6) : « Heures pas disponibles », comme la fiche.
- Mois sans aucune donnée dans une statistique : une barre à zéro, écrite « 0 », pas un trou.
- Valeurs d'un fichier d'export commençant par « = », « + », « - » ou « @ » : neutralisées pour qu'un tableur ne les exécute pas comme une formule.
- Import : fichier vide, mauvais format, titres du client (« Tél. », « Ville »), titre au-dessus du tableau, colonnes manquantes ou en trop, fichier trop grand, texte mal encodé, dates et nombres à la manière suisse (« 1'250.50 », « 1 250,50 », « 05.12.2026 ») ; deux lignes identiques dans le même fichier ; ligne qui existe déjà dans Fildeau.
- Import interrompu (fermeture de la page, deux envois en même temps) : jamais d'import partiel ; un second import du même fichier trouve tout « déjà présent ».
- Interventions sans bon : une ligne qui reprend une intervention déjà saisie à la main (autre texte de travail) est annoncée comme ressemblante, pas refusée ; une intervention créée à la main pendant l'import d'un fichier de l'année en cours attend la fin de l'import, et l'aperçu le dit (D-479).
- Un technicien ou une personne sans droit qui devine une adresse : refus côté serveur, sans montrer de donnée.

## Requirements *(mandatory)*

### Functional Requirements

**Tableaux (Bureau et Direction)**

- **FR-001**: La rubrique « Tableaux » du bureau DOIT offrir cinq tableaux : Chantiers, Sans bon reçu, Heures par mois, À facturer, Entretiens à venir ; la Direction y voit en plus « Statistiques » et « Import », refusés au Bureau (D-340).
- **FR-002**: Un technicien NE DOIT avoir accès à aucun tableau, aucune statistique ni à l'import : rubrique absente de son menu, et chaque adresse refusée côté serveur, sans donnée.
- **FR-003**: Le tableau « Chantiers » DOIT montrer par chantier : nom, numéro, client, lieu, responsable, état, devis, acomptes, reste à facturer (« — » pour un chantier facturé ou annulé), puis avancement (étapes terminées sur le total), prochaine échéance ou retard, budget d'heures, heures du chantier, travaux supplémentaires à facturer : les montants avant les dates (recette R37-6, D-786) ; mêmes règles et mêmes chiffres que la fiche du chantier (lots F5 et F7). Il s'ouvre sur les chantiers actifs (en préparation, en cours), le plus récent d'abord ; la ligne du nombre dit aussi le nombre de tout (« 33 chantiers actifs sur 479 ») et « Voir tous » y mène en un toucher ; un clic sur un titre de colonne trie comme partout (recette R55-4, D-658).
- **FR-004**: La colonne « Rentabilité » DOIT n'exister que pour la Direction, à l'écran comme dans l'export ; le Bureau ne voit jamais la rentabilité ni le coût horaire (lot F7).
- **FR-005**: Le tableau « Sans bon reçu » DOIT lister les interventions non annulées sans aucun bon de travail joint : numéro, date d'intervention, depuis combien de jours, client, lieu, travail, état, intervenants, numéro de facture, lien vers la fiche ; une intervention sort du tableau dès qu'un bon y est joint. Il NE DOIT réclamer aucun bon pour un entretien périodique, ni pour une intervention commandée par un e-mail sans pièce jointe (D-778). Par défaut, il NE DOIT montrer ni les demandeurs de type « Particulier » ni les interventions closes (facturées, non facturables) ; les filtres « Clients » et « État » DOIVENT permettre de les revoir (lot L7, D-470, D-471).
- **FR-006**: Le tableau « Heures par mois » DOIT montrer, pour le mois choisi, par personne suivie : heures effectuées, heures en plus de la journée de base, semaines validées sur le nombre de semaines du mois, et un total ; mêmes chiffres que la carte du mois de la personne (lot F6).
- **FR-007**: Le tableau « À facturer » DOIT reprendre les éléments de la page « À facturer » (interventions et chantiers), avec type, numéro, objet ou nom du chantier, demandeur ou client, lieu, date de fin, heures facturables, travaux supplémentaires et lien, puis un lien vers la page « À facturer » (lot L7, D-437).
- **FR-008**: Le tableau « Entretiens à venir » DOIT lister les prochaines échéances des entretiens actifs (lot F14) : échéance, client, lieu, rythme, jour de création de la demande ; filtre par période (30, 60, 90 jours). Chaque échéance de la période DOIT y avoir sa ligne, qu'une demande ait déjà été créée ou non : avec sa demande, l'état et le jour de création de celle-ci ; sans demande, « Actif » ou « Demande en retard » et le jour où elle sera créée, jamais un jour passé (au plus tôt demain) ; un entretien de chaque mois a une ligne par échéance (recette R55-5, D-655). Une visite en retard, dont la demande attend encore son rendez-vous après l'échéance, DOIT y rester, « Échéance dépassée », quel que soit l'état de son entretien (R08-10, D-780).
- **FR-009**: Chaque tableau DOIT offrir des filtres adaptés, un tri par colonne (croissant et décroissant) et une recherche simple ; filtres et tri restent dans l'adresse de la page, qu'on peut garder ou partager au bureau. Complété le 22.12.2026 (relecture de l'iPad, D-572) : jusqu'à 1023 px, la règle commune des listes (une carte par ligne, filtres derrière « Filtrer ») ; les exports sous la liste ; « Heures par mois », un tableau de chiffres, reste un tableau à toute taille, sa première colonne fixe.
- **FR-010**: Chaque tableau DOIT se lire par pages et indiquer le nombre total de lignes filtrées. À l'ordinateur (dès 1024 px), un tableau se lit comme un tableur : son cadre prend la hauteur de la fenêtre et défile à l'intérieur, au clavier aussi ; les titres des colonnes restent en haut, la première colonne à gauche (le nom et le numéro pour « Chantiers ») ; un tableau plus large que son cadre le dit au-dessus (« Glissez le tableau : 8 colonnes de plus ») et par une ombre au bord droit, qui cache d'un seul coup une colonne coupée ; un titre trie et ramène à sa colonne (ancre `#col-…`) ; une colonne de texte prend la largeur qui fait tenir le plus long texte de la page en deux lignes, un numéro ne se coupe jamais (recette R37-6, R55-7, R55-1, R55-9, D-786). Au téléphone et sur la tablette, où les lignes sont des cartes, « Trier par » et « Ordre » dans les filtres proposent les mêmes tris que les titres et restent dans l'adresse (recette R55-8, D-787).
- **FR-011**: Chaque tableau DOIT s'exporter vers un tableur avec les lignes filtrées, dans l'ordre affiché, avec les mêmes colonnes et les mêmes droits qu'à l'écran ; montants, heures et dates en vraies valeurs de tableur ; fichier Excel (.xlsx) ou CSV, jusqu'à 10 000 lignes, au-delà un message demande de filtrer (D-341). Le fichier de « Heures par mois » DOIT porter le mois choisi, dans son nom (« heures-2026-12-equipe.xlsx ») et sur l'onglet de la feuille (« Heures décembre 2026 ») : il part à la paie, et deux mois exportés le même jour ne doivent pas se confondre (recette R44-11, D-654). Les heures y restent décimales, comme l'export du mois (D-269, la paie les multiplie), sous un titre qui le dit (« Heures effectuées (centièmes) ») ; le tableur garde la valeur exacte, affichée à deux décimales, pour que la somme d'une colonne retombe sur la ligne « Total », et une colonne « Heures effectuées (h:min) » la suit, au format durée, égale à l'écran (recette R55-2, D-659). Chaque colonne du tableur est aussi large que son titre entier et que sa plus longue valeur (60 caractères au plus) ; un nombre de jours ou de travaux s'écrit sans décimales (recette R55-3, D-659).
- **FR-012**: Chaque export DOIT être noté au journal (qui, quel tableau, quels filtres, combien de lignes), jamais le contenu des lignes.
- **FR-013**: Les tableaux NE DOIVENT permettre aucune modification : on modifie depuis la fiche, par le lien de la ligne.

**Statistiques (Direction)**

- **FR-014**: L'onglet « Statistiques » DOIT être réservé à la Direction : refusé au Bureau et au terrain, côté serveur.
- **FR-015**: Il DOIT montrer, sur les douze derniers mois par défaut : interventions par mois (demandées, terminées), délais par mois (médiane en jours de la création de la demande au premier « Démarrer », et de la création au premier passage à « Terminée », avec le nombre compté, D-342), heures par personne, rentabilité des chantiers terminés (règle du lot F7). Chaque intervention compte dans le mois où son travail a été demandé ou fait : un travail saisi après coup (rendez-vous passé, « Travail déjà fait ») ou fermé plus tard au bureau compte le jour de son rendez-vous, une intervention importée (FR-030) le jour de son travail ; ni l'un ni l'autre n'entre dans les délais, faute de jour de demande connu, et la carte des délais le dit (recette R56-2 et R56-3, D-656) ; le jour de la saisie se lit à la création au journal, un « Travail déjà fait » portant le jour du travail comme réception (D-639). Les tuiles disent toute la période choisie (sommes, et délais médians de toutes ses interventions), sous un titre qui la nomme (« Janvier à décembre 2025 ») ; chaque tableau des chiffres finit par sa ligne de toute la période (recette R55-6, D-657).
- **FR-016**: Chaque graphique DOIT se lire sans couleur (valeurs écrites, motifs ou libellés) et DOIT être suivi du tableau de ses chiffres, lisible au lecteur d'écran. Complété le 22.12.2026 (relecture du vrai Safari d'iPhone, R-15) : au téléphone, chaque graphique est redessiné une rangée par libellé, ses textes à 12 px au moins, et le tableau de ses chiffres se replie sous « Voir les chiffres » ; depuis la recette R55-10 (D-806), ce repli vaut à toutes les tailles, les graphiques prennent toute la largeur, deux par rangée dès 1280 px, et les noms s'écrivent entiers ; les délais se disent « Délai avant le début » et « Délai jusqu'à la fin » (relecture du 22.12.2026, D-571 : le dernier mois écrit une fois au-dessus des tuiles, une valeur avec son unité, « le jour même », « 1 jour », « 2,5 jours » ; aucun chiffre au-dessus d'une barre vide).
- **FR-017**: La période DOIT pouvoir changer (douze derniers mois, année civile) ; un mois sans donnée vaut zéro.

**Import (reprise des fichiers actuels)**

- **FR-018**: L'import DOIT accepter quatre sortes de fichiers : répertoire (clients et lieux), chantiers, articles du dépôt, interventions sans bon (lot L7, D-472) ; aucune autre.
- **FR-019**: Pour chaque sorte, un modèle de fichier DOIT être téléchargeable (colonnes, une ligne d'exemple fictive, consignes) ; la ligne d'exemple laissée telle quelle est refusée à la vérification, pour qu'aucune donnée fictive n'entre dans les données réelles. Un fichier du client DOIT se lire sans le modèle quand ses titres sont courants : les autres noms d'une colonne sont reconnus, la ligne des titres est cherchée dans les dix premières lignes remplies ; une colonne que l'import ne reprend pas est nommée à l'aperçu et ne bloque rien ; les colonnes obligatoires absentes sont toutes citées en une fois, avec le modèle (D-734).
- **FR-020**: Un fichier envoyé DOIT d'abord donner un aperçu : nombre de lignes à créer, lignes déjà présentes, et chaque erreur avec son numéro de ligne, la personne, la colonne sous le titre du fichier, la valeur lue (coupée à 40 signes) et sa raison en français simple (« Ligne 6 · M. Modèle · NPA « 12O5 » : quatre chiffres attendus (cinq en France) », D-734). Sans erreur, il DOIT montrer les cinq premières lignes telles qu'elles seront enregistrées et dire qu'un import ne s'annule pas ; après l'import, le message DOIT mener à la liste de ce qui a été créé (D-733).
- **FR-032**: Le résultat d'un fichier DOIT se montrer seul (D-736) : pendant l'attente, une phrase dit ce qui se passe et la durée à prévoir, et le bouton est éteint ; puis l'écran va au résultat, dont le titre prend le clavier (« À corriger : 3 erreurs », « Prêt à importer : 6 lignes », « Rien à importer : tout est déjà dans Fildeau »), avec trois nombres, un refus dans l'encadré rouge commun, et un seul bouton principal, « Importer 6 lignes », absent quand il n'y a rien à écrire. Choisir un autre fichier ou une autre sorte DOIT effacer l'ancien résultat.
- **FR-033**: La Direction DOIT trouver l'import là où il sert (D-739) : « Importer un fichier Excel » dans la liste encore vide de Répertoire, Chantiers, Dépôt et Sans bon reçu, la sorte déjà choisie, et une ligne au choix de « À faire pour démarrer » (spécification 010, FR-025). La page d'import DOIT dire l'ordre des fichiers : répertoire, chantiers, articles du dépôt, interventions sans bon. Personne d'autre NE DOIT voir ces chemins.
- **FR-021**: L'import NE DOIT être possible que sans aucune erreur, et DOIT être tout ou rien : soit toutes les lignes valides sont créées, soit aucune.
- **FR-022**: Une ligne qui existe déjà dans Fildeau NE DOIT ni créer de doublon ni modifier l'existant : elle est ignorée et comptée « déjà présente », sans être une erreur ; une ligne qui revient dans le même fichier est une erreur sur sa seconde occurrence (D-343). L'existence se reconnaît aux règles de la saisie à la main (D-344). Renvoyer le même fichier n'ajoute rien.
- **FR-023**: Un article importé DOIT entrer avec son stock de départ comme un mouvement du dépôt, pour que le stock reste égal à la somme des mouvements (lot F9).
- **FR-024**: Le fichier envoyé et son contenu NE DOIVENT jamais être enregistrés : lus le temps de la vérification, puis de nouveau le temps de l'import (D-346) ; jamais renvoyés ni montrés à une autre personne.
- **FR-025**: Chaque import DOIT être noté au journal (qui, quelle sorte, combien de lignes créées et déjà présentes), jamais le contenu du fichier.
- **FR-030**: Une intervention importée DOIT être créée close, pour un client déjà dans le répertoire et un immeuble repris ou créé, dans le logement de la ligne quand elle donne un étage ou un logement, sinon à l'adresse seule de cet immeuble (D-475, D-737, D-823) ; l'occupant écrit, facultatif, est son contact sur place, sans changer qui habite là au répertoire ; « Terminée » sans numéro de facture, « Facturée » avec un numéro conforme à la règle de la saisie (D-478) ; sa date d'intervention, jamais à venir, est son rendez-vous d'un jour, sans intervenant, la date de sa demande et l'année de son numéro ; une seule entrée de journal « Importée » (auteur, instant réel), aucune notification (D-476) ; le travail est sa description (D-478) ; elle n'a aucun bon de travail joint, donc elle entre dans « Sans bon reçu » (D-472). Une intervention déjà présente (même client, même immeuble, même date, même travail, sauf deux logements connus et différents) est comptée « déjà présente » (D-473, D-823). Sa fiche DOIT dire « Reprise d'Excel le … », le jour de l'import, au lieu d'une heure de réception (D-823). L'aperçu DOIT annoncer les lignes qui ressemblent à une intervention de Fildeau, le nombre qui entrera dans « À facturer » et l'attente des créations à la main de l'année en cours (D-479).
- **FR-031**: Après un import de chantiers, la page de l'import DOIT dire combien de chantiers non annulés n'ont encore aucune étape (un chantier importé n'en a pas : il n'est dans aucun planning tant que le bureau ne lui en ajoute pas), avec un lien vers les chantiers en préparation (cahier de recette V13, 22.12.2026).
- **FR-026**: Un fichier importé DOIT être un fichier Excel (.xlsx) ou CSV (UTF-8 ou Windows, séparateur « ; » ou « , »), d'au plus 5 Mo et 5 000 lignes ; ces limites sont annoncées sur la page (D-341). « Interventions sans bon », la sorte la plus lourde, en prend 2 000 au plus par fichier : au-delà, la vérification dit en combien de fichiers le partager, jamais une page d'erreur (D-646, mesure du 22.12.2026).

**Transversal**

- **FR-027**: Les écrans DOIVENT suivre le look « Noir Premium » des écrans déjà faits ; les statistiques suivent la maquette du tableau de bord du bureau.
- **FR-028**: Les tableaux et l'aperçu d'import DOIVENT être accessibles : en-têtes de colonnes, ordre de tri annoncé, messages d'erreur liés à leur ligne.
- **FR-029**: Au téléphone (375 px), aucune page ne DOIT défiler de côté ; un tableau large défile dans son cadre.

### Key Entities *(include if feature involves data)*

- **Tableau** : une vue prête à l'emploi (colonnes, filtres, tri, droits) sur des données existantes (chantiers, interventions, heures, entretiens) ; ne stocke rien.
- **Export** : fichier produit à la demande depuis un tableau filtré ; seule la ligne du journal reste.
- **Statistique** : chiffres calculés sur une période (mois), avec leur tableau de chiffres ; ne stocke rien.
- **Import** : un envoi de fichier, lu puis oublié (sorte, personne, date) ; rien n'est enregistré, sauf la ligne du journal avec les nombres (D-346).
- **Ligne d'import** : numéro de ligne, valeurs lues, résultat (à créer, déjà présente dans Fildeau, erreur et sa raison, dont « déjà plus haut dans ce fichier »).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Chaque colonne des deux fichiers Excel tenus aujourd'hui (chantiers, interventions sans bon) a son équivalent dans un tableau ; la correspondance est écrite et validée par le client au premier usage.
- **SC-002**: Une personne du bureau trouve les chantiers en retard ou avec un reste à facturer en moins de 30 secondes, depuis le menu.
- **SC-003**: Un export ouvert dans un tableur contient 100 % des lignes filtrées, dans l'ordre affiché, avec 100 % des montants et des dates en valeurs utilisables (pas du texte).
- **SC-004**: Un import qui contient au moins une erreur crée 0 ligne (essais) ; un import valide de 1 000 lignes passe de l'envoi au résumé en moins de 30 secondes.
- **SC-005**: Un technicien n'atteint aucune page ni aucun export de la rubrique ; le Bureau ne voit jamais la rentabilité ni le coût horaire, à l'écran comme dans les fichiers (essais de fuite).
- **SC-006**: 100 % des valeurs d'un graphique existent aussi en texte ; chaque graphique reste lisible en niveaux de gris.
- **SC-007**: Chaque tableau et l'onglet des statistiques s'affichent en moins de 2 secondes avec un volume fictif de 5 000 interventions et 500 chantiers.

## Assumptions

- Les colonnes exactes des fichiers Excel du client sont dans les documents métier privés, jamais dans le dépôt ; les tableaux s'appuient sur les données de Fildeau, et la correspondance se valide au premier usage (D-112, « à valider au premier usage »).
- « Sans bon reçu » : aucune pièce jointe de type « Bon de travail » encore présente sur l'intervention ; les interventions annulées n'y figurent pas, ni les entretiens et les commandes arrivées par un e-mail sans pièce jointe (D-778) ; les particuliers et les interventions closes seulement si un filtre le demande (D-471).
- Les heures viennent des règles du lot F6 (heures effectuées, heures en plus, semaines validées) et la rentabilité de celles du lot F7 (devis moins heures du chantier fois le coût horaire moyen, Direction seulement).
- Les exports reprennent le mécanisme d'export existant (lot L5).
- Les statistiques et tableaux sont calculés à la demande ; aucune donnée nouvelle n'est stockée, sauf l'import en cours et les lignes du journal.
- Aucune notification nouvelle.
- Aucun agent ne voit les fichiers réels du client : le client importe lui-même ; les essais utilisent des fichiers fictifs.
- Fuseau horaire Europe/Zurich ; les mois sont des mois civils.
- Hors périmètre : tableur libre (les fichiers Excel se rangent dans Documents), rapports sur mesure, envoi programmé de rapports, appel à bexio (lot F13), import d'autres fichiers que les quatre sortes listées, mise à jour de fiches existantes par un import, annulation d'un import entier d'un coup (une intervention importée se retire une à une, par les actions existantes).
- Contraintes : droits contrôlés côté serveur et couverts par des essais de refus ; données fictives seulement ; changements de la base compatibles avec la version en service ; décisions D-340 à D-349 et D-470 à D-479 ; menaces TM-085 à TM-089 et TM-098.
