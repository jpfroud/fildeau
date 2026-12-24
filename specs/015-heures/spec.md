# Feature Specification: Heures

**Feature Branch**: `f6-heures` (lot F6 du programme complet ; dossier `specs/015-heures/`)

**Created**: 2026-12-19

**Status**: Spécifiée et clarifiée le 19.12.2026 (décisions D-260 à D-264), puis précisée le même jour par la liste de contrôle sécurité et intégration (`checklists/securite-integration.md`) et par l'analyse de cohérence (`/speckit-analyze`).

**Input**: Lot F6 du programme (`docs/plans/backlog.md`, section « F6 — Heures ») : les heures se comptent seules, la Direction valide chaque semaine (D-102). Besoins B-40 (journée de 8 h, pause fixe, heures supplémentaires notées, validation chaque semaine, corrections), B-41 (une urgence remplace les heures du chantier sans double compte), B-32 (durée comptée par le patron, chronomètre gardé, dépassement indiqué au bureau, chronomètre commun tenu par un responsable), B-31 (heures égales à plusieurs), B-09 (heures gardées jour par jour) ; messages du client [F56] à [F94] et [F120] (dossier privé « Fildeau — documents métier ») ; suite du planning 002 (horaires par intervenant, D-076) ; D-119 (compteur « Heures du jour » de l'accueil du téléphone).

## Clarifications

### Session 2026-12-19

Session autonome (JP injoignable, consigne de la session principale du 19.12.2026) : chaque réponse est l'option recommandée par l'agent, consignée dans `docs/project/decisions.md` comme « Proposé (agent, 19.12.2026), à valider au premier usage ».

- Q: Comment se compte la journée d'une personne ? → A: journée de base = les plages des horaires de l'entreprise de ce jour, limitées à ses demi-journées de travail, sans la pause entre les deux (0 un jour férié observé, fermé ou non travaillé, un jour d'absence entière et avant sa date d'entrée ; une absence d'une demi-journée retire sa plage) ; s'y ajoutent les minutes d'intervention saisies hors de ces plages (sauf celles de la pause entre deux plages travaillées), une durée sans heures seulement si elle est marquée « En dehors des heures de travail » ou si le jour n'a pas de journée de base, et les heures supplémentaires notées ; le total compte 16 h au plus, le surplus s'affiche (D-260).
- Q: Que verrouille la validation d'une semaine, et qui peut encore la changer ? → A: seule la Direction valide une semaine terminée (une personne, ou toutes d'un geste), ce qui fige un relevé de ses jours et totaux ; ensuite plus personne, Direction comprise, n'ajoute, ne corrige ni ne retire d'heures de la personne dans cette semaine : la Direction la rouvre d'abord (au journal), corrige, puis la valide de nouveau ; un changement venu d'ailleurs (absence, férié, horaires, jours de travail) ne touche pas le relevé, l'écart s'affiche au bureau ; une demande de correction reste possible (D-261).
- Q: Qui fixe et qui voit la durée comptée d'un dépannage, et que deviennent les heures facturables ? → A: le Bureau ou la Direction fixe une durée comptée pour toute l'intervention (toutes personnes, déplacement compris), tant qu'elle n'est pas facturée ; heures facturables = cette durée, sinon le total des heures saisies ; dépassement = heures saisies au-delà, indiqué au bureau seulement, sans notification ; les heures de chaque personne restent ses heures saisies (la durée comptée ne change rien à sa journée) ; un technicien ne voit jamais la durée comptée, les heures facturables ni un dépassement (D-262).
- Q: Comment fonctionne le chronomètre quand plusieurs intervenants travaillent ensemble ? → A: un seul chronomètre par intervention, commun à l'équipe : l'intervenant affecté qui appuie le premier sur « Démarrer » le tient, les autres voient « Démarrée par … à … » et ne peuvent pas en démarrer un second ; chacun peut « Terminer », qui propose les mêmes heures pour chaque intervenant affecté actif, chacun décochable (D-036) ; « Ajouter des heures » reste à chacun ; aucun réglage du bureau, et une équipe n'est jamais bloquée par l'absence d'un responsable désigné (D-263).
- Q: Comment se calcule le total des heures d'un chantier ? → A: chaque jour jusqu'à l'instant, chaque membre de l'équipe d'une étape de ce jour donne au chantier sa journée de base écoulée moins ses heures d'intervention pendant ses plages, à parts égales entre ses chantiers de ce jour ; s'y ajoutent les heures supplémentaires notées pour ce chantier ; montré au bureau seulement ; budget et rentabilité au lot F7 (D-264).

### Session 2026-12-22 (lot L6)

- Q: Le bureau change des heures au nom de quelqu'un, ou rouvre sa semaine : la personne le sait-elle ? → A: oui, par la cloche et ses appareils, avec le jour et le geste ; une seule notification pour tous les changements d'un même jour, qui dit le dernier et combien d'autres ; jamais pour ses propres gestes, rien pour une validation (D-543, FR-041).
- Q: Un changement des horaires de l'entreprise change-t-il des semaines passées ? → A: oui, celles qui ne sont pas encore validées ; la page des horaires le dit et demande de les valider d'abord (D-544, FR-042).
- Q: Comment écrire une durée au clavier à chiffres d'un téléphone ? → A: en deux petites cases, « h » et « min », sans script ; « 1,5 » reste accepté dans les heures quand les minutes sont vides (D-545, FR-043).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Les heures de la journée se comptent seules (Priority: P1)

Chaque personne qui intervient sur le terrain a sa journée de base sans rien saisir : les plages des horaires de l'entreprise (matin et après-midi), la pause de midi entre les deux ne comptant jamais. Un jour férié observé, un jour de fermeture ou une absence d'une journée ne compte rien ; une absence d'une demi-journée laisse l'autre plage. Une intervention faite en dehors des plages (urgence du soir, de la nuit ou du week-end) s'ajoute à la journée ; une intervention pendant les plages (urgence de jour qui interrompt le chantier) ne change rien : elle remplace les heures du chantier, jamais comptées deux fois. Au plus 16 h comptent par jour. La personne voit ses heures dans « Mes heures » (Profil) et sur le compteur « Heures du jour » de son accueil.

**Why this priority**: c'est la promesse du lot (« les heures se comptent seules », [F66], [F72]) et la base de tout le reste : validation, export et heures des chantiers.

**Independent Test**: avec des horaires fictifs (lundi à vendredi, 07:30–12:00 et 13:00–16:30), une semaine fictive d'un technicien (chantier du lundi au mercredi, urgence le mardi de 10:00 à 11:30, urgence le mercredi de 20:00 à 23:00, congé le jeudi, jour férié le vendredi) compte 8 h, 8 h, 11 h, 0 h et 0 h : 27 h, dont 3 h en plus de la journée de base.

**Acceptance Scenarios**:

1. **Given** les horaires ci-dessus et un technicien sans absence, **When** un lundi passe, **Then** son lundi compte 8 h sans aucune saisie.
2. **Given** le mardi, avec une urgence saisie de 10:00 à 11:30, **When** le jour se calcule, **Then** il compte toujours 8 h.
3. **Given** le mercredi, avec une urgence saisie de 20:00 à 23:00, **When** le jour se calcule, **Then** il compte 11 h, dont 3 h « hors des heures de travail ».
4. **Given** un congé accepté pour tout le jeudi, **When** le jour se calcule, **Then** il compte 0 h, avec « Congé ».
5. **Given** un vendredi férié dans le canton choisi, **When** le jour se calcule, **Then** il compte 0 h, avec « Férié » et le nom du jour.
6. **Given** une absence du matin, **When** le jour se calcule, **Then** il compte seulement la plage de l'après-midi (3 h 30).
7. **Given** des interventions de nuit qui mènent un jour au-delà de 16 h, **When** le jour se calcule, **Then** il compte 16 h et montre le surplus « au-delà de 16 h ».
8. **Given** un technicien à 10:00 un jour de travail, **When** il ouvre son accueil, **Then** « Heures du jour » montre 2 h 30 et mène à « Mes heures ».
9. **Given** une intervention saisie de 11:30 à 13:30, **When** le jour se calcule, **Then** rien ne s'ajoute à 8 h : 11:30–12:00 et 13:00–13:30 sont dans les plages, la pause de midi ne compte pas.

---

### User Story 2 - La Direction valide chaque semaine (Priority: P1)

Chaque semaine, la Direction ouvre « Employés », tuile « Heures » : la semaine de chaque personne, jour par jour, avec les totaux. Elle valide une personne, ou toutes d'un geste. Une semaine validée est figée : ses chiffres ne changent plus, et plus aucune heure de la personne ne s'y ajoute, ne s'y corrige ni ne s'y retire, au terrain comme au bureau, tant que la Direction ne la rouvre pas. Validation et réouverture vont au journal.

**Why this priority**: c'est le contrôle du patron ([F66], [F68]) et un critère d'acceptation du lot : « une semaine validée ne change plus sans la Direction, au journal ».

**Independent Test**: la Direction valide la semaine passée d'un technicien ; le technicien puis le Bureau essaient d'y ajouter ou d'y corriger des heures : tout est refusé et rien ne change ; la Direction rouvre la semaine, la correction passe, la Direction valide de nouveau ; l'historique de la semaine, sur la fiche des heures, montre les deux validations et la réouverture (qui et quand), et chacune est au journal.

**Acceptance Scenarios**:

1. **Given** la semaine passée d'un technicien, **When** la Direction la valide, **Then** la semaine affiche « Validée le … par … », ses totaux sont figés et la validation va au journal.
2. **Given** cette semaine validée, **When** le technicien termine un chronomètre ou ajoute des heures sur un de ses jours, **Then** c'est refusé avec un message clair et rien ne change.
3. **Given** cette semaine validée, **When** le Bureau ou la Direction corrige ou retire une heure du technicien dans cette semaine, **Then** c'est refusé tant que la semaine n'est pas rouverte.
4. **Given** cette semaine validée, **When** une absence est ensuite saisie pour un de ses jours, **Then** les totaux validés ne changent pas et la fiche des heures signale l'écart au bureau.
5. **Given** cette semaine validée, **When** la Direction la rouvre, **Then** la réouverture va au journal, les heures se corrigent de nouveau, et une nouvelle validation fige les nouveaux totaux.
6. **Given** le Bureau ou un technicien, **When** il envoie une validation ou une réouverture, **Then** il reçoit 403 et rien ne change.
7. **Given** la semaine en cours, **When** la Direction veut la valider, **Then** c'est refusé : seule une semaine terminée se valide.
8. **Given** des horaires de l'entreprise non saisis ou un canton non choisi, **When** la Direction veut valider, **Then** c'est refusé avec la raison et le lien pour la régler.

---

### User Story 3 - Durée comptée, heures facturables et chronomètre commun (Priority: P1)

Le bureau fixe la durée comptée d'un dépannage, déplacement compris (1 h, 2 h 30 : [F76], [F78]). Les heures facturables sont cette durée, sinon les heures saisies. Un dépassement s'indique au bureau, sans notification ([F82]). Le chronomètre « Démarrer » / « Terminer » reste ([F80]). À plusieurs, un seul chronomètre est commun à l'équipe : celui qui le démarre le tient ([F88]), et « Terminer » propose les mêmes heures pour toute l'équipe ([F84]). Un technicien ne voit jamais la durée comptée, les heures facturables ni un dépassement.

**Why this priority**: c'est ce que le patron facture ; sans durée comptée, « À facturer » ne montre que les heures saisies, et les équipes à deux saisissent chacune leur chronomètre.

**Independent Test**: le Bureau fixe 2 h 30 sur un dépannage ; « À facturer » montre 2 h 30 ; des heures saisies de 3 h 15 font paraître « Dépassement 45 min » au bureau ; le technicien ne voit aucun de ces mots ni chiffres, et les pages du bureau lui sont refusées ; à deux, un seul chronomètre tourne, et « Terminer » enregistre les mêmes heures pour les deux.

**Acceptance Scenarios**:

1. **Given** un dépannage, **When** le Bureau fixe une durée comptée de 2 h 30, **Then** la fiche du bureau montre « Durée comptée 2 h 30 » et « Heures facturables 2 h 30 », « À facturer » montre 2 h 30, et le changement va au journal.
2. **Given** cette durée et des heures saisies de 3 h 15, **When** le bureau ouvre la fiche ou « À facturer », **Then** il voit « Dépassement 45 min » ; personne n'est notifié.
3. **Given** un dépannage sans durée comptée, **When** le bureau ouvre « À facturer », **Then** les heures facturables sont le total des heures saisies.
4. **Given** un technicien affecté à ce dépannage, **When** il ouvre ses pages, son accueil, ses heures ou ses notifications, **Then** il ne voit ni durée comptée, ni heures facturables, ni dépassement ; une page ou un envoi du bureau lui est refusé (403).
5. **Given** un dépannage avec deux intervenants, **When** le premier démarre le chronomètre, **Then** l'autre voit « Démarrée par … à … », n'a plus « Démarrer » (un démarrage qu'il envoie est refusé) et garde « Terminer » et « Ajouter des heures ».
6. **Given** ce chronomètre qui tourne, **When** l'un des deux appuie sur « Terminer », **Then** la page propose le début et la fin pour les deux intervenants, chacun décochable, et l'enregistrement donne les mêmes heures aux personnes cochées et arrête le chronomètre.
7. **Given** un chronomètre démarré à 22:00, **When** il est terminé à 01:30, **Then** la page propose le jour du démarrage, une durée de 3 h 30 et la marque « En dehors des heures de travail ».
8. **Given** un dépannage facturé, **When** le bureau veut changer sa durée comptée, **Then** c'est refusé.
9. **Given** un chronomètre qui tourne, **When** le bureau ouvre la fiche, **Then** il voit qui l'a démarré et depuis quand.

---

### User Story 4 - Heures supplémentaires notées (Priority: P2)

Une heure de plus sur le chantier (par exemple de 16:30 à 18:00) se note dans l'application, par la personne ou par le bureau ([F90], [F92]), rattachée ou non au chantier ; elle s'ajoute à la journée.

**Why this priority**: sans elle, les heures du soir sur un chantier n'existent nulle part ; mais la journée de base fonctionne sans.

**Independent Test**: un technicien note 1 h 30 hier pour son chantier ; son jour compte 1 h 30 de plus, le chantier aussi ; il la retire, tout revient ; dans une semaine validée, c'est refusé.

**Acceptance Scenarios**:

1. **Given** un technicien dans l'équipe d'une étape hier, **When** il note 1 h 30 d'heures supplémentaires pour ce chantier, **Then** son jour compte 1 h 30 de plus, le chantier aussi, et la note va au journal.
2. **Given** le Bureau, **When** il note 45 min pour ce technicien, **Then** elles comptent de la même façon.
3. **Given** un jour à venir, un jour d'une semaine validée, ou une autre personne (pour un technicien), **When** la note est envoyée, **Then** elle est refusée.
4. **Given** une heure supplémentaire notée, **When** son auteur ou le bureau la retire, **Then** elle ne compte plus, reste lisible comme retirée et le retrait va au journal.

---

### User Story 5 - Demandes de correction (Priority: P2)

Un chronomètre oublié, une absence mal saisie : la personne demande une correction à la Direction depuis « Mes heures » ([F70]). La Direction est notifiée, corrige et répond ; la personne est notifiée et lit la réponse.

**Why this priority**: une semaine validée ne se corrige que par la Direction ; il faut un chemin simple pour le lui demander.

**Independent Test**: un technicien demande une correction pour un jour de la semaine validée ; chaque compte actif de la Direction reçoit une notification ; la Direction rouvre, corrige, répond ; le technicien est notifié et lit la réponse.

**Acceptance Scenarios**:

1. **Given** « Mes heures », **When** un technicien demande une correction pour un jour passé avec un message, **Then** la demande est « En attente » et chaque compte actif de la Direction reçoit une notification (cloche et appareils, pas une urgence), sans nom ni message vers l'appareil.
2. **Given** sa demande en attente, **When** il la retire, **Then** elle est « Retirée » et ne peut plus recevoir de réponse.
3. **Given** une demande en attente, **When** la Direction répond, **Then** elle est « Traitée », le technicien est notifié et lit la réponse dans « Mes heures ».
4. **Given** un jour d'une semaine validée, **When** le technicien demande une correction, **Then** la demande est acceptée.
5. **Given** une demande déjà en attente pour ce jour, ou un jour à venir, **When** il en envoie une autre, **Then** elle est refusée.
6. **Given** le Bureau, **When** il ouvre les demandes, **Then** il les lit ; une réponse envoyée par lui est refusée (403).

---

### User Story 6 - Jours de travail des temps partiels (Priority: P2)

La Direction indique les demi-journées où une personne travaille (par exemple du lundi au jeudi), à partir d'une date. La journée de base ne compte que celles-là ; le planning ne dit plus « Disponible » une demi-journée où la personne ne travaille pas (suite du planning 002) ; « Employés » montre « Ne travaille pas » un jour sans travail.

**Why this priority**: sans elle, un temps partiel aurait 8 h chaque jour ouvré et paraîtrait disponible ses jours de congé fixes ; mais les temps pleins n'en ont pas besoin.

**Independent Test**: la Direction règle « lundi à jeudi » pour une personne à partir d'un lundi ; ses vendredis suivants comptent 0 h et le planning du jour la montre « Ne travaille pas » ; ses vendredis d'avant ne changent pas.

**Acceptance Scenarios**:

1. **Given** une personne, **When** la Direction règle ses jours (lundi à jeudi, journées entières) à partir du 04.01.2027, **Then** ses vendredis comptent 0 h dès cette date, ceux d'avant ne changent pas, et le changement va au journal.
2. **Given** ce réglage, **When** le bureau ouvre le planning d'un vendredi, **Then** la personne est « Ne travaille pas », jamais « Disponible ».
3. **Given** le mercredi réglé « matin seulement », **When** le jour se calcule, **Then** il compte la plage du matin (4 h 30) et le planning ne la montre « Disponible » que le matin.
4. **Given** le Bureau ou la personne, **When** ils ouvrent ses heures, **Then** ils voient ses jours de travail ; un changement envoyé par eux est refusé (403).

---

### User Story 7 - Total des heures d'un chantier (Priority: P2)

Sur la fiche d'un chantier, le bureau voit le total des heures que l'équipe y a passées jusqu'à l'instant ([F120]).

**Why this priority**: c'est la seule information d'heures demandée pour les chantiers, et le lot F7 (budget, rentabilité) en dépend ; le reste du lot fonctionne sans.

**Independent Test**: avec la semaine fictive (étapes du lundi au mercredi), le chantier compte 22 h 30 pour ce technicien (8 h + 6 h 30 + 8 h) : l'urgence du mardi est retirée, celle du mercredi soir n'en fait pas partie.

**Acceptance Scenarios**:

1. **Given** la semaine fictive, **When** le bureau ouvre la fiche du chantier, **Then** il voit 22 h 30 pour ce technicien.
2. **Given** des heures supplémentaires notées pour ce chantier, **When** le bureau ouvre sa fiche, **Then** elles s'ajoutent au total.
3. **Given** une personne dans les équipes de deux chantiers le même jour, **When** les totaux se calculent, **Then** sa journée se partage à parts égales entre les deux.
4. **Given** un technicien de l'équipe, **When** il ouvre le chantier, **Then** il ne voit aucun total d'heures.

---

### User Story 8 - Export mensuel par personne (Priority: P3)

Le bureau télécharge le mois d'une personne en tableur Excel et en CSV, pour la paie ou les archives.

**Why this priority**: utile chaque mois, mais les heures se lisent et se valident sans.

**Independent Test**: le Bureau exporte décembre d'un technicien ; le fichier s'ouvre dans Excel, sa première colonne contient de vraies dates, les heures s'additionnent, les jours des semaines validées sont ceux du relevé figé.

**Acceptance Scenarios**:

1. **Given** le mois d'un technicien, **When** le Bureau l'exporte en Excel, **Then** le fichier a une ligne par jour avec une vraie date, les heures en nombres, puis le total du mois, et l'export va au journal.
2. **Given** une semaine validée dans ce mois, **When** il l'exporte, **Then** ses jours viennent du relevé figé.
3. **Given** un technicien, **When** il demande un export, **Then** il reçoit 403.

---

### Edge Cases

- Horaires de l'entreprise non saisis : aucune journée de base (0 h), chaque page des heures le dit, avec le lien pour la Direction ; validation refusée.
- Canton non choisi : les jours fériés ne sont pas connus et ne sont pas déduits ; les pages le disent ; validation refusée.
- Intervention qui chevauche une plage : seule la partie en dehors des plages s'ajoute ; la pause de midi entre deux plages travaillées ne compte jamais, même travaillée.
- Durée saisie sans heures un jour sans journée de base (week-end, férié, absence, jour non travaillé) : elle compte entièrement, marquée ou non.
- Chronomètre qui passe minuit : tout compte au jour du démarrage ; au-delà de 24 h, aucune heure n'est proposée : elles se saisissent à la main, et l'enregistrement arrête le chronomètre.
- Jour de changement d'heure : la durée du chronomètre est le temps réellement écoulé ; les plages de base suivent l'heure affichée.
- Personne désactivée, ou qui n'intervient plus sur le terrain : elle quitte la semaine de tous (partie, elle y reste avec « Compte désactivé » jusqu'à la semaine de son dernier jour : D-848) ; ses heures restent lisibles depuis sa fiche ; ses semaines validées gardent leur relevé. Une personne désactivée garde ses journées de base jusqu'à son dernier jour (la veille de la date notée par la purge de la nuit, sinon le jour même) ; ses semaines jusqu'à ce jour se valident et se rouvrent sans rouvrir son compte, la dernière dès son départ, et « Encore à son nom » compte les mêmes semaines « À valider » que « Heures », depuis son entrée et le début du suivi, avec ou sans saisie (recette R48, D-647, revue par D-847). Pour une personne qui n'intervient plus sur le terrain, les semaines pas validées ne comptent plus que ses heures saisies et notées, sans journée de base (à reprendre : la date du changement n'est pas gardée). Une personne qui n'intervient plus ne se voit plus proposer « Mes heures » ; le bureau peut lui exporter ses mois.
- Date d'entrée renseignée : aucune journée de base avant elle ; non renseignée : aucune avant la création du compte, et les heures du chantier disent de qui des jours prévus sont laissés de côté (D-675).
- Intervenant qui a démarré le chronomètre retiré de l'intervention : son démarrage disparaît avec son affectation, rien n'est enregistré, et un autre peut démarrer ; désactivé : un autre intervenant affecté peut encore terminer le chronomètre.
- Deux intervenants appuient sur « Démarrer » en même temps : un seul démarrage est gardé, l'autre voit « Démarrée par … », sans erreur ; deux « Terminer » enregistrés en même temps : le second est refusé (les mêmes heures existent déjà).
- Chronomètre oublié (il tourne encore le lendemain) : n'importe quel intervenant affecté le termine, la page proposant le jour du démarrage et la durée, à corriger avant d'enregistrer ; ou il l'arrête sans enregistrer. Le bureau peut aussi l'arrêter.
- Chronomètre oublié dans une semaine terminée : la semaine de la personne ne se valide pas tant qu'il tourne ; « Valider la semaine pour tous » valide les autres et dit pourquoi elle reste à valider (FR-013).
- « Fin de l'intervention » au terrain (« Terminée » ou « À poursuivre »), ou intervention passée « Terminée » ou « Annulée » au bureau, pendant que le chronomètre tourne : il s'arrête sans heures, comme aujourd'hui, après l'avertissement ; un « Terminer » resté ouvert est ensuite refusé sans rien enregistrer (FR-023).
- Intervention annulée, ou intervenant retiré de l'intervention : ses heures saisies restent comptées dans sa journée.
- Intervention avec un seul intervenant : rien ne change par rapport à aujourd'hui (il démarre et termine).
- Deux membres de la Direction valident la même semaine en même temps : une seule validation est enregistrée, l'autre voit la semaine validée, sans erreur.
- Membre de la Direction qui intervient aussi : il valide sa propre semaine et traite ses demandes comme celles des autres, au journal (la Direction peut n'avoir qu'un compte).
- Demandes en rafale : au plus cinq par personne et par jour ; au-delà, refus avec un message.
- Validation « pour tous » : seules les personnes de la semaine dont la semaine n'est pas encore validée ; une semaine refusée (raison) n'empêche pas les autres.
- Semaine à cheval sur deux mois : l'export d'un mois ne prend que ses jours ; une semaine validée se lit par jour.
- Saisie d'heures pour plusieurs personnes dont une a sa semaine validée : refusée entière, le message nomme la personne.
- Une demande de correction en attente n'empêche pas la validation ; elle s'affiche à côté du bouton.
- Absences effacées par leur durée de conservation (D-186) : les semaines validées gardent leurs totaux ; les autres se recalculent sans elles.
- Durée comptée effacée : les heures facturables redeviennent les heures saisies, sans dépassement.
- Personne du bureau qui intervient aussi sur le terrain : elle a ses propres « Mes heures », et la vue du bureau pour tous, elle comprise (mêmes règles, même verrou).

## Requirements *(mandatory)*

### Functional Requirements

**Journée comptée (US1)**

- **FR-001**: Chaque compte actif qui intervient sur le terrain (« personne suivie ») DOIT avoir, pour chaque jour passé et pour aujourd'hui, sans saisie : sa journée de base, ses heures d'intervention hors des heures de travail, ses heures supplémentaires notées et leur total.
- **FR-002**: La journée de base d'un jour DOIT être la somme des plages des horaires de l'entreprise pour ce jour de la semaine (matin, après-midi), limitées aux demi-journées de travail de la personne (FR-030) ; la pause entre deux plages ne compte jamais. Elle DOIT valoir 0 un jour férié observé, un jour de fermeture, un jour où l'entreprise ne travaille pas, un jour d'absence d'une journée et avant la date d'entrée de la personne ; une absence du matin retire la plage du matin, une absence de l'après-midi celle de l'après-midi. Une plage absente des horaires ne compte pas. Sans date d'entrée, la journée de base compte à partir de la création du compte ; un jour à venir ne compte rien.
- **FR-003**: Une intervention saisie avec ses heures DOIT ajouter à la journée ses minutes en dehors des plages de base de ce jour, sauf celles comprises dans la pause entre deux plages travaillées ; pendant les plages, rien ne s'ajoute (une urgence de jour remplace les heures du chantier, jamais de double compte).
- **FR-004**: Une durée saisie sans heures DOIT s'ajouter entièrement si la personne n'a pas de journée de base ce jour-là, ou si elle est marquée « En dehors des heures de travail » ; sinon rien ne s'ajoute : elle compte comme faite pendant les plages. La marque se choisit avec la durée, au terrain comme au bureau. Une intervention de nuit saisie à la main se note en une durée marquée, au jour de son début.
- **FR-005**: Le total d'un jour (journée de base, heures hors des heures de travail et heures supplémentaires notées) DOIT compter au plus 16 h ; le surplus DOIT s'afficher (« au-delà de 16 h ») sans compter. La journée de base d'où partent les heures en plus DOIT suivre la même limite, semaines déjà validées comprises (relues, jamais réécrites) : des horaires absurdes ne donnent jamais d'heures en plus négatives (D-714). Les heures en plus, la carte du mois et l'export partent de ce total compté.
- **FR-006**: Les heures « en plus » d'un jour (heures supplémentaires d'une période) DOIVENT être son total moins sa journée de base.
- **FR-007**: Le compteur « Heures du jour » de l'accueil du téléphone DOIT montrer les heures comptées depuis le début du jour jusqu'à l'instant (plages de base écoulées, heures d'intervention hors des heures déjà faites, heures supplémentaires notées du jour) et mener à « Mes heures ». Il remplace le total des heures saisies du jour (D-146) ; tant que les horaires ne sont pas saisis, il montre les heures saisies et notées du jour.
- **FR-008**: Tant que les horaires de l'entreprise ne sont pas saisis, la journée de base DOIT valoir 0 et chaque page des heures DOIT le dire ; tant que le canton n'est pas choisi, chaque page des heures DOIT dire que les jours fériés ne sont pas déduits. Avant « Heures suivies depuis le » (« Horaires », Direction, facultatif), la journée de base DOIT valoir 0, même pour une personne entrée plus tôt : le jour se lit « Avant le suivi des heures », aucune semaine n'y est à valider, et rien n'en paraît dans « Heures par mois », « Statistiques », le profil ni l'export. La page propose le premier du mois, jamais après une journée déjà notée ; sans date choisie (une base déjà en service), les heures partent du premier du mois de la plus ancienne journée notée (heures, heures supplémentaires, semaine validée ou absence) : rien de noté ne disparaît (recette P50-1, D-788).
- **FR-009**: « Mes heures », dans « Profil », DOIT montrer à chaque personne suivie sa semaine (d'une semaine à l'autre) : chaque jour avec son type (Travail, Férié et son nom, Fermé et son nom, Absence et son motif, Non travaillé, Avant l'entrée), sa journée de base, ses chantiers avec leur part de la journée (« Résidence du Préau · 6 h 30 », le calcul de la fiche du chantier ; recette R17-1, D-789 ; sous les chantiers d'une journée partagée, « Réparti d'après votre planning. », dans « Mes heures » seulement ; recette du 23.12.2026, R60-2), ses interventions (numéro, heures) et heures supplémentaires notées, son total et son surplus éventuel ; les totaux de la semaine et du mois ; l'état de la semaine (en cours, à valider, validée le … par … ; « Avant l'entrée » ou « Après le départ » pour une semaine entièrement hors de l'entreprise, D-611) ; ses jours de travail. Rien de ce qui est réservé au bureau (FR-021). Les heures supplémentaires notées montrent leur auteur ; aucune notification n'annonce une validation ; une réouverture et les heures changées par le bureau préviennent la personne depuis le lot L6 (FR-041).

**Validation de la semaine (US2)**

- **FR-010**: La tuile « Heures » de « Employés » DOIT ouvrir au bureau (Direction et Bureau) la semaine de chaque personne suivie : le total de chaque jour (ou son type sans heures : Férié, Fermé, Congé…), le total de la semaine, les heures en plus et l'état ; navigation d'une semaine à l'autre, la semaine passée par défaut ; les demandes de correction en attente.
- **FR-011**: La fiche des heures d'une personne (tuile « Heures » de sa fiche d'employé) DOIT montrer au bureau ce que montre « Mes heures », plus les heures supplémentaires à noter et à retirer, la validation, l'historique de la semaine (ses validations et réouvertures, qui et quand), l'export et ses demandes de correction.
- **FR-012**: La Direction DOIT pouvoir valider une semaine terminée (son dimanche passé) d'une personne, ou d'un geste celle de toutes les personnes de la semaine qui ne l'ont pas encore et qui l'ont à valider (D-611) ; la validation DOIT figer les jours et les totaux de la semaine (relevé : seulement ce que la personne voit dans « Mes heures », et pour une absence seulement son type), affichés et exportés ensuite tels quels, et aller au journal avec ses totaux. Un membre de la Direction qui intervient valide aussi sa propre semaine.
- **FR-013**: La validation DOIT être refusée pour une semaine en cours ou à venir, tant que les horaires de l'entreprise ne sont pas saisis, tant que le canton n'est pas choisi, pour une semaine entièrement avant l'entrée ou après le départ de la personne (rien à valider : ni bouton, ni place dans le nombre de la semaine de tous ; une semaine à cheval se valide ; D-611, 22.12.2026) pour un compte qui n'intervient plus sur le terrain (le réactiver d'abord ; un compte désactivé qui intervenait se valide sans le rouvrir, jusqu'à son dernier jour, et sa dernière semaine dès son départ : recette R48, D-647), ou tant qu'un chronomètre démarré un jour de cette semaine tourne encore sur une intervention de la personne (le terminer ou l'arrêter d'abord, FR-024) ; une demande de correction en attente ne l'empêche pas et s'affiche à côté du bouton. « Valider la semaine » et « Valider pour tous » DOIVENT porter le total lu de chaque personne : s'il a changé depuis l'affichage, sa semaine N'EST PAS validée, le message dit l'ancien et le nouveau total (« Les heures ont changé depuis l'affichage : 27 h, maintenant 29 h. Relisez-les. ») et la page montre les nouvelles heures ; pour tous, seules les personnes dont les heures ont changé restent à valider, nommées (recette R41-3, D-651).
- **FR-014**: Une semaine validée DOIT refuser, pour tout le monde (terrain et bureau, Direction comprise), tout ajout, correction ou retrait d'heures de la personne sur un de ses jours, avec un message clair : saisie au terrain, « Terminer » du chronomètre, ajout, correction et retrait au bureau, heures supplémentaires notées et retirées. Une saisie pour plusieurs personnes DOIT être refusée entière si l'une a sa semaine validée ; une correction qui déplace des heures d'un jour à un autre DOIT vérifier les deux jours, et être refusée entière si l'un est dans une semaine validée. Une saisie et une validation simultanées passent l'une après l'autre : la saisie est dans le relevé, ou elle est refusée, jamais perdue. Annuler une intervention ou en retirer un intervenant ne change pas ses heures saisies : elles restent comptées.
- **FR-015**: La Direction DOIT pouvoir rouvrir une semaine validée (au journal) ; ses heures se modifient alors de nouveau, et une nouvelle validation fige les nouveaux totaux ; le relevé de la dernière validation s'affiche et s'exporte. Les relevés précédents restent. La réouverture DOIT être refusée pour un compte qui n'intervient plus sur le terrain (le réactiver d'abord) ; une semaine d'un compte désactivé, jusqu'à son dernier jour, se rouvre sans rouvrir le compte (D-647).
- **FR-016**: Un changement fait après la validation (absence, congé, jour férié, fermeture, horaires de l'entreprise, jours de travail, date d'entrée, désactivation, réactivation, case « intervient sur le terrain ») NE DOIT PAS changer une semaine validée ; sa fiche DOIT signaler au bureau l'écart entre le relevé et le calcul du moment (les jours dont le type ou une valeur diffère), sans rien bloquer. Une désactivation ne change pas non plus ses semaines pas encore validées jusqu'à son dernier jour : ses journées de base y comptent, à l'écran, au mois, dans l'export et dans « Tableaux » (recette R48-1, D-647).
- **FR-017**: Seule la Direction DOIT pouvoir valider et rouvrir ; le Bureau voit ; un technicien ne voit que sa propre feuille d'heures (FR-021) : une page du bureau lui répond 403, l'objet d'une autre personne 404.

**Durée comptée, heures facturables et chronomètre commun (US3)**

- **FR-018**: Le bureau DOIT pouvoir fixer, changer ou effacer la durée comptée d'une intervention, déplacement compris (de 5 min à 99 h 55, par 5 min), tant qu'elle n'est pas facturée ; au journal.
- **FR-019**: Les heures facturables d'une intervention DOIVENT être sa durée comptée si elle est fixée, sinon le total des heures saisies (toutes les personnes) ; elles DOIVENT se lire sur la fiche du bureau et dans « À facturer ». La carte « Durée » du « Rapport d'intervention » au téléphone (s1-09) garde les heures saisies ; le rapport PDF de l'intervention aussi, sauf si une durée comptée est fixée : il montre alors les intervenants et cette seule durée, « trajet compris », pour que la régie ne lise pas deux durées (cahier de recette, V4, 22.12.2026 ; choix de la session principale, à confirmer avec le client au premier usage). Les lignes de chantier de « À facturer » (lot F5) n'ont ni heures facturables ni dépassement (« — »).
- **FR-020**: Le dépassement (heures saisies moins durée comptée, s'il est positif) DOIT s'indiquer sur la fiche du bureau et dans « À facturer », sans notification.
- **FR-021**: Ce qui est réservé au bureau (durée comptée, heures facturables, dépassement, « À facturer », prix) et la feuille d'heures d'une autre personne NE DOIVENT JAMAIS être montrés à un technicien : pages et fragments, accueil, notifications (cloche et appareil), fichiers, journal et historique, champs de formulaire. Les pages et envois du bureau DOIVENT lui être refusés (403). La feuille d'heures d'une personne, ce sont ses journées comptées, ses semaines, son mois, ses heures supplémentaires notées, ses demandes de correction et ses relevés. Sur une intervention où il est affecté, un technicien voit encore, comme aujourd'hui, les heures saisies de chaque intervenant (saisie des heures, « Rapport d'intervention », « Terminer » pour l'équipe) ; la fiche en donne le total dans sa tuile « Heures » (D-402, 22.12.2026 : elle n'a plus de carte qui répète la page des heures).
- **FR-022**: « Terminer » un chronomètre démarré un jour précédent DOIT proposer le jour du démarrage, la durée réellement écoulée (24 h au plus, même un jour de changement d'heure) et la marque « En dehors des heures de travail ». Au-delà de 24 h, aucune heure n'est proposée : elles se saisissent à la main, et l'enregistrement arrête le chronomètre. Une personne qui a déjà des heures gardées ce jour-là (sur n'importe quel travail, ou supplémentaires) NE DOIT PAS être cochée, et la page le dit ; quand toute l'équipe en a, aucune heure n'est proposée et « Arrêter sans enregistrer » vient d'abord. La réponse à une demande de correction DOIT permettre à la Direction d'arrêter ce chronomètre (D-846).
- **FR-023**: Une intervention DOIT avoir au plus un chronomètre qui tourne, commun à l'équipe : l'intervenant affecté qui démarre le premier le tient ; tant qu'il tourne, les autres intervenants affectés DOIVENT voir « Démarrée par … à … », sans « Démarrer » (un démarrage envoyé DOIT être refusé). Chaque intervenant affecté DOIT pouvoir le terminer : « Terminer » DOIT proposer les mêmes heures pour chaque intervenant affecté actif, chacun décochable (D-036), et l'enregistrement l'arrête. « Ajouter des heures » reste à chacun. Chaque intervenant affecté et le bureau DOIVENT pouvoir arrêter le chronomètre sans enregistrer d'heures (démarré par erreur, oublié), au journal. Un « Terminer » ou un arrêt qui vise un démarrage qui ne tourne plus DOIT être refusé sans rien enregistrer. Un chronomètre démarré avant ce lot DOIT toujours pouvoir se terminer ; plusieurs démarrages d'avant le lot se terminent un par un (celui de la personne s'il existe, sinon le plus ancien).
- **FR-024**: La fiche du bureau DOIT montrer un chronomètre qui tourne (qui l'a démarré et depuis quand) et permettre de l'arrêter sans enregistrer d'heures (FR-023).

**Heures supplémentaires notées (US4)**

- **FR-025**: Une personne suivie DOIT pouvoir noter pour elle seule des heures supplémentaires d'un jour (aujourd'hui ou passé, pas avant sa date d'entrée) : durée de 5 min à 12 h, par 5 min ; chantier facultatif, parmi ceux dont une étape gardée, sur un chantier non annulé, occupe ce jour (D-271) et la compte dans son équipe ; remarque facultative de 200 caractères au plus ; au journal.
- **FR-026**: Le bureau DOIT pouvoir noter de même des heures supplémentaires pour toute personne suivie. Dans les deux cas, le même formulaire arrivé deux fois (réponse perdue, double appui) ne compte qu'une fois : « Déjà enregistré », et quoi faire si la saisie avait changé (D-566) ; deux saisies voulues restent deux lignes (D-562).
- **FR-027**: L'auteur ou le bureau DOIT pouvoir retirer une heure supplémentaire notée (gardée comme retirée, au journal), jamais dans une semaine validée.

**Demandes de correction (US5)**

- **FR-028**: Une personne suivie DOIT pouvoir demander une correction pour un de ses jours (aujourd'hui ou passé), avec un message de 1 à 500 caractères, même dans une semaine validée ; une seule demande en attente par jour ; elle DOIT pouvoir la retirer tant qu'elle est en attente. Au plus cinq demandes envoyées par personne et par jour, retirées comprises ; le formulaire demande de n'écrire aucune raison de santé (« absent » suffit) et n'en donne aucune en exemple (D-564).
- **FR-029**: Chaque demande DOIT notifier chaque compte actif de la Direction (cloche et appareils, pas une urgence ; vers l'appareil, seulement « Demande de correction des heures » ou « Réponse à votre demande de correction », ni nom ni message) ; la Direction DOIT pouvoir y répondre (0 à 500 caractères), ce qui la traite et notifie la personne, qui lit la réponse dans « Mes heures » ; l'alerte ouvre la semaine du jour corrigé (constat R42-4). Le Bureau voit les demandes sans y répondre. Rien ne s'efface ; tout va au journal, sauf le message et la réponse (seulement le jour et l'état). Une notification dont le destinataire n'a plus accès à la page se lit sans lien.

**Jours de travail (US6)**

- **FR-030**: La Direction DOIT pouvoir choisir les demi-journées de travail d'une personne (du lundi matin au dimanche après-midi) à partir d'une date ; le choix précédent reste pour les jours d'avant ; sans choix, toutes les demi-journées où l'entreprise travaille ; au journal. Le Bureau et la personne les voient.
- **FR-031**: Au planning du jour, une personne NE DOIT être « Disponible » que dans les plages de ses demi-journées de travail ; un jour sans demi-journée de travail, elle DOIT être « Ne travaille pas » si aucun jour férié, aucune fermeture, aucune absence, aucune intervention ni aucune étape de chantier ne la concerne ce jour-là. Seule la vue du jour montre « Disponible » : les vues semaine et mois et le tableau de bord ne changent pas ; à la semaine du bureau, une demi-journée non travaillée est hachurée, et un travail posé un jour non travaillé DOIT être signalé, « Ne travaille pas » dit avant lui *(recette R44-1 et R28-21, D-831)*. Dans « Employés », son état du jour DOIT être « Ne travaille pas » un tel jour, après « Désactivé », « En congé », « Absent », « En intervention », « Férié » et « Fermé », avant « En poste » (appelée en urgence ce jour-là, elle est « En intervention »).

**Heures d'un chantier (US7)**

- **FR-032**: La fiche d'un chantier DOIT montrer au bureau, jamais au terrain, le total de ses heures jusqu'à l'instant : chaque jour, chaque membre de l'équipe d'une étape gardée qui occupe ce jour (D-271) lui donne sa journée de base (écoulée) moins ses heures d'intervention pendant ses plages (une durée sans heures non marquée y compte), partagée à parts égales entre ses chantiers de ce jour ; s'y ajoutent les heures supplémentaires notées pour ce chantier. Un chantier annulé compte jusqu'à son annulation ; une étape terminée avant sa date ne compte plus aucun jour après celui où elle a été terminée, et reprend ses dates si elle est rouverte *(D-672, 22.12.2026)* ; ce total n'est pas plafonné à 16 h par jour. Quand un jour prévu ne compte pas parce que la date d'entrée d'une personne manque, la fiche DOIT le dire à côté des heures et de la rentabilité, avec la fiche à compléter *(D-675, 22.12.2026)*.

**Export (US8)**

- **FR-033**: Le bureau DOIT pouvoir télécharger le mois d'une personne en tableur Excel (vraies dates, heures en nombres) et en CSV : une ligne par jour (date, jour, type, journée de base, hors des heures, heures supplémentaires notées, total, heures supplémentaires — le total moins la journée de base, le même mot qu'à l'écran (D-425, D-608) —, au-delà de 16 h, semaine validée, personne), puis le total ; les jours d'une semaine validée viennent de son relevé ; au journal ; refusé à un technicien (403). Dans le tableur, les heures sont des valeurs exactes affichées à deux décimales ; dans le CSV (réglages suisses : point-virgule, point décimal, dates JJ.MM.AAAA), deux décimales ; le total du mois se calcule sur les minutes. Le texte exporté est neutralisé contre les formules ; le nom du fichier ne contient pas le nom de la personne. La personne lit son mois dans « Mes heures », sans téléchargement.

**Règles communes**

- **FR-034**: Chaque page et chaque envoi DOIT vérifier les droits côté serveur ; un technicien ne voit que sa propre feuille d'heures (FR-021).
- **FR-035**: Rien ne DOIT s'effacer (B-77) : heures retirées, heures supplémentaires retirées, demandes, relevés et réouvertures restent ; chaque changement va au journal.
- **FR-036**: La tuile « Heures » de « Employés » et celle de la fiche d'un employé (s1-16) DOIVENT mener à la semaine de tous et à la fiche des heures de la personne ; la fiche d'un employé DOIT montrer une carte « Heures – <mois> » (heures effectuées, heures supplémentaires) comme s1-14 ; « Heures supplémentaires » sur cette carte désigne les heures en plus du mois (FR-006). « Profil » DOIT montrer « Mes heures » à chaque personne suivie ; la page « Bientôt » des heures DOIT disparaître.
- **FR-037**: Aucune page du lot NE DOIT défiler horizontalement à 320 px, même avec le pire cas fixe (un mot de 30 lettres larges dans les noms et les libellés) ; chaque page DOIT se parcourir au clavier et au lecteur d'écran.
- **FR-038**: Les règles de saisie des heures en service DOIVENT rester : chevauchement refusé, 24 h par jour au plus, nombre de saisies par jour borné, collègues proposés cochés (D-036), heures couvertes par un passage non retirables.
- **FR-039** (lot L6, 22.12.2026, D-425): La semaine de tous DOIT tenir en une ligne par personne et celle d'une personne en une ligne par jour, avec le total, partout où la largeur le permet ; la semaine NE DOIT être montrée qu'une fois par page. « Valider la semaine » DOIT être à côté de l'état ; « Valider la semaine pour tous » après la liste, avec une confirmation qui nomme les personnes sans heures et celles qui attendent une correction (D-377). Un jour sans heures est « — ». Une durée NE DOIT pas être coupée entre deux lignes. Les heures « en plus » (FR-006) DOIVENT porter un seul nom : « Heures supplémentaires ».
- **FR-040** (lot L6, 22.12.2026, D-429): À côté de la réponse à une demande de correction, la Direction DOIT voir ce qui est compté ce jour-là et ses interventions, et trouver de quoi corriger : le numéro d'une intervention mène à ses heures, « Noter des heures supplémentaires », ou « Rouvrir la semaine » si elle est validée, avec retour à la demande. La personne DOIT voir la même journée, la sienne seulement, à côté de sa demande.
- **FR-041** (lot L6, 22.12.2026, D-543): Une personne DOIT être prévenue quand le bureau ajoute, corrige ou retire des heures à son nom (intervention ou heures supplémentaires) ou rouvre sa semaine : à la cloche, le jour concerné et le geste, avec un lien vers cette semaine de « Mes heures » ; sur l'appareil, seulement « Vos heures ont changé ». Tous les changements d'un même jour de calendrier, quels que soient les jours corrigés, DOIVENT tenir en une seule notification : le dernier geste et le nombre des autres, de nouveau non lue ; l'appareil ne sonne qu'au premier. Rien pour ses propres gestes, pour une saisie au terrain, pour un changement refusé (semaine validée, fiche changée entre-temps, rien de changé), pour une validation ni pour un compte désactivé. Une panne de la notification NE DOIT jamais empêcher le changement.
- **FR-042** (lot L6, 22.12.2026, D-544): La page des horaires de l'entreprise DOIT dire, dès qu'ils sont saisis, qu'un changement vaut aussi pour les semaines passées pas encore validées, et de les valider d'abord.
- **FR-043** (lot L6, 22.12.2026, D-545): Toute durée DOIT se saisir en deux cases, « h » et « min », avec le clavier à chiffres du téléphone et sans script : heures d'une intervention (terrain et bureau), heures supplémentaires (personne et bureau), durée comptée. Une seule des deux cases suffit ; un nombre à virgule reste accepté dans les heures si les minutes sont vides ; au-delà de 59 minutes, la saisie est refusée avec un message qui le dit. Une durée refusée se réaffiche telle qu'écrite.
- **FR-044** (lot L6, 22.12.2026, D-546): « Mes heures » DOIT montrer aussi les autres mois de la personne, avec les mêmes flèches que la fiche du bureau et sans l'export ; changer de mois DOIT ramener à la carte du mois, au bureau comme pour la personne. Sans mois choisi, la carte et son export DOIVENT montrer le mois de la semaine affichée : le mois en cours pour la semaine en cours, sinon le mois du jeudi de la semaine (en janvier, la semaine du 14 au 20 décembre montre et exporte décembre) (recette R44-6, D-653).
- **FR-045** (recette du 22.12.2026, D-683): Sous chaque personne, la fiche d'un chantier DOIT montrer au bureau, dans « Voir les jours », chaque jour compté, ses heures pour ce chantier et ce qui les explique (heures d'intervention retirées, journée partagée, heures en plus) ; ces jours font exactement les heures de la personne.

### Key Entities *(include if feature involves data)*

- **Journée comptée** (calculée, jamais saisie) : pour une personne et un jour, son type, sa journée de base, ses heures hors des heures de travail, ses heures supplémentaires notées, son total (16 h au plus) et son surplus.
- **Jours de travail** : les demi-journées où une personne travaille, à partir d'une date ; l'historique reste.
- **Heure supplémentaire notée** : une durée pour une personne et un jour, avec son chantier facultatif, sa remarque, son auteur et son retrait éventuel.
- **Semaine validée** : une semaine d'une personne figée par la Direction (qui, quand), avec son relevé (jours et totaux) ; une réouverture la remplace sans l'effacer.
- **Demande de correction** : une demande d'une personne pour un de ses jours, son message, son état (en attente, retirée, traitée) et la réponse de la Direction.
- **Durée comptée** : sur une intervention, la durée retenue par le bureau, déplacement compris.
- **Chronomètre commun** : sur une intervention, le démarrage en cours (qui, depuis quand), unique pour toute l'équipe ; il s'arrête en enregistrant les heures, ou sans rien enregistrer.
- **Marque « En dehors des heures de travail »** : sur une durée saisie sans heures.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: La semaine fictive de l'histoire 1 (horaires 07:30–12:00 et 13:00–16:30, étape du lundi au mercredi, urgence le mardi de 10:00 à 11:30, urgence le mercredi de 20:00 à 23:00, congé le jeudi, férié le vendredi) donne exactement 8 h, 8 h, 11 h, 0 h, 0 h, soit 27 h dont 3 h en plus, et 22 h 30 au chantier (tests).
- **SC-002**: 100 % des tentatives de changer les heures d'une semaine validée sont refusées (chaque chemin de FR-014, au terrain, au Bureau et à la Direction sans réouverture), et chaque validation et réouverture se lit dans l'historique de la semaine de la fiche des heures, et au journal.
- **SC-003**: L'export mensuel s'ouvre dans Excel avec de vraies dates (dates reconnues comme dates, heures additionnables), vérifié par test.
- **SC-004**: 100 % des tests négatifs passent : un technicien n'obtient jamais la durée comptée, les heures facturables, un dépassement, « À facturer », un prix ni la feuille d'heures d'une autre personne (FR-021) : chaque réponse servie au terrain est relue pour ces mots, et chaque adresse des heures d'une autre personne lui répond 403 ou 404.
- **SC-005**: La Direction valide la semaine passée de toute l'équipe en un geste et en moins d'une minute.
- **SC-006**: Aucune page du lot ne défile horizontalement à 320 px, et toutes passent le contrôle d'accessibilité automatique au téléphone (390 × 844) et au bureau (1280 × 800).
- **SC-007**: Les planches côte à côte (s1-16, s1-14, s1-07) montrent des écrans quasi identiques aux maquettes, chaque écart justifié par écrit.
- **SC-008**: La semaine de vingt personnes, la fiche des heures d'une personne, l'export d'un mois et la fiche d'un chantier d'un an s'affichent chacun en moins de 2 secondes sur l'instance locale.

## Assumptions

- Heures de Genève (Europe/Zurich) ; semaine du lundi au dimanche ; une heure de nuit qui passe minuit compte au jour de son début.
- Les horaires de l'entreprise valent pour tous ; un changement d'horaires vaut pour toutes les semaines non validées, passées comprises, et change les exports refaits ensuite : valider chaque semaine fige ses heures (les horaires n'ont pas de date d'effet, au contraire des jours de travail) ; la page des horaires le dit (FR-042).
- Seul le type d'une absence (« Congé », « Formation », « Absence ») entre dans un relevé ou un export, jamais sa remarque ; les heures et le type des jours se gardent comme les interventions.
- Aucun calcul légal ni de paie (majorations, piquet, solde d'heures) : l'application compte et exporte, la paie reste hors de Fildeau.
- Le budget d'heures et la rentabilité des chantiers sont au lot F7 ; l'envoi vers bexio au lot F13.
- Une personne suivie est un compte actif qui intervient sur le terrain ; un compte du bureau qui n'intervient pas n'a pas de feuille d'heures.
- Les heures restent comme les interventions (B-77, sans tâche d'effacement) ; les absences anciennes peuvent être effacées selon leur durée de conservation (D-186).
- Le taux d'activité de la fiche d'un employé reste une information (D-181) ; ce sont les jours de travail qui comptent.
- Pas de mode hors ligne ; le bureau qui consulte au téléphone utilise les mêmes pages.
