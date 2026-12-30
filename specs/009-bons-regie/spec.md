# Feature Specification: Bons régie et demandes reçues

**Feature Branch**: `f3-bons-regie` (lot F3 du programme complet ; dossier `specs/009-bons-regie/`)

**Created**: 2026-12-18

**Status**: Spécifiée et planifiée ; construite sur la branche du lot (état réel : « Suites », en fin de document).

**Input**: Lot F3 du programme (`docs/plans/backlog.md`, section « F3 — Bons régie et demandes reçues ») : « plus de bon imprimé, photographié puis ressaisi (D-097) ». Contenu demandé : dépôt d'un PDF ou d'une photo (bureau et téléphone de la Direction) ; relève d'une boîte e-mail dédiée toutes les 5 minutes (pièces jointes, expéditeur, objet et date ; corps du message non gardé) ; texte des PDF lu pour proposer la régie, la référence du bon et l'adresse ; « Créer la demande » (formulaire de la V1 prérempli), « Rattacher à une demande » (bon arrivé après l'appel, B-78), « Classer sans suite » avec motif ; expéditeur retenu pour une régie ; même fichier reçu deux fois signalé ; notification au bureau (F2) ; effacement des bons sans suite après 90 jours. Critères d'acceptation du backlog : un bon PDF fictif devient une demande préremplie en moins d'une minute ; une photo de bon arrive sans extraction ; un même e-mail relevé deux fois ne crée qu'un bon ; un technicien reçoit 403 ; boîte non activée : la page dit comment l'activer ; le dépôt manuel marche sans elle.

Contexte : aujourd'hui, les régies envoient leurs bons de travail par e-mail (le plus souvent en PDF) ; le bureau les imprime, les photographie ou les ressaisit, puis crée la demande (B-01, B-57). Un bon arrive parfois après l'appel de la régie (B-78) : il est alors ajouté à la demande existante. La V1 sait déjà joindre un bon à une demande (pièce jointe « Bon de travail », réservée au bureau par défaut, D-020). Ce lot ajoute la boîte des bons reçus, leur lecture et leur transformation en demande. Décisions du lot : D-170 à D-179 (`docs/project/decisions.md`). Vocabulaire : « bon » = bon de travail (ou ordre de travail) d'une régie ; « bureau » = comptes Direction et Bureau ; « relève » = lecture automatique de la boîte e-mail dédiée.

## Clarifications

### Session 2026-12-18

Consigne de JP du 18.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est consigné comme décision « à valider au premier usage ».

- Q: Quelle bibliothèque lit le texte des PDF ? → A: pypdf (licence BSD, écrite en Python, maintenue, déjà épinglée et contrôlée par `pip-audit` dans les outils de test du dépôt) ; elle passe dans les dépendances de l'application. Elle tourne dans un processus à part, limité en mémoire, en temps et sans droit d'écrire un fichier, sur les 5 premières pages au plus : un PDF piégé ne peut ni bloquer ni faire tomber l'application (D-170).
- Q: Comment la boîte est-elle relevée ? → A: Par IMAP chiffré (TLS), en lecture seule : la boîte n'est jamais modifiée (ni lu, ni déplacé, ni effacé), les e-mails déjà vus sont reconnus à leur numéro (UID) et à leur identifiant. Toutes les 5 minutes, par une tâche du serveur qui lance la relève dans un conteneur éphémère de la version en service ; au plus 50 e-mails par passage et 300 par jour ; au premier passage, les 30 derniers jours seulement (D-171, D-179).
- Q: Que garde-t-on d'un e-mail ? → A: L'expéditeur (adresse et nom affiché), l'objet, la date et les pièces jointes PDF ou photo (JPEG, PNG, WebP). Jamais le corps du message. Un e-mail sans pièce jointe utilisable donne quand même une ligne « à lire dans la boîte des bons », avec la raison (aucune pièce jointe, type non lu, fichier trop grand, photo HEIC). Les petites images de moins de 15 ko (logos de signature) sont ignorées (D-172).
- Q: Comment la régie est-elle proposée ? → A: D'abord par l'expéditeur retenu (une régie déjà choisie pour cette adresse), puis par une régie du répertoire qui a la même adresse e-mail ou le même domaine (sauf les messageries publiques comme gmail.com ou bluewin.ch), puis par son nom écrit dans le texte du PDF. La référence du bon et l'adresse de l'immeuble sont cherchées dans le texte du PDF. Les photos ne sont pas lues (D-097 : trop d'erreurs). Le bureau vérifie et corrige toujours avant d'enregistrer (D-173).
- Q: Où va le bon une fois traité ? → A: Il devient la pièce jointe « Bon de travail » de la demande, réservée au bureau (D-020) ; une seule copie du fichier est gardée. La ligne du bon reste, avec le lien vers la demande, qui l'a traité et quand (D-174, D-177).
- Q: Peut-on revenir en arrière ? → A: Un bon classé sans suite peut être remis à traiter tant qu'il n'est pas effacé (90 jours). Un bon joint à une demande se retire depuis la fiche de la demande, comme toute pièce jointe (FR-028 de la V1) (D-174).
- Q: Le menu ? → A: « Bons régie / Demandes » ouvre « Bons reçus », premier onglet de la rubrique ; la pastille du menu compte les bons à traiter (D-097). Le nombre de demandes à planifier, qu'elle montrait depuis D-144, passe dans l'onglet « À planifier » (D-175).
- Q: Un même fichier reçu deux fois ? → A: Il est reçu quand même et signalé (« Déjà reçu le … »), avec un lien vers le premier ; un même e-mail relevé deux fois ne crée jamais un second bon (D-176).
- Q: Combien de temps garde-t-on les bons ? → A: Les bons classés sans suite sont effacés (ligne et fichier) 90 jours après leur classement, par la purge de nuit. Les bons traités restent avec leur demande (D-177).
- Q: Qui active la relève, et comment ? → A: JP crée la boîte, puis, sur le serveur, lance `fildeau intake-setup` : l'adresse et le serveur IMAP en arguments, le mot de passe saisi au clavier sans écho, essayé avant d'être gardé dans un fichier lisible par le seul compte d'exploitation. Personne d'autre ne le voit ; l'application web ne le reçoit jamais. La Direction voit dans « Paramètres », « Bons régie », si la relève est activée, son adresse et sa dernière relève (D-178).
- Q: Microsoft 365 ? → A: Si la messagerie du client est Microsoft 365, la relève par mot de passe est refusée par Microsoft : il faut une autorisation OAuth (application inscrite dans l'annuaire du client par son administrateur). Prévu au plan (connexion IMAP « XOAUTH2 »), pas construit dans ce lot : on ne peut pas l'essayer sans le compte du client. Une boîte chez un autre hébergeur, ou gratuite, marche sans cela (D-178, « Suites »).
- Q: La notification au bureau ? → A: Elle arrive avec le lot F2 (notifications) ; d'ici là, la pastille du menu montre les bons à traiter, sans notification inventée.

### Session 2026-12-19

- Q: La notification au bureau, que le lot F2 n'a pas livrée ? → A: Elle arrive à part (D-239, proposée par l'agent, à valider au premier usage) : à chaque réception (un dépôt, ou une relève de la boîte des bons avec tous ses e-mails), « Bon reçu » dans la cloche de chaque compte actif du bureau et de la Direction, sauf la personne qui a déposé ; elle ouvre « Bons reçus » ; vers l'appareil « Bon reçu » seulement (FR-031).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Le bureau dépose un bon PDF et crée la demande préremplie (Priority: P1)

Une personne du bureau reçoit un bon PDF d'une régie. Dans « Bons régie / Demandes », « Bons reçus », elle touche « Déposer un bon » et choisit le fichier. Fildeau lit le texte du PDF et propose la régie, la référence du bon et l'adresse. Elle ouvre le bon, touche « Créer la demande » : le formulaire de la V1 s'ouvre prérempli ; elle complète la description, corrige ce qui doit l'être et enregistre. La demande est créée avec le bon en pièce jointe, réservé au bureau.

**Why this priority**: c'est le but du lot : plus de ressaisie des bons.

**Independent Test**: sur une instance locale fictive, déposer un bon PDF fictif qui contient le nom d'une régie du répertoire, une référence et une adresse ; créer la demande ; vérifier les champs préremplis, la pièce jointe « Bon de travail » non visible par le technicien et l'état « Demande créée » du bon, en moins d'une minute.

**Acceptance Scenarios**:

1. **Given** un bon PDF fictif avec du texte, **When** le bureau le dépose, **Then** il apparaît dans « Bons reçus », à traiter, avec la régie, la référence et l'adresse proposées, et le dépôt est au journal.
2. **Given** ce bon, **When** le bureau touche « Créer la demande », **Then** le formulaire de la V1 s'ouvre avec la régie choisie, l'adresse (immeuble connu choisi, sinon saisie), la référence du bon et le bon affiché comme pièce jointe à venir ; rien n'est encore enregistré.
3. **Given** le formulaire prérempli complété, **When** il est enregistré, **Then** la demande est créée, le bon devient sa pièce jointe « Bon de travail » non visible par le technicien, le bon passe à « Demande créée » avec le lien vers la demande, l'expéditeur est retenu pour la régie choisie, et tout est au journal.
4. **Given** deux personnes qui créent la demande du même bon au même moment, **When** les deux enregistrent, **Then** une seule demande est créée ; l'autre personne lit que le bon vient d'être traité.
5. **Given** un PDF sans texte (scanné), **When** il est déposé, **Then** il est reçu sans proposition, avec la mention « PDF sans texte : rien n'a pu être lu ».

---

### User Story 2 - Les bons arrivent seuls par e-mail (Priority: P1)

Une fois la relève activée, les régies envoient (ou le client fait suivre) leurs bons à l'adresse dédiée. Toutes les 5 minutes, Fildeau relève la boîte : chaque PDF ou photo joint devient un bon à traiter, avec l'expéditeur, l'objet et la date de l'e-mail. Le corps du message n'est pas gardé.

**Why this priority**: les bons arrivent le plus souvent par e-mail ; c'est ce qui supprime vraiment la ressaisie.

**Independent Test**: avec une boîte simulée (serveur IMAP factice des tests), relever deux e-mails : l'un avec un PDF et le logo de la signature, l'autre sans pièce jointe ; relever une seconde fois : aucun nouveau bon.

**Acceptance Scenarios**:

1. **Given** un e-mail avec un bon PDF en pièce jointe, **When** la relève passe, **Then** un bon à traiter apparaît avec l'expéditeur, l'objet, la date et les propositions lues dans le PDF ; le corps du message n'est gardé nulle part.
2. **Given** le même e-mail relevé une seconde fois (relève relancée, boîte recréée), **When** la relève passe, **Then** aucun nouveau bon n'est créé.
3. **Given** un e-mail sans pièce jointe utilisable (texte seul, document Word, photo HEIC, fichier de plus de 20 Mo), **When** la relève passe, **Then** une ligne « à lire dans la boîte des bons » apparaît avec l'expéditeur, l'objet, la date et la raison.
4. **Given** un e-mail avec un PDF et une petite image de signature, **When** la relève passe, **Then** seul le PDF devient un bon.
5. **Given** une boîte injoignable ou un mot de passe refusé, **When** la relève passe, **Then** rien n'est perdu (les e-mails restent dans la boîte), l'état de la relève le dit dans « Paramètres » et, après une heure, un bandeau le dit dans « Bons reçus ».

---

### User Story 3 - Rattacher, classer sans suite, doublons (Priority: P2)

Un bon arrive après l'appel de la régie : la demande existe déjà. Le bureau ouvre le bon, touche « Rattacher à une demande », cherche la demande (numéro, adresse, demandeur) et l'y joint, avec sa référence. Un e-mail qui n'est pas un bon (publicité, réponse) est classé sans suite avec un motif. Un fichier déjà reçu est signalé.

**Why this priority**: sans cela, la boîte se remplit de bons impossibles à traiter.

**Independent Test**: rattacher un bon à une demande existante, puis classer un autre bon sans suite, le remettre à traiter, le reclasser ; déposer deux fois le même fichier.

**Acceptance Scenarios**:

1. **Given** un bon à traiter et une demande existante, **When** le bureau le rattache à cette demande, **Then** le bon devient sa pièce jointe « Bon de travail » (non visible par le technicien), la référence saisie remplace la référence vide ou différente (au journal), et le bon passe à « Rattaché ».
2. **Given** la page « Rattacher », **When** elle s'ouvre, **Then** elle propose d'abord les demandes du même immeuble ou de la même régie, et permet de chercher par numéro, adresse ou demandeur.
3. **Given** un bon à traiter, **When** le bureau le classe sans suite avec un motif, **Then** il quitte la liste à traiter, le motif et l'auteur sont gardés et au journal ; **When** il est remis à traiter, **Then** il revient dans la liste.
4. **Given** un fichier déjà reçu (même contenu), **When** il arrive à nouveau, **Then** il est reçu et marqué « Déjà reçu le … », avec un lien vers le premier.
5. **Given** un bon classé sans suite depuis plus de 90 jours, **When** la purge de nuit passe, **Then** la ligne et le fichier sont effacés, et le nombre effacé est au journal.

---

### User Story 4 - La Direction dépose la photo d'un bon depuis son téléphone (Priority: P2)

Un bon papier est remis sur un chantier. Depuis son téléphone, la Direction ouvre « Bons reçus », touche « Déposer un bon » et prend la photo (ou la choisit dans ses photos). Le bon arrive sans lecture du texte ; le bureau le traite ensuite.

**Why this priority**: c'est le seul moyen pour un bon papier ; le backlog le demande au téléphone.

**Independent Test**: au téléphone (390 × 844), déposer une photo JPEG fictive : elle arrive réduite, sans métadonnées (position GPS), sans proposition ; la page n'a aucun défilement horizontal.

**Acceptance Scenarios**:

1. **Given** le téléphone de la Direction, **When** une photo de bon est déposée, **Then** elle arrive comme bon à traiter, réduite et réenregistrée sans ses métadonnées (comme les photos du terrain, D-038), avec la mention « Photo : aucune lecture du texte ».
2. **Given** une photo HEIC de l'iPhone, **When** elle est déposée, **Then** elle est refusée avec le message de la V1 qui dit quoi faire.

---

### User Story 5 - La Direction voit l'état de la relève ; JP l'active (Priority: P2)

Dans « Paramètres », un onglet « Bons régie » dit si la relève par e-mail est activée. Non activée : la page explique comment l'activer et rappelle que le dépôt manuel marche déjà. Activée : l'adresse à donner aux régies, la dernière relève et le nombre de bons reçus. En panne : depuis quand et quoi faire. JP active la relève sur le serveur sans que le mot de passe passe par une conversation, l'application web ou le dépôt.

**Why this priority**: c'est le critère « boîte non activée : la page dit comment l'activer » ; sans activation, seul le dépôt manuel marche.

**Independent Test**: sans relève, la page dit « pas activée » et comment l'activer ; après une relève simulée réussie, elle montre l'adresse et l'heure ; après un mot de passe refusé, elle le dit.

**Acceptance Scenarios**:

1. **Given** une relève jamais lancée, **When** la Direction ouvre « Paramètres », « Bons régie », **Then** la page dit que la relève n'est pas activée, comment l'activer (boîte dédiée, commande du serveur, renvoi des bons) et que le dépôt manuel marche déjà.
2. **Given** une relève qui a réussi, **When** la page s'ouvre, **Then** elle montre l'adresse de la boîte, l'heure de la dernière relève et le nombre de bons reçus par e-mail ces 30 derniers jours.
3. **Given** une relève en échec (mot de passe refusé, serveur injoignable), **When** la page s'ouvre, **Then** elle dit depuis quand, la raison en mots simples et quoi faire.
4. **Given** le serveur, **When** JP lance `fildeau intake-setup` avec l'adresse et le serveur et saisit le mot de passe, **Then** la connexion est essayée avant que rien ne soit gardé ; un mot de passe refusé n'est pas gardé ; accepté, il est gardé dans un fichier lisible par le seul compte d'exploitation, jamais affiché ni journalisé.

---

### User Story 6 - Le nombre à traiter, et rien pour les techniciens (Priority: P3)

Le menu du bureau montre le nombre de bons à traiter. Les techniciens n'ont aucun accès aux bons.

**Why this priority**: le nombre fait venir le bureau au bon endroit ; le refus aux techniciens suit D-020 et D-031.

**Independent Test**: avec 3 bons à traiter, la pastille du menu montre 3 ; un technicien reçoit 403 sur chaque adresse de la rubrique, fichiers compris.

**Acceptance Scenarios**:

1. **Given** 3 bons à traiter, **When** le bureau ouvre une page, **Then** la pastille de « Bons régie / Demandes » montre 3, l'onglet « Bons reçus » aussi, et l'onglet « À planifier » montre le nombre de demandes à planifier.
2. **Given** un compte Technicien, **When** il ouvre une adresse des bons (liste, fiche, fichier, dépôt, actions, état de la relève), **Then** il reçoit 403, sans rien voir ni modifier.

---

### Edge Cases

- PDF piégé : bombe de décompression, boucle d'objets, milliers de pages, faux PDF (`%PDF-` puis autre chose), PDF chiffré : le bon est reçu (c'est un fichier ordinaire), la lecture s'arrête dans sa limite (15 s, mémoire limitée, 5 pages) et le bon dit « PDF illisible : rien n'a pu être lu ».
- Nom de fichier piégé (chemin, caractères de contrôle, très long, extension trompeuse) : nom affiché assaini ; fichier enregistré sous un nom tiré au hasard dans le dossier des bons ; extension tirée du contenu reconnu (pour un e-mail, l'extension fausse est remplacée ; au dépôt, refusée comme en V1).
- En-têtes d'e-mail piégés (encodages, caractères de contrôle, objet de 10 000 caractères, adresse invalide) : texte décodé, nettoyé et coupé ; une adresse invalide reste vide ; une date invalide ou peu plausible (avant le 1.1.2000, ou plus d'un jour après la relève) donne « Date inconnue », et le bon arrive quand même (D-553).
- E-mail que Fildeau ne sait pas lire, ou que la boîte refuse seul : ligne « à lire dans la boîte des bons » tout de suite, et les e-mails suivants arrivent dans la même relève (D-553). Une panne (réseau, boîte, disque, base) arrête la relève : l'e-mail est relu au passage suivant, trois fois au plus.
- E-mail de 30 Mo ou plus : non téléchargé ; ligne « à lire dans la boîte des bons » (« message trop grand »).
- Plus de 10 pièces jointes dans un e-mail : les 10 premières seulement ; la ligne le dit.
- Image géante ou bombe de décompression : refusée comme les photos du terrain (plafonds par format, D-065).
- Expéditeur usurpé (adresse « De » falsifiée) : l'expéditeur n'est qu'une indication ; la régie proposée est toujours vérifiée par le bureau ; aucun droit n'en dépend.
- Pluie d'e-mails (pourriel) : au plus 50 par relève et 300 par jour ; au-delà, la relève s'arrête jusqu'au lendemain et le dit dans « Paramètres ».
- Bon traité pendant qu'un autre écran le montre encore : l'action suivante dit « Ce bon a déjà été traité » sans rien changer.
- Bon dont le fichier a disparu du disque (restauration partielle) : la fiche le dit ; « Classer sans suite » reste possible.
- Régie proposée retirée du répertoire entre-temps : la proposition disparaît, sans erreur.
- Relève et mise en ligne en même temps : la relève utilise la version en service ; les migrations restent compatibles (D-071).
- Boîte recréée (numéro UIDVALIDITY changé) : tout est relu, mais aucun e-mail déjà reçu ne recrée de bon.
- Téléphone : dépôt d'une photo prise sur le moment ou choisie ; aucune page de la rubrique ne défile à l'horizontale.

## Requirements *(mandatory)*

### Functional Requirements

**Réception**

- **FR-001**: Le bureau (Direction et Bureau) DOIT pouvoir déposer un ou plusieurs bons (10 au plus par envoi), PDF ou photo JPEG, PNG ou WebP de 20 Mo au plus chacun, depuis l'ordinateur ou le téléphone ; chaque fichier devient un bon à traiter.
- **FR-002**: Chaque fichier DOIT être contrôlé comme les pièces jointes de la V1 (type reconnu sur le contenu, taille, nom assaini, nom d'enregistrement tiré au hasard) ; une photo DOIT être réduite et réenregistrée sans métadonnées comme les photos du terrain (D-038, D-065).
- **FR-003**: Une fois activée, la relève DOIT lire la boîte dédiée toutes les 5 minutes, par IMAP sur TLS (certificat vérifié), en lecture seule : aucun e-mail n'est marqué, déplacé ni effacé.
- **FR-004**: Pour chaque e-mail nouveau, la relève DOIT garder l'adresse et le nom de l'expéditeur, l'objet et la date, et créer un bon par pièce jointe PDF ou photo admise (10 au plus) ; elle NE DOIT jamais garder le corps du message. *(Complétée par la spéc. 026, D-444 à D-447 : le corps est lu pour les propositions et gardé pour un bon sans fichier seulement.)*
- **FR-005**: Un e-mail sans pièce jointe utilisable DOIT donner une ligne à traiter sans fichier, avec la raison (aucune pièce jointe, type non lu, trop grand, photo HEIC, plus de 10 pièces) ; les images de moins de 15 ko DOIVENT être ignorées (logos de signature). *(Complétée par la spéc. 026, D-445 : cette ligne est un bon à traiter, avec son texte, que « Créer la demande » reprend.)*
- **FR-006**: Un même e-mail (même identifiant de message, ou même numéro dans la même boîte) relevé plusieurs fois NE DOIT créer ses bons qu'une fois, y compris si deux relèves se chevauchent.
- **FR-007**: La relève DOIT se limiter à 50 e-mails par passage, 300 par jour, 30 Mo par e-mail ; au premier passage, aux 30 derniers jours.
- **FR-008**: Chaque réception (dépôt ou relève) DOIT être journalisée sans contenu du bon : source, nom du fichier, auteur du dépôt.

**Lecture et propositions**

- **FR-009**: Le texte d'un PDF DOIT être lu dans un processus à part, limité à 15 secondes, à une mémoire bornée et sans droit d'écrire un fichier, sur les 5 premières pages ; un échec NE DOIT jamais empêcher la réception du bon.
- **FR-010**: Fildeau DOIT proposer la régie : d'abord celle retenue pour l'expéditeur, puis une régie du répertoire de même adresse e-mail ou de même domaine (hors messageries publiques), puis une régie dont le nom figure dans le texte du PDF.
- **FR-011**: Fildeau DOIT proposer la référence du bon et l'adresse de l'immeuble lues dans le texte du PDF (l'adresse de l'immeuble avant celle de la régie) ; un immeuble connu DOIT être reconnu par sa clé normalisée.
- **FR-012**: Une photo NE DOIT pas être lue (aucune reconnaissance de texte) ; le bon le dit.
- **FR-013**: Le texte lu NE DOIT pas être conservé : seules les propositions le sont. *(Complétée par la spéc. 026, D-446 : exception, le texte d'un bon sans fichier jusqu'à son traitement.)*

**Traitement**

- **FR-014**: « Bons reçus » DOIT lister les bons à traiter (les plus anciens d'abord), avec un filtre « Traités » et « Sans suite », une recherche (expéditeur, objet, nom du fichier, référence, adresse) et 50 lignes par page.
- **FR-015**: La fiche d'un bon DOIT montrer le fichier (photo affichée, PDF à ouvrir), sa provenance (dépôt et auteur, ou e-mail avec expéditeur, objet et date), les propositions, le doublon éventuel et les actions possibles.
- **FR-016**: « Créer la demande » DOIT ouvrir le formulaire de la V1 prérempli (régie, immeuble ou adresse, référence) ; à l'enregistrement, la demande DOIT être créée avec le bon en pièce jointe « Bon de travail » non visible par le technicien (D-020), le bon DOIT passer à « Demande créée » et l'expéditeur DOIT être retenu pour la régie choisie, en une seule transaction.
- **FR-017**: « Rattacher à une demande » DOIT permettre de chercher une demande (numéro, adresse, demandeur ; d'abord celles du même immeuble ou de la même régie), de la choisir et de saisir la référence du bon ; le bon DOIT devenir sa pièce jointe « Bon de travail » et passer à « Rattaché ».
- **FR-018**: « Classer sans suite » DOIT exiger un motif ; « Remettre à traiter » DOIT ramener un bon classé sans suite dans la liste à traiter.
- **FR-018a** (D-867, retour du client) : « Supprimer », corbeille de chaque ligne « À traiter », DOIT demander une confirmation (nom, date et provenance du bon, caractère définitif, rappel de « Classer sans suite »), puis effacer le bon, les photos reçues avec lui et leurs fichiers, et ramener à la même liste. Un bon déjà traité ou déjà supprimé NE DOIT rien changer et le dit. L'e-mail d'un bon supprimé NE DOIT PAS le ramener à une autre relève.
- **FR-019**: Un bon NE DOIT être traité qu'une fois : chaque action DOIT vérifier, sous verrou, qu'il est encore à traiter (ou sans suite pour « Remettre à traiter »).
- **FR-020**: Un fichier dont le contenu a déjà été reçu DOIT être signalé (« Déjà reçu le … », lien vers le premier), jamais refusé.
- **FR-021**: Chaque action (demande créée, rattachement, classement, remise à traiter, suppression) DOIT être journalisée avec l'auteur.

**Conservation**

- **FR-022**: Un bon traité NE DOIT garder qu'une copie du fichier : celle de la pièce jointe de la demande.
- **FR-023**: Les bons classés sans suite DOIVENT être effacés (ligne et fichier) 90 jours après leur classement, par la purge de nuit, avec le nombre effacé au journal.

**Relève : activation et état**

- **FR-024**: Le mot de passe de la boîte DOIT être saisi par JP sur le serveur (commande `fildeau intake-setup`, sans écho), essayé avant d'être gardé, gardé dans un fichier lisible par le seul compte d'exploitation, transmis au seul conteneur de la relève ; il NE DOIT jamais apparaître dans le dépôt, l'application web, une adresse, un journal ou un message d'erreur.
- **FR-025**: « Paramètres », « Bons régie » (Direction seulement) DOIT dire si la relève est activée ; sinon comment l'activer ; activée : l'adresse, la dernière relève réussie, le nombre de bons reçus par e-mail sur 30 jours ; en panne : depuis quand, la raison en mots simples et quoi faire.
- **FR-026**: « Bons reçus » DOIT afficher un bandeau quand la relève est en panne depuis plus d'une heure.
- **FR-027**: Le dépôt manuel DOIT marcher sans la relève.

**Menu, droits, accessibilité**

- **FR-028**: « Bons régie / Demandes » DOIT ouvrir « Bons reçus » ; la pastille du menu DOIT compter les bons à traiter ; les onglets « Bons reçus » et « À planifier » DOIVENT montrer leur nombre.
- **FR-029**: Toutes les pages et fichiers des bons DOIVENT être réservés au bureau (403 pour un technicien, contrôle côté serveur) ; « Paramètres », « Bons régie » à la Direction.
- **FR-030**: Les nouvelles pages DOIVENT suivre le système de design (rangées en cartes, pastilles, boutons de la partie C1 du look), au bureau et au téléphone (aucun défilement horizontal, cibles de 44 px), avec des libellés, des messages d'erreur liés aux champs et une alternative textuelle aux images.
- **FR-031** (19.12.2026, D-239) : Chaque réception (un dépôt, ou une relève de la boîte des bons avec tous ses e-mails : une seule notification par passage, même pour les 50 e-mails d'un passage de la première relève) DOIT prévenir chaque compte actif du bureau et de la Direction, sauf la personne qui a déposé, par une notification « Bon reçu » : « Bon déposé par Lou L. », « 3 bons reçus par e-mail », « Bon reçu par e-mail, à vérifier » (ligne sans fichier : e-mail sans pièce jointe utilisable), « 3 bons reçus par e-mail, dont 1 à vérifier » (pièce jointe écartée à côté de bons, FR-005) ; elle DOIT ouvrir « Bons reçus » et n'envoyer à l'appareil que « Bon reçu » (ni expéditeur, ni objet, ni nom de fichier) ; jamais aux techniciens ; une réception annulée ne prévient personne, et une erreur de notification n'empêche jamais l'enregistrement du bon.
- **FR-032** (30.12.2026, D-870, retour du client) : La fiche d'un bon DOIT avoir une carte « Contact avec le client », enregistrée par un seul bouton, quel que soit l'état du bon : deux cases indépendantes, « Contact sans réponse le » et « Message laissé le », chacune avec sa date, et une « Note » libre (2 000 caractères). Tout est facultatif. Cocher propose la date du jour (heure suisse), modifiable, sans script ; décocher efface la date ; une case cochée sans date et une date à venir sont refusées, la saisie reste à l'écran. Une seule date de chaque sorte, la dernière : pas d'historique des appels.
- **FR-033** (D-870) : La liste des bons DOIT dire ces dates en peu de mots (« Sans réponse le 29.12 · Message laissé le 30.12 · Note » ; l'année si ce n'est pas celle en cours), sans le texte de la note. La fiche de l'intervention DOIT montrer au bureau ce qui est rempli sur chacun de ses bons, avec « Modifier » vers le bon, même si le fichier du bon en a été retiré ; rien n'est recopié sur l'intervention. La recherche ne lit pas la note.
- **FR-034** (D-870) : Cette carte est réservée au bureau et à la Direction. Un technicien ou un sous-traitant NE DOIT voir ni la carte, ni les dates, ni la note, sur aucune page (la note peut porter un prix). Deux personnes qui l'enregistrent en même temps NE DOIVENT PAS s'écraser en silence : la seconde est avertie (D-661).
- **FR-035** (D-870) : Conservation : contrairement au texte de l'e-mail et aux propositions personnelles (D-446), ces champs NE s'effacent PAS au traitement du bon, parce que la fiche de l'intervention les montre ; ils suivent le bon. « Détacher ce bon », « Classer sans suite » et « Remettre à traiter » les gardent sur le bon (détaché, il ne les montre plus sur l'intervention). « Supprimer » et la purge des bons sans suite (90 jours) les effacent avec lui. Un e-mail qui porte plusieurs demandes (D-752) : chaque demande sortie de lui en prend une copie, seule exception, car elle devient un bon à elle.

### Key Entities

- **Bon reçu** : source (dépôt ou e-mail), date de réception ; fichier (nom affiché, type, taille, empreinte) ou raison d'une ligne sans fichier ; pour un e-mail : expéditeur, nom affiché, objet, date, clé du message ; auteur du dépôt ; lecture du texte (lu, sans texte, illisible, photo) et propositions (régie, référence, adresse, immeuble) ; état (à traiter, demande créée, rattaché, sans suite) ; demande et pièce jointe produites ; motif, date et auteur du traitement.
- **Expéditeur retenu** : une adresse e-mail et la régie choisie pour elle, mise à jour à chaque demande créée depuis un bon de cette adresse.
- **État de la relève** : adresse de la boîte, numéro de la boîte (UIDVALIDITY) et dernier numéro relevé, dates de la dernière relève et de la dernière réussite, panne en cours et depuis quand. Écrit par la relève seulement.
- **Pièce jointe** (V1) : le bon traité y devient « Bon de travail », réservé au bureau.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Un bon PDF fictif déposé devient une demande préremplie (régie, adresse, référence) enregistrée en moins d'une minute (parcours E2E chronométré).
- **SC-002**: Une photo de bon arrive sans extraction, réduite et sans métadonnées (tests).
- **SC-003**: Un même e-mail relevé deux fois, ou par deux relèves en même temps, ne crée qu'un bon (tests sur la boîte simulée).
- **SC-004**: Un technicien reçoit 403 sur 100 % des adresses de la rubrique (inventaire des routes et tests négatifs).
- **SC-005**: Boîte non activée : la page dit comment l'activer ; le dépôt manuel marche sans elle (tests).
- **SC-006**: Aucun fichier piégé de la série de tests (bombe de décompression, boucle, milliers de pages, faux PDF, PDF chiffré, image géante, nom piégé) ne bloque une requête plus de 20 secondes ni n'écrit hors du dossier des bons ; chacun est reçu sans proposition ou refusé avec un message.
- **SC-007**: Aucun corps d'e-mail, mot de passe ni texte de bon n'apparaît dans les journaux capturés pendant les tests de la relève et du dépôt.
- **SC-008**: Les nouvelles pages passent l'analyse d'accessibilité automatique (axe) sans violation, au téléphone (390 × 844) et au bureau (1280 × 800), sans défilement horizontal.
- **SC-009**: Suite complète et parcours E2E verts ; migration compatible avec la version en service (D-071).

## Assumptions

- Les bons des régies arrivent surtout en PDF avec du texte ; un PDF scanné (image seule) est reçu sans proposition, comme une photo.
- Les régies écrivent l'adresse en format suisse (« Rue du Rhône 10 », « 1204 Genève ») ; une adresse écrite autrement n'est simplement pas proposée.
- La boîte dédiée accepte IMAP avec un mot de passe (ou un mot de passe d'application) ; Microsoft 365 demande OAuth (« Suites »).
- Le bureau garde l'accès à la boîte par sa messagerie (webmail) pour lire un e-mail sans pièce jointe utilisable.
- Les notifications (F2) n'existent pas encore : la pastille du menu suffit en attendant.
- Les données sont fictives sur l'instance locale ; le dev partagé reçoit les vrais bons après l'activation par JP.

## Suites

État réel à la fin du lot : voir `docs/plans/current.md`, section « Bons régie et demandes reçues ».

- **Plus tard** : relève Microsoft 365 par OAuth (XOAUTH2, application inscrite par l'administrateur du client) ; lecture des photos (reconnaissance de texte) à revoir sur de vrais bons (D-097) ; signaler un expéditeur dont l'authenticité n'est pas confirmée (en-tête `Authentication-Results` ajouté par la boîte : SPF, DKIM, DMARC), une fois le fournisseur de la boîte connu (revue technique du plan, TODO D17).
