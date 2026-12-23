# Feature Specification: Sous-traitants

**Feature Branch**: `f11-sous-traitants` (lot F11 du programme complet ; dossier `specs/018-sous-traitants/`)

**Created**: 2026-12-19

**Status**: Clarifiée le 19.12.2026 (cinq questions, D-300 à D-304). Rédigée en autonomie sur consigne de la session principale du 19.12.2026 (choix recommandés, consignés comme décisions « proposé (agent), à valider au premier usage » ; numéros réservés : D-300 à D-309, TM-070 à TM-074).

**Input**: Lot F11 du programme (`docs/plans/backlog.md`, section « F11 — Sous-traitants ») : donner aux sous-traitants l'accès à leurs seuls chantiers (D-108, B-59). Rôle « Sous-traitant » (double authentification obligatoire, date de fin d'accès), rattaché à une entreprise du répertoire ; ses chantiers, étapes, plans et documents montrés ; photos, observations, date de fin annoncée ; groupe du chantier ; ses étapes au planning du bureau. Critères d'acceptation : un sous-traitant reçoit 403 sur toute adresse hors de ses chantiers, sur chaque dépannage et sur toute donnée de facturation (tests négatifs complets) ; son accès s'arrête à la date de fin.

Contexte : aujourd'hui, les sous-traitants (électricien, carreleur, peintre…) n'ont aucun compte. Le bureau leur envoie plans et photos à la main et échange avec eux dans des groupes WhatsApp personnels (spécification 012). Les chantiers (lot F5, spécification 011) ont des étapes avec une équipe et des dates, des photos, des observations, des plans et des documents « montrés à l'équipe » ou « contient des prix » (jamais les deux). Le technicien voit déjà ses chantiers au téléphone, sans client ni mot de la facturation (D-221). La double authentification existe pour le bureau (lot T2, spécification 008), avec un délai de sept jours pour l'activer.

Vocabulaire : « bureau » = les comptes actifs Direction et Bureau ; « technicien » = un employé qui intervient sur le terrain ; « sous-traitant » = le compte d'une personne d'une entreprise extérieure qui travaille sur des chantiers ; « entreprise » = la fiche de cette entreprise extérieure dans le répertoire ; « ses chantiers » = les chantiers non annulés dont au moins une étape non retirée a ce sous-traitant dans son équipe ; « ses étapes » = ces étapes-là ; « date de fin d'accès » = le dernier jour où il peut se servir de Fildeau ; « groupe du chantier » = le groupe de discussion lié à un chantier.

## Clarifications

### Session 2026-12-19

Consigne de la session principale du 19.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est consigné comme décision « proposé (agent), à valider au premier usage ».

- Q: Qui crée et gère les comptes des sous-traitants ? → A: Le Bureau et la Direction, pour les seuls comptes sous-traitants : création (rôle fixé), noms, coordonnées, entreprise, fin d'accès, « Mettre fin à l'accès », rétablissement, nouveau mot de passe provisoire, réinitialisation de la double authentification ; chaque geste au journal ; les comptes des employés restent à la Direction seule (D-300).
- Q: Dans quel groupe de discussion le sous-traitant écrit-il ? → A: Dans le groupe de chacun de ses chantiers, créé par Fildeau au premier sous-traitant mis sur une étape ; Fildeau y ajoute et en retire les sous-traitants selon les étapes, les employés se gèrent à la main ; aucun sous-traitant ajouté à la main, ni dans un autre groupe ; pas de groupe par sous-traitant dans ce lot (question au client) (D-301).
- Q: Que voit le sous-traitant dans un de ses chantiers ? → A: La fiche du technicien en entier (toutes les étapes, photos et observations ; plans et documents montrés à l'équipe et sans prix), sans les documents de l'immeuble, ni client, ni occupant ; il n'agit que sur ses étapes (photo ou observation liée, annonce de fin) et ne termine aucune étape (D-302).
- Q: Quand et comment l'accès d'un sous-traitant s'arrête-t-il ? → A: Date de fin obligatoire, dernier jour inclus, saisie entre aujourd'hui et 366 jours ; dès 0 h (heure suisse) le lendemain, connexion refusée (message clair seulement après un mot de passe juste), session fermée à la requête suivante, connexion en attente du code refusée, plus aucune notification ; « Mettre fin à l'accès » place la date à hier, ferme ses sessions et retire ses appareils ; une nouvelle date rouvre l'accès avec la même double authentification (D-303).
- Q: Où le bureau gère-t-il les sous-traitants et leurs entreprises ? → A: Dans un onglet « Sous-traitants » de la rubrique « Chantiers » (onglets « Chantiers » et « Sous-traitants », menu de la maquette inchangé) ; les entreprises dans le Répertoire (groupe « Entreprises » de sa recherche, fiche), ou créées depuis le formulaire du sous-traitant (D-304).

### Session 2026-12-22

Réponse du client relevée par la recette finale (`couverture-demandes.md`, E6 : un groupe de discussion par sous-traitant, séparé de celui des employés, en plus du groupe du chantier ; plan des manques, rang 14). Elle tranche la question au client et remplace D-301 sur ce point (« pas de groupe par sous-traitant dans ce lot »). L'agent du lot L7 applique l'option recommandée sans attendre ; chaque choix est consigné comme décision « proposé (agent), à valider au premier usage ».

- Q: Un groupe par compte sous-traitant ou par entreprise ? → A: Par entreprise : les comptes d'une entreprise sous-traitante et le bureau (Direction et Bureau), en plus des groupes de leurs chantiers, nommé comme l'entreprise (D-512).
- Q: Qui en est membre, et qui le tient ? → A: Fildeau le crée au premier compte de l'entreprise dont l'accès court, avec la personne qui agit et les comptes actifs de la Direction et du Bureau ; à chaque geste sur un compte de l'entreprise, il y ajoute ses comptes actifs et en retire celui qui a changé d'entreprise ou a été désactivé ; les employés se gèrent ensuite à la main ; personne n'y ajoute ni n'en retire un sous-traitant à la main (FR-028) (D-512).
- Q: Quand est-il fermé ? → A: Quand plus aucun compte actif de l'entreprise n'a d'accès qui court : au geste qui coupe le dernier accès (« Mettre fin à l'accès », changement d'entreprise), sinon la nuit qui suit (date de fin atteinte, compte désactivé) ; il est archivé (lecture seule) et réactivé quand un accès reprend. Fildeau ne change son état que quand l'accès de l'entreprise change : un archivage ou une réactivation à la main de la Direction reste (D-513).
- Q: Et les entreprises enregistrées avant ce lot ? → A: Leur groupe naît la nuit qui suit la mise en ligne, si un de leurs comptes a un accès qui court, au nom de la personne qui a enregistré l'entreprise (D-514).
- Q: Ce groupe créé la nuit prévient-il ses membres ? → A: Non (revue technique du 22.12.2026, plan-eng-review, D-514 ; décision automatique de la revue, à valider au premier usage) : ni cloche ni téléphone ; ses lignes d'information portent le nom de la personne qui a enregistré l'entreprise, le journal celui de Fildeau ; cette personne n'en est membre que si son compte est actif ; le groupe paraît dans la liste de chacun.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Le bureau crée un sous-traitant et le met sur une étape (Priority: P1)

Le bureau ouvre la rubrique « Chantiers », onglet « Sous-traitants » : la liste des sous-traitants, dessinée comme les listes de la maquette s1-16. Avec « Ajouter un sous-traitant », il saisit le prénom, le nom, l'identifiant, le téléphone et l'e-mail (facultatifs), l'entreprise (choisie dans le répertoire, ou nouvelle : son nom et son métier), la date de fin d'accès et un mot de passe provisoire. Puis, sur l'étape d'un chantier, il le choisit dans l'équipe, où les sous-traitants paraissent avec leur entreprise.

**Why this priority**: sans compte ni affectation, rien d'autre du lot n'existe.

**Independent Test**: le bureau crée un sous-traitant d'une nouvelle entreprise et le met sur une étape ; la liste le montre avec un chantier ; la fiche de l'entreprise le liste.

**Acceptance Scenarios**:

1. **Given** le bureau, **When** il crée un sous-traitant d'une entreprise du répertoire avec une fin d'accès dans trois mois, **Then** le compte existe avec le rôle « Sous-traitant », doit changer son mot de passe à sa première connexion, et la liste le montre « Actif jusqu'au JJ.MM.AAAA ».
2. **Given** une entreprise absente du répertoire, **When** le bureau tape son nom et son métier dans le formulaire, **Then** l'entreprise est créée avec ce sous-traitant ; un nom déjà présent (sans tenir compte des majuscules, des accents ni des espaces en trop) reprend l'entreprise existante au lieu d'en créer une seconde.
3. **Given** une date de fin d'accès absente, passée ou à plus d'un an, **When** il enregistre, **Then** le formulaire refuse avec un message qui dit la règle.
4. **Given** le formulaire d'une étape, **When** le bureau ouvre la liste de l'équipe, **Then** les sous-traitants dont l'accès court sont proposés après les techniciens, sous la forme « Nom Prénom — Entreprise » ; un sous-traitant dont l'accès a pris fin n'est plus proposé, mais reste dans l'équipe où il était déjà.
5. **Given** un technicien ou un sous-traitant, **When** il demande la liste des sous-traitants, une fiche ou le formulaire, **Then** 403.

---

### User Story 2 - Le sous-traitant se connecte et voit ses chantiers (Priority: P1)

À sa première connexion, le sous-traitant change son mot de passe provisoire, puis active la double authentification (application d'authentification et codes de secours) avant de voir quoi que ce soit. Ensuite, au téléphone, son accueil est construit comme celui du technicien (s1-07) : sa salutation, ses étapes « Aujourd'hui » et « À venir », et un « Accès rapide » réduit à « Chantiers » et « Groupes de discussion ». La liste « Chantiers » montre ses chantiers seulement ; la fiche d'un chantier est celle du technicien (s1-08, s1-10).

**Why this priority**: c'est le but du lot : remplacer les envois à la main par un accès direct et sûr.

**Independent Test**: un sous-traitant placé sur une étape de deux chantiers se connecte (mot de passe, double authentification), voit ces deux chantiers et rien d'autre.

**Acceptance Scenarios**:

1. **Given** un nouveau sous-traitant, **When** il se connecte avec son mot de passe provisoire, **Then** il doit le changer, puis activer la double authentification ; toute autre page le renvoie à l'étape à faire tant qu'elle ne l'est pas.
2. **Given** sa double authentification active, **When** il se connecte, **Then** il donne son mot de passe puis un code de son application (ou un code de secours), comme le bureau.
3. **Given** deux chantiers où il est sur une étape et un troisième où il n'est pas, **When** il ouvre « Chantiers », **Then** il voit les deux premiers seulement, sans filtre « Annulés », sans client ni montant.
4. **Given** la fiche d'un de ses chantiers, **When** il l'ouvre, **Then** il voit le nom, le numéro, l'adresse, la période, l'avancement, toutes les étapes du chantier (rang, libellé, dates, état), les photos, les observations, les plans et documents montrés à l'équipe et sans prix ; il ne voit ni le panneau du bureau (client, devis, facture, historique), ni les documents de l'immeuble, ni aucun occupant.
5. **Given** son accueil au téléphone, **When** il l'ouvre, **Then** il voit « Aujourd'hui » et « À venir » avec ses étapes (chantier, étape, dates, état, lien vers la fiche), ses étapes en retard sous « Pas encore terminées », et un « Accès rapide » limité à « Chantiers » et « Groupes de discussion ».

---

### User Story 3 - Rien d'autre que ses chantiers (Priority: P1)

Toute autre adresse lui répond 403 : les chantiers qui ne sont pas les siens, chaque dépannage et chaque entretien, la facturation, les demandes, les bons reçus, le répertoire, le planning, les employés, la rubrique « Documents », la recherche, les paramètres, les pages « bientôt » et toute page future qui ne lui a pas été expressément ouverte.

**Why this priority**: c'est le critère d'acceptation du lot ; la confidentialité des clients et des occupants en dépend.

**Independent Test**: un test parcourt toutes les adresses de Fildeau avec un compte sous-traitant : chacune répond 403, sauf la liste fermée de ses pages, et celles-ci ne montrent que ses chantiers.

**Acceptance Scenarios**:

1. **Given** une adresse hors de la liste fermée de ses pages, **When** il la demande (GET, HEAD ou POST), **Then** 403, sans rien révéler de l'objet demandé.
2. **Given** un chantier qui n'est pas le sien (ou qui n'existe pas, ou annulé, ou dont son étape a été retirée), **When** il ouvre sa fiche, une photo, un fichier ou un geste de ce chantier, **Then** 403.
3. **Given** une intervention (dépannage ou entretien), **When** il ouvre sa fiche, ses pièces jointes ou un de ses gestes, **Then** 403.
4. **Given** un document « bureau seulement » ou « contient des prix » d'un de ses chantiers, **When** il demande le fichier, **Then** 403, et ce document n'est compté nulle part chez lui.
5. **Given** une page qui lui est ouverte, **When** elle s'affiche, **Then** elle ne contient aucun prix, montant, mot de la facturation (« à facturer », « facturé », devis, facture), nom de client ni occupant.

---

### User Story 4 - L'accès s'arrête à la date de fin (Priority: P1)

Le lendemain de sa date de fin d'accès, à 0 h (heure suisse), le sous-traitant ne peut plus se connecter et sa session ouverte se ferme à sa prochaine action. Le bureau peut prolonger ou avancer la fin d'accès, la couper tout de suite (« Mettre fin à l'accès ») et la rétablir avec une nouvelle date.

**Why this priority**: l'accès d'un tiers doit s'éteindre de lui-même, sans dépendre d'un oubli.

**Independent Test**: avec une horloge simulée, un sous-traitant connecté la veille de sa fin d'accès est déconnecté à sa première requête du lendemain, et sa connexion est refusée avec un message clair.

**Acceptance Scenarios**:

1. **Given** une fin d'accès au 31.12.2026, **When** il se connecte le 31 à 23 h 59, **Then** il entre ; **When** il se connecte le 1er janvier à 0 h 00, **Then** sa connexion est refusée après un mot de passe juste, avec « Votre accès a pris fin le 31.12.2026. Demandez au bureau de le prolonger. » ; un mot de passe faux reçoit le message habituel (rien n'est révélé).
2. **Given** une session ouverte, **When** la date de fin passe, **Then** sa prochaine requête ferme la session et le renvoie à la connexion avec ce message ; une connexion qui attendait son code est refusée de même.
3. **Given** le bureau, **When** il « met fin à l'accès », **Then** la fin d'accès devient hier, ses sessions sont fermées tout de suite et ses appareils ne reçoivent plus de notification.
4. **Given** un accès terminé, **When** le bureau choisit une nouvelle date de fin (aujourd'hui ou plus tard, un an au plus), **Then** le sous-traitant peut se reconnecter, avec sa double authentification existante.
5. **Given** un accès terminé, **Then** le sous-traitant ne reçoit aucune notification, n'est plus proposé dans les équipes, et la liste le montre « Accès terminé le JJ.MM.AAAA ».

---

### User Story 5 - Photos, observations et date de fin annoncée (Priority: P2)

Sur ses chantiers, le sous-traitant ajoute des photos et des observations (au chantier ou à une de ses étapes) et retire les siennes. Sur une de ses étapes non terminée, il « annonce la fin » : une date (aujourd'hui ou plus tard) et une remarque facultative. Le bureau et l'équipe voient la fin annoncée sur l'étape ; le groupe du chantier reçoit une ligne qui le dit.

**Why this priority**: B-59 — photos en cours et en fin de travaux, date de fin annoncée ; utile dès qu'il voit ses chantiers.

**Independent Test**: un sous-traitant ajoute une photo et une observation à son étape, annonce sa fin ; le bureau voit les trois sur la fiche du chantier et la ligne dans le groupe.

**Acceptance Scenarios**:

1. **Given** une de ses étapes, **When** il ajoute une photo ou une observation, **Then** elle paraît sur le chantier avec son nom et son entreprise, comme celles des techniciens.
2. **Given** une photo ou une observation d'un autre, **When** il veut la retirer, **Then** refus (403) ; la sienne, il la retire tant que le chantier n'est ni terminé ni facturé (D-561).
3. **Given** une de ses étapes non terminée, **When** il annonce une fin au 12.01.2027, **Then** l'étape montre « Fin annoncée le 12.01.2027 par Nom Prénom (Entreprise) » au bureau et à l'équipe ; une nouvelle annonce remplace la précédente ; le journal garde chaque annonce.
4. **Given** une date passée, une étape terminée ou une étape qui n'est pas la sienne, **When** il annonce une fin, **Then** refus avec un message clair (403 pour une étape qui n'est pas la sienne).
5. **Given** une étape, **When** il la regarde, **Then** il n'a ni « Terminer » ni « Rouvrir » : terminer une étape reste au bureau, au responsable et aux techniciens de l'équipe.
6. **Given** un chantier terminé ou facturé, **When** il veut y ajouter ou en retirer quelque chose, **Then** rien ne change (même règle et même message que pour le technicien, sans un mot de la facturation) ; « Retirer » ne lui est plus proposé (D-561).

---

### User Story 6 - Le groupe du chantier (Priority: P2)

Quand un premier sous-traitant est mis sur une étape d'un chantier qui n'a pas encore de groupe, Fildeau crée le groupe du chantier (nommé d'après le numéro et le nom du chantier) avec le responsable du chantier, son équipe par défaut, les équipes des étapes et ses sous-traitants. Ensuite, chaque sous-traitant mis sur une étape y est ajouté, et celui qui n'est plus sur aucune étape du chantier en est retiré. Le sous-traitant y lit et y écrit comme tout membre ; il n'est dans aucun autre groupe et n'en crée aucun.

**Why this priority**: D-108 — il écrit dans le groupe de son chantier ; c'est ce qui remplace les groupes WhatsApp avec les sous-traitants.

**Independent Test**: le bureau met un sous-traitant sur une étape : le groupe du chantier apparaît chez le bureau et chez le sous-traitant ; retiré de l'étape, le sous-traitant le quitte.

**Acceptance Scenarios**:

1. **Given** un chantier sans groupe, **When** le bureau met un sous-traitant sur une étape, **Then** le groupe du chantier est créé avec ses membres et une ligne d'information ; le bureau et le sous-traitant le voient dans leurs groupes.
2. **Given** un groupe du chantier, **When** un autre sous-traitant est mis sur une étape, **Then** il y est ajouté (ligne « … a été ajouté ») et prévenu comme tout membre ajouté.
3. **Given** un sous-traitant retiré de sa dernière étape du chantier (ou l'étape retirée, ou le chantier annulé), **Then** il quitte le groupe (ligne « … a été retiré »).
4. **Given** le bureau qui gère les membres d'un groupe ou crée un groupe, **When** il cherche un sous-traitant, **Then** il ne le trouve pas : seules les étapes des chantiers décident des sous-traitants d'un groupe.
5. **Given** le sous-traitant, **When** il ouvre « Groupes de discussion », **Then** il voit seulement les groupes de ses chantiers ; tout autre groupe lui répond 403.

---

### User Story 7 - Ses étapes au planning du bureau (Priority: P2)

Au planning du bureau (semaine, tableau de bord, mois et jour), chaque sous-traitant qui a une étape dans la période apparaît avec son nom et son entreprise, après les employés ; ses étapes y sont dessinées comme celles des techniciens.

**Why this priority**: B-59 — un agenda qui inclut les sous-traitants ; le bureau voit qui est sur quel chantier.

**Independent Test**: un sous-traitant sur une étape de cette semaine a sa ligne au planning de la semaine, avec sa barre aux bons jours ; la semaine suivante sans étape, il n'a pas de ligne.

**Acceptance Scenarios**:

1. **Given** un sous-traitant sur une étape du lundi au mercredi, **When** le bureau ouvre la semaine, **Then** une ligne « Nom Prénom » marquée de son entreprise suit les lignes des employés, avec la barre de l'étape du lundi au mercredi.
2. **Given** une semaine où il n'a aucune étape, **Then** il n'a pas de ligne.
3. **Given** le mois et le jour, **When** le bureau les ouvre, **Then** le sous-traitant y figure les jours de ses étapes, avec son entreprise.
4. **Given** le tableau de bord, **Then** il tient toujours sur un écran de 1280 × 720 (D-138) ; le planning défile dans sa carte s'il le faut.

---

### User Story 8 - Les entreprises dans le répertoire (Priority: P3)

Le répertoire gagne les entreprises : une fiche par entreprise extérieure (nom, métier, téléphone, e-mail, adresse, remarques) qui liste ses sous-traitants et leur fin d'accès. La recherche du répertoire trouve les entreprises par leur nom ou leur métier. Le bureau modifie une entreprise ; une entreprise n'est jamais supprimée.

**Why this priority**: le rattachement est exigé, mais l'entreprise peut naître depuis le formulaire du sous-traitant (US1) ; sa fiche et sa recherche viennent ensuite.

**Independent Test**: le bureau cherche « carrel » dans le répertoire, ouvre l'entreprise trouvée, corrige son téléphone et voit ses deux sous-traitants.

**Acceptance Scenarios**:

1. **Given** une entreprise, **When** le bureau cherche un morceau de son nom ou de son métier dans le répertoire, **Then** elle est dans le groupe « Entreprises ».
2. **Given** la fiche d'une entreprise, **When** le bureau la modifie, **Then** le nom reste unique (même règle qu'à la création) et la modification est inscrite au journal.
3. **Given** un technicien ou un sous-traitant, **When** il demande la fiche d'une entreprise, **Then** 403.

---

### User Story 9 - Le groupe de l'entreprise (Priority: P2)

En plus du groupe de chacun de ses chantiers, chaque entreprise sous-traitante a son groupe avec le bureau, séparé de celui des employés : on y parle de ce qui ne touche pas un chantier (disponibilités, prochains travaux, papiers).

**Why this priority**: demande du client (E6) ; remplace le groupe WhatsApp de chaque sous-traitant.

**Independent Test**: le bureau crée le premier compte d'une entreprise : le groupe de l'entreprise apparaît chez la Direction, le Bureau et le sous-traitant ; « Mettre fin à l'accès » sur ce compte archive le groupe ; une nouvelle date de fin le réactive.

**Acceptance Scenarios**:

1. **Given** une entreprise sans groupe, **When** le bureau crée son premier compte sous-traitant, **Then** le groupe de l'entreprise est créé (nom de l'entreprise) avec la personne qui agit, les comptes actifs de la Direction et du Bureau et ce compte, prévenus comme tout membre ajouté.
2. **Given** le groupe de l'entreprise, **When** le bureau crée un autre compte de l'entreprise, **Then** il y est ajouté ; **When** un compte passe à une autre entreprise, **Then** il quitte ce groupe et entre dans celui de sa nouvelle entreprise.
3. **Given** le dernier compte de l'entreprise dont l'accès court, **When** le bureau met fin à son accès, **Then** le groupe est archivé (ligne « … a archivé le groupe ») ; **When** la date de fin passe d'elle-même, **Then** il est archivé la nuit suivante, sans ligne ; **When** une nouvelle date de fin rouvre un accès, **Then** il est réactivé.
4. **Given** un sous-traitant d'une autre entreprise ou un technicien, **Then** il n'est jamais membre du groupe et reçoit 403 sur chacune de ses adresses.
5. **Given** la Direction, **When** elle archive à la main le groupe d'une entreprise dont l'accès court, **Then** il reste archivé : Fildeau ne change son état que quand l'accès de l'entreprise prend fin ou reprend.
6. **Given** une entreprise enregistrée avant ce lot dont un compte a un accès qui court, **When** la nuit passe après la mise en ligne, **Then** son groupe est créé sans prévenir personne (ni cloche ni téléphone), au journal au nom de Fildeau, et paraît dans la liste « Groupes de discussion » de chaque membre (D-514).

---

### Edge Cases

- Sous-traitant sans aucune étape : sa liste « Chantiers » et son accueil disent « Aucun chantier pour l'instant : le bureau vous ajoutera à une étape. » ; il n'a que le groupe de son entreprise (US9, FR-031), aucun groupe de chantier.
- Étape retirée ou chantier annulé : le chantier disparaît de sa liste et lui répond 403 ; il quitte le groupe du chantier s'il n'y a plus d'étape.
- Étape terminée : le chantier reste le sien (l'étape n'est pas retirée), lisible jusqu'à la fin de son accès.
- Chantier terminé ou facturé : lisible, rien ne s'y ajoute et rien ne s'en retire (D-561) ; le mot « facturé » n'apparaît jamais chez lui (même état que pour le technicien).
- Deux sous-traitants de la même entreprise : deux comptes, chacun ses étapes ; aucun partage de compte.
- Changement d'entreprise : le bureau change l'entreprise d'un sous-traitant ; ses photos et observations gardent leur auteur et montrent son entreprise du moment.
- Double authentification perdue (téléphone perdu, codes de secours épuisés) : le bureau la réinitialise ; le sous-traitant la réactive à sa connexion suivante, avant toute autre page.
- Mot de passe oublié : le bureau lui donne un nouveau mot de passe provisoire, à changer à la connexion suivante, dans les 30 jours ; ensuite la connexion est refusée et la page dit d'en demander un nouveau (D-556).
- Employé qui devient sous-traitant, ou l'inverse : le rôle ne change pas ; on crée un autre compte (FR-005).
- Fin d'accès avant la fin de ses étapes : rien ne l'empêche ; la fiche du sous-traitant le signale au bureau.
- L'accès se termine pendant un envoi de photo : une requête qui arrive après 0 h est refusée et rien n'est enregistré ; une requête déjà acceptée avant 0 h se termine (TM-072).
- Sous-traitant dont l'accès a pris fin : il reste dans les équipes où il était et dans le groupe du chantier, sans pouvoir se connecter ni recevoir de notification ; une nouvelle date lui rend ses chantiers et son groupe sans autre geste.
- Deux changements d'équipe simultanés sur le même chantier : un seul groupe, avec les sous-traitants voulus par le dernier état des étapes.
- Deux personnes du bureau changent la même fin d'accès : la dernière enregistrée gagne ; le journal garde les deux.
- Groupe du chantier archivé par la Direction : le sous-traitant le lit sans y écrire (règle des groupes, F10) ; un sous-traitant mis ensuite sur une étape y est ajouté comme membre, toujours en lecture seule.
- Nom du groupe déjà pris par un autre groupe (sans tenir compte des majuscules) : Fildeau ajoute un numéro (« (2) ») pour le rendre unique. Nom de chantier long : le nom du groupe le coupe pour tenir, numéro compris, dans les 60 caractères d'un nom de groupe.
- Sous-traitant retiré d'un groupe puis remis sur une étape du chantier : il revient dans le groupe et lit la conversation depuis ce nouvel ajout seulement.
- Adresse qui n'existe pas ou mal formée : 403 pour le sous-traitant, comme toute page hors de sa liste ; les autres rôles gardent leur réponse habituelle (404).
- Deux personnes du bureau créent en même temps la même entreprise : une seule fiche, reprise par les deux sous-traitants.
- Nom d'entreprise ou de sous-traitant très long : il passe à la ligne ; aucun défilement de côté à 320 px.
- Le jour courant est celui de Genève (Europe/Zurich), comme partout dans Fildeau ; la fin d'accès suit les changements d'heure.
- Deux personnes du bureau créent au même instant deux comptes d'une même entreprise sans groupe : un seul groupe est créé, avec les deux comptes.
- Le nom de l'entreprise est déjà pris par un groupe actif : le groupe reçoit le nom suivi de « (2) », « (3) »… ; à sa réactivation, si son nom a été repris entre-temps, il est renommé de même.
- L'entreprise est renommée dans le répertoire : le nom du groupe ne change pas (le bureau le renomme à la main s'il le souhaite).
- Le dernier compte de l'entreprise est désactivé (seulement possible après un retour arrière vers une version d'avant F11, runbook : les pages des comptes ne montrent pas les sous-traitants) : le groupe est archivé la nuit suivante ; le compte en est retiré au prochain geste sur un compte de l'entreprise.
- Deux comptes changent d'entreprise au même instant en sens contraire (de A vers B et de B vers A) : les deux gestes aboutissent, les entreprises étant toujours verrouillées dans le même ordre (D-519).
- Le bureau enregistre la fiche d'un compte sans rien changer : les membres du groupe de l'entreprise sont remis en ordre (FR-032).
- Le passage de la nuit échoue pour une entreprise : les autres sont traitées, puis l'alerte de l'effacement de la nuit part (D-519).

## Requirements *(mandatory)*

### Functional Requirements

**Rôle, comptes et entreprises**

- **FR-001**: Fildeau DOIT offrir un rôle « Sous-traitant », distinct de Direction, Bureau et des employés du terrain : un compte par personne ; aucune fiche d'employé, aucun congé, aucune heure, aucune intervention, aucun planning du terrain.
- **FR-002**: Chaque sous-traitant DOIT être rattaché à exactement une entreprise du répertoire et avoir une date de fin d'accès (dernier jour inclus) ; un compte sous-traitant sans entreprise ou sans date de fin ne peut pas exister, et cette règle est garantie par la base de données, pas seulement par les formulaires.
- **FR-003**: Le bureau (Direction et Bureau) DOIT pouvoir créer un sous-traitant (prénom, nom de famille, identifiant proposé d'après eux comme pour un employé (D-721), téléphone et e-mail facultatifs, entreprise existante ou nouvelle, date de fin d'accès, mot de passe provisoire valable 30 jours (D-556) ; le nom de famille ne peut pas être l'identifiant, majuscules comprises, D-373), modifier ses noms, coordonnées, entreprise et fin d'accès, mettre fin à son accès, le rétablir avec une nouvelle date, lui donner un nouveau mot de passe provisoire (ce qui débloque sa connexion, D-712), débloquer sa connexion après trop de mots de passe faux (D-713) et réinitialiser sa double authentification. Ces gestes ne visent que des comptes sous-traitants ; chacun est inscrit au journal (qui, quoi, quand), sans mot de passe ni secret. Les comptes des employés restent gérés par la Direction seule, comme aujourd'hui (D-300).
- **FR-004**: La date de fin d'accès saisie DOIT être aujourd'hui ou plus tard, et au plus 366 jours après le jour de la saisie ; elle se prolonge autant de fois que nécessaire. Seul « Mettre fin à l'accès » la place dans le passé (hier).
- **FR-005**: Le rôle d'un compte est fixé à sa création : un compte sous-traitant ne devient pas un compte d'employé, et l'inverse ; les formulaires des comptes d'employés ne proposent jamais le rôle « Sous-traitant ». Les pages du personnel ne comptent jamais un sous-traitant : ni « Employés » (liste, présence, groupe « Employés » de la recherche globale), ni « Congés » ; sa fiche d'employé et sa fiche de compte n'existent pas pour lui (introuvables).
- **FR-006**: Le répertoire DOIT contenir des entreprises : nom (obligatoire, unique sans tenir compte des majuscules, des accents ni des espaces en trop), métier, téléphone, e-mail, adresse et remarques (facultatifs) ; une fiche qui liste ses sous-traitants (nom, fin d'accès, état) ; modification par le bureau (un nom changé vers celui d'une autre entreprise est refusé) ; deux créations simultanées du même nom donnent une seule entreprise ; chaque création et chaque modification est inscrite au journal ; jamais de suppression ; la recherche du répertoire trouve une entreprise par début de mot de son nom ou de son métier, sans accents ni majuscules.
- **FR-007**: La rubrique « Chantiers » du bureau DOIT avoir deux onglets, « Chantiers » et « Sous-traitants » ; le menu reste celui de la maquette (D-144, D-304). La liste des sous-traitants (onglet « Sous-traitants », au bureau seulement) DOIT montrer, comme les listes de s1-16 : nom, entreprise et métier, fin d'accès (« Actif jusqu'au … » ou « Accès terminé le … »), double authentification à activer, écrite seulement quand elle manque (la fiche l'écrit toujours ; relecture iPad R-121, D-539), nombre de ses chantiers ; nom et métier entiers, jamais coupés ; une recherche par nom ou entreprise ; un filtre « Actifs » (par défaut), « Accès terminé », « Tous » ; le bouton « Ajouter » (nommé « Ajouter un sous-traitant » pour les lecteurs d'écran, R-121).
- **FR-008**: La fiche d'un sous-traitant (bureau) DOIT montrer ses coordonnées, son entreprise, sa fin d'accès, l'état de sa double authentification et ses étapes (chantier, étape, dates, fin annoncée), et signaler une étape qui finit après la fin d'accès.

**Connexion, double authentification et fin d'accès**

- **FR-009**: À sa première connexion, le sous-traitant DOIT changer son mot de passe provisoire puis activer la double authentification, avec la méthode du bureau (application d'authentification et codes de secours, lot T2) ; tant que ce n'est pas fait, seules l'étape à faire (changement du mot de passe, activation) et la déconnexion lui sont ouvertes, et toute autre page le renvoie à l'étape à faire. Il n'a aucun délai de grâce.
- **FR-010**: Ensuite, chaque connexion DOIT demander le mot de passe puis un code ou un code de secours, comme pour le bureau ; après une réinitialisation par le bureau, il réactive la double authentification avant toute autre page ; une réinitialisation, comme « Mettre fin à l'accès », ferme ses sessions et rend caducs ses appareils reconnus (règle de T2, D-164).
- **FR-011**: Dès 0 h (heure suisse) le lendemain de sa date de fin d'accès, le sous-traitant NE DOIT plus pouvoir se connecter : message clair après un mot de passe juste (texte de US4, scénario 1), message habituel après un mot de passe faux ; toute session ouverte se ferme à sa requête suivante, avec le même message ; une connexion en attente de son code est refusée.
- **FR-012**: « Mettre fin à l'accès » DOIT fermer ses sessions tout de suite et retirer ses appareils inscrits aux notifications ; aucune notification n'est envoyée à un sous-traitant dont l'accès a pris fin.

**Ce que voit le sous-traitant**

- **FR-013**: Le sous-traitant DOIT voir seulement ses chantiers (les chantiers non annulés dont une étape non retirée l'a dans son équipe) ; un chantier cesse d'être le sien dès que cette condition tombe. Seule l'équipe d'une étape lui donne un chantier : il n'est jamais responsable d'un chantier ni membre de son équipe par défaut (FR-026).
- **FR-014**: Sa liste « Chantiers » DOIT être celle du technicien (recherche, filtres d'état sans « Annulés », cartes sans client ni montant), limitée à ses chantiers.
- **FR-015**: La fiche d'un de ses chantiers DOIT être celle du technicien : nom, numéro, adresse, période, avancement, toutes les étapes (rang, libellé, dates, état, fin annoncée), photos, observations, plans et documents montrés à l'équipe et sans prix ; jamais le panneau du bureau, un encadré ajouté à la fiche par un autre lot (documents de l'immeuble du lot F8, stock, encadrés à venir) sauf s'il lui est expressément ouvert, un client ni un occupant.
- **FR-016**: Son accueil DOIT reprendre l'accueil du technicien au téléphone (s1-07) : salutation, chiffres « Chantier » et « Pas terminées » (jamais d'intervention ni d'heures), onglets « Aujourd'hui » et « À venir » avec ses étapes (chantier, libellé, dates, état, lien vers la fiche) et, sous « Pas encore terminées », ses étapes en retard (D-272), « Accès rapide » limité à « Chantiers » et « Groupes de discussion » ; la même page sert au grand écran.
- **FR-017**: Son menu ☰ DOIT contenir seulement « Accueil », « Chantiers » et « Groupes de discussion » ; ses onglets du bas « Accueil », « Chantiers », « Groupes » et « Profil » ; aucun champ de recherche ; son profil montre son nom, son entreprise, sa fin d'accès, le changement de mot de passe, la double authentification et ses appareils, sans congés ni fiche d'employé.
- **FR-018**: Dans le groupe de chacun de ses chantiers, le sous-traitant DOIT lire et écrire messages et fichiers comme tout membre, à partir de son arrivée dans le groupe : les messages, fichiers et lignes d'information d'avant ne lui sont jamais montrés, ni dans l'aperçu de la liste des groupes ni dans le nombre de messages non lus (un rajout repart de sa nouvelle arrivée), alors que les employés gardent toute la conversation ; il ne voit aucun autre groupe, ne crée aucun groupe et ne gère aucun membre.

**Cloisonnement**

- **FR-019**: Toute adresse de Fildeau DOIT répondre 403 au sous-traitant, sauf une liste fermée de pages qui lui sont expressément ouvertes : connexion et déconnexion, changement de mot de passe, double authentification, profil et appareils, accueil, liste et fiche de ses chantiers avec leurs photos, plans et documents permis, ajout et retrait de ses photos et observations, annonce de fin, groupes de ses chantiers, notifications, logo du site. Une page ajoutée plus tard lui reste fermée tant qu'elle n'entre pas dans cette liste (refus par défaut) ; une adresse qui n'existe pas lui répond aussi 403.
- **FR-020**: Sur une page ouverte, chaque objet DOIT être vérifié : un chantier qui n'est pas le sien ou n'existe pas, une photo, un plan, un document ou une observation d'un autre chantier, une étape qui n'est pas la sienne pour l'annonce de fin, un groupe d'un autre chantier répondent 403, sans révéler si l'objet existe : toute réponse « introuvable » qui lui serait faite devient 403.
- **FR-021**: Le sous-traitant NE DOIT jamais voir un prix, un montant, un devis, une facture, les mots « facturé » ou « à facturer », un client (demandeur), un occupant ou une intervention, par aucun chemin : pages et titres, encadrés de la fiche, fichiers et vignettes, nombres et pastilles, notifications, messages d'erreur, et le groupe du chantier pour tout ce qui précède son arrivée (FR-018).
- **FR-022**: Les notifications envoyées à un sous-traitant DOIVENT se limiter à celles des groupes de ses chantiers (ajout à un groupe, nouveau message) ; aucune ne porte sur un dépannage, un entretien, un congé, un bon reçu ou la facturation. *Étendue par la spécification 024 (FR-015 à FR-020, D-494) : s'y ajoutent les messages d'équipe des étapes de ses chantiers (ajout à une étape, retrait, étape déplacée, chantier annulé ou réactivé), avec les mêmes interdits ; la contradiction relevée par le cahier de recette est levée ainsi (D-535).*

**Gestes du sous-traitant**

- **FR-023**: Sur ses chantiers ni terminés ni facturés, le sous-traitant DOIT pouvoir ajouter des photos et des observations, au chantier ou à une de ses étapes (seules ses étapes lui sont proposées), et retirer les siennes, avec les mêmes limites de fichiers que le technicien ; sur un chantier terminé ou facturé, ajout et retrait sont refusés avec le même message, contrôlés sous le verrou du chantier (D-561).
- **FR-024**: Il NE DOIT pas terminer ni rouvrir une étape, ajouter un plan ou un document, ni modifier une étape ou un chantier.
- **FR-025**: Sur une de ses étapes non terminée d'un chantier ni terminé ni facturé, il DOIT pouvoir annoncer une date de fin (de aujourd'hui à 366 jours plus tard) avec une remarque facultative de 200 caractères au plus ; la dernière annonce s'affiche sur l'étape (« Fin annoncée le … par … ») pour le bureau et l'équipe, une ligne l'annonce dans le groupe du chantier, et chaque annonce est inscrite au journal.

**Équipes, groupe du chantier et planning**

- **FR-026**: Le choix de l'équipe d'une étape (bureau) DOIT proposer, après les techniciens, les sous-traitants dont l'accès court, sous la forme « Nom Prénom — Entreprise » ; un sous-traitant dont l'accès a pris fin n'est plus proposé mais reste dans les équipes où il était. Le choix du responsable et de l'équipe par défaut d'un chantier ne propose jamais un sous-traitant, et un envoi forgé qui l'y mettrait est refusé.
- **FR-027**: Le groupe du chantier DOIT être créé automatiquement quand un premier sous-traitant est mis sur une étape d'un chantier qui n'en a pas, nommé « numéro · nom du chantier » (coupé pour tenir dans les 60 caractères d'un nom de groupe, rendu unique au besoin), avec le responsable, l'équipe par défaut et les équipes des étapes (comptes actifs seulement) et les sous-traitants du chantier ; un chantier a au plus un groupe et un groupe au plus un chantier. Ensuite, chaque sous-traitant mis sur une étape du chantier y est ajouté, et celui qui n'est plus sur aucune étape non retirée d'un chantier non annulé en est retiré, avec les lignes d'information des groupes (F10). Un employé qui arrive ensuite au chantier (équipe d'une étape, équipe par défaut ou responsable, compte actif) y est ajouté et prévenu au geste suivant sur les étapes (cahier de recette V6, 22.12.2026, D-624) ; aucun employé n'en est retiré tout seul, ni rajouté après avoir été retiré du groupe : les membres employés se gèrent ensuite à la main, comme dans tout groupe.
- **FR-028**: Seules les étapes des chantiers et l'entreprise des comptes (FR-031) décident des sous-traitants d'un groupe : le bureau ne peut ni créer un groupe avec un sous-traitant, ni en ajouter ou en retirer un à la main.

**Groupe de l'entreprise (US9 ; 22.12.2026)**

- **FR-031**: Chaque entreprise qui a un compte sous-traitant DOIT avoir un groupe, créé automatiquement au premier geste sur un de ses comptes (création, modification, fin d'accès) quand un de ses comptes actifs a un accès qui court, nommé comme l'entreprise (coupé pour tenir dans les 60 caractères d'un nom de groupe, rendu unique au besoin), avec la personne qui agit, les comptes actifs de la Direction et du Bureau et les comptes actifs de l'entreprise ; une entreprise a au plus un groupe et un groupe au plus une entreprise ; le nom du groupe ne suit pas un renommage de l'entreprise.
- **FR-032**: À chaque geste sur un compte de l'entreprise (y compris une fiche enregistrée sans changement), Fildeau DOIT y ajouter ses comptes actifs et en retirer le compte qui a changé d'entreprise ou a été désactivé, avec les lignes d'information des groupes (F10) ; aucun technicien ni sous-traitant d'une autre entreprise n'en est jamais membre ; les employés s'y gèrent ensuite à la main (spec 012, FR-002).
- **FR-033**: Le groupe de l'entreprise DOIT être archivé quand plus aucun compte actif de l'entreprise n'a d'accès qui court, et réactivé quand un accès reprend : au geste qui change l'accès, avec la ligne d'information au nom de la personne ; sinon au passage de la nuit (date de fin atteinte, compte désactivé), sans ligne, au journal au nom de Fildeau. Fildeau ne change l'état du groupe que quand l'accès de l'entreprise change : un archivage ou une réactivation à la main de la Direction reste. Une entreprise enregistrée avant ce lot dont un compte a un accès qui court reçoit son groupe au passage de la nuit, ses lignes d'information au nom de la personne qui a enregistré l'entreprise, sans notification (ni cloche ni téléphone) et au journal au nom de Fildeau ; cette personne n'en est membre que si son compte est actif (D-514). Un échec du passage de la nuit pour une entreprise n'arrête pas les autres et déclenche l'alerte de l'effacement de la nuit (D-519).
- **FR-029**: Le planning du bureau (semaine, tableau de bord, mois et jour) DOIT montrer chaque sous-traitant qui a une étape dans la période, après les employés, avec son nom et son entreprise ; ses étapes y sont dessinées comme celles des techniciens ; un sous-traitant sans étape dans la période n'y figure pas.

**Look**

- **FR-030**: Les pages du sous-traitant au téléphone DOIVENT être quasi identiques aux maquettes : accueil comme s1-07, fiche comme s1-08 (et s1-10 pour le chantier) ; les pages du bureau (liste et fiche des sous-traitants, entreprises) comme les listes de s1-16 ; tout écart est justifié (WCAG AA, règle de sécurité ou forme des données réelles). Cibles tactiles de 44 px au téléphone (FR-025 du look) ; aucun défilement de côté à 320 px.
- **FR-031**: Une fin annoncée qui dépasse la fin prévue de l'étape DOIT prévenir la Direction comme un retard (cloche et appareil) : numéro du chantier, rang de l'étape et les deux dates, jamais un nom, une adresse, une remarque ou un prix ; une fin à la date prévue ou avant ne prévient personne, ni la même date annoncée de nouveau avec une autre remarque *(lot « premiers pas » et relecture iOS, 22.12.2026)* (D-534).
- **FR-034** (R40-4, R40-6): La liste des sous-traitants, la fiche de l'entreprise et sa fiche DOIVENT dire quand une de ses étapes finit après son accès, avec « Prolonger l'accès » ; un accès coupé par « Mettre fin à l'accès » DOIT porter le jour du geste, partout où sa fin est écrite *(D-684, D-685, 23.12.2026)*.
- **FR-035** (R39-5): Une fin annoncée avant le début de l'étape DOIT être refusée ; l'aide du champ dit le premier jour possible *(D-685, 23.12.2026)*.
- **FR-036** (R39-3, R39-4): L'accueil du sous-traitant DOIT dire ce que compte sa tuile (« Chantier aujourd'hui ») et, un jour sans étape, montrer sa prochaine étape et sa carte ; « Chantiers » et la fiche disent son étape et ses dates *(D-802, 23.12.2026)*.

### Key Entities *(include if feature involves data)*

- **Sous-traitant** : un compte du rôle « Sous-traitant » : prénom, nom, identifiant, téléphone et e-mail facultatifs, mot de passe, double authentification, date de fin d'accès ; rattaché à une seule entreprise ; jamais employé, jamais technicien.
- **Entreprise** : une entreprise extérieure du répertoire : nom unique (sans majuscules, accents ni espaces en trop), métier, téléphone, e-mail, adresse, remarques ; ses sous-traitants ; jamais supprimée.
- **Fin annoncée** : portée par une étape : date, remarque facultative, auteur, moment ; la dernière fait foi ; le journal garde les précédentes.
- **Groupe du chantier** : un groupe de discussion (F10) lié à un seul chantier, et un chantier à un seul groupe ; créé avec son premier sous-traitant.
- **Groupe de l'entreprise** : un groupe de discussion lié à une seule entreprise, et une entreprise à un seul groupe ; créé au premier compte de l'entreprise dont l'accès court ; garde l'état de l'accès de l'entreprise vu au dernier passage.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100 % des adresses de Fildeau hors de la liste fermée de ses pages répondent 403 à un sous-traitant, en GET, HEAD et POST (un test parcourt toutes les routes, celles d'un lot futur comprises) ; 100 % des objets des chantiers qui ne sont pas les siens répondent 403 (chantier, photo, vignette, plan, document, observation, annonce, groupe), comme 100 % des objets absents et des adresses inconnues ou mal formées essayés ; les autres rôles gardent leurs réponses.
- **SC-002**: Sur des données piégées (prix, montants, client, occupant, mots de la facturation) posées sur le chantier, ses étapes, ses documents à prix et réservés au bureau, son immeuble, les interventions du même immeuble et les messages du groupe d'avant son arrivée, aucune page ni aucun fichier ouvert au sous-traitant n'en montre un seul.
- **SC-003**: Le lendemain de la fin d'accès à 0 h 00 (heure suisse), 100 % des tentatives sont refusées (connexion, session ouverte, connexion en attente du code) ; la veille à 23 h 59, il entre.
- **SC-004**: Le bureau crée un sous-traitant et le met sur une étape en moins de deux minutes.
- **SC-005**: Au téléphone, après sa connexion, un sous-traitant ouvre la fiche d'un de ses chantiers et y ajoute une photo en moins d'une minute.
- **SC-006**: Les nouvelles pages passent les contrôles d'accessibilité automatiques sans violation, sans défilement de côté à 320 px avec le pire cas de texte ; cibles de 44 px au téléphone ; le tableau de bord tient toujours sur 1280 × 720.
- **SC-007**: Les planches côte à côte avec s1-07, s1-08 et s1-16 ne montrent aucun écart non justifié.
- **SC-008**: Un sous-traitant ajouté à un groupe qui a déjà des messages et des fichiers n'en lit aucun (0 sur 100 % des lectures du groupe) ; un sous-traitant au nom piégé n'apparaît sur aucune page du personnel (« Employés », présence, « Congés », recherche globale), et ses fiches d'employé et de compte répondent 404.
- **SC-009**: Après un changement d'entreprise ou une fin d'accès, un sous-traitant n'est membre d'aucun groupe d'une autre entreprise (100 % des cas essayés) ; le groupe d'une entreprise sans accès qui court est archivé au plus tard le matin qui suit la date de fin.

## Assumptions

- « Le bureau » désigne les comptes actifs Direction et Bureau : tous deux gèrent les sous-traitants, sans risque d'élévation de droits puisque le rôle d'un sous-traitant est fixé et le plus restreint.
- Le nombre de sous-traitants est inconnu (contradiction 6 de la discovery) : quelques dizaines au plus ; aucune limite n'est imposée.
- Le client règle avec ses sous-traitants la confidentialité des données (backlog F11) ; Fildeau montre l'adresse du chantier, nécessaire pour s'y rendre, et jamais d'occupant ni de client.
- La double authentification du bureau (T2) est reprise telle quelle : application d'authentification à codes temporaires et codes de secours.
- Les photos et observations d'un sous-traitant restent sur le chantier après sa fin d'accès, avec son nom ; un compte sous-traitant n'est jamais supprimé (historique) : sa fin d'accès suffit à le rendre inutilisable.
- Le sous-traitant voit toutes les étapes de ses chantiers (dates et états des autres corps de métier), pour se coordonner ; il n'agit que sur les siennes.
- Les documents de l'immeuble du chantier (lot F8) restent au bureau et aux techniciens : ils peuvent concerner d'autres travaux, des occupants ou des contrats.

## Dependencies

- Lots F5 (chantiers, spécification 011), F8 (documents, spécification 016 : documents de l'immeuble sur la fiche), F10 (groupes de discussion, spécification 012), T2 (double authentification, spécification 008), F2 (notifications, spécification 004), tous dans `main`.
- Lots en parallèle : F6 (heures, touche les chantiers), F9 (dépôt et stocks : écrans du terrain et notifications), T4 (préproduction). `main` est fusionnée souvent dans la branche ; pour une migration en double, le dernier arrivé renumérote.

## Out of Scope

- Un groupe par compte sous-traitant : un groupe par entreprise (US9, D-512) suffit.
- Sous-traitants sur des dépannages ou des entretiens ; leurs heures, leurs devis et leurs factures.
- Ajout de plans ou de documents par un sous-traitant : il ajoute des photos et des observations.
- Un compte partagé par toute une entreprise (un compte par personne).
- Nouvelles sortes de notifications (par exemple « vous avez été mis sur une étape ») : le groupe du chantier suffit dans ce lot. *Faites depuis par la spécification 024 (FR-015 à FR-020, D-494).*
- Connexion sans double authentification, ou par lien envoyé par e-mail.
- Entreprises dans la recherche globale de l'en-tête (lot F8) : elles sont dans la recherche du répertoire.

## Questions pour le client

- Le Bureau peut-il gérer les sous-traitants comme la Direction (création, fin d'accès, réinitialisations) ?
- Un an au plus pour la fin d'accès, prolongeable : est-ce le bon rythme ?
- Le sous-traitant doit-il pouvoir terminer lui-même son étape, ou seulement annoncer sa fin ?
- Le sous-traitant doit-il voir les étapes des autres corps de métier de son chantier, ou seulement les siennes ?
