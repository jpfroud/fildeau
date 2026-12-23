# Feature Specification: Bon de travail signé

**Feature Branch**: `programme-complet` (branche du programme complet ; la fonctionnalité sera construite sur la branche de son lot, F1 ; dossier `specs/003-bon-de-travail-signe/`)

**Created**: 2026-12-18

**Status**: Brouillon, prêt pour le plan. Rédigée en autonomie sur consigne de JP du 18.12.2026 (construire toute l'application sans attendre de réponses, avec le choix recommandé à chaque question). Les choix appliqués sont listés dans « Clarifications », « Assumptions » et « Questions pour le client » ; ils reprennent les décisions D-092 à D-094, à valider au premier usage.

**Input**: User description : « Lot F1 du programme complet (`docs/plans/backlog.md`) : le passage chez le client se termine sur le téléphone par un rapport complet et signé, comme la maquette du rapport d'intervention : durée, travaux effectués (avec dictée), photos, matériel, signature du client avec « client absent » ou « refus de signer », bouton « Terminer et envoyer le rapport » ; un seul rapport PDF qui montre les signatures ; un objet court pour chaque intervention ; des phrases types plutôt qu'un rapport rédigé par IA. »

Contexte : depuis la V1 (L3), l'intervenant démarre et termine sur son téléphone, saisit ses heures, le matériel, les photos et le compte rendu commun, puis choisit, sur la page « Fin de l'intervention », « Intervention terminée » ou « À poursuivre » (avec motif) ; ensuite il ne modifie plus rien (D-035). Le bureau corrige, change les statuts et produit le rapport PDF (D-044, D-047, D-055). Aucune signature n'existe, une intervention n'a pas d'objet court (seulement une description) et les photos n'ont pas d'étiquette. Le client veut une signature, avec « client absent » ou « refus » [F32], « si possible » [E] (B-35, D-022), un seul PDF [F34], un seul rapport final pour plusieurs jours [F154] ; il renonce au rapport rédigé par IA s'il faut payer un abonnement [E] (B-60). Les maquettes du téléphone titrent chaque intervention par un objet court et montrent l'écran « Rapport d'intervention » (durée, travaux effectués avec un micro, photos, matériel utilisé, signature du client, « Terminer et envoyer le rapport »). Provenance : voir l'en-tête des décisions D-090 et suivantes.

Vocabulaire repris de la V1 : « intervenant » = compte affecté à l'intervention ; « bureau » = rôles Bureau et Direction ; « technicien » = le rôle et ses restrictions. Nouveau : un **passage** est la fin d'une visite enregistrée sur le téléphone, par « Intervention terminée » ou par « À poursuivre » ; une intervention sur plusieurs visites a donc plusieurs passages. Le **client**, ici, est la personne présente sur place (occupant, concierge, représentant de la régie ou du propriétaire).

## Clarifications

### Session 2026-12-18

Réponses par défaut : l'option recommandée est appliquée sans attendre (consigne de JP du 18.12.2026). Chacune est à revoir au premier usage.

- Q: Une signature à chaque visite, ou seulement à la fin de l'intervention ? → A: À chaque passage (« Intervention terminée » comme « À poursuivre ») : chaque visite a sa preuve ; le rapport PDF unique les réunit.
- Q: Que signe le client ? → A: Un récapitulatif du passage, sans aucun prix : date, intervenants, heures du passage de chacun et total, matériel, travaux effectués, nombre de photos, et l'issue (« Travaux terminés » ou « Travaux à poursuivre », sans le motif).
- Q: La fin peut-elle s'enregistrer sans signature ? → A: Non : il faut une signature avec le nom du signataire, ou la mention « Client absent », ou « Refus de signer » (remarque facultative dans les deux cas).
- Q: Une signature peut-elle être corrigée ? → A: Jamais, par personne. Si le bureau corrige ensuite les heures ou le matériel du passage, la fiche et le PDF le disent (« corrigé par le bureau après la signature ») ; le passage garde ce que le client a vu.
- Q: « Envoyer le rapport », à qui ? → A: Au bureau, qui le retrouve aussitôt sur la fiche ; aucun envoi automatique par e-mail : le bureau envoie le PDF lui-même.
- Q: Dictée : un micro dans l'application ? → A: Non : l'application n'a pas accès au micro (réglage de sécurité actuel) ; l'écran rappelle la dictée par le micro du clavier du téléphone, et la Direction gère des phrases types à ajouter en un toucher.
- Q: L'objet est-il obligatoire ? → A: Non : 80 caractères au plus, saisi par le bureau ; vide (toutes les demandes existantes), le début de la description en tient lieu.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Faire signer le client à la fin du passage (Priority: P1)

L'intervenant a fini sa visite. Il ouvre « Rapport d'intervention » : l'écran récapitule la durée du passage, les travaux effectués, les photos et le matériel, avec les avertissements de la V1 (aucune heure, compte rendu vide…). Il choisit l'issue, « Intervention terminée » ou « À poursuivre » (avec son motif), puis tend le téléphone au client : celui-ci voit un récapitulatif sans prix, signe du doigt et l'intervenant (ou le client) écrit son nom. Si le client n'est pas là ou refuse, l'intervenant choisit « Client absent » ou « Refus de signer », avec une remarque s'il le veut. « Terminer et envoyer le rapport » enregistre le tout en une fois ; l'intervention change de statut comme en V1 et le bureau voit le passage signé sur la fiche.

**Why this priority**: c'est le besoin le plus demandé après la V1 (D-022 : signature en tête) et la fin de chaque dépannage en dépend.

**Independent Test**: avec des données fictives, un technicien affecté termine une intervention sur un écran de 390×844 : il ne peut pas terminer sans signature ni mention ; avec une signature et un nom, l'intervention passe « Terminée » et la fiche du bureau montre la signature, le nom, la date et l'heure.

**Acceptance Scenarios**:

1. **Given** une intervention « En cours » avec des heures, du matériel et deux photos, **When** l'intervenant choisit « Intervention terminée », fait signer le client, saisit le nom et touche « Terminer et envoyer le rapport », **Then** l'intervention passe « Terminée », le passage est enregistré avec la signature, le nom, la date et l'heure, et l'intervenant ne peut plus rien modifier.
2. **Given** le même écran, **When** l'intervenant touche « Terminer et envoyer le rapport » sans signature ni mention, **Then** rien n'est enregistré et l'écran demande la signature du client, « Client absent » ou « Refus de signer ».
3. **Given** une signature tracée mais sans nom, **When** l'intervenant valide, **Then** rien n'est enregistré, la signature reste à l'écran et le nom est demandé.
4. **Given** une intervention « À poursuivre » choisie avec le motif « Pièce manquante », **When** le client signe, **Then** le récapitulatif signé dit « Travaux à poursuivre » sans le motif, et l'intervention passe « À poursuivre » comme en V1.
5. **Given** un client absent, **When** l'intervenant choisit « Client absent » et écrit « clé laissée chez le concierge », **Then** le passage porte la mention et la remarque, sans signature.
6. **Given** un envoi qui échoue (réseau perdu), **When** l'intervenant touche de nouveau le bouton, **Then** la signature et les saisies de la page sont toujours là et un seul passage est enregistré.

---

### User Story 2 - Un objet court pour chaque intervention (Priority: P1)

À la création d'une demande ou plus tard, le bureau saisit un objet court (« Recherche de fuite », « Remplacement mitigeur »). L'objet sert de titre partout : listes, planning, fiche, cartes du téléphone, rapport PDF.

**Why this priority**: les maquettes titrent chaque intervention par son objet ; sans lui, les cartes du téléphone et le rapport n'ont qu'une description longue.

**Independent Test**: créer une demande avec un objet, puis une sans objet : la première est titrée par son objet dans la liste, le planning, la fiche, le téléphone et le PDF ; la seconde par le début de sa description.

**Acceptance Scenarios**:

1. **Given** une nouvelle demande avec l'objet « Recherche de fuite », **When** elle est planifiée, **Then** la liste, le planning, la fiche, la carte du téléphone et le rapport PDF la titrent « Recherche de fuite ».
2. **Given** une demande existante sans objet, **When** elle s'affiche, **Then** son titre est le début de la description (la première phrase de sa première ligne), coupé à 80 caractères au dernier mot entier, comme les libellés du tableau de bord.
3. **Given** un objet de 81 caractères ou fait seulement d'espaces, **When** le bureau enregistre, **Then** le premier est refusé avec un message clair et le second compte comme vide.

---

### User Story 3 - Écrire les travaux effectués plus vite (Priority: P2)

Sur l'écran des travaux effectués, l'intervenant touche une phrase type (« Remplacement du joint du siphon ») : elle s'ajoute au texte ; il complète en dictant avec le micro de son clavier, que l'écran lui rappelle. La Direction gère la liste des phrases types dans Paramètres.

**Why this priority**: une alternative gratuite au rapport rédigé par IA (B-60) ; utile, mais le compte rendu de la V1 suffit à terminer.

**Independent Test**: la Direction ajoute trois phrases types ; un technicien en ajoute deux à son compte rendu en deux touchers ; une phrase désactivée n'est plus proposée.

**Acceptance Scenarios**:

1. **Given** trois phrases types actives, **When** l'intervenant en touche une, **Then** elle s'ajoute à la fin du texte, sur une nouvelle ligne, sans effacer ce qui était écrit.
2. **Given** une phrase type désactivée par la Direction, **When** l'intervenant ouvre l'écran, **Then** elle n'est plus proposée et les textes qui la contiennent ne changent pas.
3. **Given** un compte du Bureau ou un technicien, **When** il ouvre la gestion des phrases types, **Then** l'accès est refusé (Direction seulement).

---

### User Story 4 - Étiqueter les photos avant, pendant, après (Priority: P3)

En ajoutant une photo, l'intervenant peut la marquer « Avant », « Pendant » ou « Après » (rien par défaut). Le rapport PDF reprend l'étiquette.

**Why this priority**: le bon type du client montre des photos avant et après (B-36), mais l'ordre d'ajout suffit souvent ; c'est un toucher de plus, jamais obligatoire.

**Independent Test**: ajouter une photo « Avant » et une sans étiquette ; le PDF montre « Avant » pour la première, rien pour la seconde.

**Acceptance Scenarios**:

1. **Given** une photo ajoutée avec l'étiquette « Après », **When** le bureau produit le rapport PDF, **Then** sa légende dit « Photo n · Après · ajoutée le … par … ».
2. **Given** une photo sans étiquette, **When** l'intervenant ou le bureau la marque « Avant » plus tard (tant que l'intervenant peut encore modifier, ou à tout moment pour le bureau), **Then** l'étiquette change et le journal le garde.

---

### User Story 5 - Le bureau retrouve les signatures et le rapport PDF les montre (Priority: P1)

Sur la fiche, le bureau voit chaque passage : date et heure, intervenant qui l'a enregistré, issue, signature et nom du signataire, ou mention et remarque ; et, si le bureau a corrigé ensuite les heures ou le matériel du passage, la mention « corrigé par le bureau après la signature ». Le rapport PDF unique montre chaque passage avec sa signature ou sa mention.

**Why this priority**: la signature ne sert que si le bureau peut la montrer à la régie, dans le PDF qu'il envoie déjà.

**Independent Test**: une intervention en deux passages (« À poursuivre » signé, puis « Terminée » avec « Client absent ») : la fiche et le PDF montrent les deux passages dans l'ordre ; après une correction d'heures du premier passage par le bureau, les deux le signalent.

**Acceptance Scenarios**:

1. **Given** une intervention avec deux passages, **When** le bureau ouvre la fiche, **Then** les deux passages s'affichent dans l'ordre, chacun avec sa signature ou sa mention.
2. **Given** la même intervention, **When** le bureau produit le rapport PDF, **Then** une section « Passages et signatures » montre chaque passage (date et heure, issue, image de la signature et nom, ou « Client absent » ou « Refus de signer ») ; les remarques n'y figurent pas.
3. **Given** un passage signé dont le bureau corrige ensuite une ligne d'heures, **When** la fiche ou le PDF s'affiche, **Then** le passage porte « corrigé par le bureau après la signature », et la fiche montre ce que le client avait signé.
4. **Given** une intervention terminée par le bureau (D-044) ou avant la mise en service de cette fonction, **When** le PDF est produit, **Then** il ne contient pas de section des passages, sans erreur.

---

### Edge Cases

- Deux intervenants affectés : l'un enregistre la fin ; l'autre, s'il valide en même temps, voit que l'intervention vient d'être terminée par son collègue ; un seul passage est enregistré (version vérifiée comme en V1).
- Double toucher sur « Terminer et envoyer le rapport », ou nouvel envoi après une coupure : un seul passage.
- Le bureau annule ou retire l'intervenant pendant la signature : l'envoi est refusé avec le message de la V1 ; rien n'est enregistré.
- Signature vide ou presque (un point) : refusée, « Signature trop courte ».
- Nom de plus de 100 caractères : refusé ; remarque de plus de 300 caractères : refusée.
- Téléphone tourné pendant la signature : la zone s'adapte ; la signature déjà tracée reste ou l'écran demande de recommencer, jamais une image déformée.
- Navigateur sans script : la signature au doigt n'est pas possible ; l'écran le dit et « Client absent » et « Refus de signer » restent possibles.
- Récapitulatif d'un passage sans heure ni matériel : il le dit (« aucune heure saisie ») ; l'avertissement de la V1 reste ; la signature reste possible.
- Intervention rouverte par le bureau (D-044) puis terminée de nouveau : un nouveau passage, les anciens restent.
- Heures saisies sur plusieurs jours avant la fin (sans « À poursuivre ») : le récapitulatif du passage les couvre toutes, jour par jour.
- Phrase type plus longue que la place restante du compte rendu : refusée avec un message ; le texte ne change pas.
- Photos étiquetées puis retirées : l'étiquette disparaît avec elles du rapport (règle de la V1 sur les photos retirées).
- Objet avec des caractères spéciaux ou un emoji : gardé tel quel ; le PDF l'affiche ou le remplace proprement s'il ne peut pas l'écrire.

## Requirements *(mandatory)*

### Functional Requirements

**Objet de l'intervention (US2)**

- **FR-001**: Le bureau DOIT pouvoir saisir un objet facultatif d'au plus 80 caractères à la création d'une demande et le modifier ensuite, à tout statut ; un objet fait seulement d'espaces compte comme vide ; chaque changement passe au journal. À la limite, le champ DOIT le dire sous lui, « 80 lettres au plus. », jamais couper un mot en silence (recette du 22.12.2026, P44-1, D-667).
- **FR-002**: L'objet DOIT servir de titre dans les listes du bureau, le planning, la fiche, les écrans du téléphone et le rapport PDF ; sans objet, le titre est le début de la description (la première phrase de sa première ligne), coupé à 80 caractères au dernier mot entier, avec « … » (même règle que les libellés du tableau de bord, revue technique R6).
- **FR-003**: Le technicien DOIT voir l'objet de ses interventions, sans pouvoir le modifier.

**Rapport d'intervention et fin du passage (US1)**

- **FR-004**: La page de fin de la V1 DOIT devenir l'écran « Rapport d'intervention » : durée du passage (heures de chaque intervenant et total), travaux effectués, photos (vignettes, ajout), matériel (liste, ajout), avertissements de la V1, choix de l'issue, signature du client et bouton « Terminer et envoyer le rapport », ou « Envoyer le rapport » quand le travail n'est pas fini (recette R12-5, D-811) ; chaque partie mène à sa page de saisie de la V1 (une action par écran).
- **FR-005**: Le récapitulatif d'un passage DOIT couvrir ce qui a été saisi depuis la fin du passage précédent (ou depuis le début) : lignes d'heures actives (jour, intervenant, plages ou durée), lignes de matériel actives, nombre de photos ajoutées ; et le compte rendu commun en entier. Précision (revue technique, R15) : il couvre ce qu'aucun passage ne couvre encore ; sans passage antérieur (intervention commencée avant la mise en service, terminée par le bureau puis rouverte), le premier passage couvre donc tout le travail déjà saisi, jour par jour.
- **FR-006**: Le récapitulatif montré au client NE DOIT contenir ni prix, ni donnée de facturation, ni motif d'« À poursuivre », ni journal, ni coordonnées de personnes ; il dit « Travaux terminés » ou « Travaux à poursuivre ». Précision (revue de sécurité) : son titre est l'objet seul, sinon « Intervention <numéro> », jamais le début de la description, texte du bureau.
- **FR-007**: « Terminer et envoyer le rapport » DOIT exiger l'issue (avec son motif pour « À poursuivre », règles de la V1) et exactement l'une des trois preuves : une signature avec le nom du signataire, « Client absent » ou « Refus de signer » ; sinon rien n'est enregistré et l'écran dit ce qui manque, sans perdre la signature tracée ni les saisies. « À poursuivre » pour « Accès impossible », « Occupant absent », vaut « Client absent » : la signature n'est pas redemandée ; avant de démarrer, « Personne sur place ? », sur la fiche, DOIT ouvrir l'écran avec les deux premiers choix faits (recette R13-5, D-810).
- **FR-008**: L'enregistrement de la fin DOIT être indivisible : changement de statut (règles de la V1, démarrages en cours effacés), passage, preuve et récapitulatif signé sont enregistrés ensemble ou pas du tout, sous le contrôle de version de la V1.
- **FR-009**: Un même envoi répété (double toucher, nouvel essai après coupure) NE DOIT enregistrer qu'un passage.
- **FR-010**: Après l'enregistrement, l'intervenant DOIT voir une confirmation (« Rapport envoyé au bureau ») et ne plus pouvoir rien modifier, comme en V1 ; sur sa fiche en lecture, il voit l'issue et « Signé par <nom> le <date> », ou la mention, sans l'image de la signature.
- **FR-011**: Aucun e-mail NE DOIT partir automatiquement ; « envoyer » signifie que le passage est aussitôt visible par le bureau.

**Signature (US1)**

- **FR-012**: La zone de signature DOIT se tracer au doigt (et à la souris ou au stylet), être assez grande pour un pouce sur un écran de 390 px de large, offrir « Effacer » et refuser une signature trop courte.
- **FR-013**: Le nom du signataire (100 caractères au plus) DOIT accompagner toute signature ; la remarque (300 caractères au plus) est facultative pour « Client absent » et « Refus de signer ».
- **FR-014**: Chaque passage DOIT garder : la date et l'heure (Zurich), l'intervenant qui l'a enregistré, l'issue, la preuve (signature et nom, ou mention et remarque) et le récapitulatif tel qu'il a été montré au client.
- **FR-015**: Une signature, une mention ou un récapitulatif signé NE DOIT jamais pouvoir être modifié ni retiré, par aucun rôle ; le système n'offre aucune action pour le faire.
- **FR-016**: Quand le bureau corrige ensuite une ligne d'heures ou de matériel couverte par un passage, ce passage DOIT être marqué « corrigé par le bureau après la signature » (fiche et PDF), sans que le récapitulatif signé change. Une ligne d'heures ou de matériel, ou une photo du rapport, ajoutée après le dernier passage DOIT porter « ajouté après la signature », ou « après le dernier passage » si ce passage n'est pas signé (fiche et PDF), tant qu'aucun passage ne la couvre (revue technique, R14 ; recette R60-1, D-809) ; le matériel et la photo disent aussi qui et quand. « À facturer » DOIT porter la même marque sur l'intervention « Terminée » qui a un tel matériel ou une telle photo, et « État et facturation » DOIT dire ce qui a été ajouté, avant de facturer comme dans le refus d'un « Facturer » ouvert avant l'ajout. De même, un compte rendu modifié après le dernier passage DOIT porter « Modifié après le dernier passage » (fiche et PDF), la copie signée restant dans le passage (revue de sécurité).
- **FR-017**: L'image d'une signature NE DOIT être servie qu'au bureau et dans le rapport PDF, jamais à un technicien, et sans mise en cache.
- **FR-018**: Une intervention terminée par le bureau (D-044) NE DOIT pas créer de passage ni demander de signature.

**Travaux effectués : phrases types et dictée (US3)**

- **FR-019**: La Direction DOIT pouvoir gérer, dans « Paramètres » (onglet « Phrases types »), une liste de phrases types : ajouter (200 caractères au plus), modifier, classer, désactiver ; 100 phrases actives au plus ; aucune n'est fournie d'avance.
- **FR-020**: Sur l'écran des travaux effectués, l'intervenant DOIT pouvoir ajouter une phrase type active en un toucher, à la fin du texte et sur une nouvelle ligne, sans effacer ce qui est écrit ; la règle de la V1 contre l'écrasement d'un texte changé entre-temps (D-039) s'applique. Ouvert depuis le rapport, le compte rendu y ramène encore après une phrase type (recette R10-2, D-816).
- **FR-021**: L'écran DOIT rappeler que la dictée se fait avec le micro du clavier du téléphone ; l'application NE DOIT enregistrer aucun son, et la politique de sécurité du contenu reste inchangée (aucun accès au micro).
- **FR-022**: Une phrase désactivée ou modifiée NE DOIT pas changer les textes déjà écrits.

**Photos étiquetées (US4)**

- **FR-023**: À l'ajout d'une photo, l'intervenant DOIT pouvoir choisir « Avant », « Pendant » ou « Après », ou rien (par défaut) ; il peut la changer tant qu'il peut modifier l'intervention ; le bureau, à tout moment ; chaque changement passe au journal.
- **FR-024**: Le rapport PDF DOIT reprendre l'étiquette dans la légende de la photo ; l'ordre des photos reste l'ordre d'ajout.

**Bureau et rapport PDF (US5)**

- **FR-025**: La fiche du bureau DOIT montrer une section « Passages et signatures » : pour chaque passage, dans l'ordre, la date et l'heure, l'intervenant, l'issue (avec le motif pour le bureau), l'image de la signature et le nom, ou la mention et la remarque, la marque « corrigé par le bureau après la signature » et le récapitulatif signé.
- **FR-026**: Le rapport PDF (D-055) DOIT ajouter, s'il y a au moins un passage, une section « Passages et signatures » : date et heure, issue (« Travaux terminés » ou « Travaux à poursuivre »), image de la signature et nom, ou « Client absent » ou « Refus de signer », et la marque de correction ; jamais les remarques, ni le motif d'« À poursuivre », ni de prix.
- **FR-027**: Le titre du rapport PDF DOIT reprendre l'objet (FR-002) à côté du numéro.
- **FR-028**: Le rapport PDF DOIT rester léger (D-055) : une signature n'y pèse pas plus de 100 Ko.
- **FR-029**: Les exports de la V1 (tableur, CSV) DOIVENT ajouter l'objet ; les signatures n'y figurent pas.

**Droits et qualité**

- **FR-030**: Seul un intervenant affecté à une intervention « Planifiée » ou « En cours » DOIT pouvoir enregistrer un passage (règles de la V1) ; tout autre compte est refusé par le serveur, pas seulement par l'écran, et couvert par des tests négatifs.
- **FR-031**: Les nouveaux écrans du terrain NE DOIVENT montrer aucun prix ni aucune donnée de facturation ; la gestion des phrases types est réservée à la Direction ; la section des signatures de la fiche, au bureau.
- **FR-032**: Les nouveaux écrans DOIVENT rester utilisables au téléphone (aucun défilement horizontal, cibles de 44 px), au style du lot look, et accessibles : la zone de signature a un texte pour les lecteurs d'écran, et « Client absent » et « Refus de signer » restent atteignables sans tracer.
- **FR-033**: La mise à jour NE DOIT ni interrompre le travail ni modifier les données existantes (D-071) ; les interventions existantes restent sans objet ni passage.
- **FR-034**: Les données fictives locales DOIVENT couvrir ces parcours (objet, passages signés, absent, refus, phrases types, étiquettes).

### Key Entities *(include if feature involves data)*

- **Objet** (de l'intervention) : texte court facultatif, au plus 80 caractères.
- **Passage** : la fin d'une visite enregistrée sur le téléphone ; intervention, intervenant qui l'enregistre, date et heure, issue (terminée ou à poursuivre), preuve (signature, client absent, refus de signer), nom du signataire, remarque, récapitulatif signé (lignes d'heures et de matériel couvertes, nombre de photos, texte du compte rendu) et marque de correction par le bureau. Jamais modifié ni effacé.
- **Signature** : l'image tracée par le client, liée à un passage ; servie seulement au bureau et au PDF.
- **Phrase type** : texte d'au plus 200 caractères, ordre, active ou non ; gérée par la Direction.
- **Étiquette de photo** : « Avant », « Pendant », « Après » ou aucune, sur une photo de la V1.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Sur un téléphone, faire signer le client et envoyer le rapport ajoute moins de 30 secondes à la fin de la V1 (mesuré en recette, depuis l'ouverture de l'écran jusqu'à la confirmation).
- **SC-002**: 100 % des passages enregistrés sur le téléphone portent une signature avec un nom, ou une mention (tests automatiques ; aucune autre fin possible).
- **SC-003**: Aucune signature, mention ou récapitulatif signé ne peut être modifié ou retiré, par aucun rôle (tests négatifs sur chaque adresse).
- **SC-004**: Le rapport PDF d'une intervention avec 10 photos et 3 passages signés montre chaque signature lisible et pèse moins de 3 Mo.
- **SC-005**: Un technicien ne voit aucun prix, aucune donnée de facturation et aucune image de signature sur les nouveaux écrans ; 403 sur la gestion des phrases types (tests).
- **SC-006**: L'écran « Rapport d'intervention » s'affiche en moins de 2 s dans le profil « 4G lente » de la V1 (D-042) ; aucune violation d'accessibilité détectée.
- **SC-007**: Ajouter une phrase type au compte rendu demande un seul toucher.

## Assumptions

- La signature recueillie à l'écran n'est pas une signature électronique qualifiée : elle atteste le passage et le récapitulatif montré, comme le bon papier signé d'aujourd'hui ; sa valeur en cas de litige est une question pour le client.
- Le client signe sur le téléphone de l'intervenant ; aucune identité n'est vérifiée ; le nom est celui que la personne donne.
- Le récapitulatif montre les heures de chaque intervenant, sans prix ; le client voit ainsi ce qui sera compté.
- Les signatures, comme le reste du dossier, ne sont jamais effacées (B-77) ; elles sont des données personnelles, servies seulement au bureau et dans le PDF que le bureau choisit d'envoyer.
- La fin par le bureau (D-044) ne demande pas de signature : le bureau n'est pas chez le client.
- Pas de dictée intégrée ni d'IA (coût, données envoyées à un tiers) ; la dictée du clavier du téléphone suffit.
- Aucune phrase type n'est fournie d'avance (rien d'inventé) ; le guide en donne des exemples.
- Aucune notification n'est envoyée par ce lot (elles arrivent avec F2).
- Fuseau de Zurich ; français seulement.

## Questions pour le client

À poser sans bloquer ; la réponse recommandée est appliquée en attendant.

1. **Une signature à chaque visite, ou seulement à la fin des travaux ?** Appliqué : à chaque visite ; le rapport PDF les réunit.
2. **Le client doit-il voir les heures avant de signer ?** Appliqué : oui, par personne, sans prix.
3. **Faut-il noter qui signe (occupant, concierge, régie) ?** Appliqué : le nom seulement.
4. **Le rapport doit-il partir tout seul par e-mail à la régie ?** Appliqué : non, le bureau l'envoie lui-même.
5. **Les remarques « client absent » ou « refus » doivent-elles figurer sur le PDF ?** Appliqué : non, seulement sur la fiche du bureau.
6. **Quelles phrases types voulez-vous au départ ?** Appliqué : aucune ; la Direction les saisit dans Paramètres.
7. **Vos régies acceptent-elles une signature sur téléphone comme preuve ?** Appliqué : oui, comme le bon papier signé ; à confirmer.

## Suites

- Passages et signatures en ajout seul dans la base : retrait au rôle de l'application du droit de les modifier ou de les effacer, sans exception, avec le journal (D-070), avant la production (revue technique du plan, TODO D14).
