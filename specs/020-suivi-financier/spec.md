# Feature Specification: Suivi financier des chantiers

**Feature Branch**: `f7-suivi-financier` (lot F7 du programme complet ; dossier `specs/020-suivi-financier/`)

**Created**: 2026-12-19

**Status**: Spécifiée et clarifiée le 19.12.2026 (décisions D-330 à D-334, proposées par l'agent, à valider au premier usage).

**Input**: Lot F7 du programme (`docs/plans/backlog.md`, section « F7 — Suivi financier des chantiers ») : savoir ce que rapporte un chantier et ce qu'il reste à facturer (D-103). Besoin B-50 (travaux supplémentaires, acomptes, rentabilité) ; messages du client [F116] (devis et prix au bureau seulement), [F120] (total des heures du chantier, fait au lot F6), [F122] (budget d'heures facultatif), [F124] (rentabilité simple avec le devis et le coût de la main-d'œuvre), [F126] (un coût horaire moyen pour tous les ouvriers), [F128] (suivi simple des acomptes, sans création de factures), [F148] (rubrique « Travaux supplémentaires » avec description et photos par l'ouvrier, puis suivi au bureau), [F150] (classement simple « À facturer » ou « Non facturable » par le bureau), [F152] (récapitulatif automatique à la fin du chantier) et [F200] (pas de facturation client dans Fildeau) ; dossier privé « Fildeau — documents métier ». Maquette secondaire s1-10 (chantier au téléphone) : quatrième tuile d'action « Travaux supplémentaires ». Suite des lots F5 (chantiers, spécification 011) et F6 (heures, spécification 015 : « Heures jusqu'à maintenant » d'un chantier).

## Clarifications

### Session 2026-12-19

Questions tranchées par l'agent avec l'option recommandée (session autonome, JP injoignable), consignées en décisions « Proposé (agent, 19.12.2026), à valider au premier usage ».

- Q: Qui peut corriger ou retirer un travail supplémentaire, et le bureau est-il prévenu quand le terrain en note un ? → A: Personne ne le modifie : on le retire et on le note de nouveau. Son auteur le retire tant qu'il est « À classer », le Bureau ou la Direction tant que le chantier n'est pas facturé. Aucune notification (comme les observations, [F146]) : la carte « Suivi financier » compte les travaux « À classer » et le récapitulatif de fin de chantier les signale (D-330).
- Q: Que se passe-t-il pour un chantier facturé ou pas encore terminé ? → A: Le récapitulatif existe seulement pour un chantier terminé ou facturé ; avant, son adresse ramène à la fiche avec un message. Une fois la référence de facture saisie, classements et acomptes sont figés. Le terrain peut toujours noter un travail supplémentaire, pour que rien ne lui montre l'état de la facturation : ce travail arrive « À classer », signalé « Noté après la facture » au bureau, qui efface la référence de facture pour le classer (le chantier revient dans « À facturer », lot F5), puis la saisit de nouveau. Une étape rouverte fait sortir le chantier de « Terminé » : il n'a plus de récapitulatif jusqu'à sa nouvelle fin (D-331).
- Q: Quelles règles pour un acompte et pour des acomptes au-delà du devis ? → A: Montant positif, deux décimales au plus, au plus CHF 9 999 999 999,99 (le plafond du montant du devis), saisie suisse comprise (« 12'500.50 », « 12 500,50 ») ; date obligatoire, aujourd'hui par défaut, jamais dans le futur ni avant le 01.01.2000 ; référence bexio facultative, 50 caractères au plus. Des acomptes au-delà du devis ne sont pas bloqués : le reste à facturer vaut alors CHF 0,00 et la carte écrit « Acomptes au-delà du devis de CHF … », en mots et en couleur (D-332).
- Q: En quelle unité se saisit le budget d'heures, où s'affiche-t-il et prévient-il d'un dépassement ? → A: En heures entières, de 1 à 99 999 ; il s'affiche seulement dans la carte « Suivi financier » du bureau, avec les heures du chantier, la part consommée et le dépassement en mots, avec une icône et une couleur ; aucune notification et aucune marque dans la liste des chantiers (D-333).
- Q: Le coût horaire est-il un seul montant ou daté, et où la Direction lit-elle la rentabilité ? → A: Un seul montant actuel, de CHF 0,01 à CHF 999,99 de l'heure, chaque changement au journal avec l'ancien et le nouveau montant ; la rentabilité se calcule à la lecture avec ce coût et les heures du chantier jusqu'à maintenant (lot F6, semaines pas encore validées comprises, ce qu'une mention rappelle), le coût de la main-d'œuvre arrondi au centime, la part du devis au dixième de pour cent ; elle s'affiche seulement dans le panneau du bureau du chantier, pour la Direction ; une perte s'écrit « Perte de CHF … », en mots et en couleur ; ni dans la liste, ni dans le récapitulatif, ni dans un export (D-334).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - L'intervenant note un travail supplémentaire (Priority: P1)

Sur un chantier, un intervenant de l'équipe fait un travail qui n'était pas prévu au devis. Depuis la fiche du chantier au téléphone, il touche la tuile « Travaux supplémentaires », décrit le travail (au clavier ou en dictée), l'attache au besoin à une étape et ajoute des photos. Le travail s'affiche dans l'onglet « Étapes », avec son auteur et sa date, pour toute l'équipe et pour le bureau. L'intervenant ne voit jamais ce que le bureau en décide.

**Why this priority**: c'est le geste du terrain sans lequel rien ne se facture en plus ; tout le reste du lot en dépend ([F148]).

**Independent Test**: un technicien de l'équipe d'un chantier fictif note « Remplacement d'une vanne d'arrêt » avec deux photos, attaché à l'étape 2 ; le travail apparaît dans l'onglet « Étapes » pour lui, pour un collègue de l'équipe et pour le bureau ; aucune page servie au technicien ne contient de classement ni « À facturer ».

**Acceptance Scenarios**:

1. **Given** un technicien de l'équipe d'un chantier en cours, **When** il ouvre la fiche du chantier, **Then** il voit la tuile « Travaux supplémentaires » à côté de « Ajouter des photos » et « Observation / Remarque », comme sur la maquette s1-10.
2. **Given** le formulaire d'un travail supplémentaire, **When** il envoie une description, une étape et deux photos, **Then** le travail s'enregistre, avec son auteur, sa date, son étape et ses photos, et s'affiche dans l'onglet « Étapes ».
3. **Given** un travail supplémentaire noté, **When** un collègue de l'équipe ouvre le chantier, **Then** il voit sa description, ses photos, son auteur et sa date, sans aucun classement.
4. **Given** un technicien qui n'est pas de l'équipe de ce chantier, **When** il tente d'en ouvrir les travaux supplémentaires ou d'en ajouter un, **Then** la réponse est la même que pour un chantier inconnu.
5. **Given** un chantier annulé, **When** quelqu'un tente d'y noter un travail supplémentaire, **Then** rien ne s'enregistre et la tuile ne s'affiche pas.

---

### User Story 2 - Le bureau classe les travaux supplémentaires (Priority: P1)

Au bureau, chaque travail supplémentaire arrive « À classer ». Le Bureau ou la Direction le classe « À facturer » ou « Non facturable » ; le classement se change tant que le chantier n'est pas facturé, et ensuite pour les travaux que la facture ne comprend pas (D-673). Le bureau peut aussi noter lui-même un travail supplémentaire.

**Why this priority**: sans classement, le récapitulatif de fin de chantier ne dit pas quoi facturer ([F150]).

**Independent Test**: le bureau classe le travail de l'histoire 1 « À facturer », puis « Non facturable », puis de nouveau « À facturer » ; chaque changement se lit dans l'historique du chantier ; le technicien ne voit toujours aucun classement.

**Acceptance Scenarios**:

1. **Given** un travail supplémentaire « À classer », **When** le Bureau le classe « À facturer », **Then** son état devient « À facturer », au journal, avec l'auteur et le moment du classement.
2. **Given** un travail classé, **When** le Bureau le reclasse « Non facturable », **Then** son état change et l'historique garde les deux gestes.
3. **Given** un chantier facturé (référence de facture saisie), **When** le bureau tente de reclasser un travail classé avant la facture, **Then** le geste est refusé avec un message qui explique comment rouvrir la facturation ; ce travail, « À facturer » jusque-là, se lit « Compris dans la facture … » (D-673).
4. **Given** un technicien, **When** il envoie lui-même la demande de classement, **Then** elle est refusée et rien ne change.
5. **Given** un chantier facturé, **When** un technicien de l'équipe y note un travail supplémentaire, **Then** le travail s'enregistre « À classer », le bureau le voit signalé « Noté après la facture » et le classe en un geste, sans effacer la référence, et rien de ce que voit le technicien ne change (D-331, D-673).

---

### User Story 3 - Récapitulatif automatique en fin de chantier et « À facturer » (Priority: P1)

Quand toutes les étapes d'un chantier sont terminées, son récapitulatif existe sans que personne ne le prépare : travaux supplémentaires à facturer, non facturables et encore à classer, acomptes, reste à facturer. Dans « À facturer », le chantier terminé montre combien de travaux supplémentaires sont à facturer et mène à son récapitulatif, que le bureau lit et imprime pour facturer dans bexio.

**Why this priority**: c'est le critère d'acceptation du lot et le moment où l'argent se récupère ([F152]).

**Independent Test**: on termine la dernière étape du chantier fictif ; « À facturer » le montre avec « 1 travail supplémentaire à facturer » ; son récapitulatif liste ce travail, avec ses photos, et pas les travaux non facturables parmi ceux à facturer.

**Acceptance Scenarios**:

1. **Given** un chantier dont toutes les étapes sont terminées et un travail supplémentaire classé « À facturer », **When** le bureau ouvre « À facturer », **Then** le chantier y figure avec le nombre de ses travaux supplémentaires à facturer et un lien vers son récapitulatif.
2. **Given** ce récapitulatif, **When** le bureau l'ouvre, **Then** il lit le numéro et le montant du devis, les étapes et le jour où chacune a été terminée, les heures (total, budget, par personne), les travaux à facturer (description, date, auteur, étape, photos), les non facturables à part, les travaux encore à classer signalés, les acomptes et le reste à facturer : tout pour facturer sans rouvrir la fiche (D-676).
3. **Given** un travail encore « À classer » à la fin du chantier, **When** le bureau ouvre « À facturer », **Then** le chantier signale le nombre de travaux à classer.
4. **Given** le récapitulatif ouvert, **When** le bureau l'imprime, **Then** la page imprimée est lisible (texte foncé sur fond clair, sans menu ni icône), les travaux commencent sur la première feuille, et chaque feuille porte le numéro du chantier et le sien (« Page 1 sur 2 »).
5. **Given** un chantier qui n'est pas terminé, **When** le bureau demande son récapitulatif, **Then** il est ramené à la fiche du chantier avec un message qui dit que le récapitulatif se fait à la fin du chantier.
6. **Given** le récapitulatif d'un chantier terminé, **When** le bureau enregistre une référence vide, **Then** il reste sur le récapitulatif et l'erreur est sous le champ ; **When** il enregistre une référence déjà prise par un autre chantier, **Then** elle est enregistrée et le message nomme cet autre chantier (D-677).

---

### User Story 4 - Acomptes et reste à facturer (Priority: P2)

Le Bureau ou la Direction note les acomptes facturés d'un chantier : montant, date et référence bexio (simple texte). La carte « Suivi financier » du panneau du bureau montre le montant du devis, le total des acomptes et le reste à facturer.

**Why this priority**: le client suit ses acomptes sans factures dans Fildeau ([F128], [F200]) ; utile seul, sans les travaux supplémentaires.

**Independent Test**: sur un devis de CHF 12 000,00, deux acomptes de CHF 3 000,00 et CHF 2 500,00 donnent un total de CHF 5 500,00 et un reste à facturer de CHF 6 500,00 ; un acompte retiré disparaît des totaux et reste au journal.

**Acceptance Scenarios**:

1. **Given** un chantier avec un montant de devis, **When** le Bureau ajoute un acompte, **Then** il s'affiche dans la carte, avec son montant, sa date et sa référence, et les totaux se recalculent.
2. **Given** un acompte, **When** le Bureau le retire, **Then** il sort des totaux et le retrait se lit dans l'historique du chantier.
3. **Given** un chantier sans montant de devis, **When** le bureau ouvre la carte, **Then** le total des acomptes s'affiche et le reste à facturer dit qu'il manque le montant du devis.
4. **Given** un technicien, **When** il ouvre le chantier ou envoie une demande d'acompte, **Then** il ne voit aucun montant et la demande est refusée.

---

### User Story 5 - Budget d'heures facultatif (Priority: P2)

Le bureau peut fixer un budget d'heures dans la fiche du chantier. La carte « Suivi financier » le compare aux heures du chantier jusqu'à maintenant (lot F6) et indique un dépassement.

**Why this priority**: demandé comme facultatif ([F122]) ; il ne bloque rien.

**Independent Test**: un budget de 80 h et 96 h 30 au chantier affichent « 96 h 30 sur 80 h » et « Dépassé de 16 h 30 » ; sans budget, la ligne n'apparaît pas.

**Acceptance Scenarios**:

1. **Given** un chantier sans budget, **When** le bureau ouvre la carte, **Then** aucune ligne de budget ne s'affiche.
2. **Given** un budget de 120 h et 96 h 30 au chantier, **When** le bureau ouvre la carte, **Then** il lit « 96 h 30 sur 120 h » et la part consommée.
3. **Given** un budget dépassé, **When** le bureau ouvre la carte, **Then** le dépassement s'affiche en mots et en couleur.
4. **Given** un technicien, **When** il ouvre le chantier, **Then** il ne voit aucun budget.

---

### User Story 6 - Rentabilité pour la Direction (Priority: P2)

La Direction règle dans Paramètres un coût horaire moyen, le même pour tous les intervenants. Sur chaque chantier, elle voit la rentabilité : montant du devis moins les heures du chantier multipliées par ce coût horaire, en francs et en part du devis. Le matériel n'est pas compté.

**Why this priority**: « ce que rapporte un chantier » ([F124], [F126]) ; réservé à la Direction.

**Independent Test**: devis de CHF 12 000,00, 96 h 30 au chantier, coût horaire de CHF 65,00 : main-d'œuvre CHF 6 272,50, rentabilité CHF 5 727,50, soit 47,7 % du devis ; le Bureau et le technicien n'en voient rien.

**Acceptance Scenarios**:

1. **Given** un coût horaire réglé et un montant de devis, **When** la Direction ouvre le chantier, **Then** elle lit le devis, les heures, le coût de la main-d'œuvre et la rentabilité en francs ; tant que le chantier n'est pas terminé, « Rentabilité à ce jour », la réserve « Chantier à n %. Sans le matériel ni les heures à venir. » avant le montant et aucun pour cent ; une fois terminé, la part du devis en pour cent (lot L5, D-411).
2. **Given** un coût horaire ou un montant de devis manquant, **When** la Direction ouvre le chantier, **Then** la rentabilité dit ce qui manque, sans chiffre.
3. **Given** le Bureau, **When** il ouvre le chantier, Paramètres ou toute adresse de la rentabilité ou du coût horaire, **Then** il ne voit ni la rentabilité ni le coût horaire (refus côté serveur).
4. **Given** la Direction, **When** elle change le coût horaire, **Then** la rentabilité de chaque chantier se recalcule avec le nouveau coût et le changement se lit au journal.

---

### Edge Cases

- Chantier annulé : ni travail supplémentaire, ni classement, ni retrait, ni acompte ; ce qui existe reste lisible ; tout reprend à sa réactivation (règle du lot F5).
- Chantier facturé (référence de facture saisie) : les acomptes et les classements faits avant la facture ne changent plus ; effacer la référence (lot F5) rouvre la facturation et remet le chantier dans « À facturer » avec son récapitulatif à jour ; la même référence remise garde la date de la facture (D-673).
- Travail supplémentaire noté par le terrain après la facture : le terrain le note comme avant, sans rien voir de la facturation ; il arrive « À classer », signalé « Noté après la facture » sur la fiche et le récapitulatif ; le bureau le classe « À facturer » (une facture de plus), « Non facturable » ou « Compris dans la facture » sans effacer la référence (D-331, revu par D-673).
- Travail pas encore décidé quand la facture est notée : elle ne le comprend pas ; il reste « À décider » et le chantier reste signalé dans « À facturer » (D-673).
- Référence de facture corrigée (faute de frappe) : c'est la même facture, ni sa date ni ce qu'elle comprend ne changent (D-673).
- Étape rouverte sur un chantier terminé et pas encore facturé : le chantier repasse « En cours », sort de « À facturer », et l'adresse de son récapitulatif ramène à la fiche jusqu'à sa nouvelle fin (D-331).
- Étape à laquelle un travail supplémentaire non retiré est attaché : elle ne se retire pas, comme une étape qui a des photos ou des observations (lot F5).
- Auteur qui quitte l'équipe ou dont le compte est désactivé : ses travaux restent, à son nom ; il ne voit plus le chantier et ne les retire plus, le bureau le peut (D-330).
- Compte du bureau qui intervient aussi au terrain : il voit la vue du bureau, états compris, et retire comme le bureau (D-330).
- Retrait d'un travail supplémentaire : par son auteur tant que le bureau ne l'a pas classé, par le bureau tant que le chantier n'est pas annulé et que la facture ne l'a pas figé (D-673) ; le travail retiré sort des listes et du récapitulatif, et reste au journal. Une faute dans la description se corrige en retirant le travail et en le notant de nouveau (D-330).
- Auteur qui tente de retirer son travail après son classement : refusé sans rien changer, avec « Ce travail ne peut plus être retiré : demandez au bureau. », sans état ni facturation (D-330). Retrait envoyé deux fois : rien ne change, avec un message.
- Classement d'un travail que son auteur vient de retirer, ou retrait par l'auteur d'un travail que le bureau vient de classer : le premier geste passe, le second est refusé avec un message, rien ne change.
- Formulaire d'un travail supplémentaire envoyé deux fois (réponse perdue, double appui) : un seul travail ; « Déjà enregistré », et quoi faire si la saisie avait changé (D-562, D-566).
- Formulaire d'acompte envoyé deux fois : deux acomptes, chacun retirable, comme deux saisies.
- Deux personnes du bureau qui classent le même travail en même temps : le dernier geste compte, les deux se lisent dans l'historique.
- Acomptes au-delà du montant du devis : jamais bloqués ; le reste à facturer vaut CHF 0,00 et la carte écrit « Acomptes au-delà du devis de CHF … », en mots et en couleur (D-332).
- Montant du devis effacé ou changé après des acomptes : reste à facturer et rentabilité se recalculent.
- Montant du devis à CHF 0,00 : la rentabilité s'affiche en francs, sans part du devis.
- Aucune heure au chantier : rentabilité égale au montant du devis ; budget à 0 h consommée.
- Heures d'une semaine pas encore validée : les heures du chantier sont celles du moment (lot F6) ; la rentabilité peut encore changer jusqu'à la validation, ce qu'une mention rappelle (D-334).
- Étape terminée avant sa date : le budget et la rentabilité ne comptent plus aucun jour après celui où elle a été terminée ; rouverte, elle reprend ses dates (D-672).
- Rentabilité négative : « Perte de CHF … », en mots et en couleur, jamais un signe moins seul (D-334).
- Montants saisis à la manière suisse (« 12'500.50 », « 12 500,50 ») : compris ; plus de deux décimales, montant nul, négatif ou au-delà du plafond : refusés avec un message (D-332).
- Date d'acompte dans le futur ou avant le 01.01.2000 : refusée avec un message (D-332).
- Description très longue, dictée avec des retours à la ligne : gardée telle quelle jusqu'à 2 000 caractères (la limite des observations), affichée sans casser la page à 320 px.
- Photo trop lourde ou d'un format refusé : mêmes règles et mêmes messages que les photos du chantier (lot F5).
- Coût horaire jamais réglé : la rentabilité le signale ; le reste du lot fonctionne.
- Heures du chantier pas disponibles (relevé du lot F6 absent) : la carte écrit « Heures pas disponibles », sans comparaison au budget ni rentabilité (D-337).

## Requirements *(mandatory)*

### Functional Requirements

**Travaux supplémentaires (US1, US2)**

- **FR-001**: Toute personne qui voit un chantier non annulé (son équipe au terrain, le bureau) DOIT pouvoir y noter un travail supplémentaire : une description obligatoire, une étape facultative parmi ses étapes non retirées, et des photos facultatives.
- **FR-002**: La fiche du chantier DOIT montrer, au téléphone comme au bureau, la tuile d'action « Travaux supplémentaires » dans la rangée d'actions de la maquette s1-10, à côté de « Ajouter des photos », « Ajouter un document » (bureau) et « Observation / Remarque » ; elle ne s'affiche pas sur un chantier annulé.
- **FR-003**: L'onglet « Étapes » DOIT lister les travaux supplémentaires non retirés du chantier, du plus récent au plus ancien, avec description, auteur, date, étape et photos ; pour le terrain, sans aucun classement.
- **FR-004**: Un travail supplémentaire DOIT être « À classer » à sa création ; le Bureau et la Direction DOIVENT pouvoir le classer « À facturer » ou « Non facturable », et changer ce classement tant que le chantier n'est pas facturé ; ensuite, seulement pour un travail que la facture ne comprend pas (FR-025).
- **FR-005**: Chaque création, classement, changement de classement et retrait d'un travail supplémentaire DOIT passer au journal et se lire dans l'historique du chantier, au bureau comme le reste de cet historique (lot F5), avec l'auteur, le moment et le nouvel état. Aucune notification n'est envoyée, comme pour les observations ([F146]) : la carte « Suivi financier » compte les travaux « À classer » (FR-014) et le récapitulatif les signale (D-330).
- **FR-006**: Un travail supplémentaire NE DOIT pas se modifier une fois noté : pour le corriger, on le retire puis on le note de nouveau. Il DOIT pouvoir être retiré par son auteur tant qu'il est « À classer » et que le chantier n'est pas annulé, et par le Bureau ou la Direction tant que le chantier n'est pas annulé et que le travail n'est pas figé avec la facture (FR-025) ; rien n'est effacé (B-77, D-330). Le terrain n'apprend jamais l'état d'un travail : son auteur voit seulement disparaître le bouton « Retirer » une fois le travail classé, et un retrait refusé dit « Ce travail ne peut plus être retiré : demandez au bureau. », sans état ni facturation (D-330).
- **FR-007**: Les photos d'un travail supplémentaire DOIVENT suivre les règles des photos du chantier (formats, poids, préparation au téléphone, retrait) et se voir avec lui ; elles comptent comme photos de leur étape pour le rappel d'une étape terminée sans photo (lot F5).

**Récapitulatif et « À facturer » (US3)**

- **FR-008**: Dès que toutes les étapes non retirées d'un chantier, au moins une, sont terminées (états « Terminé » et « Facturé » du lot F5), son récapitulatif DOIT exister sans geste de personne et rester à jour : travaux compris dans la facture (chantier facturé, FR-025), à facturer, non facturables, encore à classer (signalés, avec « Noté après la facture » s'il y a lieu), acomptes, total des acomptes et reste à facturer sur le devis (en tête, le devis, les étapes et les heures : FR-026). Avant, et pour un chantier annulé ou sans étape, son adresse DOIT ramener à la fiche du chantier avec un message (D-331).
- **FR-009**: Le récapitulatif DOIT être réservé au Bureau et à la Direction, lisible au téléphone comme au bureau, et imprimable proprement (texte foncé sur fond clair, sans menu ni boutons ; en tête, le numéro, le nom et le client du chantier ; les photos en vignettes).
- **FR-010**: Dans « À facturer », chaque chantier terminé DOIT montrer, s'il y en a, le nombre de ses travaux supplémentaires à facturer et celui des travaux encore à classer, et mener à son récapitulatif. Les chantiers facturés qui ont un travail que la facture ne comprend pas, « À décider » ou « À facturer », DOIVENT y paraître à part (« Travaux pas compris dans la facture »), chacun menant à sa fiche : sans notification, c'est là que le bureau les trouve ; le compteur « À facturer » du tableau de bord ne les compte pas (D-331, D-673).
- **FR-011**: Une fois la référence de facture saisie, les acomptes du chantier, et le classement et le retrait par le bureau des travaux classés avant elle, NE DOIVENT plus changer ; effacer la référence (lot F5) DOIT tout rouvrir. Le terrain DOIT pouvoir noter un travail supplémentaire sur un chantier facturé comme sur un autre, sans rien voir de la facturation : il arrive « À classer » et le bureau le voit signalé « Noté après la facture », mention qui reste écrite au bureau une fois le travail classé, tant que la facture ne le comprend pas (D-331, D-673).

**Acomptes (US4)**

- **FR-012**: Le Bureau et la Direction DOIVENT pouvoir ajouter à un chantier non annulé et non facturé un acompte : montant en CHF (de CHF 0,01 à CHF 9 999 999 999,99, deux décimales au plus, saisie suisse comprise), date (obligatoire, aujourd'hui par défaut, ni dans le futur ni avant le 01.01.2000) et référence bexio facultative (simple texte, 50 caractères au plus) ; aucun échange avec bexio (lot F13, D-332).
- **FR-013**: Le Bureau et la Direction DOIVENT pouvoir retirer un acompte d'un chantier ni annulé ni facturé ; il sort des totaux et reste au journal (B-77).
- **FR-014**: La carte « Suivi financier » du panneau du bureau DOIT montrer le montant du devis, la liste des acomptes, leur total, le reste à facturer sur le devis (devis moins acomptes, ou ce qui manque pour le calculer ; CHF 0,00 et « Acomptes au-delà du devis de CHF … » quand les acomptes le dépassent, D-332) et le nombre de travaux supplémentaires « À classer », « À facturer » et « Non facturable » ; à côté du reste, la carte écrit le nombre de travaux à facturer en plus du devis, sans prix (le bureau les chiffre dans bexio).

**Budget d'heures (US5)**

- **FR-015**: La fiche du chantier DOIT accepter un budget d'heures facultatif, en heures entières de 1 à 99 999, saisi, changé et effacé par le Bureau et la Direction, chaque changement dans l'historique du chantier (D-333) ; une fois le chantier facturé, le budget, comme le numéro et le montant du devis, NE DOIT plus changer tant que la référence de facture n'est pas effacée (D-674).
- **FR-016**: Avec un budget, la carte « Heures » de la fiche (lot L5, D-410 ; d'abord la carte « Suivi financier ») DOIT montrer en une ligne les heures du chantier jusqu'à maintenant (le total du lot F6), le budget et la part consommée (en pour cent entier), « 96 h 30 sur 80 h (121 %) », et, au-delà, le dépassement en mots, avec une icône et une couleur ; aucune notification ni aucune marque dans la liste des chantiers (D-333).

**Rentabilité et coût horaire (US6)**

- **FR-017**: Paramètres DOIT offrir à la Direction un onglet où régler le coût horaire moyen, un seul montant actuel de CHF 0,01 à CHF 999,99 de l'heure (saisie suisse comprise), le même pour tous les intervenants ; chaque changement passe au journal avec l'ancien et le nouveau montant (D-334).
- **FR-018**: La rentabilité d'un chantier DOIT valoir le montant du devis moins les heures du chantier jusqu'à maintenant multipliées par le coût horaire moyen du moment, calculée à la lecture, le coût de la main-d'œuvre arrondi au centime (arrondis au plus proche, la moitié vers le haut, D-338) ; elle DOIT s'afficher en francs, avec le détail (heures, coût de la main-d'œuvre ; le devis est en tête de la carte) ; tant que le chantier n'est pas terminé, sous le nom « Rentabilité à ce jour », avec la réserve « Chantier à n %. Sans le matériel ni les heures à venir. » écrite avant le montant et sans part du devis ; une fois terminé, avec la réserve « Chantier terminé. Sans le matériel. » et la part du devis (au dixième de pour cent) (lot L5, décision 20 du plan du bureau, D-411) ; avec une mention rappelant que les semaines pas encore validées y sont comprises ; une perte DOIT s'écrire « Perte de CHF … », en mots et en couleur ; elle DOIT dire ce qui manque quand le devis, le coût horaire ou les heures du chantier manquent (« Heures pas disponibles », D-337). Le matériel et les travaux supplémentaires n'y entrent pas (aucun prix dans Fildeau, D-334).
- **FR-019**: La rentabilité et le coût horaire DOIVENT être réservés à la Direction, dans le seul panneau du bureau de la fiche du chantier et l'onglet de Paramètres : ni le Bureau ni le terrain ne les reçoivent, dans aucune page, aucun fragment, aucune adresse ni aucun export, et ni la liste des chantiers ni le récapitulatif ne les montrent (D-334).

**Droits et cohérence (toutes les histoires)**

- **FR-020**: Un technicien NE DOIT jamais recevoir de montant, de prix, d'acompte, de budget, de classement, de rentabilité, de coût horaire, ni le statut « À facturer » ; chaque adresse du bureau de ce lot lui répond par un refus, et chaque page du terrain est contrôlée pour ces mots par des tests négatifs.
- **FR-021**: Un compte qui ne voit pas un chantier (lot F5) NE DOIT rien obtenir de ses travaux supplémentaires, photos, acomptes ou récapitulatif : même réponse que pour un chantier inconnu.
- **FR-022**: Les pages du lot DOIVENT suivre le look « Noir Premium » : quasi identiques à la maquette s1-10 pour la rangée d'actions, au style des écrans déjà faits ailleurs ; aucun défilement horizontal à 320 px ; cibles de 44 px au téléphone ; jamais la couleur seule pour un état.
- **FR-023**: Les données du lot DOIVENT se garder comme le dossier du chantier (lot F5, D-199), sans tâche d'effacement ; seuls les fichiers des photos retirées s'effacent, comme ceux du chantier.
- **FR-024**: Un chantier facturé DOIT écrire « Facturé », la référence et la date de la facture à la place du reste à facturer (carte et récapitulatif) ; un travail supplémentaire non classé se dit « À décider » (« à facturer ou non ? ») partout ; le récapitulatif n'affiche pas de carte « Non facturables » vide *(lot « premiers pas » et relecture iOS, 22.12.2026)* (D-536, D-539).
- **FR-025** (R38-4, R38-5): Sur un chantier facturé, un travail classé « À facturer » avant la facture DOIT se lire « Compris dans la facture » et sa référence, sans couleur d'alerte ; tout travail que la facture ne comprend pas (noté après elle, ou pas décidé quand elle a été notée) DOIT rester à traiter et se classer en un geste, sans toucher à la référence : « À facturer », « Non facturable » ou « Compris dans la facture ». Corriger la référence NE DOIT changer ni la date de la facture ni ce qu'elle comprend ; la même référence, effacée puis remise, DOIT garder la date et l'auteur de la facture *(D-673, 22.12.2026)*.
- **FR-026** (R38-1, R38-9): Le récapitulatif DOIT suffire pour facturer : avant les travaux supplémentaires, le numéro et le montant du devis, les étapes (nom, dates prévues, jour où elle a été terminée) et les heures (total, budget d'heures, par personne, jours pas comptés). Imprimé, chaque feuille DOIT porter le numéro et le nom du chantier, le jour et son propre numéro ; aucune feuille presque vide, aucun travail coupé en deux ; ni icône ni place vide à sa gauche, règle commune à toutes les pages imprimées *(D-676, 22.12.2026)*.
- **FR-027** (R38-3, R38-6): Une référence de facture vide sur un chantier pas encore facturé DOIT être refusée, l'erreur sous son champ, sans quitter le récapitulatif. Une référence déjà prise par un autre chantier DOIT être enregistrée et le message DOIT nommer cet autre chantier *(D-677, 22.12.2026)*.
- **FR-028** (R35-1): La liste des chantiers et la tête d'« À facturer » DOIVENT dire au bureau et à la Direction combien de travaux supplémentaires attendent leur décision, chantier par chantier, sans ouvrir la fiche ; jamais au terrain ni à un sous-traitant *(D-805, 23.12.2026)*.
- **FR-029** (R35-2, précise FR-006): Quand son auteur ne peut plus retirer un travail supplémentaire, sa ligne DOIT lui dire « Demandez au bureau pour le retirer. », sans dire l'état ni la décision du bureau.
- **FR-030** (R37-3, précise FR-017): Le coût horaire est un seul montant, sans date (D-334) : l'onglet DOIT dire « Ce coût vaut pour tous les chantiers, aussi ceux déjà facturés. », et un autre montant DOIT poser d'abord la question, avec l'ancien et le nouveau montant et la même phrase ; rien n'est enregistré avant la réponse. Le premier montant et un montant inchangé ne posent pas de question.
- **FR-031** (D-871, demande du client du 30.12.2026) : « Ajouter un acompte », la carte « Suivi financier » (près d'« Ajouter un acompte ») et la carte « Facture » d'un chantier terminé pas encore facturé DOIVENT mener à la page « Nouvelle facture » de bexio, comme « À facturer » (spec 022, FR-009a) : un autre onglet, rien d'envoyé ni prérempli. Sur l'écran d'acompte, le lien est hors du formulaire : la saisie reste. Bureau et Direction seulement.

### Key Entities *(include if feature involves data)*

- **Travail supplémentaire** : un chantier, une étape facultative, une description (jamais modifiée), un auteur et un moment ; un état (« À classer », « À facturer », « Non facturable ») avec l'auteur et le moment du dernier classement ; « Noté après la facture » quand il a été noté sur un chantier facturé ; « Compris dans la facture » quand il était « À facturer » avant elle, ou que le bureau l'a dit ensuite (D-673) ; un retrait éventuel (qui, quand).
- **Photo d'un travail supplémentaire** : une photo du chantier rattachée à un travail supplémentaire, avec les règles des photos du chantier.
- **Acompte** : un chantier, un montant en CHF, une date, une référence bexio facultative, l'auteur et le moment de la saisie ; un retrait éventuel (qui, quand).
- **Budget d'heures** : un nombre d'heures entières facultatif (1 à 99 999) sur la fiche du chantier.
- **Coût horaire moyen** : un montant en CHF par heure (CHF 0,01 à CHF 999,99), un seul pour toute l'entreprise, réglé par la Direction ; ses changements au journal, avec l'ancien et le nouveau montant.
- **Récapitulatif de fin de chantier** : vue calculée d'un chantier terminé ou facturé (travaux supplémentaires par état, acomptes, reste à facturer sur le devis) ; rien n'est stocké en double.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Le cas fictif de l'histoire 6 (devis CHF 12 000,00, 96 h 30 au chantier, coût horaire CHF 65,00) donne exactement une main-d'œuvre de CHF 6 272,50, une rentabilité de CHF 5 727,50 et 47,7 % du devis ; le cas de l'histoire 4 donne exactement CHF 5 500,00 d'acomptes et CHF 6 500,00 de reste à facturer (tests).
- **SC-002**: Un travail supplémentaire classé « À facturer » apparaît dans le récapitulatif de son chantier terminé et dans « À facturer » ; un travail « Non facturable » ou retiré n'est jamais parmi ceux à facturer (tests et parcours de bout en bout).
- **SC-003**: 100 % des tests négatifs passent : un technicien n'obtient jamais montant, prix, acompte, budget, classement, rentabilité, coût horaire ni « À facturer » (chaque page servie au terrain relue pour ces mots ; chaque adresse du bureau refusée) ; le Bureau n'obtient jamais la rentabilité ni le coût horaire.
- **SC-004**: Au téléphone, un intervenant note un travail supplémentaire avec une description et deux photos en moins d'une minute, sans quitter la fiche du chantier plus d'un écran.
- **SC-005**: Chaque création, classement, retrait, acompte, budget et changement du coût horaire se lit dans l'historique du chantier ou au journal (tests).
- **SC-006**: Aucune page du lot ne défile horizontalement à 320 px, avec le pire cas des mots longs, et toutes passent le contrôle d'accessibilité automatique au téléphone (390 × 844) et au bureau (1280 × 800).
- **SC-007**: La planche côte à côte du chantier au téléphone montre une rangée d'actions quasi identique à la maquette s1-10 ; les autres écrans suivent le style des écrans déjà faits ; chaque écart est justifié par écrit.
- **SC-008**: La fiche d'un chantier avec 50 travaux supplémentaires et 20 acomptes, son récapitulatif et « À facturer » avec 20 chantiers terminés s'affichent chacun en moins de 2 secondes sur l'instance locale.

## Assumptions

- Montants en francs suisses, deux décimales ; aucune TVA ni aucun prix calculé par Fildeau : le montant du devis vient de la fiche du chantier (lot F5), saisi au bureau d'après bexio.
- Les travaux supplémentaires n'ont pas de prix dans Fildeau : le bureau les chiffre dans bexio d'après le récapitulatif ([F200]).
- Les heures du chantier sont le total « Heures jusqu'à maintenant » du lot F6 (part de chaque journée de l'équipe et heures supplémentaires notées pour ce chantier) ; le lot F7 n'en recalcule pas.
- Le coût horaire moyen est un seul montant actuel, sans date d'effet ; la rentabilité d'un chantier, même facturé, se lit avec le coût du moment (l'ancien reste au journal, D-334).
- La dictée est celle du clavier du téléphone ; aucun service de reconnaissance vocale n'est ajouté.
- Les travaux supplémentaires ne sont pas des objets de la recherche globale (le chantier l'est déjà, lot F8) ; aucun export existant ne lit les données des chantiers (relu le 19.12.2026) ; le lot n'ajoute aucun bloc au tableau de bord : la maquette s1-13, relue le 19.12.2026, n'en montre pas ; le compteur « À facturer » garde son sens (lots V1 et F5).
- Les rôles restent ceux de l'application : Direction, Bureau, comptes qui interviennent sur le terrain ; les sous-traitants viendront avec le lot F11.
- Pas de mode hors ligne ; le bureau qui consulte au téléphone utilise les mêmes pages.
- Hors périmètre : appel à bexio et factures (lot F13), prix des travaux supplémentaires, prix d'achat du matériel, coût des sous-traitants (lot F11), statistiques sur plusieurs chantiers (lot F15).
