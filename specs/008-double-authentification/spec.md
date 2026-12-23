# Feature Specification: Double authentification

**Feature Branch**: `t2-double-authentification` (lot T2 du programme complet ; dossier `specs/008-double-authentification/`)

**Created**: 2026-12-18

**Status**: Spécifiée et planifiée ; construite sur la branche du lot (état réel : « Suites », en fin de document).

**Input**: Lot T2 du programme (`docs/plans/backlog.md`, section « T2 — Double authentification ») : « un mot de passe volé ou deviné ne suffit plus (D-063, D-114) ». Contenu demandé : code d'une application d'authentification (TOTP), obligatoire pour la Direction et le Bureau (7 jours pour s'équiper), proposé aux techniciens ; code QR affiché par le serveur ; dix codes de secours à usage unique ; appareil reconnu 30 jours ; réinitialisation par la Direction, au journal ; limites d'essais comme pour le mot de passe ; choix vide « --------- » du rôle retiré.

Contexte : depuis la V1, la connexion se fait par identifiant et mot de passe, avec des limites d'essais par compte, par adresse et un cookie d'appareil (T111). La double authentification manquait : c'était le principal risque moyen accepté pour l'essai (D-063, TM-001 du modèle de menaces), à traiter avant la production. Décisions de ce lot : D-160 à D-169 (`docs/project/decisions.md`). Vocabulaire : « comptes du bureau » = Direction et Bureau ; « application d'authentification » = une application du téléphone qui affiche un code à 6 chiffres renouvelé toutes les 30 secondes (Google Authenticator, Microsoft Authenticator, le gestionnaire de mots de passe de l'iPhone, etc.).

## Clarifications

### Session 2026-12-18

Consigne de JP du 18.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est consigné comme décision « à valider au premier usage ».

- Q: Quand commencent les 7 jours pour s'équiper ? → A: À la première connexion par mot de passe d'un compte du bureau après la mise en ligne (ou après une réinitialisation par la Direction), comme le dit D-114 (« mise en place à la connexion suivante »). Une personne absente une semaine n'est donc pas bloquée à son retour sans avoir été prévenue (D-162).
- Q: Que veut dire « refusé » passé le délai ? → A: Une nouvelle connexion par mot de passe d'un compte du bureau sans application est refusée, avec un message qui dit de demander à la Direction de rouvrir l'accès ; un mot de passe volé ne peut donc plus servir à installer une application à la place de la personne. Une session déjà ouverte par la personne pendant le délai n'est pas coupée : elle ne donne plus accès qu'à l'activation (comme le mot de passe provisoire à changer) (D-162).
- Q: Et si personne d'autre ne peut rouvrir l'accès ? → A: La seule personne de la Direction n'est jamais dehors : après son mot de passe, elle arrive sur l'activation, et rien d'autre ne s'ouvre avant (D-720, recette du 22.12.2026).
- Q: Comment la personne est-elle prévenue ? → A: Par un message à la connexion et une fois par jour pendant le délai (date limite, où activer, ce qui arrive après), qui reste à l'accueil jusqu'à l'activation (D-720 ; à la Direction, la première ligne de « À faire pour démarrer » en tient lieu, D-725) ; la rubrique « Double authentification » est dans « Profil ». Pas de page imposée à la connexion pendant le délai : la personne arrive là où elle allait (D-162).
- Q: Les sessions ouvertes avant la mise en ligne ? → A: Elles continuent : une mise en ligne ne déconnecte personne (D-071). Leur délai de 7 jours part de leur première requête après la mise en ligne, comme à une connexion (converge : une session vit jusqu'à 30 jours après la connexion ; sans cela, un compte du bureau pourrait y travailler tout ce temps sans double authentification ni rappel) ; la Direction peut fermer les sessions d'un compte pour imposer la double authentification tout de suite (D-162).
- Q: Combien d'essais de code ? → A: 5 codes faux, puis 15 minutes d'attente ; chaque code faux suivant double l'attente (30 minutes, 1 heure…, 24 heures au plus). Compté par compte, quel que soit l'appareil ou l'adresse, codes de secours compris ; remis à zéro par un code juste ou par une réinitialisation (D-165).
- Q: Les codes de secours ? → A: 10 codes de 10 caractères (sans les caractères qu'on confond : 0, O, 1, I, L, U), montrés une seule fois, chacun utilisable une seule fois ; de nouveaux codes remplacent tous les anciens, après confirmation par un code (D-163).
- Q: « Appareil reconnu 30 jours » ? → A: Une case à cocher sous le code, non cochée par défaut (« seulement sur un appareil personnel ») ; ce navigateur ne demande plus de code pour ce compte pendant 30 jours ; le mot de passe reste demandé. Annulé par une nouvelle application, une réinitialisation, la fermeture des sessions ou la désactivation du compte (D-164).
- Q: Qui réinitialise et que fait la réinitialisation ? → A: La Direction, depuis la fiche du compte, jamais pour son propre compte (elle passe par « Profil ») ; l'application, les codes de secours et les appareils reconnus sont effacés, les sessions fermées ; un nouveau délai de 7 jours commence à la connexion suivante. En secours (dernier compte Direction bloqué), JP lance une commande sur le serveur. Tout est au journal (D-166).
- Q: Changer de téléphone ? → A: La personne le fait seule depuis « Profil », après un code de son application actuelle ou un code de secours ; la nouvelle application remplace l'ancienne seulement après un code juste ; les codes de secours restent valables (D-167). Un technicien qui veut arrêter la double authentification le demande à la Direction (réinitialisation).
- Q: Où garder les secrets ? → A: Les secrets des applications sont chiffrés dans la base avec une clé dérivée de la clé secrète Django existante : aucun nouveau secret pour JP ; une copie de la base ne suffit pas pour fabriquer des codes. Les codes de secours ne sont gardés que sous forme d'empreinte (D-161).
- Q: Quelles bibliothèques ? → A: pyotp pour les codes (RFC 6238), cryptography pour le chiffrement, l'encodeur QR de ReportLab (déjà présent) pour le code QR ; versions épinglées, licences et provenance vérifiées (D-160).
- Q: Le rôle à la création d'un compte ? → A: Plus de choix vide ; « Technicien », le rôle qui a le moins de droits, est proposé par défaut (D-168).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Une personne du bureau active sa double authentification (Priority: P1)

À sa connexion suivante, une personne de la Direction ou du Bureau lit qu'elle doit activer la double authentification avant une date (7 jours). Dans « Profil », « Double authentification », elle scanne le code QR avec l'application de son téléphone (ou touche « Ajouter à l'application » si elle est sur ce téléphone, ou recopie la clé), saisit le code à 6 chiffres affiché, puis note ses 10 codes de secours. Passé la date, un compte du bureau sans application ne peut plus se connecter.

**Why this priority**: c'est le but du lot : un mot de passe volé ne suffit plus pour les comptes qui voient tout (demandes, facturation, comptes).

**Independent Test**: sur une instance locale fictive, créer un compte Bureau, se connecter, suivre le message jusqu'à l'activation, puis se déconnecter et se reconnecter : le code est demandé. Avec une date limite passée, la connexion par mot de passe seul est refusée.

**Acceptance Scenarios**:

1. **Given** un compte Bureau sans application qui se connecte pour la première fois depuis la mise en ligne, **When** le mot de passe est juste, **Then** la personne arrive sur la page demandée, avec un message « … avant le <date dans 7 jours> … », et la date limite est notée au journal.
2. **Given** la page « Double authentification » d'un compte sans application, **When** elle s'affiche, **Then** elle montre un code QR produit par le serveur, la clé en clair à recopier, un lien « Ajouter à l'application » et un champ pour le code ; recharger la page garde le même code QR.
3. **Given** le code QR affiché, **When** la personne saisit le code juste de son application, **Then** la double authentification est active, 10 codes de secours s'affichent une seule fois, et l'activation est au journal ; **When** le code est faux, **Then** rien n'est activé et un message dit quoi vérifier (l'heure du téléphone).
4. **Given** un compte Bureau sans application dont la date limite est passée, **When** son mot de passe juste est saisi, **Then** la connexion est refusée avec « Demandez à la Direction de la réinitialiser », et le refus est au journal ; de même pour une personne de la Direction, si une autre peut réinitialiser la sienne.
   **Given** la seule personne de la Direction, date limite passée, **When** son mot de passe juste est saisi, **Then** elle arrive sur l'activation, aucune autre page ne s'ouvre avant le code juste, et le journal le note ; **When** le mot de passe est faux, **Then** la page est celle d'un compte qui n'existe pas (D-720).
5. **Given** une session ouverte pendant le délai, **When** la date limite passe, **Then** toute page renvoie vers l'activation (seules l'activation, le changement de mot de passe et la déconnexion restent permises ; le logo de l'en-tête s'affiche), jusqu'à l'activation.

---

### User Story 2 - Se connecter avec un code (Priority: P1)

Une personne dont la double authentification est active saisit son mot de passe, puis le code à 6 chiffres de son application. Sur son appareil personnel, elle peut cocher « Ne plus demander de code sur cet appareil pendant 30 jours ».

**Why this priority**: sans cette étape, l'activation ne protège rien.

**Independent Test**: un compte avec application : mot de passe juste puis code juste ouvre la session ; un code faux est refusé ; le même code ne sert pas deux fois ; après 5 codes faux, il faut attendre 15 minutes.

**Acceptance Scenarios**:

1. **Given** une application active, **When** le mot de passe est juste, **Then** la page « Code de vérification » s'affiche et la session n'est pas encore ouverte (aucune page de l'application n'est accessible).
2. **Given** la page du code, **When** le code juste est saisi, **Then** la session s'ouvre et la personne arrive sur la page demandée au départ (adresse du site seulement).
3. **Given** un code déjà accepté pour ce compte, **When** il est saisi de nouveau dans les mêmes 30 secondes, **Then** il est refusé (et la tentative est au journal).
4. **Given** 5 codes faux de suite pour un compte, **When** un sixième essai arrive, même juste et depuis un autre appareil, **Then** il est refusé sans être examiné, avec l'heure à laquelle réessayer (réponse 429) ; 15 minutes après le dernier code faux, un code juste ouvre la session et remet le compteur à zéro.
5. **Given** la case « Ne plus demander de code sur cet appareil pendant 30 jours » cochée lors d'une connexion, **When** la personne se reconnecte depuis ce navigateur dans les 30 jours, **Then** seul le mot de passe est demandé ; **When** la Direction a fermé ses sessions, réinitialisé sa double authentification, ou que la personne a changé de téléphone, **Then** le code est de nouveau demandé.
6. **Given** la page du code laissée plus de 10 minutes, **When** un code est saisi, **Then** la personne doit recommencer la connexion.

---

### User Story 3 - Utiliser un code de secours, en refaire, changer de téléphone (Priority: P2)

Sans son téléphone, la personne choisit « Utiliser un code de secours » et saisit un de ses 10 codes. Chaque code ne sert qu'une fois ; on lui dit combien il en reste. Depuis « Profil », elle peut obtenir 10 nouveaux codes ou installer l'application sur un nouveau téléphone, après avoir donné un code.

**Why this priority**: évite de bloquer quelqu'un qui a oublié ou perdu son téléphone, sans affaiblir la protection.

**Independent Test**: se connecter avec un code de secours (accepté, « il vous en reste 9 »), puis réessayer le même code (refusé) ; générer de nouveaux codes : un ancien code non utilisé est refusé.

**Acceptance Scenarios**:

1. **Given** un code de secours jamais utilisé, **When** il est saisi à la connexion (majuscules ou minuscules, avec ou sans tiret), **Then** la session s'ouvre, le code est marqué utilisé, l'usage est au journal et un message dit combien il en reste (avec une invitation à en refaire s'il en reste 2 ou moins).
2. **Given** un code de secours déjà utilisé, **When** il est saisi, **Then** il est refusé et compté comme un code faux ; **When** deux connexions envoient en même temps le même code, **Then** une seule l'accepte.
3. **Given** « Nouveaux codes de secours », **When** la personne confirme par un code puis valide, **Then** 10 nouveaux codes s'affichent une fois et tous les anciens cessent de fonctionner (journal).
4. **Given** « Changer de téléphone », **When** la personne a donné un code de son application actuelle ou un code de secours, puis le code juste de la nouvelle application, **Then** seule la nouvelle application fonctionne, les appareils reconnus sont oubliés, les codes de secours restent valables (journal) ; tant que la nouvelle application n'est pas confirmée, l'ancienne fonctionne toujours.

---

### User Story 4 - La Direction réinitialise la double authentification d'un compte (Priority: P2)

Une personne a perdu son téléphone et ses codes, ou a laissé passer la date limite : la Direction ouvre la fiche du compte, « Réinitialiser la double authentification », et confirme.

**Why this priority**: c'est la seule issue quand les deux moyens sont perdus ; elle doit rester rare, tracée et réservée à la Direction.

**Independent Test**: depuis la fiche d'un compte Bureau actif, réinitialiser : le compte se reconnecte avec son seul mot de passe et a de nouveau 7 jours ; l'entrée du journal nomme l'auteur et le compte.

**Acceptance Scenarios**:

1. **Given** la fiche d'un compte, **When** la Direction confirme la réinitialisation, **Then** l'application, les codes de secours et les appareils reconnus du compte sont effacés, ses sessions sont fermées, un nouveau délai de 7 jours commencera à sa connexion suivante, et le journal note l'auteur, le compte et la date.
2. **Given** un compte Bureau ou Technicien, **When** il demande la page de réinitialisation, **Then** il est refusé (403) ; **Given** la Direction sur son propre compte, **Then** la réinitialisation est refusée avec un renvoi vers « Profil ».
3. **Given** le seul compte Direction bloqué, **When** JP lance la commande de réinitialisation sur le serveur, **Then** le résultat est le même, au journal sans auteur (« commande du serveur »).
4. **Given** la fiche ou la liste des comptes, **When** la Direction la lit, **Then** l'état de la double authentification de chaque compte est visible (active depuis telle date et codes restants, à activer avant telle date, délai dépassé, pas encore demandée, facultative).

---

### User Story 5 - Un technicien choisit la double authentification (Priority: P3)

La double authentification est proposée aux techniciens dans « Profil », sans date limite. S'ils l'activent, elle fonctionne comme pour le bureau.

**Why this priority**: protège les comptes qui le souhaitent sans gêner ceux qui n'ont pas de téléphone adapté.

**Independent Test**: un technicien sans application se connecte comme avant, sans message ; il l'active dans « Profil » ; à la connexion suivante, le code est demandé.

**Acceptance Scenarios**:

1. **Given** un technicien sans application, **When** il se connecte, **Then** aucun message ni date limite ; « Profil » montre « Double authentification (facultative) ».
2. **Given** un technicien qui l'a activée, **When** il se connecte, **Then** le code est demandé, comme au bureau.

---

### User Story 6 - Créer un compte sans choix vide de rôle (Priority: P3)

La liste des rôles ne propose plus « --------- » : « Technicien » est choisi par défaut à la création, et la fiche d'un compte ne propose que les trois rôles.

**Why this priority**: évite une erreur de saisie et la création d'un compte trop puissant par mégarde.

**Independent Test**: la page « Créer un compte » ne contient pas « --------- » et « Technicien » y est sélectionné.

**Acceptance Scenarios**:

1. **Given** « Créer un compte », **When** la page s'affiche, **Then** le choix du rôle propose Direction, Bureau et Technicien, « Technicien » sélectionné, sans « --------- ».

### Edge Cases

- Téléphone à l'heure fausse : les codes de la période précédente et suivante (30 secondes de chaque côté) sont acceptés ; au-delà, le message d'erreur dit de vérifier l'heure automatique du téléphone.
- Même code deux fois, ou deux onglets qui envoient le même code : un seul passe (pas déjà utilisé, mise à jour atomique).
- Compte désactivé, mot de passe réinitialisé ou double authentification réinitialisée entre le mot de passe et le code : la connexion n'aboutit pas, il faut recommencer.
- Adresse de retour (`next`) vers un autre site : ignorée, la personne arrive sur l'accueil.
- Rôle changé pour Bureau ou Direction : les sessions du compte sont fermées, la fiche le dit, et la date limite commence à la connexion suivante, sauf si elle est déjà fixée (D-551) ; de Bureau à Technicien : la session reste ouverte sans les droits du bureau, et l'application active reste demandée.
- Mot de passe provisoire à changer : le changement passe d'abord ; le message de rappel suit. Pas changé dans les 30 jours : la connexion est refusée, même avec un code juste en attente, et la page dit d'en demander un nouveau (D-556).
- Poste partagé au bureau : la case « appareil reconnu » n'est pas cochée par défaut ; le cookie distingue les comptes (5 au plus).
- Dernier compte Direction bloqué (téléphone et codes perdus) : commande de secours sur le serveur (runbook). Délai dépassé sans application : l'activation, après le mot de passe (D-720).
- Clé secrète Django changée sans garder l'ancienne : les secrets deviennent illisibles ; chaque compte doit être réinitialisé (procédure du runbook pour l'éviter).
- Requête HTMX pendant le délai : pas de message de rappel dans une réponse partielle (il serait perdu).
- Page d'activation ouverte sur deux appareils : seule la dernière clé affichée peut être activée, depuis la session qui l'a affichée ; l'autre page le dit et montre une nouvelle clé à scanner.
- Code QR impossible à scanner (lecteur d'écran, même téléphone) : clé en clair et lien « Ajouter à l'application ».

## Requirements *(mandatory)*

### Functional Requirements

**Obligation et délai**

- **FR-001**: La double authentification DOIT être obligatoire pour les comptes Direction et Bureau, et facultative pour les comptes Technicien.
- **FR-002**: À la première connexion par mot de passe réussie d'un compte du bureau sans application (depuis la mise en ligne ou depuis une réinitialisation), ou à la première requête d'une session ouverte avant la mise en ligne (converge), le système DOIT fixer une date limite à 7 jours, la noter au journal et ouvrir la session.
- **FR-003**: Pendant le délai, le système DOIT afficher un rappel à la connexion (après le changement d'un mot de passe provisoire, qui passe d'abord) puis au plus une fois par jour, avec la date limite, où activer (« Profil ») et la conséquence ; à l'accueil, le rappel DOIT rester jusqu'à l'activation (D-720), dit une seule fois : à la Direction, par la première ligne de « À faire pour démarrer », sans l'avis du haut (D-725) ; jamais dans une réponse partielle.
- **FR-004**: Passé la date limite, une connexion par mot de passe d'un compte du bureau sans application DOIT être refusée (aucune session ouverte), avec un message qui renvoie vers la Direction, et le refus DOIT être journalisé. Seule exception (D-720) : une personne de la Direction, quand aucune autre personne de la Direction ne peut réinitialiser la sienne (compte actif, qui entre encore lui-même : mot de passe provisoire valable, double authentification active ou dans son délai) ; après son mot de passe, elle NE DOIT accéder qu'à ce que permet FR-005, et le journal DOIT le noter.
- **FR-005**: Une session ouverte pendant le délai et toujours active à la date limite DOIT ne plus donner accès qu'à l'activation, au changement de mot de passe et à la déconnexion, jusqu'à l'activation.

**Activation et code QR**

- **FR-006**: La page « Double authentification » DOIT afficher, pour un compte sans application, un code QR produit par le serveur (aucun service externe), la clé en clair groupée par 4 caractères, un lien `otpauth://` et un champ pour le code ; la clé en attente DOIT rester la même, dans la session qui l'a affichée, tant qu'elle n'est pas confirmée ; affichée dans une autre session, la page DOIT en créer une nouvelle, et seule la session qui a affiché la clé en attente DOIT pouvoir l'activer (revue de sécurité de la PR 29 : une clé copiée pendant le délai par quelqu'un qui connaît le mot de passe ne doit jamais devenir l'application active).
- **FR-007**: L'activation DOIT exiger un code juste de la nouvelle application ; elle DOIT alors produire 10 codes de secours affichés une seule fois, et être journalisée. La page des codes DOIT permettre de les copier, de les enregistrer dans un fichier fait dans la page (sans nom ni identifiant, jamais renvoyé par le serveur) et, à l'ordinateur, de les imprimer ; elle DOIT demander de cocher « Je les ai gardés dans un endroit sûr » avant de continuer (D-724).
- **FR-008**: Les paramètres des codes DOIVENT être ceux que toutes les applications courantes acceptent : HMAC-SHA1, 6 chiffres, 30 secondes ; secret de 160 bits tiré au hasard ; le nom affiché dans l'application est le nom de l'entreprise des Réglages, sinon « Fildeau », suivi de l'identifiant.

**Connexion**

- **FR-009**: Pour un compte dont l'application est active, un mot de passe juste NE DOIT PAS ouvrir la session : le système DOIT demander le code, sur une page publique liée à cette connexion en attente (10 minutes au plus).
- **FR-010**: Le code DOIT être accepté pour la période en cours et les périodes voisines (±30 s), jamais deux fois pour le même compte (période déjà utilisée refusée), avec une vérification atomique.
- **FR-011**: Au code juste, le système DOIT ouvrir la session (nouvelle clé de session), conduire vers l'adresse demandée si elle est sur le site, et revérifier entre-temps que le compte est actif, que son mot de passe n'a pas changé et qu'il entre encore (fin d'accès, D-303 ; mot de passe provisoire de plus de 30 jours, D-556).
- **FR-012**: Limites : après 5 codes faux de suite pour un compte (codes de secours compris, tous appareils et adresses confondus), tout essai DOIT être refusé sans examen pendant 15 minutes après le dernier code faux, puis le double à chaque nouveau code faux, 24 heures au plus ; un code juste ou une réinitialisation remet le compteur à zéro ; réponses en 429 avec l'heure de reprise ; refus et codes faux journalisés. Les limites du mot de passe à la connexion restent inchangées ; le mot de passe actuel, demandé pour le changer, suit la même attente que les codes, avec un compteur à part (D-555).
- **FR-013**: Une case « Ne plus demander de code sur cet appareil pendant 30 jours », non cochée par défaut, DOIT permettre à ce navigateur de sauter le code pour ce compte pendant 30 jours, par un cookie signé, `HttpOnly`, `Secure`, limité aux pages de connexion ; il NE DOIT plus valoir après une nouvelle application, une réinitialisation, une fermeture des sessions ou une désactivation du compte, et une connexion par ce moyen DOIT être journalisée.

**Codes de secours**

- **FR-014**: Un code de secours DOIT être accepté à la place du code de l'application, sur une page à part, quelle que soit la casse et avec ou sans tiret ou espace ; chaque code NE DOIT servir qu'une fois, y compris en cas d'envois simultanés ; l'usage est journalisé et le nombre de codes restants est affiché.
- **FR-015**: La personne DOIT pouvoir remplacer tous ses codes de secours par 10 nouveaux, après confirmation par un code de moins de 15 minutes ; les anciens cessent alors de fonctionner (journal). Leur page est celle de FR-007.
- **FR-016**: Les codes de secours NE DOIVENT être conservés que sous forme d'empreinte salée et dépendante d'une clé du serveur ; ils NE DOIVENT jamais être réaffichés.

**Changement de téléphone et réinitialisation**

- **FR-017**: La personne DOIT pouvoir installer une nouvelle application après confirmation par un code (application actuelle ou code de secours) de moins de 15 minutes ; l'ancienne reste valable jusqu'au code juste de la nouvelle ; ensuite les appareils reconnus sont oubliés (journal).
- **FR-018**: La Direction DOIT pouvoir réinitialiser la double authentification d'un autre compte depuis sa fiche, après une page de confirmation : application, application en attente, codes de secours et compteur d'essais effacés, date limite remise à vide, sessions et appareils reconnus fermés, entrée de journal avec l'auteur. Ni le Bureau ni les techniciens NE DOIVENT y avoir accès (contrôlé côté serveur), et la Direction NE DOIT pas le faire sur son propre compte.
- **FR-019**: Une commande du serveur DOIT faire la même réinitialisation pour un identifiant, journalisée sans auteur, pour le cas où aucun compte Direction ne peut se connecter.
- **FR-020**: La fiche et la liste des comptes DOIVENT montrer à la Direction l'état de la double authentification de chaque compte ; la fiche DOIT montrer aussi la date d'activation et la dernière réinitialisation (date, auteur ou « commande du serveur ») ; « Profil » DOIT montrer à chacun le sien.

**Secrets, journaux, accessibilité, rôle**

- **FR-021**: Les secrets des applications (actifs et en attente) DOIVENT être chiffrés dans la base par une clé dérivée de la clé secrète Django (aucun nouveau secret à créer) ; une ancienne clé gardée dans les clés de secours de Django DOIT encore permettre de les lire.
- **FR-022**: Aucun secret, code ni code de secours NE DOIT apparaître dans les journaux (journal de l'application, journaux du serveur, rapports d'erreur), dans une adresse (URL) ni dans la session ; les pages qui en montrent ne DOIVENT pas être gardées en cache.
- **FR-023**: Les nouvelles pages DOIVENT suivre le système de design en place (comme la page de connexion), fonctionner sans script côté connexion, au téléphone (aucun défilement horizontal, cibles de 44 px) et au bureau, avec des libellés, des messages d'erreur liés aux champs, un clavier numérique pour le code, le curseur dans son champ à l'ouverture (D-723) et une alternative textuelle au code QR.
- **FR-024**: Le choix du rôle NE DOIT plus proposer de valeur vide ; « Technicien » DOIT être proposé par défaut à la création d'un compte.

### Key Entities

- **Double authentification d'un compte** : une par compte concerné ; secret de l'application active (chiffré) et date d'activation ; secret en attente de confirmation (chiffré) ; dernière période de code acceptée ; date limite pour s'équiper ; nombre de codes faux de suite et date du dernier. Conservée tant que le compte existe ; effacée en partie par une réinitialisation.
- **Code de secours** : appartient à un compte ; empreinte, sel, date d'usage. Les 10 codes sont remplacés ensemble ; une réinitialisation les efface.
- **Appareil reconnu** : rien dans la base ; un cookie signé du navigateur (compte, date), valable 30 jours sous conditions.
- **Entrées du journal** : date limite fixée, activation, changement de téléphone, nouveaux codes, réinitialisation (Direction ou commande), code faux, essai refusé par l'attente, code de secours utilisé, connexion par appareil reconnu, connexion refusée faute d'application, activation après le délai par la seule personne de la Direction. Jamais de secret ni de code.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Passé la date limite, 100 % des connexions par mot de passe seul d'un compte du bureau sans application sont refusées, ou limitées à l'activation pour la seule personne de la Direction (tests pour la Direction et le Bureau, session ouverte comprise).
- **SC-002**: Un code de secours ouvre une session une fois et une seule, y compris avec deux envois simultanés ; un code de l'application ne sert qu'une fois (tests de concurrence).
- **SC-003**: Chaque réinitialisation (fiche du compte ou commande du serveur) laisse une entrée de journal avec la date, le compte et l'auteur (ou « commande du serveur »).
- **SC-004**: Sur les parcours complets (activation, connexions par code et par code de secours, nouveaux codes, changement de téléphone, réinitialisation, essais faux), aucun secret, code ni code de secours n'apparaît dans les journaux capturés, le journal de l'application, la session ou les adresses ; la base ne contient ni secret ni code de secours en clair.
- **SC-005**: Au plus 11 codes faux sont examinés pour un compte pendant les premières 24 heures d'une attaque, puis 1 par jour.
- **SC-006**: Les nouvelles pages passent l'analyse d'accessibilité automatique (axe) sans violation, au téléphone (390 × 844) et au bureau (1280 × 800), sans défilement horizontal.
- **SC-007**: Une personne active sa double authentification en moins de 2 minutes, du message à la confirmation (parcours E2E et passage dans le navigateur).
- **SC-008**: Aucun parcours existant ne change pour un compte sans obligation (technicien) ni pour les tests qui ouvrent une session sans passer par la connexion (converge : par la fixture `login_client`, qui pose le repère ; une vraie session d'avant la mise en ligne reçoit, elle, son délai) ; suite complète et E2E verts.

## Assumptions

- Chaque personne du bureau a un téléphone sur lequel installer une application d'authentification gratuite ; sinon, la Direction peut la réinitialiser et la personne garde ses codes de secours (limite acceptée, D-162).
- Pas de SMS ni d'e-mail (coût, D-114) ; pas encore de notification à la personne lors d'un code réutilisé ou d'une réinitialisation (les notifications arrivent avec F2) : le journal fait foi.
- L'horloge du serveur est juste (synchronisée par le système) ; celle des téléphones aussi, à 30 secondes près.
- Les comptes du client ne sont peut-être pas encore créés : JP active sa propre double authentification à sa connexion suivante, dans les 7 jours (« Ce qui attend JP »).
- La conservation suit la vie du compte : rien n'est effacé automatiquement, sauf l'application en attente remplacée et les codes de secours remplacés ou réinitialisés.
- Les sessions ouvertes avant la mise en ligne continuent ; leur délai part de leur première requête (D-162). Choix d'origine changé au converge : elles allaient jusqu'à leur fin (30 jours au plus après la connexion), sans rappel ni délai.

## Suites

État réel à la fin du lot (converge du 18.12.2026) :

- **Livré** : FR-001 à FR-024, user stories 1 à 6, décisions D-160 à D-169 (proposées par l'agent, à valider au premier usage). Preuves : `docs/plans/current.md` (« État des tests et CI ») et `docs/security/controls.md` (SEC-04) ; passage dans le navigateur au bureau et au téléphone ; code QR lu par un lecteur indépendant.
- **Écarts corrigés au converge** : une session vit jusqu'à 30 jours après la connexion, sans rappel ni délai pour une session ouverte avant la mise en ligne : son délai part désormais de sa première requête (Clarifications, FR-002, SC-008, hypothèses) ; code faux à la connexion : le message invite à vérifier l'heure du téléphone (cas limite) ; anciennes clés de Django passées par `deploy/compose.yaml`, sans quoi FR-021 n'aurait pas marché sur le serveur ; clés Fernet essayées dans l'ordre plutôt que `MultiFernet` (plan).
- **Après la fusion** : mise en ligne automatique (D-078), relevée au début du lot suivant ; JP active sa double authentification dans les 7 jours (« Attendu de JP ») ; étape `files` nécessaire seulement avant un changement de la clé Django (runbook, « Secrets »).
- **Plus tard** : clés d'accès (passkeys, D15) en option ; notification à la personne d'une réinitialisation ou d'un code réutilisé, avec F2 (hypothèses).
