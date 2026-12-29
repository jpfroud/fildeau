# Feature Specification: Planning par mois et par jour

**Feature Branch**: `001-v1-intervention-complete` (branche durable du projet ; la fonctionnalité 002 vit dans `specs/002-planning-mois-jour/`)

**Created**: 2026-12-13

**Status**: Brouillon. Rédigée d'après les premiers retours du client sur le planning (13.12.2026) et le périmètre accordé par JP le même jour. Les choix recommandés sont appliqués sans attendre (consigne de JP : ne pas bloquer) ; ils sont listés dans « Clarifications », « Assumptions » et « Questions pour le client », à revoir avec JP ou le client.

**Input**: User description : « Premiers retours du client sur le planning : se repérer par jour et voir vite qui est disponible, et quand ; une couleur par personne, avec son nom visible ; fonctionner comme l'agenda de son téléphone, surtout sur téléphone : la vue du mois donne les repères, et toucher un jour affiche la liste des rendez-vous avec leurs horaires. Périmètre accordé par JP : vue du mois pensée pour le téléphone, vue du jour, une couleur par intervenant (jamais la couleur seule), disponibilité honnête en quatre états, saisie des absences avec des motifs neutres, horaires de l'entreprise dans « Réglages » sans valeur inventée. »

Contexte : depuis L2 (V1), le bureau voit le planning de la semaine, une ligne par intervenant (FR-032 et D-034 de la V1). Les rendez-vous ont un créneau (matin, après-midi, toute la journée) ou des heures précises (D-032). Il n'existe en base ni absence ni horaire de travail (backlog : B-43, B-52, cités d'après `docs/plans/backlog.md` ; la discovery du Drive n'a pas été relue pour ce lot). Les deux messages actuels de planning vide ne sont pas des défauts : aucun intervenant n'est coché « intervient sur le terrain », ou aucune intervention n'est planifiée.

Vocabulaire repris de la V1 : « intervenant » = tout compte affecté à une intervention ou coché « intervient sur le terrain » ; « bureau » = rôles Bureau et Direction ; « technicien » = le rôle et ses restrictions.

## Clarifications

### Session 2026-12-13

Réponses par défaut : l'option recommandée est appliquée sans attendre JP (consigne du 11.12.2026, rappelée le 12.12.2026 : ne pas bloquer). Chacune est à revoir avec lui ou le client.

- Q: Quand Fildeau peut-il afficher « Disponible » pour un intervenant ? → A: Seulement si les horaires de ce jour de la semaine sont saisis, que la Direction a coché dans « Réglages » que les absences de l'équipe sont tenues dans Fildeau, et que l'intervenant n'a ce jour-là aucune intervention sans heure précise ; les plages affichées sont les horaires moins les interventions et les absences. Sinon : « Rien de planifié », et la page dit pourquoi (devenu « Disponibilité inconnue » à la recette finale, N-G2, FR-036).
- Q: Que voit un technicien des absences ? → A: Rien, pas même les siennes : les pages des absences lui sont refusées et ses écrans n'en parlent pas ; le bureau le prévient. Révisé le 22.12.2026 (D-401) : « Ma semaine » montre ses propres jours d'absence par leur seul motif neutre, comme « Mes heures » (spécification 015) ; jamais ceux d'un autre ; l'accueil et « Mon planning » n'en parlent toujours pas.
- Q: Comment corrige-t-on une absence mal saisie ? → A: On la retire, puis on la saisit de nouveau ; pas de modification sur place. Le journal garde l'ajout et le retrait.
- Q: Que montre la vue du jour pour un intervenant qui a à la fois une absence et des interventions ? → A: Toutes ses lignes, dans l'ordre : absences, puis interventions ; ensuite, s'il ne reste rien d'autre à dire, une seule ligne parmi « Disponible » (avec ses plages), « Rien de planifié » ou « Hors horaires ». Quand les horaires et les absences sont connus mais qu'aucune plage ne reste, la ligne dit « Aucune plage libre ».
- Q: Peut-on saisir une absence pour des jours passés ? → A: Oui, pour corriger l'historique, sans alerte particulière ; seules les dates de 2000 à 2100 sont admises.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Voir le mois et repérer qui travaille (Priority: P1)

Le patron ouvre « Planning » sur son téléphone. Le mois en cours s'affiche comme dans l'agenda d'un téléphone : une grille du lundi au dimanche ; chaque jour porte un repère par intervenant qui a au moins une intervention ce jour-là (sa couleur et ses initiales), et un repère distinct pour chaque intervenant absent. Une légende donne le nom complet derrière chaque couleur et chaque jeu d'initiales. Il passe d'un mois à l'autre et touche un jour pour en voir le détail (User Story 2). La vue de la semaine reste disponible.

**Why this priority**: c'est la demande principale du client (13.12.2026) : se repérer par jour, surtout sur le téléphone.

**Independent Test**: avec des données fictives (deux intervenants, des interventions sur le mois), ouvrir le mois sur un écran de 390×844 : chaque jour occupé montre les bonnes initiales dans la bonne couleur ; toucher un jour ouvre ce jour ; mois suivant et précédent fonctionnent.

**Acceptance Scenarios**:

1. **Given** deux intervenants ayant chacun une intervention le 14.12.2026, **When** le bureau ouvre le mois de décembre 2026, **Then** le 14 porte les initiales des deux, chacune dans la couleur de la personne, et la légende donne leurs noms complets.
2. **Given** une intervention du 14 au 16.12.2026 pour un intervenant, **When** le mois s'affiche, **Then** son repère figure les 14, 15 et 16.
3. **Given** plus de quatre intervenants occupés le même jour, **When** le mois s'affiche, **Then** le jour montre les quatre premiers dans l'ordre alphabétique et « +N » pour les autres ; la vue du jour les liste tous.
4. **Given** le mois de décembre 2026, **When** le bureau touche « Mois suivant », **Then** janvier 2027 s'affiche ; « Aujourd'hui » ramène au mois en cours.
5. **Given** le mois affiché, **When** le bureau touche un jour (y compris un jour du mois voisin, grisé), **Then** la vue de ce jour s'ouvre.
6. **Given** une adresse avec un mois invalide, **When** la page s'ouvre, **Then** le mois en cours s'affiche, sans erreur.
7. **Given** une intervention « À planifier » ou « Annulée », **When** le mois s'affiche, **Then** elle n'y figure jamais.
8. **Given** le menu, **When** le bureau touche « Planning », **Then** le mois s'ouvre ; des onglets mènent à la semaine, au jour et aux absences.

---

### User Story 2 - Le détail d'un jour (Priority: P1)

Depuis le mois (ou par ses propres flèches), la vue d'un jour liste les rendez-vous triés par heure : horaire, numéro de la demande (lien vers sa fiche), badge « Urgent », statut, intervenants (couleur et nom complet) et adresse courte. Sous la liste, une ligne par intervenant dit où il en est ce jour-là (User Story 4).

**Why this priority**: c'est la seconde moitié de la demande : « toucher un jour affiche la liste des rendez-vous avec leurs horaires ».

**Independent Test**: trois interventions fictives le même jour, à 13:00, à 08:00 et « matin » ; la vue du jour les montre dans l'ordre « matin », 08:00, 13:00, chacune avec le nom de son intervenant à côté de sa couleur et un lien vers sa fiche.

**Acceptance Scenarios**:

1. **Given** trois interventions le 14.12.2026 (« matin », 08:00–10:00, 13:00–15:00), **When** le bureau ouvre ce jour, **Then** elles apparaissent dans cet ordre ; la première porte « matin · heure non précisée ».
2. **Given** une intervention affectée à deux intervenants, **When** le jour s'affiche, **Then** les deux noms figurent, chacun avec sa couleur ; jamais une couleur sans nom.
3. **Given** un rendez-vous de la liste, **When** le bureau touche son numéro, **Then** la fiche de l'intervention s'ouvre.
4. **Given** la vue d'un jour, **When** le bureau touche « Jour suivant », « Jour précédent », « Aujourd'hui », « Mois » ou « Semaine », **Then** la vue demandée s'ouvre, au bon jour, au mois ou à la semaine de ce jour.
5. **Given** un jour sans rendez-vous, **When** il s'affiche, **Then** la page dit « Aucun rendez-vous ce jour » et garde les lignes des intervenants.

---

### User Story 3 - Saisir les absences (Priority: P2)

Le bureau ou la Direction saisit les absences des intervenants : intervenant, premier et dernier jour, toute la journée, le matin ou l'après-midi, et un motif neutre (congé, formation, autre). Aucun champ libre : jamais de motif de santé. L'absence apparaît dans le mois et dans le jour ; elle se retire (le journal garde qui, quand). Planifier un intervenant absent, ou saisir une absence pendant une de ses interventions, donne une alerte sans bloquer.

**Why this priority**: sans absences, Fildeau ne peut pas dire honnêtement qui est disponible (consigne de JP) ; c'est le premier préalable de la disponibilité.

**Independent Test**: saisir un congé fictif du 21 au 31.12.2026 pour un intervenant ; il apparaît absent ces jours-là dans le mois et le jour ; le retirer le fait disparaître, et le journal en garde la trace.

**Acceptance Scenarios**:

1. **Given** la page « Absences », **When** le bureau saisit un congé pour un intervenant du 21 au 31.12.2026, toute la journée, **Then** l'absence est listée ; ces jours-là, la vue du jour dit « Absent (congé) » et le mois porte son repère d'absence.
2. **Given** le formulaire, **When** il s'affiche, **Then** il ne propose que « Congé », « Formation » et « Autre », sans champ libre ; une autre valeur envoyée est refusée.
3. **Given** une absence existante du même intervenant sur ces jours et ce moment, **When** le bureau en saisit une seconde qui la chevauche, **Then** elle est refusée avec un message.
4. **Given** un intervenant planifié le 22.12.2026, **When** le bureau saisit son absence ce jour-là, **Then** elle est enregistrée avec une alerte qui nomme la demande concernée.
5. **Given** un intervenant absent le 22.12.2026, **When** le bureau le planifie ce jour-là, **Then** la planification est enregistrée avec une alerte d'absence, jamais bloquée.
6. **Given** une absence, **When** le bureau la retire, **Then** elle disparaît du planning et de la liste ; le journal garde l'ajout et le retrait (qui, quand) ; rien n'est effacé.
7. **Given** un technicien, **When** il ouvre la page des absences ou envoie un ajout ou un retrait, **Then** il reçoit un refus (403).

---

### User Story 4 - Horaires de l'entreprise et disponibilité honnête (Priority: P2)

La Direction saisit les horaires de l'entreprise dans « Réglages » : elle coche les jours ouverts et saisit une seule fois leurs horaires habituels (une plage le matin et/ou l'après-midi), puis, au besoin, d'autres horaires pour un jour donné (par exemple le samedi matin seulement) ; rien n'est prérempli. La vue du jour dit pour chaque intervenant : « En intervention » (avec ses horaires), « Absent » (avec le motif), « Hors horaires » (jour fermé) ou « Rien de planifié ». « Disponible », avec ses plages, n'apparaît que si les horaires de ce jour sont saisis et que la Direction a confirmé que les absences sont tenues dans Fildeau ; jamais par simple absence de rendez-vous.

**Why this priority**: le client veut « voir vite qui est disponible, et quand » ; JP exige que cette information soit honnête.

**Independent Test**: sans horaires, aucun « disponible » ; avec des horaires fictifs et la confirmation des absences, un intervenant occupé de 08:00 à 10:00 un lundi est dit disponible sur le reste des plages de ce lundi.

**Acceptance Scenarios**:

1. **Given** aucun horaire saisi, **When** le bureau ouvre un jour, **Then** la page dit « Horaires non renseignés », n'affiche jamais « Disponible », et un intervenant sans intervention ni absence est « Disponibilité inconnue » (FR-017).
2. **Given** des horaires saisis mais les absences non confirmées, **When** le bureau ouvre un jour ouvré, **Then** les intervenants libres sont « Disponibilité inconnue » et un message dit pourquoi « Disponible » n'apparaît pas et qui peut le changer.
3. **Given** des horaires du lundi (07:30–12:00 et 13:00–17:00) et les absences confirmées, **When** un intervenant a une intervention de 08:00 à 10:00 ce lundi, **Then** il est « En intervention 08:00–10:00 » et « Disponible 07:30–08:00, 10:00–12:00, 13:00–17:00 ».
4. **Given** une intervention sans heure précise (matin, après-midi ou toute la journée), **When** le jour s'affiche, **Then** elle porte « heure non précisée » et cet intervenant n'est jamais « Disponible » ce jour-là.
5. **Given** le dimanche fermé, **When** le bureau ouvre un dimanche, **Then** un intervenant sans intervention est « Hors horaires » ; s'il a une intervention, elle s'affiche quand même.
6. **Given** une absence le matin seulement et les absences confirmées, **When** le jour s'affiche, **Then** il est « Absent le matin (congé) » et « Disponible » seulement sur les plages de l'après-midi.
7. **Given** le formulaire des horaires, **When** une fin précède son début, qu'une plage n'a qu'une de ses deux heures, que l'après-midi commence avant la fin du matin, ou qu'aucun jour n'a de plage, **Then** il est refusé avec un message ; le Bureau et le Technicien reçoivent un refus (403).

---

### User Story 5 - Droits : le technicien ne voit rien de plus (Priority: P1)

Les nouvelles vues sont celles du bureau. Le technicien garde « Mon planning » tel qu'il est : il ne voit ni le mois ni le jour du bureau, ni les absences (pas même les siennes, sauf ses jours d'absence dans « Ma semaine » depuis D-401), ni les horaires ; jamais de prix ni de facturation.

**Why this priority**: règle de la V1 et de la constitution (droits vérifiés côté serveur, tests négatifs) ; les absences sont des données personnelles d'employés.

**Independent Test**: un compte technicien reçoit 403 sur chaque nouvelle adresse, en lecture et en écriture ; ses écrans ne contiennent aucun mot de facturation, ni d'absence hors de « Ma semaine », où seuls ses propres jours d'absence paraissent (D-401).

**Acceptance Scenarios**:

1. **Given** un technicien connecté, **When** il ouvre le mois, le jour, les absences ou les horaires, ou envoie un formulaire à ces adresses, **Then** il reçoit 403.
2. **Given** un technicien absent, **When** il ouvre « Mon planning », **Then** rien n'y parle d'absence ; ses interventions s'affichent comme avant.
3. **Given** une personne non connectée, **When** elle ouvre une nouvelle adresse, **Then** elle est renvoyée vers la connexion.

---

### Edge Cases

- Intervenant désactivé, ou qui n'intervient plus sur le terrain, mais encore affecté dans le mois : il figure avec la même mention que dans la semaine (« compte désactivé », « n'intervient plus sur le terrain »).
- Plus d'intervenants que de couleurs (12) : les couleurs se répètent ; les initiales et les noms les distinguent.
- Deux personnes du mois avec les mêmes initiales : les initiales s'allongent jusqu'à être distinctes (par exemple « JDu » et « JDr ») ; sans prénom ni nom, le nom du compte sert.
- Intervention ou absence à cheval sur deux mois : elle apparaît sur les jours concernés de chaque mois.
- Mois de six semaines ; jours des mois voisins grisés mais utilisables.
- Changement d'heure (mars, octobre) : les jours sont des dates de Zurich ; les heures sont celles de l'horloge, sans effet sur l'affichage.
- Horaires d'un jour avec le matin seulement, ou l'après-midi seulement.
- Absence de l'après-midi un jour où l'entreprise ne travaille que le matin : rien ne change aux plages du matin.
- Adresse avec un mois, un jour ou une année hors de 2000 à 2100 : le mois ou le jour en cours.
- Nom très long : coupé dans les repères du mois, complet dans la légende et dans le jour.
- Absence de plus de 366 jours : refusée (saisir en plusieurs fois).
- Deux personnes du bureau saisissent en même temps deux absences qui se chevauchent pour le même intervenant : une seule est enregistrée.

## Requirements *(mandatory)*

### Functional Requirements

**Vue du mois (US1)**

- **FR-001**: Le système DOIT offrir au bureau une vue du mois : une grille du lundi au dimanche couvrant tout le mois (quatre à six semaines), avec les jours des mois voisins grisés, le jour en cours mis en évidence et, quand les horaires sont saisis, les jours fermés signalés.
- **FR-002**: Chaque jour DOIT porter un repère par intervenant ayant au moins une intervention au planning ce jour-là (mêmes statuts que la semaine : jamais « À planifier » ni « Annulée »), et un repère d'absence, d'aspect distinct, par intervenant absent ; chaque repère montre la couleur et les initiales, dans l'ordre alphabétique des noms, et un texte pour les lecteurs d'écran nomme chaque personne et son état.
- **FR-003**: Un jour DOIT montrer au plus quatre repères, puis « +N » pour les personnes restantes. Au téléphone (moins de 48rem), un jour DOIT écrire à la place deux chiffres : en plein, le nombre de personnes prises ce jour-là (en intervention ou sur chantier, chacune une fois) ; en pointillé, le nombre d'absents ; la phrase lue par les lecteurs d'écran et la page du jour nomment toujours chacun ; le planning d'une personne (FR-028) garde son repère (relecture du vrai Safari d'iPhone, R-13 : les quatre mêmes personnes chaque jour, puis « +4 » à « +7 » ; D-521).
- **FR-004**: Une légende DOIT associer chaque couleur et chaque jeu d'initiales du mois au nom complet de la personne, et désigner chaque sorte de repère par sa forme, jamais par sa couleur, qui est aussi celle d'une personne : plein (en intervention), avec un casque (sur chantier), en pointillé (absent) ; au téléphone, elle explique les deux chiffres (FR-003) et dit de toucher un jour pour savoir qui (R-13, D-521).
- **FR-005**: Le bureau DOIT pouvoir passer au mois précédent, au mois suivant et revenir au mois en cours ; « Planning » dans le menu ouvre le mois ; des onglets mènent au mois, à la semaine, au jour et aux absences.
- **FR-006**: Toucher un jour (lien de toute la case) DOIT ouvrir la vue de ce jour.

**Vue du jour (US2)**

- **FR-007**: La vue du jour DOIT lister les rendez-vous de ce jour : le matin d'abord (« matin », puis les heures précises qui commencent avant midi), puis « toute la journée », puis l'après-midi (« après-midi », puis ses heures précises), dans chaque partie par début, fin et numéro (relecture du vrai Safari d'iPhone, R-32 : « 08:00–10:00 » venait après chaque « journée » ; D-522 ; la semaine garde l'ordre de ses barres) ; chacun montre son horaire (« 08:00–10:00 », ou « Matin » en gras et « heure non précisée » en petit dessous, FR-036), le numéro avec un lien vers la fiche, le badge « Urgent », le statut, chaque intervenant (couleur et nom complet) et l'adresse courte (rue et numéro). Sous 64rem, l'état d'un rendez-vous et ses intervenants partagent une rangée, sous l'horaire et la barre (R-32 : quatre rangées par rendez-vous, 5 341 px pour une journée au téléphone).
- **FR-008**: La vue du jour DOIT offrir le jour précédent, le jour suivant, aujourd'hui, le mois de ce jour et la semaine de ce jour.

**Couleurs (US1, US2)**

- **FR-009**: Chaque intervenant DOIT recevoir automatiquement une couleur d'une palette de 12 : la première qui n'est pas déjà prise par un intervenant actif, gardée ensuite (stable) ; la même dans le mois, le jour et la semaine. Les couleurs ne se répètent que s'il y a plus d'intervenants que de couleurs.
- **FR-010**: Une couleur ne DOIT jamais être seule : initiales ou nom toujours à côté. Sur le thème sombre (D-014), le texte d'un repère DOIT atteindre un contraste de 4,5:1 et le repère 3:1 sur son fond ; repères lisibles à l'impression et en mode de contraste élevé ; la politique de sécurité du contenu reste inchangée.
- **FR-011**: Les initiales DOIVENT être la première lettre du prénom et celle du nom, avec les chiffres du nom ; si deux comptes ont les mêmes, elles s'allongent jusqu'à être distinctes ; sans prénom ni nom, le nom du compte sert. Une personne DOIT garder la même pastille sur toutes les pages qui montrent des collègues : planning, employés, urgence, heures, sous-traitants, discussions (lot L6, 22.12.2026, D-547).

**Absences (US3)**

- **FR-012**: Le Bureau et la Direction DOIVENT pouvoir saisir une absence : intervenant (actif, qui intervient sur le terrain), premier jour, dernier jour (366 jours au plus), moment (toute la journée, matin, après-midi, valable chaque jour) et motif parmi « Congé », « Formation », « Autre » ; aucun champ libre, jamais de motif de santé.
- **FR-013**: Une absence qui chevauche une autre absence du même intervenant (mêmes jours et même moment) DOIT être refusée, y compris quand deux saisies arrivent en même temps. Une absence pendant une intervention de cet intervenant, ou une planification pendant son absence, DOIT donner une alerte qui nomme la demande ou l'absence, sans bloquer.
- **FR-014**: Une absence DOIT pouvoir être retirée ; elle est alors marquée retirée (qui, quand) et sort du planning ; l'ajout et le retrait sont journalisés ; rien n'est effacé. Une absence ne se modifie pas : on la retire, puis on la saisit de nouveau. Les jours passés sont admis (correction de l'historique). L'intervenant est prévenu d'une absence notée ou retirée au planning tant qu'il en reste un jour à venir (constat R28-11, D-642) : cloche « Absence ajoutée : le 05.01.2027 (matin) », appareil « Absence ajoutée », jamais le motif ; rien pour l'auteur du geste ni pour l'absence née d'un congé, dont l'alerte suffit ; le lien ouvre sa semaine.
- **FR-015**: La page des absences DOIT lister les absences en cours, à venir et finies depuis moins de 30 jours, par premier jour. Les plus anciennes se lisent et se retirent sur la page « Absences » de la personne, et la liste le dit (D-429). La liste vient d'abord ; la saisie (FR-012) s'ouvre par « Ajouter une absence », à droite des onglets (au téléphone, sous eux), et d'office après une erreur, depuis un jour du planning (`?jour=`) ou quand rien n'est listé ; « Annuler » la referme quand une absence est listée (relecture du vrai Safari d'iPhone, R-33 : la liste venait un écran et demi plus bas, après tout le formulaire ; relecture du vrai iPad, R-118 : le bouton était seul sur une deuxième rangée, D-527).

**Horaires et disponibilité (US4)**

- **FR-016**: La Direction DOIT pouvoir saisir, dans « Réglages », les horaires de l'entreprise pour chaque jour de la semaine : fermé, ou une plage le matin et/ou une plage l'après-midi ; aucun horaire n'est prérempli ni inventé. La saisie ne se répète pas (retour de JP du 14.12.2026) : la Direction coche les jours ouverts et saisit une seule fois leurs horaires habituels ; un jour ouvert peut avoir d'autres horaires, saisis à part dans une ligne repliée tant qu'elle est vide ; décocher un jour le ferme. Au téléphone, la page reste courte. La page et le message d'enregistrement DOIVENT dire le total (« 8 h par jour, 41 h par semaine »), et une journée de plus de 12 h, sans la pause, DOIT être refusée avec sa durée et son jour : ces horaires font la journée de base de chacun (D-714). Elle y confirme aussi, par une case à cocher, que les absences de l'équipe sont tenues dans Fildeau. Chaque modification est journalisée.
- **FR-017**: Pour chaque intervenant et chaque jour, la vue du jour DOIT dire son état, dans cet ordre : ses absences (« Absent », avec le moment et le motif), ses interventions (« En intervention », avec les horaires) ; puis, s'il n'a rien d'autre ce jour-là, « Hors horaires » (jour fermé) ou « Disponibilité inconnue » quand la journée ne peut pas être calculée (horaires non saisis, absences non confirmées : N-G2 de la recette finale ; « Rien de planifié » la faisait croire libre) ; ou encore « Disponible » avec ses plages, ou « Aucune plage libre », quand FR-018 le permet. Un intervenant dont le compte est désactivé, ou qui n'intervient plus sur le terrain, n'a que ses lignes d'absence et d'intervention et la mention de la semaine : jamais « Disponible », « Aucune plage libre », « Disponibilité inconnue » ni « Hors horaires ».
- **FR-018**: « Disponible », avec ses plages libres, NE DOIT apparaître que si les horaires de ce jour de la semaine sont saisis, que les absences sont confirmées (FR-016) et que l'intervenant n'a ce jour-là aucune intervention sans heure précise ; jamais par simple absence de rendez-vous. Les plages libres sont les horaires du jour moins les interventions et les absences (le matin finit à 12:00, l'après-midi commence à 12:00, comme pour les chevauchements de la V1) ; par prudence, une absence du matin retire aussi toute la plage du matin de l'entreprise et une absence de l'après-midi toute celle de l'après-midi, même quand elles débordent midi.
- **FR-019**: Une intervention sans heure précise DOIT porter la mention « heure non précisée » et compter, pour la disponibilité, comme occupant toute la journée.
- **FR-020**: Quand « Disponible » ne peut pas s'afficher, la vue du jour DOIT dire pourquoi (« Horaires non renseignés » ou absences non confirmées) et qui peut le régler (la Direction, dans « Réglages »).

**Droits, semaine, qualité (US5)**

- **FR-021**: Le mois, le jour et les absences DOIVENT être refusés (accès refusé) à tout compte hors du bureau, en lecture comme en écriture, et les horaires à tout compte hors de la Direction ; le contrôle est fait par le serveur, pas par l'interface, et couvert par des tests négatifs. Les écrans du terrain ne montrent aucune absence, sauf ses propres jours d'absence dans « Ma semaine », par leur seul motif neutre (D-401, 22.12.2026) ; aucune nouvelle vue ne montre de prix ni de donnée de facturation.
- **FR-022**: La vue de la semaine DOIT rester, avec la couleur et le nom de chaque intervenant en tête de sa ligne.
- **FR-023**: Les pages DOIVENT rester utilisables au téléphone (aucun défilement horizontal, cibles de 44 px) et aussi rapides avec 10 intervenants qu'avec un seul (SC-002).
- **FR-024**: Une adresse avec un mois ou un jour invalide DOIT afficher le mois ou le jour en cours, sans erreur.
- **FR-025**: La mise à jour NE DOIT ni interrompre le travail ni modifier les données existantes (D-071).
- **FR-026** (lot L4b, rang 3 du plan des demandes manquantes, D-481) : Le planning DOIT ouvrir « Nouvelle intervention » : un bouton sur la semaine, le mois et le jour (le jour montré prérempli au jour) ; à la semaine, une demi-journée vide d'une personne (son jour, la personne et le matin ou l'après-midi) ; au jour, un « + » à côté de chaque personne libre (sa première plage libre) ; au mois, un « + » au survol d'un jour (souris seulement). Le tableau de bord et la liste du téléphone n'ont pas de case à toucher ; au clavier, le bouton suffit. Une valeur reçue fausse est ignorée par la page de saisie (lot L4a).
- **FR-027** (lot L4b, rang 13, D-482) : La semaine et le planning des équipes du tableau de bord DOIVENT montrer chaque absence en vigueur sur les demi-journées qu'elle couvre, en barre grise en pointillé comme le repère « absent » du mois : « Congé » pour un congé, « Absent » pour tout autre motif, jamais le motif (FR-012) ; sans lien ; elle ne s'allonge pas pour son libellé et aucune autre barre ne passe dessus. Ses jours et son moment sont lus par les lecteurs d'écran et écrits au téléphone.
- **FR-028** (lot L4b, rang 15, D-483) : Le planning du bureau DOIT pouvoir montrer une seule personne : `?personne=<numéro>` sur le mois, la semaine et le jour ne garde que ses interventions, ses étapes de chantier, ses absences et les urgences où elle est affectée, avec sa couleur et ses initiales (sa légende) ; « Planning de <nom> » et « Toute l'équipe » (la même période) au-dessus de la vue ; les onglets, les flèches, « Aujourd'hui » et « Nouvelle intervention » gardent la personne. Une valeur fausse (autre chose que des chiffres ASCII) ou un compte inconnu est ignoré : toute l'équipe. La tuile « Planning » de la fiche d'un employé ouvre son mois.
- **FR-029** (lot L4b, I-21, D-520) : Le planning du jour et du mois NE DOIT couper ni un nom, ni une adresse, ni des initiales, ni un numéro. Au mois, sur la tablette et au bureau, chaque repère écrit le nom entier (« Hugo Modèle », plus « Hugo M. ») et passe à la ligne entre deux mots ; la pastille des initiales s'allonge pour trois lettres (« SEs ») ; le nom d'un jour fermé s'écrit en entier. Au jour, sous 64rem, la barre d'un rendez-vous écrit l'adresse entière à la taille du texte (1rem) ; au téléphone, la nature et le numéro sur la première ligne, la rue en dessous, sur toute la largeur, un mot trop long coupé plutôt que de déborder, le numéro de la maison toujours avec le mot d'avant (jamais « 1 » seul sur une ligne) ; un numéro (« 2026-0007 », « CH-2026-001 ») tient toujours sur une ligne. Au téléphone, chaque numéro de « Qui est disponible » se touche du doigt : 44 px de haut au moins (D-357), sa ligne grandit avec lui (retour de la session principale du 22.12.2026 : 20 px seulement).
- **FR-030** (lot L4b, relecture du vrai Safari d'iPhone du groupe 2, D-521 et D-522) : La barre d'une étape de chantier dans la semaine DOIT écrire ses jours dans la semaine montrée (« du lundi 14.12 au mercredi 16.12 », ou un seul jour), lus partout, montrés au téléphone sous la barre et dans son infobulle (R-12). Les jours de la semaine en tête du mois NE DOIVENT pas ressembler à des liens : « lun » sans soulignement, « lundi » lu par les lecteurs d'écran (R-36). Au téléphone, un titre de semaine écrit « 14 au 20 décembre 2026 » (« Semaine du » reste lu) et ne laisse jamais l'année seule sur sa ligne : planning, tableau de bord, heures et semaine du technicien (R-37 ; la relecture proposait « 14 – 20 décembre 2026 » : les mots restent, seule la mise en page change). Une semaine à cheval sur deux années garde ses deux dates entières et ses boutons sur la même ligne dans le tableau de bord ; une étape de chantier à cheval sur deux années s'écrit « 28.12.26 – 08.01.27 » (29.12.2026).
- **FR-031** (lot L4b, relecture du vrai iPad à 820 px du groupe 2, décision 13 de la passe tablette, TAB-B1, D-527) : De 768 à 1023 px, la semaine DOIT garder sa grille, avec une colonne des noms resserrée (5,5 rem : le repère, le nom dessous, l'entreprise d'un sous-traitant en petit) et des barres de 44 px sur deux lignes : le lieu (la rue sans « Rue de » dans une barre courte, D-362), puis l'heure (« 08:00–10:00 », le début seul dans une barre très étroite, ou « matin », « après-midi », « journée ») ; une étape de chantier écrit son nom sur deux lignes au plus ; une absence, « Congé » ou « Absent », puis son moment. Le jour, le téléphone et le bureau gardent leurs barres (R-111 : une barre de 80 × 22 px n'écrivait que sept lettres, la colonne des noms prenait 168 px).
- **FR-032** (lot L4b, relecture du vrai iPad, D-527) : De 768 à 1023 px, « Nouvelle intervention » DOIT passer sur la rangée de la date de la semaine, du mois et du jour, à droite des flèches, au lieu d'une deuxième rangée pour lui seul sous les onglets ; « À planifier » reste à droite des onglets. Pour qu'il y tienne, le titre de la semaine s'écrit sans « Semaine du » (lu par les lecteurs d'écran, comme au téléphone, FR-030) et un titre long (deux mois, l'année qui change) passe à la ligne au lieu de pousser le bouton dessous (R-118).
- **FR-033** (lot L4b, relecture du vrai iPad, R-117) : La légende du mois DOIT laisser 16 px sous le calendrier, à toutes les tailles.
- **FR-034** (lot L4b, relecture de l'iPhone du groupe 2, R-135, B-G2) : Au téléphone (moins de 48rem), la semaine du planning DOIT se lire jour par jour : un titre par jour montré (« Lundi 21.12 »), « Aujourd'hui » mis en valeur, « Fermé » dans le titre d'un jour fermé (son nom lu par les lecteurs d'écran et dans l'infobulle) ; dans chaque jour, les interventions dans l'ordre de la vue du jour (FR-007), chacune une seule fois avec le repère et le prénom de chacun de ses intervenants (« Tom T. », le nom entier lu par les lecteurs d'écran) ; chaque étape de chantier une seule fois par jour occupé, avec toute son équipe ; les absents sur une ligne (« Absents : Tom T. (congé) », jamais le motif, FR-012 ; aucun sur un jour fermé) ; sinon « Rien de planifié ». La semaine en cours s'ouvre sur aujourd'hui : ses jours passés sont repliés, leur titre dit ce qu'ils contiennent (« 3 interventions, 2 étapes de chantier ») et un toucher les ouvre. Dès 768 px, la tablette et l'ordinateur gardent la grille (FR-031 ; à 768 px tout juste, la pile par intervenant s'appliquait encore) ; le tableau de bord garde sa semaine.
- **FR-035** (recette finale, look-c n° 1, décision 28) : Une barre de la semaine (intervention, étape de chantier, rendez-vous simple) rallongée pour que son libellé tienne DOIT garder sa vraie durée en plein ; la rallonge, qui n'est pas du temps pris, n'a ni cadre ni fond : seul le texte y déborde sur la case vide, comme dans un tableur (D-633, recette R25-1, 22.12.2026 ; avant : un contour pâle). Avant : la rallonge avait la couleur pleine, deux heures avaient l'air d'une demi-journée, une intervention du mardi après-midi avait l'air de durer jusqu'au jeudi. Au téléphone, chaque barre est une rangée entière : rien à distinguer.
- **FR-036** (recette finale, look-c n° 3 et 16 ; décision 26, N-G2, TAB-G9, A-F18) : La vue du jour DOIT mettre « Qui est disponible » en haut, avant les rendez-vous, et dès 80rem à leur droite (les rendez-vous gardent la plus grande place ; dans leur colonne, l'heure et la barre sur une rangée, l'état et les intervenants dessous). Deux rendez-vous de la même personne à la même heure DOIVENT être en rouge tous les deux (un trait au bord de la rangée, l'heure, le nom de la personne) avec la phrase écrite sous la rangée, « Lou Fictif : deux rendez-vous à la même heure », jamais la couleur seule ; « à la même heure » : leurs heures se croisent, ou l'un prend tout le moment où l'autre est prévu (une journée entière, ou un rendez-vous simple, dont le moment compte entier même sans heure) ; deux interventions du même moment sans heure, ou l'une d'elles et une heure précise de ce moment, se font l'une après l'autre et ne sont pas en rouge. L'horaire d'un rendez-vous sans heure s'écrit « Matin » (« Après-midi », « Journée ») en gras, « heure non précisée » en petit dessous. Les lignes d'une personne n'ont pas de puce. Une ligne par personne (« En intervention le matin », A-F21, D-468) suit la fusion de `look-lumiere`, qui l'a déjà pour le choix des intervenants.
- **FR-037** (recette finale, look-c n° 10 ; TAB-F12) : de 768 à 1023 px, où les initiales laissent la place, un jour DOIT montrer jusqu'à huit repères (en deux ou trois rangées selon la largeur), puis « +N » ; au bureau, dès 1024 px, chaque repère prend une ligne avec le nom : quatre, puis « +N », comme FR-003 ; le téléphone garde ses deux chiffres.
- **FR-038** (recette finale, look-c, retouches 1 et 2 ; complète FR-032 et D-282) : Les deux gestes « Nouvelle intervention » et « Nouveau rendez-vous » DOIVENT se trouver sur la rangée de la date de la semaine, du mois et du jour. Au téléphone (moins de 48rem) : les onglets, puis la rangée de la date (flèches, date, « Aujourd'hui »), puis une seule ligne de deux boutons de même largeur, « Intervention » et « Rendez-vous » avec leur « + » (noms lus : « Nouvelle intervention », « Nouveau rendez-vous ») ; si un écran est trop étroit pour les deux mots côte à côte (320 px), l'un sous l'autre, jamais un mot coupé ; « À planifier » n'y est plus (« Demandes » de la barre du bas ouvre la même liste) et le titre « Planning » n'est que lu (l'onglet « Planning » de la barre du bas et les onglets des vues disent où l'on est ; aussi aux absences, pour que les onglets restent en place) : à 390 × 844, le planning commence avant 300 px. À la tablette (de 48 à 64rem), les deux boutons courts à droite de la date (FR-032). Au bureau, « Nouveau rendez-vous » à droite de la date (il restait seul sous les onglets de 1024 à 1500 px) ; « Nouvelle intervention » reste avec « À planifier » à droite des onglets, en mot court de 1024 à 1119 px pour que la barre tienne sur une ligne.

### Key Entities *(include if feature involves data)*

- **Couleur de planning** (liée au compte, dans une table à part) : une couleur de la palette, attribuée automatiquement à un intervenant la première fois qu'il apparaît au planning, puis gardée.
- **Absence** : un intervenant, un premier et un dernier jour, un moment (toute la journée, matin, après-midi), un motif (congé, formation, autre), qui l'a saisie et quand, et, si elle est retirée, qui l'a retirée et quand. Jamais effacée.
- **Horaires de l'entreprise** : pour chaque jour de la semaine, une plage du matin et une plage de l'après-midi, chacune facultative (aucune = jour fermé) ; et, dans les réglages de l'entreprise, la confirmation que les absences sont tenues dans Fildeau.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Au téléphone, depuis le menu, le patron voit la liste des rendez-vous d'un jour du mois en cours en deux gestes (« Planning », puis le jour).
- **SC-002**: Le mois et le jour s'affichent en moins de 2 s dans le profil « 4G lente » de la V1 (D-042), avec 10 intervenants et 300 interventions dans le mois.
- **SC-003**: 100 % des repères de personne portent des initiales ou un nom ; chaque couleur de la palette atteint 4,5:1 pour son texte et 3:1 sur son fond (contrôle automatique) ; aucune violation d'accessibilité détectée sur les nouveaux écrans.
- **SC-004**: Aucun « Disponible » quand les horaires du jour ou la confirmation des absences manquent, ni un jour où l'intervenant a une intervention sans heure précise (tests automatiques).
- **SC-005**: Le technicien reçoit 403 sur 100 % des nouvelles adresses, en lecture et en écriture ; ses écrans ne contiennent aucune absence (hors ses propres jours d'absence dans « Ma semaine », D-401) ni aucun prix.
- **SC-006**: Saisir une absence demande au plus cinq champs et prend moins d'une minute.

## Assumptions

- Le mois et le jour sont des vues du bureau, comme la semaine (FR-005 de la V1) ; elles montrent les mêmes interventions que la semaine.
- Les horaires sont ceux de l'entreprise, les mêmes pour tous ; temps partiels, horaires individuels et jours fériés ne sont pas gérés (une absence ou un jour fermé en tient lieu). Les jours fériés (B-43) restent au backlog.
- « Planning » ouvre le mois sur tous les écrans : le serveur ne devine pas l'appareil ; la semaine et le jour restent à un geste.
- Palette de 12 couleurs ; attribution automatique et stable ; un choix manuel par la Direction viendra si le client le demande.
- Le technicien ne voit aucune absence, pas même les siennes (moins de données personnelles exposées ; le bureau le prévient).
- Le matin finit à 12:00 et l'après-midi commence à 12:00 (règle des chevauchements de la V1, D-032) : une absence « matin » couvre les plages du matin.
- Fuseau de Zurich ; dates de 2000 à 2100 ; aucune notification.
- Ce lot ne touche ni aux droits existants, ni à la facturation, ni aux écrans du terrain.

## Questions pour le client

À poser sans bloquer ; la réponse recommandée est appliquée en attendant.

1. **Vos horaires, samedi compris ou non ?** Fildeau n'invente rien : la Direction les saisit dans « Réglages » ; d'ici là, « horaires non renseignés » et jamais « disponible ».
2. **Qui saisit les absences ?** Recommandé et appliqué : le Bureau et la Direction.
3. **Couleurs choisies ou automatiques ?** Recommandé et appliqué : automatiques et stables ; un choix manuel peut suivre.
4. **Au téléphone, la vue de départ est-elle le mois ?** Recommandé et appliqué : oui, sur tous les écrans.
5. **Un rendez-vous « matin » ou « après-midi » bloque-t-il toute la journée dans les disponibilités ?** Appliqué : oui (règle « heure non précisée ») ; avec des heures précises, seules ces heures comptent.
6. **Combien de temps garder les absences passées ?** Ce sont des données personnelles d'employés : la durée revient à l'entreprise (salaires, droit du travail). En attendant, rien n'est effacé ; l'effacement des absences anciennes est noté au backlog.
