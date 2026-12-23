# Feature Specification: Documents et recherche globale

**Feature Branch**: `f8-documents-recherche` (lot F8 du programme complet ; dossier `specs/016-documents-recherche/`)

**Created**: 2026-12-19

**Status**: Clarifiée le 19.12.2026 (cinq questions, D-280 à D-284). Rédigée en autonomie sur consigne de la session principale du 19.12.2026 (choix recommandés, consignés comme décisions « proposé (agent), à valider au premier usage » ; numéros réservés : D-280 à D-289, TM-060 à TM-064).

**Input**: Lot F8 du programme (`docs/plans/backlog.md`, section « F8 — Documents et recherche globale ») : tout retrouver en quelques secondes (D-104, D-105). Rubrique « Documents » ; champ de recherche de l'en-tête ; bloc « Documents récents » du tableau de bord. Documents rattachés à un immeuble, un logement, un chantier, une intervention ou à l'entreprise ; pièces jointes de la V1 et documents des chantiers réunis ; vidéos courtes ; visibilité « bureau seulement » par défaut, « contient des prix » jamais montré ; recherche du Bureau et de la Direction, groupée par type, alimentée par chaque application. Besoin B-81 de la discovery : plans, photos et vidéos postés aujourd'hui dans un groupe de messagerie, à ranger avec le lieu ou le chantier et à retrouver par recherche [E].

Contexte : la V1 range des pièces jointes sur chaque intervention (bon de travail, photos, documents ; « visible par le technicien » au choix du bureau, D-020). Le lot F5 (spécification 011) range sur chaque chantier ses photos, ses plans et ses documents (« visible par l'équipe », « contient des prix », jamais les deux ensemble). Il n'existe encore aucun endroit pour un document de l'immeuble (plan des colonnes, code d'accès), d'un logement ou de l'entreprise, ni de vidéo. La maquette de référence du tableau de bord (s1-13, qui prime) montre l'entrée « Documents » du menu, le champ « Rechercher (intervention, chantier, document…) », la tuile « Documents récents » et le bloc du même nom ; depuis F5, la troisième tuile montre « À planifier » en attendant ce lot (D-220), et le bloc « Documents récents » dit « Bientôt ». Aucune des 21 maquettes ne montre une page « Documents » : la liste suit les rangées de la maquette « Employés » (s1-16) et la fiche d'un document les cartes de la fiche du téléphone (s1-08, « C2 ») ; deux propositions de couleurs du téléphone (s1-17, s1-21) montrent une tuile « Documents » dans l'« Accès rapide », une autre (s1-20) une activité « Nouveau document ».

Vocabulaire : « bureau » = les comptes Direction et Bureau ; « technicien » = un compte qui intervient sur le terrain sans être du bureau ; « document » = tout fichier rangé dans Fildeau (PDF, photo, plan, vidéo, bon de travail) ; « rattachement » = ce à quoi un document appartient (l'entreprise, un immeuble, un lieu, un chantier ou une intervention) ; « lieu » = un logement ou une partie commune d'un immeuble, comme dans le répertoire ; « montré à l'équipe » = visible par les techniciens concernés par le rattachement ; « documents rangés » = ce qui a été rangé comme document (vue « Documents » de la rubrique), par opposition à « tous les fichiers ».

## Clarifications

### Session 2026-12-19

Consigne de la session principale du 19.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est consigné comme décision « proposé (agent), à valider au premier usage ».

- Q: Quels techniciens voient un document de l'entreprise, d'un immeuble ou d'un lieu que le bureau a montré à l'équipe ? → A: Entreprise : tous les comptes qui interviennent sur le terrain. Immeuble : ceux qui y ont une intervention qu'ils voient sur le terrain ou un chantier qu'ils voient. Lieu : ceux qui y ont une intervention qu'ils voient, ou un chantier qu'ils voient dans son immeuble. Intervention : ceux qui la voient. Jamais un document à prix ; le droit tombe dès que le lien disparaît (D-280). Précision de la revue technique (D-289) : un document de la rubrique n'est jamais rattaché à un chantier ; les fichiers d'un chantier gardent les règles de F5.
- Q: La rubrique « Documents » et le bloc « Documents récents » montrent-ils tous les fichiers, ou seulement ce qui a été rangé comme document ? → A: Deux vues. « Documents » (par défaut, seule comptée par la tuile et le bloc) : les documents rangés, c'est-à-dire ceux de la rubrique (photos et vidéos comprises), les plans et documents des chantiers et les pièces jointes « Document » des interventions. « Tous les fichiers » y ajoute les bons de travail et les photos prises sur les interventions et les chantiers, qui sinon rempliraient le bloc (estimation de taille réelle : environ 150 pièces jointes par semaine) (D-281).
- Q: Où va le nombre « À planifier », qui quitte la troisième tuile du tableau de bord ? → A: En pastille sur l'entrée « Planning » du menu du bureau (lue « n à planifier ») et sur le bouton « À planifier » de la page Planning ; l'onglet « À planifier (n) » (D-175) et le compteur de l'accueil du téléphone restent, comme « À reprogrammer » est devenu une pastille du menu avec F5 (D-220) (D-282).
- Q: Qui utilise la recherche globale, et que couvre-t-elle dès ce lot ? → A: Le Bureau et la Direction seulement (403 au technicien, D-105). Toutes les rubriques qui existent : interventions, chantiers, documents (toutes les sortes), immeubles, demandeurs, personnes, employés, bons reçus, groupes de discussion (ceux dont on est membre ; tous pour la Direction, sans les messages) ; dix résultats par groupe au plus, « Voir tout » vers la liste filtrée (D-283). Précision de la revue technique : chaque groupe cherche avec la règle de sa liste « Voir tout », pour que le nombre annoncé soit celui de la liste.
- Q: Le technicien a-t-il une rubrique « Documents » ? → A: Oui, en lecture seule : ses documents seulement, dans son menu ☰ et son « Accès rapide », comme les propositions d'accueil du téléphone (s1-17, s1-21, D-119) ; aucun ajout ni modification ; il ajoute ses photos à ses interventions et à ses chantiers comme aujourd'hui (D-284).

### Session 2026-12-22 (lot L5, demandes du client)

Demandes du client relevées par la relecture de couverture (rangs 11 et 18, 22.12.2026) ; chaque réponse est l'option recommandée par l'agent, consignée dans `docs/project/decisions.md` comme « Proposé (agent, lot L5, 22.12.2026), à valider au premier usage ».

- Q: Que lit la recherche d'un document, en plus de son nom et de son libellé, et que trouve le terrain ? → A: ce qui entoure le fichier : l'adresse de l'immeuble lié (directement, par le lieu, l'intervention ou le chantier), le numéro de l'intervention, le nom et le numéro du chantier ; au bureau seulement, la régie (client de l'intervention ou du chantier, gérance de l'immeuble). Le terrain ne trouve que ce qu'il ouvre déjà, jamais par le nom d'une régie ; le sous-traitant n'a pas la rubrique (D-486).
- Q: Quels tableurs la rubrique accepte-t-elle, et qui les voit ? → A: le classeur Excel ordinaire (.xlsx) et le CSV, de 20 Mo au plus, au bureau seulement (jamais montrés à l'équipe ni trouvés par le terrain, jamais un plan), toujours téléchargés, jamais affichés ; refusés : classeur avec macros ou contenu actif, .xlsm, .xlsb et l'ancien .xls (aucune bibliothèque du projet ne sait y chercher des macros sans risque : « enregistrez-le en .xlsx » ; à confirmer par JP) (D-489).
- Q: Comment le bureau sait-il qui verra un document, et comment lit-il un document à prix ? → A: sous le choix de la visibilité, une phrase : « Montré à l'équipe : pour l'entreprise, tous les techniciens ; sinon, ceux qui travaillent sur cette intervention ou à cette adresse. » Un document à prix porte la pastille « Bureau seulement » et une petite marque « prix » (lue « Contient des prix ») ; « Montré à l'équipe » est le seul mot, chantiers compris (relecture du bureau, C-G2).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ajouter un document et le ranger (Priority: P1)

Le bureau ajoute un ou plusieurs fichiers (PDF, photos, plans, vidéos courtes) et les rattache à l'entreprise, à un immeuble, à un lieu ou à une intervention ; un fichier pour un chantier, vidéo et tableur compris, est rangé par le chantier (F5, D-694). Par défaut, un document reste au bureau ; le bureau peut le montrer à l'équipe, sauf s'il contient des prix.

**Why this priority**: c'est le besoin B-81 : aujourd'hui, plans, photos et vidéos se perdent dans les groupes de messagerie ; sans rangement, rien ne se retrouve.

**Independent Test**: un compte du bureau fictif ajoute « Plan colonnes.pdf » à un immeuble et une vidéo MP4 à une intervention ; les deux apparaissent dans la rubrique « Documents » et sur les fiches de l'immeuble et de l'intervention, marqués « Bureau seulement ».

**Acceptance Scenarios**:

1. **Given** un compte du bureau sur la page « Ajouter un document », **When** il choisit deux PDF, les rattache à l'intervention 2026-0012 et envoie, **Then** les deux documents sont rangés avec l'intervention, « Bureau seulement », avec la date, l'heure et son nom.
2. **Given** la fiche d'un immeuble dans le répertoire, **When** le bureau touche « Ajouter un document », **Then** le rattachement à cet immeuble est déjà choisi et ne se retape pas.
3. **Given** un document coché « Contient des prix » et « Montré à l'équipe », **When** le bureau envoie, **Then** rien n'est enregistré et un message clair explique qu'un document à prix reste au bureau.
4. **Given** une vidéo MP4 de 40 Mo, **When** le bureau l'ajoute à un immeuble, **Then** elle est acceptée ; une vidéo de 60 Mo, un fichier d'un autre type ou une photo HEIC sont refusés avec un message en français qui dit quoi faire, et rien n'est rangé.
5. **Given** la page « Ajouter un document », **When** le bureau tape un numéro, une rue ou un nom dans « Rattaché à », **Then** il voit les interventions, les chantiers et les immeubles trouvés, chacun nommé, et touche le bon ; un texte qui ne désigne rien est refusé avec un message clair, avant l'envoi des fichiers, et le reste du formulaire est gardé (D-692).
6. **Given** un technicien, **When** il ouvre la page d'ajout ou envoie le formulaire, **Then** il reçoit 403 et rien n'est rangé.

---

### User Story 2 - Retrouver un document dans la rubrique « Documents » (Priority: P1)

Le bureau ouvre « Documents » : tous les fichiers de Fildeau, réunis et classés du plus récent au plus ancien (documents de la rubrique, pièces jointes des interventions, plans, documents et photos des chantiers). Il filtre par nature, par rattachement et par période, ou cherche par nom ; chaque document s'ouvre en un toucher.

**Why this priority**: « tout retrouver en quelques secondes » (D-104) : la rubrique est l'endroit unique où chercher un fichier sans savoir où il a été rangé.

**Independent Test**: avec les données fictives, le bureau filtre « Plans » et « Chantiers » : seuls les plans des chantiers restent ; la recherche « colonnes » trouve « Plan colonnes.pdf » ; le toucher ouvre le document.

**Acceptance Scenarios**:

1. **Given** des fichiers dans les quatre sortes de rangements, **When** le bureau ouvre « Documents », **Then** il voit les documents rangés (ceux de la rubrique, les plans et documents des chantiers, les pièces jointes « Document » des interventions), les plus récents d'abord, chacun avec son icône (PDF, photo, plan, vidéo), son nom, son rattachement, sa date et sa visibilité ; la vue « Tous les fichiers » y ajoute les bons de travail et les photos des interventions et des chantiers.
2. **Given** la liste, **When** il choisit « Vidéos » et « 7 derniers jours », **Then** seules les vidéos ajoutées ces sept derniers jours restent, et l'adresse de la page garde les filtres.
3. **Given** une pièce jointe de la V1 dans la liste, **When** il la touche, **Then** sa fiche s'ouvre, avec l'aperçu, le téléchargement et un lien vers l'intervention, là où elle est rangée ; de même pour un document ou une photo de chantier et pour un document de la rubrique ; « ‹ » ramène à la liste avec ses filtres (D-696).
4. **Given** un document retiré, **When** le bureau ouvre la liste ou cherche son nom, **Then** il n'apparaît nulle part.
5. **Given** plus de documents qu'une page n'en montre, **When** il descend en bas, **Then** il passe à la page suivante sans perdre ses filtres.
6. **Given** des fichiers rattachés à un immeuble, à un de ses lieux, à une intervention ou à un chantier de cet immeuble, **When** le bureau cherche l'adresse de l'immeuble, le numéro de l'intervention, le nom ou le numéro du chantier, ou le nom de la régie (client ou gérance), **Then** il les trouve, dans la rubrique comme dans la recherche globale (lot L5, FR-029).

---

### User Story 3 - Chercher n'importe quoi depuis l'en-tête (Priority: P1)

Depuis n'importe quelle page, le bureau tape un numéro, une adresse, un nom (de chantier, de demandeur, de personne, d'employé, de document) dans le champ « Rechercher (intervention, chantier, document…) ». Les résultats arrivent groupés par type, avec un lien direct vers chaque objet.

**Why this priority**: c'est la promesse du lot (D-105) ; la recherche de l'en-tête ne cherche aujourd'hui que les interventions.

**Independent Test**: sur des données fictives de taille réelle, « tilleuls » montre le chantier « Villa des Tilleuls », ses documents et l'immeuble de la rue ; « 2026-0012 » montre l'intervention ; chaque recherche répond en moins d'une seconde.

**Acceptance Scenarios**:

1. **Given** un compte du bureau, **When** il tape « rue du stand 14 » et valide, **Then** il voit, groupés, les interventions de cette adresse, l'immeuble et les documents dont le nom contient ces mots, avec le nombre de résultats de chaque groupe.
2. **Given** plus de dix résultats dans un groupe, **When** la page s'affiche, **Then** le groupe en montre dix et un lien « Voir tout » ouvre la liste de ce type déjà filtrée par la recherche.
3. **Given** « Secheron » tapé sans accent ni majuscule, **When** il cherche, **Then** les objets écrits « Sécheron » sont trouvés ; les mots peuvent être tapés dans le désordre.
4. **Given** une seule lettre, **When** il valide, **Then** la page demande au moins deux lettres ou chiffres, sans rien chercher.
5. **Given** un technicien, **When** il ouvre l'adresse de la recherche, **Then** il reçoit 403 ; aucun champ de recherche globale n'apparaît chez lui.
6. **Given** le bureau au téléphone, **When** il touche la loupe de l'en-tête, **Then** la page de recherche s'ouvre avec son champ.

---

### User Story 4 - Le technicien voit ce qu'on lui montre, jamais un prix (Priority: P1)

Le technicien retrouve, sur la fiche de son intervention ou de son chantier et dans sa propre page « Documents », les documents que le bureau a montrés à l'équipe : ceux de l'intervention, de son lieu ou de son immeuble, ceux de l'immeuble d'un chantier dont il est l'équipe, et ceux de l'entreprise. Il lit une vidéo courte sur son téléphone. Un document « bureau seulement » ou « contient des prix » ne lui est jamais servi, par aucun chemin.

**Why this priority**: règle de toujours de Fildeau (jamais de prix chez le technicien) et utilité directe sur le terrain (plan de l'immeuble, vidéo d'une fuite).

**Independent Test**: un document à prix et un document « bureau seulement » sont rattachés à l'intervention d'un technicien fictif ; ni sa fiche, ni sa page « Documents », ni l'adresse directe des fichiers, ni leurs vignettes ne les lui donnent (404), alors que le document montré à l'équipe s'ouvre et que sa vidéo se lit.

**Acceptance Scenarios**:

1. **Given** un document de l'immeuble montré à l'équipe, **When** le technicien ouvre la fiche d'une intervention dans cet immeuble, **Then** il voit le document dans la carte « Documents / Photos » de la fiche et l'ouvre.
2. **Given** le même document, **When** un technicien sans intervention ni chantier dans cet immeuble essaie son adresse, **Then** il reçoit 404.
3. **Given** un document « Contient des prix » ou « Bureau seulement », **When** un technicien essaie sa fiche, son fichier, sa vignette, la liste filtrée, les nombres, la carte « Documents / Photos » d'une fiche ou la page « Documents », **Then** il reçoit 404 ou ne voit rien, et aucun nombre ne trahit son existence.
4. **Given** une vidéo MP4 rangée avec l'immeuble d'un chantier et montrée à l'équipe, **When** un membre de l'équipe du chantier la touche au téléphone (fiche du chantier ou page « Documents »), **Then** elle se lit dans la page, avance et recule sans tout télécharger ; si son téléphone ne sait pas la lire, un lien « Télécharger la vidéo » reste là.
5. **Given** une intervention retirée à un technicien, **When** il rouvre l'adresse d'un de ses documents, **Then** il reçoit 404 dès le retrait.
6. **Given** un technicien, **When** il ouvre « Documents » dans son menu, **Then** il voit seulement ses documents, sans bouton d'ajout ni de modification.
7. **Given** des fichiers autour d'un immeuble où il a une intervention et un chantier, dont un « Contient des prix » et un « Bureau seulement », **When** le technicien cherche l'adresse ou le nom du chantier dans « Documents », **Then** il trouve exactement ce qu'il ouvre déjà, jamais ces deux-là ; **When** il cherche le nom de la régie, **Then** il ne trouve rien. Un sous-traitant, même dans l'équipe d'une étape, n'ouvre pas la rubrique (403) (lot L5, FR-029).

---

### User Story 5 - Tableau de bord et menu comme la maquette s1-13 (Priority: P2)

Le tableau de bord du bureau suit la maquette s1-13 : la troisième tuile redevient « Documents récents » avec son nombre ; le bloc « Documents récents » remplace le cadre « Bientôt » ; le menu gagne « Documents ». « À planifier » garde une place visible ailleurs.

**Why this priority**: look quasi identique aux maquettes demandé par JP ; la tuile et le bloc n'ont de sens qu'une fois les documents rangés (US1, US2).

**Independent Test**: avec des données fictives, la planche côte à côte du tableau de bord montre la tuile, le bloc et l'entrée du menu à la place et dans le style de la maquette, et le nombre des demandes à planifier reste visible.

**Acceptance Scenarios**:

1. **Given** trois documents rangés ces sept derniers jours, et des photos ajoutées aux rapports, **When** le bureau ouvre le tableau de bord, **Then** la troisième tuile montre « Documents récents » et « 3 » (les photos des rapports ne comptent pas), et mène à la vue « Documents » filtrée sur les sept derniers jours.
2. **Given** des documents récents, **When** le tableau de bord s'affiche, **Then** le bloc montre les trois derniers : icône PDF ou photo (ou plan, vidéo), nom, le chantier ou la rue (recette finale, N-F4), et « Voir tout ».
3. **Given** aucun document ajouté ces sept derniers jours, **When** le tableau de bord s'affiche, **Then** la tuile montre 0 et le bloc le dit en une phrase, sans rien d'inventé.
4. **Given** des demandes à planifier, **When** le bureau regarde le menu, **Then** l'entrée « Planning » montre leur nombre (lu « n à planifier ») ; le bouton « À planifier » de la page Planning et l'onglet « À planifier » le montrent aussi ; sans demande à planifier, aucune pastille.
5. **Given** le grand écran de 1280 × 720, **When** le tableau de bord s'affiche, **Then** il tient toujours sur un écran (D-138).

---

### User Story 6 - Modifier, déplacer ou retirer un document (Priority: P2)

Le bureau corrige le libellé d'un document de la rubrique, le marque comme plan, change son rattachement ou sa visibilité, ou le retire s'il a été ajouté par erreur. Chaque changement passe au journal. Les pièces jointes de la V1 et les documents des chantiers se modifient toujours depuis leur fiche, comme avant.

**Why this priority**: les erreurs de rangement arrivent ; sans correction, la rubrique perd sa valeur. Moins urgent que l'ajout et la lecture.

**Independent Test**: le bureau déplace un document d'une intervention vers son immeuble puis le montre à l'équipe ; le journal garde les deux changements avec leur avant et après ; le technicien concerné le voit aussitôt.

**Acceptance Scenarios**:

1. **Given** un document de la rubrique, **When** le bureau change son libellé et le montre à l'équipe, **Then** la fiche, la liste et la recherche montrent le nouveau libellé, et le journal note l'avant et l'après.
2. **Given** un document montré à l'équipe, **When** le bureau coche « Contient des prix » sans retirer « Montré à l'équipe », **Then** Fildeau refuse avec un message clair ; une fois « Bureau seulement » choisi, le changement passe.
3. **Given** un document ajouté par erreur, **When** le bureau le retire et confirme, **Then** il disparaît de partout, son fichier est effacé, et sa ligne et le journal restent.
4. **Given** deux personnes du bureau qui retirent le même document en même temps, **When** les deux confirment, **Then** une seule suppression a lieu et l'autre lit « Ce document était déjà retiré ».

---

### User Story 8 - Ranger un tableur au bureau (Priority: P2)

Le bureau range un tableau Excel (tarifs d'un fournisseur, relevé de compteurs) ou un CSV avec les autres documents : il le retrouve dans la liste et la recherche, et le télécharge pour l'ouvrir dans Excel. Le terrain ne le voit jamais.

**Why this priority**: demande du client (rang 18 de la relecture de couverture, 22.12.2026) ; ces fichiers circulent aujourd'hui par e-mail.

**Independent Test**: le bureau ajoute « tarifs.xlsx » et « articles.csv » à un immeuble : ils sont dans la liste (« Documents »), la fiche propose « Télécharger » sans aperçu ; un classeur avec macros, un .xlsm et un .xls sont refusés avec un message qui dit quoi faire ; un technicien de cet immeuble ne les voit ni ne les trouve, et leur adresse lui répond 404.

**Acceptance Scenarios**:

1. **Given** le bureau, **When** il ajoute un classeur .xlsx ordinaire ou un CSV « Bureau seulement », **Then** il est rangé comme document, avec son nom d'origine, et passe au journal.
2. **Given** un classeur qui contient des macros ou du contenu actif (projet VBA, feuille de macros, ActiveX, objet intégré), un .xlsm, .xltm, .xlam ou .xlsb, **When** il est envoyé, **Then** il est refusé et le message dit de l'enregistrer en « Classeur Excel (.xlsx) ».
3. **Given** un ancien classeur .xls, **When** il est envoyé, **Then** il est refusé et le message dit de l'enregistrer en .xlsx ou en CSV.
4. **Given** une archive .xlsx énorme une fois ouverte, abîmée, protégée par un mot de passe, ou dont la description est piégée (entités XML), ou un CSV qui n'est pas du texte, **When** il est envoyé, **Then** il est refusé sans rien ranger.
5. **Given** un tableur, **When** le bureau choisit « Montré à l'équipe » ou « C'est un plan », **Then** Fildeau refuse avec un message clair ; la modification ne propose que « Bureau seulement ».
6. **Given** un tableur rangé, **When** quelqu'un du bureau ouvre sa fiche ou son fichier, **Then** aucun aperçu n'est montré et le fichier est toujours téléchargé.
7. **Given** un technicien, **When** il ouvre la liste, cherche, ou ouvre l'adresse du tableur, **Then** il ne le voit pas, ne le trouve pas, et reçoit 404.

---

### Edge Cases

- Un envoi de plus de 200 Mo en tout (par exemple cinq vidéos de 50 Mo) : la page prévient avant l'envoi et le bouton reste inactif ; si l'envoi part quand même, il est refusé sans rien ranger.
- Une vidéo de l'iPhone au format MOV (souvent HEVC) : acceptée ; un ordinateur qui ne sait pas la lire propose de la télécharger.
- Un fichier renommé en « .mp4 » qui n'est pas une vidéo, ou une vidéo dont la structure est cassée : refusé (contenu reconnu, jamais le nom ni le type annoncé).
- Le rattachement disparaît pour un technicien (intervention réaffectée, annulée ou terminée hors de son planning, chantier annulé, retrait de l'équipe) : les documents liés ne lui sont plus servis, dès la requête suivante.
- Le bureau repasse un document en « Bureau seulement », coche « Contient des prix » ou change son rattachement : les techniciens qui le voyaient le perdent dès la requête suivante, et ceux du nouveau rattachement le voient s'il leur est montré.
- Une intervention ou un chantier annulés : leurs documents restent au bureau, dans la liste et la recherche.
- Un document retiré pendant que quelqu'un le regarde : son fichier répond 404 à la requête suivante, sans erreur serveur.
- Une demande de plage d'octets mal formée, multiple ou hors du fichier : réponse sûre (le fichier entier, ou « plage impossible »), jamais une erreur serveur ni un contenu hors du fichier.
- Une recherche avec des caractères spéciaux (`%`, `_`, `\`, `(`, `*`, guillemets, balises) : traitée comme du texte, sans erreur et sans effet sur la requête ; une recherche de plus de 100 caractères est coupée.
- Un nom de fichier ou un libellé avec des balises ou des guillemets : affiché comme du texte partout (liste, fiche, recherche, tableau de bord) ; le fichier téléchargé porte le nom d'origine assaini, comme une pièce jointe de la V1.
- Un disque plein pendant l'envoi : rien n'est rangé et aucun fichier à moitié écrit ne reste.
- Deux fichiers identiques envoyés deux fois : rangés deux fois (aucune fusion silencieuse), comme les pièces jointes de la V1.
- Un compte désactivé, ou qui n'intervient plus sur le terrain : plus aucun document ne lui est servi.
- Les pages à 320 px de large : aucun défilement de côté ; cibles de 44 px au téléphone.

## Requirements *(mandatory)*

### Functional Requirements

**Rubrique « Documents » et ajout**

- **FR-001**: Fildeau DOIT offrir une rubrique « Documents » : au menu du bureau (icône de dossier, après « Employés », place prévue par D-091), au menu ☰ du téléphone et dans l'« Accès rapide » de l'accueil du téléphone, pour le bureau comme pour le technicien ; le technicien la lit seulement, dans les mêmes deux vues, avec ses documents seulement (FR-011, FR-012, D-284).
- **FR-002**: La rubrique DOIT réunir, sans les copier, les fichiers non retirés que la personne peut ouvrir, en deux vues (D-281) : « Documents », par défaut, avec les documents rangés (ceux de la rubrique, photos et vidéos comprises ; les plans et documents des chantiers ; les pièces jointes « Document » des interventions) ; « Tous les fichiers », qui y ajoute les bons de travail et les photos des interventions et des chantiers. Du plus récent au plus ancien ; chaque rangée montre une icône selon la nature (PDF, photo, plan, vidéo, bon), le nom, le rattachement avec la rue de l'intervention ou du chantier, la date et l'auteur, et la visibilité (« Bureau seulement » ou « Montré à l'équipe », avec la marque « prix » d'un document à prix, FR-034) pour le bureau.
- **FR-003**: La liste DOIT se filtrer par nature (tous, documents, plans, photos, vidéos ; bons de travail dans « Tous les fichiers »), par rattachement (tous, entreprise, immeubles et lieux, chantiers, interventions), par période (tout, 7 derniers jours, 30 derniers jours) et par nom (recherche dans la liste) ; vue et filtres se combinent et restent dans l'adresse de la page ; la liste se lit par pages.
- **FR-004**: Le bureau DOIT pouvoir ajouter de 1 à 10 fichiers par envoi, 200 Mo au plus en tout : PDF et images JPEG, PNG ou WebP de 20 Mo au plus (règle de la V1, D-026), vidéos MP4 ou MOV de 50 Mo au plus. Le type DOIT être reconnu sur le contenu ; l'extension du nom doit lui correspondre ; une photo HEIC reçoit le conseil de la V1. Une image DOIT être rangée sans la position ni les informations du téléphone, ses points inchangés ; PDF et vidéos sont rangés tels quels (D-554). Chaque limite est contrôlée par le serveur, même si la page a déjà prévenu. Un seul fichier refusé et rien n'est rangé (D-026) : aucun fichier écrit ne reste. Un refus laisse le formulaire rempli (sauf les fichiers) avec un message en français.
- **FR-005**: Chaque document de la rubrique DOIT avoir exactement un rattachement : l'entreprise, un immeuble, un lieu (logement ou partie commune) ou une intervention ; jamais un chantier, dont les fichiers se rangent dans le chantier (F5, D-289). Depuis la rubrique, le bureau choisit l'entreprise, ou une intervention, un chantier ou un immeuble trouvé en tapant (numéro, rue, nom, dans n'importe quel ordre ; huit lignes au plus ; un numéro entier ou une adresse entière suffisent) ; un fichier pour un chantier est rangé par le chantier, avec ses droits, son journal et ses limites, qui sont les mêmes (D-692, D-694) ; l'aide à la frappe est réservée au bureau ; depuis une fiche, il choisit l'objet ou l'un de ses parents (intervention : elle-même, son lieu, son immeuble ; lieu : lui-même, son immeuble ; immeuble ; chantier : son immeuble), sans rien retaper.
- **FR-006**: Un document de la rubrique DOIT avoir un libellé facultatif (sinon, le nom du fichier le remplace partout) ; un PDF ou une image peut être marqué « Plan » ; sa nature (document, plan, photo, vidéo) découle de son contenu et de cette case.
- **FR-007**: Un document de la rubrique DOIT être « Bureau seulement » par défaut ; le bureau peut le « Montrer à l'équipe » ; un document « Contient des prix » NE DOIT JAMAIS être montré à l'équipe (refus clair dans le formulaire, refus aussi par la base de données).
- **FR-008**: Le bureau DOIT pouvoir modifier un document de la rubrique (libellé, plan, rattachement, visibilité, prix) et le retirer avec une confirmation ; un retrait efface le fichier après l'enregistrement, garde la ligne et le journal, et le document n'apparaît plus nulle part ; si l'effacement du fichier échoue, le retrait reste fait (le fichier n'est plus jamais servi) et l'échec est noté pour l'exploitation. Les pièces jointes de la V1 et les documents des chantiers gardent leurs propres gestes, sur leur fiche.
- **FR-009**: Chaque fichier de la liste (document de la rubrique, pièce jointe, document ou photo d'un chantier) DOIT avoir sa fiche, ouverte en touchant sa rangée dans « Documents », dans la recherche globale ou dans « Documents récents » : nom, nature, rattachement (lien vers l'objet), rue, date, auteur, taille, visibilité ; aperçu d'une image, ouverture d'un PDF, lecture d'une vidéo ; téléchargement ; gestes du bureau, ceux de l'endroit où le fichier est gardé. « ‹ » ramène à la page quittée. Mêmes droits que la liste (D-696).
- **FR-010**: Une vidéo DOIT se lire dans la page, au téléphone comme au bureau, sans plein écran imposé, et pouvoir avancer ou reculer sans tout télécharger ; si l'appareil ne sait pas la lire, un lien « Télécharger la vidéo » DOIT rester. Chaque morceau demandé passe par le contrôle des droits, comme la première demande, et chaque réponse partielle reste bornée, pour qu'une lecture n'occupe pas le serveur (D-286, TM-062).

**Droits**

- **FR-011**: Le bureau DOIT voir tous les documents non retirés de toutes les sortes. Un technicien NE DOIT voir un document de la rubrique que s'il est montré à l'équipe, sans prix, non retiré, et rattaché (D-280) : à l'entreprise ; à une intervention qu'il voit sur le terrain ; à un immeuble où il a une intervention ou un chantier qu'il voit ; à un lieu où il a une intervention qu'il voit, ou dont l'immeuble a un chantier qu'il voit.
- **FR-012**: Pour les pièces jointes de la V1 et les fichiers des chantiers, la liste et la recherche DOIVENT appliquer exactement leurs règles d'aujourd'hui : « visible par le technicien » sur une intervention qui lui est affectée (D-020) ; plans et documents montrés à l'équipe et sans prix, photos, sur un chantier qu'il voit (F5).
- **FR-013**: Tout document qu'une personne ne peut pas ouvrir DOIT lui répondre « introuvable » (404) ou rester absent, par tous les chemins : fiche, fichier (affichage, téléchargement, chaque morceau d'une vidéo), vignette (celles des pièces jointes de la V1 et des photos des chantiers ; la rubrique montre des icônes), liste et ses deux vues, filtres, nombres, recherche, carte « Documents / Photos » d'une intervention, fiche d'un chantier ou du répertoire, bloc « Documents récents ». Aucun nom, aucun nombre et aucune vignette d'un tel document ne doit apparaître chez elle. Un fichier n'est jamais gardé en cache par le navigateur ni par un intermédiaire, pour que la perte d'un droit vaille dès la requête suivante.
- **FR-014**: Seul le bureau DOIT pouvoir ajouter, modifier ou retirer un document de la rubrique ; un technicien reçoit 403 sur ces adresses, que le document existe ou non (le rôle est contrôlé avant l'objet).
- **FR-015**: La fiche d'une intervention DOIT montrer les documents de la rubrique rattachés à l'intervention, à son lieu et à son immeuble que la personne peut ouvrir : au téléphone, dans la carte « Documents / Photos » de la maquette s1-08, avec les pièces jointes et comptés avec elles ; au bureau, sous « Pièces jointes », avec « Ajouter un document ». La fiche d'un chantier DOIT montrer, dans les mêmes listes que ses plans et documents et comptés avec eux, ceux de son immeuble que la personne peut ouvrir, avec « Immeuble » sur leur ligne ; aucun pour un sous-traitant (D-289, revu le 23.12.2026, recette R52-4). Les fiches d'un immeuble et d'un lieu du répertoire (bureau) montrent les leurs, avec « Ajouter un document ».

**Recherche globale**

- **FR-016**: Le bureau DOIT avoir en haut de chaque page, au grand écran, le champ « Rechercher (intervention, chantier, document…) » ; au téléphone, une loupe à côté de la cloche ouvre la page de recherche. Une page qui a sa propre recherche en tête de liste garde sa règle d'aujourd'hui (D-140).
- **FR-017**: La recherche globale DOIT être réservée au bureau : un technicien reçoit 403 sur son adresse et n'a aucun champ de recherche globale (D-105).
- **FR-018**: Les résultats DOIVENT être groupés par type (D-283), dans un ordre fixe : interventions, chantiers, documents, immeubles, demandeurs, personnes, entreprises sous-traitantes, employés, bons reçus, groupes de discussion ; chaque groupe montre son nombre de résultats et dix résultats au plus, chacun avec un titre, un détail et un lien direct ; « Voir tout » mène à la liste de ce type filtrée par la recherche quand une telle liste existe (tous les groupes, sauf les groupes de discussion, dont la liste n'a pas de recherche) ; chaque liste « Voir tout » s'ouvre au Bureau comme à la Direction.
- **FR-019**: La recherche DOIT ignorer accents et majuscules ; un numéro de téléphone d'au moins six chiffres se compare sur ses chiffres seuls, qu'il soit tapé ou enregistré en « 0… », « +41 … » ou « 0041 … » (D-781) ; chaque groupe DOIT chercher avec la règle de sa liste « Voir tout » (D-140), pour que son nombre soit celui de la liste : interventions, numéro et références par un morceau, ou chaque mot tapé commence un mot des noms, de l'adresse, de l'objet, de la description ou d'une référence, chacun où qu'il soit (« Truelle avenue des Démos 12 », D-793) ; une rue tapée passe avant les autres rues de la commune du même nom, et « Rue » suivi d'un autre mot n'est pas « Ruelle » (D-795) ; documents, immeubles, demandeurs et personnes, chaque mot tapé doit commencer un mot cherché, dans n'importe quel ordre ; groupes de discussion, de même dans leur nom ; chantiers et employés, chaque mot tapé est un morceau d'un des champs cherchés ; bons reçus, le texte tapé est un morceau d'un des champs cherchés (précision du 19.12.2026 à l'implémentation : la liste des chantiers de F5 cherche par morceau de mot, et garde sa règle, désormais sans accents). La page du répertoire annonce son nombre quand elle n'en montre qu'une partie (« Les 20 premiers sur N »), et la liste des bons reçus a une vue « Tous », sans onglet, pour le « Voir tout » de son groupe. Il faut au moins deux lettres ou chiffres ; au-delà de 100 caractères, le texte est coupé ; tout caractère est cherché comme du texte.
- **FR-020**: Chaque rubrique DOIT apporter ses objets à la recherche : interventions (numéro, avec ou sans son tiret, objet, description, adresse, demandeur, contact sur place ou occupant du logement ce jour-là (D-794), leur téléphone, personne qui a signé un passage (D-797), références du bon et de la facture), chantiers (numéro, nom, adresse, client), documents (nom et libellé, de toutes les sortes), immeubles (adresse), demandeurs (nom, téléphone), personnes (nom, téléphone), entreprises sous-traitantes (nom, métier, téléphone, téléphone de ses sous-traitants), employés (prénom, nom, fonction ; identifiant pour la Direction ; comptes actifs seulement pour le Bureau, comme la liste des employés), bons reçus (expéditeur, objet, nom du fichier, propositions de rattachement), groupes de discussion (nom seulement, jamais les messages ni leurs fichiers : ceux dont la personne est membre ; tous pour la Direction, comme « Tous les groupes »). Les listes d'interventions qui cherchent comme le suivi (demandes, suivi, facturation, à planifier) trouvent aussi par l'objet et la description. Une rubrique livrée plus tard y ajoute les siens.
- **FR-021**: La recherche NE DOIT montrer que ce que la personne peut ouvrir, selon les règles de chaque rubrique.
- **FR-029** (lot L5, D-486): La recherche des documents (rubrique et recherche globale) DOIT lire aussi ce qui entoure chaque fichier : l'adresse de l'immeuble lié (directement, par le lieu, l'intervention ou le chantier), le numéro de l'intervention, le nom et le numéro du chantier ; et, pour le bureau seulement, le nom de la régie (client de l'intervention ou du chantier, gérance de l'immeuble). Le terrain NE DOIT trouver que ce qu'il ouvre déjà (jamais un document « Contient des prix » ni « Bureau seulement ») et rien par le nom d'une régie ; le sous-traitant n'a pas la rubrique.

**Tableau de bord, menu et look**

- **FR-022**: La troisième tuile du tableau de bord du bureau DOIT montrer « Documents récents » : le nombre de documents rangés (vue « Documents », D-281) ajoutés ces sept derniers jours, et mener à cette vue filtrée sur cette période.
- **FR-023**: Le bloc « Documents récents » DOIT remplacer son cadre « Bientôt » : les trois derniers documents rangés (et deux de plus quand l'écran a la hauteur : décision 30 de la recette finale, look-c n° 11), avec l'icône de leur nature, leur nom, le chantier ou la rue d'où il vient (« Entreprise » pour un document de l'entreprise), un lien vers chacun et « Voir tout » (vue « Documents ») ; sans document récent, une phrase le dit. Recette finale (look-c n° 8, N-F4, décision 30) : le chantier ou la rue remplace « Ajouté aujourd'hui – 10:14 », qui ne disait pas de quel chantier ou de quelle rue venait le document ; lus avec les trois rangées, sans lecture de plus.
- **FR-024**: Le nombre des demandes « À planifier » DOIT rester visible du bureau hors du tableau de bord (D-282) : en pastille sur l'entrée « Planning » du menu (lue « n à planifier », absente à 0), sur le bouton « À planifier » de la page Planning, sur l'onglet « À planifier » (D-175) et sur l'accueil du bureau au téléphone.
- **FR-025**: Les écrans DOIVENT suivre la maquette s1-13 (tuile, bloc, champ, entrée du menu), les rangées de s1-16 (liste) et les cartes C2 (fiche) ; contraste WCAG AA, jamais la couleur seule, lecteurs d'écran, cibles de 44 px au téléphone, aucun défilement de côté de 320 px au grand écran.

**Tableurs (US8, lot L5, D-489, TM-103)**

- **FR-030**: La rubrique, comme un chantier (D-694), DOIT accepter le classeur Excel ordinaire (.xlsx) et le CSV, de 20 Mo au plus, reconnus sur leur contenu : un .xlsx est une archive ZIP de 2 000 éléments et 300 Mo une fois ouverte au plus (d'après son répertoire, rien n'est extrait), dont la description des types (1 Mo au plus, lue sans DTD ni entités) déclare un classeur ordinaire ; un CSV est du texte UTF-8 ou Windows-1252, sans caractère nul ni de contrôle.
- **FR-031**: Un classeur avec macros ou contenu actif (projet VBA, feuille de macros, type « macro », ActiveX, objet OLE intégré, classeur binaire), un .xlsm, .xltm, .xlam ou .xlsb, et l'ancien .xls DOIVENT être refusés avec un message qui dit de l'enregistrer en « Classeur Excel (.xlsx) » (ou en CSV pour un .xls) ; rien n'est rangé.
- **FR-032**: Un tableur DOIT rester au bureau : jamais « Montré à l'équipe », jamais un plan (formulaire, service et contraintes de la base) ; le terrain ne le voit, ne le trouve ni ne l'ouvre jamais (404).
- **FR-033**: Un tableur DOIT toujours être servi en téléchargement (`Content-Disposition: attachment`), jamais affiché ; sa fiche dit qu'il n'a pas d'aperçu et propose « Télécharger ».

**Mots de la visibilité (lot L5, C-G2)**

- **FR-034**: Le formulaire DOIT dire, sous le choix de la visibilité, qui verra un document « Montré à l'équipe » (l'entreprise : tous les techniciens ; sinon, ceux qui travaillent à cet endroit, règles de FR-011) ; un document à prix DOIT se lire « Bureau seulement » avec la marque « prix » (liste, fiche, onglet « Documents » d'un chantier) ; le mot est « Montré à l'équipe » partout, formulaire et historique des chantiers compris. Le terrain ne voit ni pastille ni marque.

**Journal, conservation et exploitation**

- **FR-026**: L'ajout, chaque modification (avant et après) et le retrait d'un document de la rubrique DOIVENT passer au journal, sans le contenu du fichier. La consultation et le téléchargement n'y passent pas, comme pour les pièces jointes de la V1.
- **FR-027**: Un document de la rubrique DOIT être gardé tant que le bureau ne le retire pas (aucun effacement automatique), comme les pièces jointes de la V1 et les fichiers des chantiers.
- **FR-028**: La taille d'un envoi DOIT rester sous la limite que le serveur accepte déjà, pour qu'aucun réglage du serveur ne change ; l'espace disque et les sauvegardes DOIVENT rester suivis par la surveillance existante (alerte à 85 % du disque, T3), et le runbook DOIT dire ce que les vidéos y ajoutent, et que les fichiers sont servis sans compression ni transformation par le serveur frontal (une plage d'octets doit rester exacte, D-286).
- **FR-029**: Les photos de chantier DOIVENT avoir leur vignette et un titre clair (« Photo de l'étape « … » » ou « Photo du chantier ») dans « Documents » ; les deux boutons d'ajout de l'onglet « Documents » d'un chantier DOIVENT nommer leur place (« Ajouter à l'immeuble », « Ajouter un document ») ; l'aide de la visibilité DOIT tenir en une phrase selon le rattachement ; « Titre » et « Sinon, le nom du fichier sert de titre. » partout *(lot « premiers pas » et relecture iOS, 22.12.2026)* (D-538, D-539).

### Key Entities *(include if feature involves data)*

- **Document de la rubrique** : un fichier rangé depuis la rubrique ou une fiche. Fichier (nom généré), nom d'origine, type reconnu, taille, empreinte ; libellé facultatif ; nature (document, plan, photo, vidéo) ; un seul rattachement (entreprise, immeuble, lieu ou intervention ; jamais un chantier, D-289) ; « Montré à l'équipe » ; « Contient des prix » (jamais avec « Montré à l'équipe ») ; ajouté le et par ; retiré le et par.
- **Document réuni** : la vue commune d'un fichier, quelle que soit sa sorte (document de la rubrique, pièce jointe d'une intervention, plan ou document de chantier, photo de chantier) : nom, nature, rattachement, date, auteur, visibilité, lien vers sa fiche ou son fichier, et s'il est un document rangé (vue « Documents ») ou seulement l'un de « Tous les fichiers » (bon de travail, photo d'une intervention ou d'un chantier). Il n'est pas copié : chaque sorte reste rangée là où elle l'est aujourd'hui.
- **Résultat de recherche** : un objet trouvé (type, titre, détail, lien), dans un groupe qui compte ses résultats.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Sur des données fictives de taille réelle (dix ans d'activité, voir Assumptions), 95 % des recherches du bureau (numéro, adresse, nom de chantier, de document, de personne) affichent leurs résultats en moins d'une seconde, et l'objet cherché est dans son groupe.
- **SC-002**: 100 % des tentatives d'un technicien d'obtenir un document « bureau seulement » ou « contient des prix », par chacun des chemins de FR-013, échouent (404, ou document absent de la liste, des nombres et des cartes), pour chacune des quatre sortes de documents (tests négatifs ; la recherche lui répond 403).
- **SC-003**: Une vidéo MP4 de 50 Mo commence à se lire au téléphone (émulé, réseau lent) en moins de 5 secondes après le toucher, sans téléchargement complet préalable.
- **SC-004**: Le bureau range un document avec son rattachement en moins d'une minute, depuis la rubrique comme depuis une fiche.
- **SC-005**: Le tableau de bord tient toujours sur un écran de 1280 × 720 ; les nouvelles pages n'ont aucun défilement de côté de 320 px au grand écran et passent les contrôles d'accessibilité automatiques sans violation.
- **SC-006**: Les planches côte à côte avec la maquette s1-13 (tuile, bloc, champ, menu) ne montrent aucun écart non justifié.

## Assumptions

- **Données de taille réelle** (SC-001) : une petite entreprise de six à dix personnes pendant dix ans : environ 25 000 interventions, 75 000 pièces jointes, 3 000 immeubles et 9 000 lieux, 12 000 personnes, 600 demandeurs, 500 chantiers avec leurs étapes, 2 000 plans et documents de chantier, 10 000 photos de chantier, 5 000 documents de la rubrique, 30 employés. Créées par une commande de données fictives en local, jamais sur le dev partagé.
- Les pièces jointes de la V1 et les fichiers des chantiers restent où ils sont (aucune migration des applications des interventions et des chantiers, que d'autres lots modifient en parallèle) ; la rubrique les lit tels quels. Les documents de la rubrique vivent dans leur propre application.
- Les vidéos ne sont ni converties, ni réduites, ni analysées image par image : Fildeau vérifie leur structure et les sert telles quelles ; aucune image d'aperçu n'est tirée d'une vidéo (icône).
- « Le bureau » désigne les comptes actifs des rôles Bureau et Direction ; leurs seules différences dans ce lot sont celles de FR-020 (employés inactifs et identifiants, tous les groupes de discussion pour la Direction).
- « Montré à l'équipe » d'un document de l'entreprise : tous les comptes qui interviennent sur le terrain, c'est-à-dire les comptes actifs dont la case « Intervient sur le terrain » est cochée (fiche de l'employé). Un compte du bureau qui va aussi sur le terrain voit déjà tout comme bureau ; un technicien dont la case est décochée ne voit plus aucun document.
- Un document retiré reste dans les sauvegardes jusqu'à la fin de leur durée de conservation (douze mois au plus, runbook), comme une pièce jointe retirée de la V1 ; rien n'est effacé dans les sauvegardes, qui restent réservées à l'exploitation.
- Les fichiers des groupes de discussion (F10) restent dans leurs groupes : ils ne sont ni dans la rubrique ni dans la recherche de documents.
- Les pièces jointes de la V1 n'ont pas de case « Contient des prix » : leur case « visible par le technicien » (le bon au bureau par défaut, D-020) reste leur seule règle.
- La limite d'un envoi accepté par le serveur (220 Mo, D-028) couvre 200 Mo de fichiers plus le formulaire : aucun réglage du serveur ne change.

## Dependencies

- Lot F5 (chantiers, spécification 011, PR 45) : ses plans, documents et photos, ses droits (`field_documents`, chantiers visibles) et ses pages ; `main` est fusionnée dans la branche de ce lot dès la PR 45 en place, avant toute modification du code des chantiers. La table de la rubrique ne dépend pas des chantiers (D-289) : seuls la liste réunie (branche des chantiers), la recherche des chantiers et la fiche d'un chantier attendent F5.
- Lots en parallèle : F6 (heures), F14 (entretiens périodiques), T4 ; F7 touchera plus tard l'application des chantiers. Ce lot ne crée de migration que dans sa propre application.
- La surveillance existante (T3) pour le disque et les sauvegardes.

## Out of Scope

- Copier dans la rubrique les fichiers des groupes de discussion, ou y ranger un fichier depuis un message (suite possible).
- Ajouter une case « Contient des prix » aux pièces jointes de la V1 (il faudrait modifier l'application des interventions).
- Convertir, réduire ou découper les vidéos ; vidéos de plus de 50 Mo ; autres formats (AVI, WebM…).
- Recherche dans le contenu des PDF (texte des fichiers) ; recherche par numéro de téléphone.
- Limitation du nombre de recherches par minute : la recherche est réservée à une dizaine de comptes du bureau, et chaque recherche est déjà bornée (100 caractères, deux lettres ou chiffres au moins, dix résultats par groupe ; TM-063).
- Ajout de documents par un technicien depuis le téléphone (il ajoute des photos à ses interventions et à ses chantiers comme aujourd'hui).
- Activité « Nouveau document » des « Dernières activités » de l'accueil du téléphone (proposition de couleurs s1-20, non choisie).
- Sous-traitants (F11), qui réutiliseront ces documents.

## Questions pour le client

Déjà répondu par le client (recette finale, relevé des demandes, D29 ; 22.12.2026) : **les techniciens ajoutent eux-mêmes des documents à leur chantier** depuis leur téléphone, comme le montre sa maquette du chantier au téléphone (bouton « Ajouter un document ») ; construit par le lot L5 (plan des manques, rang 17 : pour l'équipe de l'étape, jamais « Contient des prix », le bureau peut cacher le document). Ce n'est plus une question.

- Les vidéos de 50 Mo (environ une minute) suffisent-elles, ou faut-il des vidéos plus longues (espace disque et sauvegardes à prévoir) ?
- Faut-il pouvoir marquer « Contient des prix » sur les pièces jointes d'une intervention (aujourd'hui : seulement « visible par le technicien ») ?
- Une vidéo d'un chantier peut-elle rester rangée avec l'immeuble du chantier (montrée sur sa fiche), ou doit-elle aller dans le chantier lui-même, à côté de ses plans (D-289) ? Réponse proposée le 22.12.2026 : dans le chantier lui-même (D-694).
