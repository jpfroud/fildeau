# Recherche : rendez-vous simples et échéance d'une offre (spécification 025)

Choix techniques de la tranche, faits en autonomie (consigne de la session principale) ; les choix
de produit sont D-523 à D-528.

## R1. Où vit le rendez-vous simple

- **Choix** : modèle `Meeting` dans l'app `interventions`, à côté d'`Absence` ; lectures et services
  dans `apps/interventions/meetings.py`, pages dans `views_meetings.py`.
- **Raison** : la semaine, le mois, le jour, « Qui est disponible », la journée avant une urgence
  et l'accueil du terrain sont dans `interventions` ; ils lisent le modèle directement, comme les
  absences, sans registre ni lecture de plus par personne.
- **Écarté** : une app `agenda` au-dessus d'`interventions` (il faudrait un registre par vue du
  planning, sept points d'entrée de plus) ; une « intervention sans client » (elle entrerait dans
  les compteurs, « À planifier », la facturation et les heures, ce que FR-019 interdit).

## R2. Forme du créneau

- **Choix** : les champs du créneau d'une intervention (`start_date`, `end_date`, `slot`,
  `start_time`, `end_time`) et `Meeting.span()` qui rend un `appointments.Appointment` ; la
  validation reprend `Appointment.validate()` (31 jours au plus, heures dans l'ordre). Une offre a
  `start_date == end_date`, `slot` vide et aucune heure (contraintes en base).
- **Raison** : chevauchements, minutes couvertes, « matin » avant 12 h et libellés existent déjà et
  sont essayés ; une seule règle pour tout ce qui occupe une personne.

## R3. Personnes et lignes du planning

- **Choix** : `people` en plusieurs-à-plusieurs vers le compte ; proposées : comptes actifs du
  personnel (`staff()`, jamais un sous-traitant), le terrain d'abord puis le bureau et la Direction,
  chaque groupe par nom (D-528) ; une personne désactivée reste sur ses rendez-vous passés.
  `office_week` et `agenda.day` ajoutent les personnes des rendez-vous de la période aux lignes,
  comme celles affectées à une intervention (`workers.setdefault`).
- **Raison** : demande de la session principale ; la règle des lignes existe déjà pour les
  interventions.

## R4. Barres de la semaine

- **Choix** : `planning.Bar` gagne `meeting` ; `_bars()` place un rendez-vous comme une absence :
  ses demi-journées exactes, sans allongement dans la place libre (revue technique, constat 1 :
  une visite d'une heure ne prend pas la journée, la demi-journée libre reste une case qui ouvre
  « Nouvelle intervention », rang 3) ; libellé « Séance – titre » abrégé par « … » (lu en entier et
  dans l'infobulle), lieu en deuxième ligne sur tablette (R-111), icône propre (`i-meeting`) et
  bord distinct : jamais la couleur seule (D-521). Le lien mène à la fiche du rendez-vous.
- **Raison** : la règle des absences garde la place des autres ; le pire cas (titre de 120 lettres)
  s'abrège par « … » comme une rue longue.

## R5. Mois et alertes

- **Choix** : `agenda.month` compte les personnes d'un rendez-vous parmi les personnes prises
  (repère plein, chiffre plein ; légende « en intervention ou en rendez-vous ») et les écrit dans
  leur propre liste de la case, « en rendez-vous : … », à côté de « en intervention : … » (revue
  technique, constat 2) ; une offre écrit
  « Offre » sur la case de son jour. Après l'enregistrement d'un rendez-vous, une alerte par
  personne déjà prise ce jour-là (absence, intervention, autre rendez-vous) ; après
  « Planifier », les alertes d'après l'enregistrement (`absences.planning_alerts`) signalent aussi
  un rendez-vous au même moment (changé à la réalisation, R14 : `find_conflicts` ne regarde que
  les interventions, et les alertes de « Planifier » sur les absences passent déjà par là).
- **Raison** : D-526 ; « signalée, jamais refusée » (FR-003).

## R6. Disponibilité

- **Choix** : `availability.DayWork` porte une sorte (`meeting`) : la ligne dit « En rendez-vous
  10:00–11:30 » et les plages libres excluent ce moment (`free_ranges` inchangé) ;
  `workday.day_texts` écrit « En rendez-vous » avec l'heure ou le moment ;
  `notifications.urgent.available_workers` écarte qui est en rendez-vous à cette minute
  (`meetings.busy_at`, même règle que `absences.away_at`).
- **Raison** : FR-009 ; une seule règle des minutes.

## R7. Notifications

- **Choix** : trois sortes, `meeting_added` « Rendez-vous », `meeting_moved` « Rendez-vous déplacé »,
  `meeting_removed` « Rendez-vous retiré », et une colonne facultative `meeting`. Le texte enregistré
  dit le jour et le moment (« Rendez-vous : mardi 22.12.2026, 10:00–11:30 ») ; le titre et le lieu
  se lisent à l'affichage, seulement si la personne figure encore sur un rendez-vous non retiré (ou
  si elle est du bureau), comme le titre d'une intervention. Écouteur inscrit
  (`extensions.register_meeting_listener`) : `interventions` n'importe pas `notifications`.
  Un rendez-vous passé ou une offre ne notifie personne ; l'auteur non plus (règle de `notify`).
- **Raison** : règle du modèle des notifications (ni objet ni adresse dans le texte gardé 90 jours).

## R8. « Échéances chantiers »

- **Choix** : `worksites.provider.deadlines()` réunit les étapes et les offres ni rendues ni
  retirées, en retard d'abord puis par date, trois au plus (D-207) ; la ligne d'une offre dit
  « Offre à rendre – titre », avec l'icône d'un document et un lien vers sa fiche.
- **Raison** : FR-012 ; `worksites` est au-dessus d'`interventions` et lit déjà ses modèles.

## R9. Enregistrements concurrents

- **Choix** : `version` sur le rendez-vous ; le formulaire la renvoie ; le service verrouille la
  ligne (`select_for_update`) et refuse une version dépassée avec un message, comme « Planifier ».

## R10. Droits

- **Choix** : nouveau, modifier, retirer et rendue : politique `office` (403 au terrain) ; fiche :
  bureau et Direction, ou une personne du rendez-vous (jamais une offre), sinon 403, même pour un
  numéro inconnu ; rendez-vous retiré : 404 « n'existe plus » pour qui pouvait le voir. Le
  sous-traitant n'a aucune de ces adresses dans sa liste fermée (403 par l'intergiciel).
- **Raison** : FR-017, FR-018, D-524 ; ne rien révéler de l'existence d'un rendez-vous.

## R11. Journal

- **Choix** : `core.audit.record` dans la transaction : `meeting.create`, `meeting.update` (un
  enregistrement par champ changé, personnes comprises, par leurs identifiants), `meeting.remove`,
  `meeting.hand`, `meeting.unhand`, objet `meeting` (noms changés à la réalisation, R14).

## R12. Boutons et accueil du bureau

- **Choix** : « Nouveau rendez-vous », bouton secondaire, suit « Nouvelle intervention » dans la
  barre du planning (semaine, mois, jour, absences exclues) ; sur tablette, il reste dans la
  rangée des onglets quand « Nouvelle intervention » monte sur la rangée de la date (D-527), et au
  téléphone il passe sous les onglets comme l'autre. L'accueil du bureau montre « Mes
  rendez-vous » (aujourd'hui et les 14 jours suivants, cinq au plus) à qui y figure, au bureau et
  au téléphone, sauf s'il intervient aussi sur le terrain (son accueil du terrain les montre déjà).

## R13. Semaine du téléphone, jour par jour

- **Choix** : depuis R-135 (FR-034 de la spécification 002), la semaine du téléphone se lit jour
  par jour (`OfficeWeek.by_day`). Un rendez-vous y paraît une fois par jour qu'il occupe, à son
  heure dans l'ordre de la vue du jour (matin, « journée », après-midi), avec son icône,
  « Rendez-vous » écrit, son titre et le repère et le prénom de chacune de ses personnes ; le
  résumé d'un jour replié compte « 1 rendez-vous ». Lu sur les barres des lignes (`bar.meeting`),
  comme les étapes de chantier : aucune lecture de plus (revue technique, constat 3).
- **Raison** : la semaine du téléphone ne montre plus la grille ; sans cela, un rendez-vous n'y
  paraîtrait pas.

## R14. Choix de la réalisation (22.12.2026)

Choix faits en réalisant, sur la consigne de la session principale (« choisis toi-même et note
chaque choix ») ; aucun ne change une exigence de la spécification.

- **Journal** : actions `meeting.create`, `meeting.update`, `meeting.remove`, `meeting.hand`,
  `meeting.unhand`, la forme de tout le journal ; personnes par leurs identifiants (comme les
  absences, « aucun nom » au journal). `data-model.md` et R11 mis à jour.
- **Offre** : ce qui est saisi pour une offre (dernier jour, moment, heures, personnes) n'est pas
  gardé ; ses champs se cachent dès que « Offre à rendre » est choisie (`:has()`), sans
  JavaScript. Un moment autre que « Heures précises » oublie les heures tapées, au lieu d'une
  erreur (plus simple au téléphone).
- **Alertes de « Planifier »** : par `absences.planning_alerts`, après l'enregistrement, comme les
  absences et les chantiers (R5 amendé).
- **Rendez-vous retiré** : sa fiche répond 404 « Ce rendez-vous n'existe plus » à qui pouvait le
  voir (bureau, Direction, ses personnes), 403 aux autres (R10) ; « Modifier » et « Retirer » d'un
  rendez-vous déjà retiré : 404 ordinaire.
- **Planning d'une personne** (`?personne=`, rang 15) : ses rendez-vous y sont ; les offres, qui
  n'ont personne, n'y sont pas (mois et jour).
- **Semaine** : la barre d'un rendez-vous couvre ses demi-journées exactes, comme une absence, et
  dit « Séance – titre », l'heure en deuxième ligne sur tablette, le lieu dans l'infobulle ;
  tube turquoise, icône d'un calendrier avec une personne, « Rendez-vous » lu.
- **Téléphone, semaine jour par jour** : les rendez-vous se mêlent aux interventions du jour à
  leur heure (`WeekDay.visits`) ; le résumé d'un jour replié compte « n rendez-vous » à part.
- **Accueil du terrain** : un rendez-vous ne passe jamais en tête du jour (il n'a pas de
  « Démarrer ») ; il se mêle aux autres cartes à son heure ; « À venir » les range par date puis
  à l'heure ; la carte mène à la fiche du rendez-vous.
- **« Mes rendez-vous » du bureau** : au-dessus du tableau de bord sur grand écran (il ne
  déplace aucun bloc de la maquette quand il est vide : il n'est pas dessiné), entre les tuiles et
  « Nouvelle intervention » au téléphone.
- **« Échéances chantiers »** : une lecture de plus (les offres), trois lignes au plus en tout ;
  une étape passe avant une offre du même jour.
- **Données fictives** : les rendez-vous du kit viennent de son propre script, hors du dépôt ; `seed_demo_planning` n'en ajoute pas, parce que la CI le lance avant tous les E2E : des rendez-vous dans la semaine en cours changeraient les essais des autres écrans selon le jour de la semaine. L'E2E de la spécification note les siens et les retire à la fin.
- **Essais** : réunis dans `tests/interventions/test_meetings.py` (modèle, services, pages et
  droits) et `tests/interventions/test_meetings_planning.py` (planning, accueils, échéances,
  notifications), au lieu des cinq fichiers prévus par `tasks.md`.
- Après les captures (22.12.2026) : une personne du bureau ou de la Direction porte son rôle dans
  le planning (« bureau », « Direction », `access.worker_note`) au lieu de « n'intervient plus sur
  le terrain », qu'elle n'a peut-être jamais fait (D-528 l'y fait entrer) ; « Nouveau rendez-vous »
  reste à droite quand la barre passe à la ligne ; la note d'une personne passe sous son nom dans
  la vue du jour (1 180 px défilait de 12 px).
- Revue GStack en ligne depuis `b326fd2c` : aucun constat ; budgets de lectures relevés pour les
  seules lectures nouvelles (une au planning du terrain, deux à l'accueil, une aux échéances).
