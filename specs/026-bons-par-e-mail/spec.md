# Feature Specification: Bons par e-mail : ce qu'il faut retaper

**Feature Branch**: `l4a-interventions` (dossier `specs/026-bons-par-e-mail`)

**Created**: 2026-12-22

**Status**: Draft

**Input**: User description: « Rang 2 de la répartition des manques : bons par e-mail. Le bureau retape aujourd'hui le locataire, son téléphone, l'étage et le problème, et doit ressaisir à la main un e-mail sans pièce jointe (il ne peut que le classer sans suite). Lire ces quatre informations dans le texte d'un PDF qui contient du texte et dans le corps de l'e-mail, toujours proposées et corrigibles, jamais inventées. Un e-mail sans pièce jointe utilisable devient un bon à traiter : son texte est gardé pour le bureau seul, « Créer la demande » le reprend, il s'efface avec les règles de purge des bons. Rien pour les photos et les PDF scannés (D-097). »

Complète la spécification 009 « Bons régie et demandes reçues » (dossier `specs/009-bons-regie`). Elle change trois de ses exigences et une décision, pour les seuls cas décrits ici :

- 009/FR-004 et D-172 (« jamais le corps du message ») : le corps est lu pour proposer ces informations, et son texte est gardé avec le bon jusqu'à son traitement (FR-008 ci-dessous, D-746) ;
- 009/FR-005 (ligne sans fichier qu'on ne peut que classer) : cette ligne devient un bon à traiter, que « Créer l'intervention » reprend dès que l'e-mail a un texte, même si sa pièce jointe est illisible ;
- 009/FR-013 (« le texte lu n'est pas conservé ») : reste vrai pour le texte d'un PDF ; l'exception est le texte de l'e-mail qui a apporté le bon.

Les boutons de la fiche d'un bon s'appellent aujourd'hui « Créer l'intervention » (« Créer la demande » dans la spéc. 009 et dans la description d'origine) et « Rattacher à une intervention ».

Tout le reste de la spécification 009 s'applique sans changement : contrôle des fichiers, lecture du PDF à part et bornée, propositions de la régie, de la référence et de l'adresse, traitement unique sous verrou, droits, purge de nuit.

## Clarifications

### Session 2026-12-22

Choix pris sans question (consigne d'autonomie de JP du 18.12.2026), réponse recommandée appliquée et consignée (D-444 à D-448, « Proposé (agent, rang 2, 22.12.2026), à valider au premier usage ») :

- Q: Les propositions de nom, de téléphone et de problème d'un bon avec fichier sont-elles gardées une fois le bon traité ? → A: Non : effacées dès que le bon est traité (demande créée ou rattachement), comme le texte d'un bon sans fichier ; gardées tant que le bon est à traiter ou sans suite, et effacées avec la ligne 90 jours après un classement sans suite (D-446). La régie, la référence et l'adresse proposées restent, comme aujourd'hui.
- Q: Le corps d'un e-mail qui apporte plusieurs bons donne-t-il ses propositions à chacun d'eux ? → A: Non : le corps ne sert que si l'e-mail donne un seul bon (avec ou sans fichier) ; avec plusieurs bons, rien ne dit auquel il se rapporte, chacun n'a que les propositions de son propre PDF (D-447).
- Q: Où le bureau lit-il le texte d'un e-mail pendant « Créer la demande » ? → A: Sur la page même, au-dessus du formulaire, dans une partie qu'on peut replier ; « Ouvrir le bon » et la ligne « Bon de travail » n'y sont pas, puisqu'il n'y a pas de fichier (D-448).

### Session 2026-12-23 (recette du 22.12.2026)

Une recette a joué ces parcours avec des bons et des e-mails inventés ; ses constats sont tranchés par D-742 à D-755 (« Proposé (agent, recette du 22.12.2026), à valider au premier usage »). Ce qui change ici :

- Q: Quelle adresse remplir quand un bon en écrit plusieurs ? → A: Celle qui porte un mot du lieu, sinon celle du locataire, sinon la seule du bon ; jamais celle d'un destinataire, d'une facture ou de la régie. Plusieurs possibles : aucune n'est remplie, chacune se choisit en un toucher (D-742, D-745).
- Q: Que met « Créer l'intervention » dans la description, que le technicien lit ? → A: Le problème seul, sans montant, sans régie, sans politesse ; jamais l'e-mail entier (D-743, remplace la fin de D-449). Le titre vient du problème, plus de l'objet de l'e-mail (D-750).
- Q: Le texte d'un e-mail est-il gardé quand il apporte un fichier ? → A: Oui, dans tous les cas, pour le bureau seul, jusqu'au traitement du bon (D-746, change D-445, D-447 et D-449 ; les effacements de D-446 restent).
- Q: Deux photos dans un e-mail font-elles deux bons ? → A: Non : un seul, avec toutes ses photos ; avec un PDF, elles l'accompagnent (D-746).
- Q: Un e-mail demande deux interventions : que devient la seconde ? → A: L'e-mail reste à traiter, avec son texte, tant qu'il en reste une ; chaque adresse ouvre le formulaire de sa demande (D-752).
- Q: Et une régie jamais vue ? → A: Son nom et ses numéros, lus sur le bon, remplissent « Demandeur » ; elle n'entre au répertoire qu'à l'enregistrement (D-751).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Le locataire, son téléphone, l'étage et le problème déjà remplis (Priority: P1)

Un bon PDF arrive par e-mail ou par dépôt. Il dit, par exemple : « Locataire : M. Exemple », « Tél. : 079 123 45 67 », « Étage : 3e », « Travaux : fuite sous l'évier de la cuisine ». Sur la fiche du bon, le bureau voit ces quatre informations sous « Propositions », avec leur provenance (le PDF ou l'e-mail). « Créer l'intervention » ouvre le formulaire avec le contact sur place (nom, téléphone, rôle), l'étage du lieu et la description déjà remplis, en plus de la régie, de l'adresse et de la référence qu'il remplit déjà. Le bureau corrige au besoin et enregistre.

**Why this priority**: c'est ce que le bureau retape pour chaque bon ; la plupart des bons des régies sont des PDF avec du texte.

**Independent Test**: déposer un PDF fictif avec du texte qui contient les quatre informations, ouvrir « Créer l'intervention » : les quatre champs sont remplis, modifiables, et la demande enregistrée porte les valeurs corrigées.

**Acceptance Scenarios**:

1. **Given** un bon PDF avec du texte qui écrit le locataire, son téléphone, l'étage et le problème avec leurs mots habituels, **When** le bureau ouvre « Créer l'intervention », **Then** le nom et le téléphone du contact sur place, l'étage et la description sont remplis, chacun modifiable.
2. **Given** un bon PDF qui n'écrit pas le téléphone du locataire mais un e-mail dont le corps le donne, **When** le bureau ouvre la fiche du bon, **Then** le téléphone est proposé « lu dans l'e-mail » et les autres « lus dans le PDF ».
3. **Given** un bon PDF dont l'en-tête porte le téléphone de la régie et aucun téléphone du locataire, **When** le bon est lu, **Then** aucun téléphone n'est proposé.
4. **Given** un bon qui cite deux locataires différents, **When** le bon est lu, **Then** aucun nom n'est proposé (rien n'est choisi au hasard).
5. **Given** un bon photo ou un PDF scanné sans texte, **When** il est reçu, **Then** rien n'est lu dans l'image ; seul le corps de l'e-mail, s'il y en a un, peut donner des propositions.

---

### User Story 2 - Un e-mail sans pièce jointe se traite comme un bon (Priority: P1)

Une régie écrit simplement : « Bonjour, fuite d'eau chez Mme Exemple, 2e étage, Rue Fictive 4, tél. 078 000 00 00. » sans pièce jointe. Ce message arrive dans « Bons reçus » comme un bon à traiter, avec son texte, ses propositions et la raison « aucune pièce jointe ». « Créer l'intervention » ouvre le formulaire prérempli : la description reprend le problème lu ; s'il n'est pas sûr, elle reste vide et le texte du message se lit à côté ; la demande se crée sans pièce jointe « Bon de travail ».

**Why this priority**: aujourd'hui ces messages ne peuvent qu'être classés sans suite, puis ressaisis entièrement depuis la messagerie.

**Independent Test**: faire relever un e-mail fictif sans pièce jointe, ouvrir le bon, « Créer l'intervention », enregistrer : l'intervention existe, sa description vient du message, le bon est « Demande créée ».

**Acceptance Scenarios**:

1. **Given** un e-mail sans pièce jointe relevé, **When** le bureau ouvre « Bons reçus », **Then** il est listé à traiter, avec pour titre son adresse, sinon le problème, sinon l'objet de l'e-mail (D-750), et la raison « aucune pièce jointe ».
2. **Given** ce bon, **When** le bureau ouvre sa fiche, **Then** il voit le texte du message (texte seul, sans mise en page, images ni liens actifs) et les propositions lues.
3. **Given** ce bon, **When** le bureau choisit « Créer l'intervention » et enregistre, **Then** la demande est créée sans pièce jointe, avec la description préremplie et corrigée par le bureau, et le bon passe « Demande créée ».
4. **Given** un e-mail dont les pièces jointes ne sont pas utilisables (trop grandes, photo HEIC, type non lu) mais qui a un texte, **When** il est relevé, **Then** ce texte, ses propositions et « Créer l'intervention » sont là comme pour un e-mail sans pièce jointe, et la page dit quelle pièce manque et qu'elle ne sera pas dans l'intervention (D-746).
5. **Given** un e-mail avec deux photos et un texte, **When** il est relevé, **Then** il donne un seul bon qui montre le texte et les deux photos ; « Créer l'intervention » les joint toutes, « Bureau seulement » (D-746).
6. **Given** un e-mail qui demande une intervention à deux adresses, **When** le bureau crée la première, **Then** l'e-mail reste « À traiter » avec son texte et le lien de l'intervention créée ; après la seconde, il est traité et son texte s'efface (D-752).

---

### User Story 3 - Le texte gardé reste au bureau et s'efface (Priority: P2)

Le texte d'un e-mail gardé avec son bon contient des données personnelles (nom, téléphone, adresse). Il n'est montré qu'au bureau, sur la fiche du bon, jamais à un technicien, jamais dans le journal, les notifications ou les exports. Il s'efface dès que le bon est traité (« Créer l'intervention ») : ce que le bureau a gardé est dans la demande. Un bon classé sans suite garde son texte jusqu'à l'effacement de sa ligne, 90 jours après son classement (règle des bons, 009/FR-023).

**Why this priority**: la règle de minimisation des données (nLPD) ; elle encadre la User Story 2 mais ne change rien au travail du bureau.

**Independent Test**: un technicien reçoit 403 sur la fiche du bon ; après « Créer l'intervention », le texte et les propositions personnelles ne sont plus gardés ; le journal ne le contient pas ; un bon classé sans suite depuis plus de 90 jours est effacé avec son texte par la purge de nuit.

**Acceptance Scenarios**:

1. **Given** un bon reçu par e-mail, avec son texte, **When** un technicien demande sa fiche, **Then** il reçoit 403 et ne voit rien du texte.
2. **Given** ce bon, **When** le bureau crée la demande, **Then** le texte du message n'est plus gardé avec le bon, ni ses propositions de nom, de téléphone et de problème.
3. **Given** ce bon classé sans suite il y a plus de 90 jours, **When** la purge de nuit passe, **Then** la ligne et son texte sont effacés, et seul leur nombre est au journal.
4. **Given** n'importe quel bon, **When** il est reçu, traité ou effacé, **Then** le journal ne contient ni son texte ni ses propositions de locataire, de téléphone ou de problème.

### Edge Cases

- Deux valeurs différentes pour la même information (deux locataires, deux étages) : rien n'est proposé pour cette information. Un locataire et un concierge nommés : le locataire est proposé (ordre de FR-003). Un fixe et un mobile du même locataire : les deux sont proposés, séparés par « / ».
- Le téléphone de la régie ou de l'expéditeur (en-tête, pied de page, signature) n'est jamais proposé comme téléphone du locataire ; seul un téléphone écrit avec le locataire, ou avec un mot qui le désigne, l'est.
- Le mot « étage » absent : aucun étage proposé, même si « sous-sol » ou « cave » figure dans le problème.
- Un concierge désigné comme contact (« Concierge : M. Exemple ») : le nom est proposé avec le rôle « Concierge ».
- Un problème très long : proposé coupé à la longueur de la description (5 000 caractères), la coupure dite.
- Un e-mail en HTML seul : son texte est tiré de la mise en page (tableaux compris), sans jamais exécuter ni charger quoi que ce soit ; ce qui ne se lit pas comme du texte est ignoré.
- Une réponse qui cite l'ancien message (« > ») ou une signature : le texte cité n'est pas repris dans la description proposée.
- Un e-mail avec une seule pièce jointe utilisable : son corps complète les propositions de ce bon, après le texte du PDF, et son texte se lit sur la fiche et au-dessus du formulaire (D-746 ; avec plusieurs bons, voir plus bas : aucune proposition tirée du corps, D-447).
- Un ancien bon sans fichier, reçu avant ce changement : il n'a pas de texte ; « Créer l'intervention » s'ouvre sans description, comme un formulaire vide.
- Un bon sans fichier « Rattacher à une intervention » : non proposé (il n'y a pas de fichier à joindre) ; « Classer sans suite » reste possible.
- Un e-mail qui apporte plusieurs PDF : son corps ne donne aucune proposition ; chaque bon garde celles de son propre PDF (D-447), et le texte de l'e-mail se lit sur chacun (D-746).
- Une relance ou une réponse sans pièce jointe : une ligne à traiter avec son texte ; sa fiche montre les interventions du même immeuble, sinon de la même régie, et « Classer sans suite » évite le doublon (D-449).
- Une photo HEIC, une pièce trop grande ou, seule, d'un type non lu : dite sur le bon, avec quoi faire ; le texte de l'e-mail, gardé, suffit pour « Créer l'intervention » (D-746). Sans aucun texte : la ligne de la spéc. 009.
- Un PDF qui contient deux numéros de bon, en haut de pages différentes : un bon chacun, lu dans ses seules pages. Rien d'aussi clair : un seul bon, et la page dit qu'il en contient peut-être plusieurs (D-755).
- Un PDF protégé par un mot de passe, une photo, un PDF sans texte : une phrase dit pourquoi rien n'est lu et quoi faire, à la place des lignes « Aucun » (D-755).
- « Pas urgent », « numéro d'urgence », les cases vides d'un formulaire : ce n'est pas une urgence (D-753).
- Un bon détaché après son traitement (« Détacher ce bon », D-442) : son PDF est relu, et ce qui y avait été lu revient (D-747) ; le texte de l'e-mail, effacé à son traitement, ne revient pas.
- Écriture inhabituelle (autre langue, abréviations rares) : rien n'est proposé, le bureau saisit comme aujourd'hui.

## Requirements *(mandatory)*

### Functional Requirements

#### Lire les quatre informations

- **FR-001**: Fildeau DOIT proposer, pour chaque bon, le nom du locataire (ou du contact sur place), son téléphone, l'étage et le problème, lus dans le texte d'un PDF qui en contient et dans le corps de l'e-mail qui l'a apporté ; le texte du PDF passe en premier, le corps de l'e-mail complète ce qu'il ne dit pas (D-444). Le corps ne sert que si l'e-mail donne un seul bon, avec ou sans fichier (D-447, D-746). Il complète de même la régie, la référence et l'adresse que la spéc. 009 propose déjà (009/FR-011) : un e-mail sans pièce jointe n'a que lui.
- **FR-002**: Une information NE DOIT être proposée que si elle est écrite clairement : avec un mot qui la désigne (locataire, occupant, contact, concierge ; téléphone, tél., natel, mobile ; étage ; problème, description, travaux, motif, défaut) ou, pour l'étage, dans une forme sans ambiguïté (« 3e étage », « rez-de-chaussée ») ; un téléphone DOIT être un numéro bien formé (suisse ou international). Sinon, rien n'est proposé.
- **FR-003**: Deux valeurs différentes pour une même information NE DOIVENT donner aucune proposition pour celle-ci : deux noms de contact du même genre, deux étages. Le contact retenu suit un ordre fixe, jamais le hasard : « contact sur place » d'abord, puis le locataire (ou l'occupant), puis le concierge. Deux numéros écrits pour le même contact (fixe et mobile) sont proposés ensemble ; plus de deux, aucun. Plusieurs passages « Problème : », « Travaux : » sont joints : ils décrivent le même travail (D-444).
- **FR-004**: Le téléphone proposé DOIT être celui écrit avec le locataire ou le contact ; un téléphone d'en-tête, de pied de page ou de signature, celui de la régie proposée ou celui du concierge à la place du locataire NE DOIT jamais l'être. Un second numéro écrit seul sous le premier est aussi le sien (R01-10).
- **FR-005**: Le rôle du contact proposé DOIT suivre le mot lu : locataire ou occupant donnent « Occupant », concierge donne « Concierge » ; « contact sur place » ou aucun de ces mots : le rôle reste celui du formulaire.
- **FR-006**: Une photo ou un PDF sans texte NE DOIT jamais être lu (aucune reconnaissance de texte, D-097) ; seul le corps de l'e-mail peut alors donner des propositions, si l'e-mail ne donne que ce bon (D-447) : un e-mail de photos, sans PDF, donne un seul bon avec toutes ses photos (D-746).
- **FR-007**: La fiche d'un bon DOIT montrer ces propositions avec leur provenance (« lu dans le PDF » ou « lu dans l'e-mail ») ; « Créer l'intervention » DOIT les reprendre dans le formulaire (nom, téléphone et rôle du contact sur place, étage du lieu, description), toutes modifiables avant l'enregistrement.

#### E-mail sans pièce jointe

- **FR-008** (D-445, D-449, D-746): Un e-mail DOIT donner un bon à traiter qui garde le texte du message, avec ou sans pièce jointe utilisable (les petites images de signature ne comptent pas) : texte seul, au plus 5 000 caractères (coupure dite), sans mise en page ni images. Une pièce écartée (trop grande, photo HEIC, plus de 10 pièces) DOIT être dite sur le bon, avec quoi faire ; une pièce d'un type non lu, souvent une carte de visite ou une invitation, seulement s'il n'y a pas d'autre pièce. Un e-mail que Fildeau n'a pas pu lire du tout reste comme dans la spéc. 009 : la raison et son conseil, « Classer sans suite » seulement.
- **FR-009**: La fiche de ce bon DOIT montrer ce texte tel qu'il a été écrit (retours à la ligne gardés), sans rien interpréter : aucun lien actif, aucune image chargée, aucun contenu exécuté. Un long texte montre ses premières lignes, puis « Voir tout le texte ».
- **FR-010**: « Créer l'intervention » DOIT être possible pour un bon sans fichier (D-445) : le formulaire prérempli reprend les propositions, et la description le problème lu, jamais le texte entier du message (D-743) ; la page montre ce texte au-dessus du formulaire, dans une partie qu'on peut replier, pour tout bon reçu par e-mail ; sans fichier, ni « Ouvrir le bon » ni ligne « Bon de travail » (D-448), et la demande se crée sans pièce jointe « Bon de travail ». La fiche d'une ligne sans fichier montre les interventions du même immeuble, sinon de la même régie (cinq au plus, les plus récentes, avec lien, classées comme pour « Rattacher »), pour qu'une relance ou une réponse ne devienne pas un doublon (D-449).
- **FR-011**: « Rattacher à une intervention » NE DOIT pas être proposé pour un bon sans fichier ; « Classer sans suite » et « Remettre à traiter » restent possibles comme pour tout bon.

#### Données et droits

- **FR-012**: Le texte d'un e-mail et les propositions de nom, de téléphone, de logement et de problème de tout bon, comme le demandeur lu et absent du répertoire, NE DOIVENT être gardés que tant que le bon est « à traiter » ou « sans suite » : ils DOIVENT être effacés dès que le bon est traité (demande créée ou rattachement), et effacés avec la ligne 90 jours après un classement sans suite (009/FR-023, D-446). Un e-mail qui demande plusieurs interventions garde son texte jusqu'à la dernière (D-752). La régie, la référence et l'adresse proposées restent, comme aujourd'hui ; l'objet de l'e-mail et le nom du fichier aussi (spéc. 009) : ils peuvent nommer le locataire, comme la demande elle-même.
- **FR-013**: Ni ce texte ni les propositions de locataire, de téléphone ou de problème NE DOIVENT apparaître dans le journal, les notifications, les exports ou les messages d'erreur ; le journal garde seulement ce qu'il garde déjà (source, nom du fichier ou raison, auteur, action).
- **FR-014**: Le texte lu dans un PDF NE DOIT jamais être gardé (009/FR-013) ; celui d'un e-mail ne l'est que selon FR-008 et FR-012. Les photos reçues avec un bon suivent son sort partout (créer, rattacher, classer, détacher, purge) et DOIVENT entrer dans l'intervention « Bureau seulement » (D-746).
- **FR-015**: La fiche d'un bon, son texte et ses propositions DOIVENT rester réservés au bureau (Direction et Bureau) : 403 pour un technicien, contrôle côté serveur (009/FR-029).
- **FR-016**: Les pages touchées DOIVENT suivre le système de design (009/FR-030) de 390 à 1440 px, sans défilement horizontal, cibles d'au moins 44 px au téléphone.

#### Après la recette du 22.12.2026

- **FR-017** (D-742, D-745): L'adresse remplie DOIT être celle des travaux ; jamais celle de l'entreprise, d'une facture ou de la régie. Plusieurs adresses possibles : aucune n'est remplie, chacune est proposée en un toucher. Le numéro est entier (« 12-14 », « 16/18 ») ; sans numéro postal, l'immeuble connu s'il est le seul à cette adresse, sinon « NPA à compléter ».
- **FR-018** (D-743, D-750): Le titre et la description préremplis, que le technicien lit, NE DOIVENT contenir ni montant, ni nom ou adresse de la régie. Rien de sûr : ils restent vides.
- **FR-019** (D-751): Un demandeur écrit sur le bon mais absent du répertoire DOIT être proposé (nom, type, téléphone, e-mail) et n'entrer au répertoire qu'à l'enregistrement ; un e-mail transféré par le bureau propose l'auteur du message transféré, jamais l'entreprise.
- **FR-020** (D-752): Un e-mail qui demande plusieurs interventions DOIT le dire, ouvrir le formulaire de chacune, et rester à traiter tant qu'il en reste ; une demande n'est jamais créée deux fois.
- **FR-021** (D-753): « Urgent » écrit par la régie DOIT se voir dans la liste et sur le bon, mettre ce bon en tête et choisir « Urgente » d'avance ; aucune alerte de plus.
- **FR-022** (D-754): Le locataire connu dans l'immeuble DOIT donner son logement si le bon ne dit pas un autre étage ou un autre numéro ; au même étage qu'un autre locataire, un nouveau logement est proposé. Un autre concierge nommé sur le bon ne remplace celui de l'immeuble que par « Remplacer ».
- **FR-023** (D-755): Au téléphone et à la tablette, le bon DOIT rester à portée pendant la saisie (« Voir le bon », en haut de l'écran, replié s'il est lu) sans jamais couvrir le champ où l'on écrit.
- **FR-024** (D-748, D-749): La seconde personne qui enregistre le même bon DOIT retrouver ce qu'elle a écrit ; une référence ou un fichier déjà reçus sont dits, jamais bloquants.

### Key Entities *(include if feature involves data)*

- **Bon reçu** (spéc. 009) : reçoit en plus les quatre propositions (nom et rôle du contact, téléphone, étage, problème), chacune avec sa provenance (PDF ou e-mail), le logement et le demandeur lus, l'urgence, les adresses à choisir, et le texte de l'e-mail qui l'a apporté. Le texte et les propositions de nom, de téléphone et de problème n'existent que tant que le bon est à traiter ou sans suite (D-446). Une photo reçue avec un bon est une ligne reliée à lui, cachée des listes (D-746).
- **Demande d'intervention** (spéc. 001) : inchangée ; reçoit les valeurs choisies par le bureau dans ses champs habituels (contact sur place, lieu, description).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Sur les bons d'essai fictifs aux écritures courantes des régies (au moins six modèles : PDF avec texte, e-mail seul, e-mail en HTML, réponse avec message cité), chaque information écrite avec son mot habituel est proposée dans 100 % des cas.
- **SC-002**: Sur les bons d'essai pièges (deux locataires, téléphone de la régie seul, étage absent, autre langue), aucune proposition fausse : 0 valeur proposée qui n'est pas celle du locataire écrite dans le bon.
- **SC-003**: Un e-mail sans pièce jointe devient une demande en un seul passage par « Créer l'intervention », sans retaper ce que le message écrit.
- **SC-004**: Un technicien n'obtient rien d'un bon (403 sur 100 % des pages et fichiers des bons) ; le texte gardé n'apparaît dans aucune ligne du journal, aucune notification et aucun export (0 occurrence dans les essais).
- **SC-005**: Une fois le bon traité (demande créée ou rattachement), ni le texte du message ni les propositions de nom, de téléphone et de problème ne sont gardés (0 bon traité qui en garde ; un e-mail à plusieurs demandes compte comme traité à la dernière) ; la purge de nuit efface les bons sans suite de plus de 90 jours avec leur texte.
- **SC-006**: Un bon photo ou un PDF scanné ne reçoit aucune proposition tirée de l'image (0 lecture d'image).
- **SC-007**: « Bons reçus », la fiche d'un bon et « Créer l'intervention » restent sans défilement horizontal de 320 à 1920 px.
- **SC-008**: Sur vingt bons inventés, tous différents, écrits comme les régies les écrivent, chaque valeur remplie est celle du bon ou la case reste vide : 0 adresse fausse, 0 montant et 0 nom de régie dans le titre ou la description.

## Assumptions

- Les bons et e-mails des régies écrivent ces informations en français, avec des mots habituels (« Locataire », « Tél. », « Étage », « Travaux ») ; une autre écriture n'est simplement pas proposée.
- Les essais utilisent des bons et des e-mails fictifs, construits d'après les formats courants décrits par le client ; aucun vrai bon n'entre dans le dépôt (dépôt public).
- La relève de la boîte (spéc. 009) n'a pas besoin d'être active pour la User Story 1 : les bons déposés à la main sont lus de la même façon.
- Le bureau garde l'accès à la boîte par sa messagerie : le texte gardé sert à traiter le bon, pas d'archive.
- La recherche de « Bons reçus » porte aussi sur ce qui est lu sur le bon (adresse, nom sur place, régie, problème, téléphones), mot par mot ; le texte gardé de l'e-mail n'y entre pas.
- Aucune information n'est envoyée à un service extérieur : tout est lu sur le serveur, comme le texte des PDF aujourd'hui.

## Suites

- **Plus tard** : lecture des photos et PDF scannés (reconnaissance de texte, D-097) une fois de vrais bons vus ; autres langues ; « Rattacher » un e-mail sans pièce jointe à une demande existante (son texte en note), si le bureau le demande.
- **Plus tard** : mesurer la lecture sur de vrais bons (commande locale qui ne montre que des comptes, fichiers hors du dépôt), si les propositions se trompent au premier usage (revue technique, R17).
