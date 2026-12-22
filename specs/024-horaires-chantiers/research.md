# Research: Moment des étapes de chantier et ouvriers prévenus

Phase 0 du plan ([plan.md](plan.md)). Aucune inconnue technique ne restait après la clarification (D-492 à D-496) : chaque point ci-dessous fixe un choix de mise en œuvre, lu dans le code de `main` au 22.12.2026 et dans la branche `l5-chantiers` (étapes proposées par « Nouveau chantier »). Les choix structurants sont les décisions D-497 (R1 à R7), D-498 (R8) et D-499 (R9, R10).

## R1. Où ranger le moment

- **Decision** : trois champs sur `worksites.Step` : `slot` (choix `AppointmentSlot` des rendez-vous, défaut et `db_default` « journee »), `start_time` et `end_time` (vides sauf « Heures précises ») ; deux contraintes comme l'intervention (choix connu ; heures présentes et fin après le début si et seulement si « Heures précises »).
- **Rationale** : les mots, l'ordre et les règles sont ceux du créneau d'un rendez-vous (FR-001, FR-005) ; `worksites` importe déjà `interventions` (frontière permise) ; `db_default` rend la migration compatible avec la version en service, qui crée des étapes sans connaître la colonne (D-071) ; toutes les étapes existantes deviennent « Toute la journée » sans réécriture (FR-004, FR-023).
- **Alternatives considered** : une table des moments par jour (hors périmètre : un moment différent par jour se fait avec deux étapes) ; un texte libre (ni règle ni calcul possibles).

## R2. Une seule validation pour le créneau et le moment

- **Decision** : la partie « créneau et heures » de `Appointment.validate` (lignes du choix et des heures) devient `appointments.slot_errors(slot, start_time, end_time, missing=...)`, qui rend les erreurs par champ ; `Appointment.validate` l'appelle (messages inchangés) ; le formulaire d'étape, la ligne d'étape proposée et `Step.clean` l'appellent avec « Choisissez un moment. ».
- **Rationale** : mêmes règles et mêmes messages (« Indiquez l'heure de début et l'heure de fin. », « L'heure de fin doit suivre l'heure de début. », heures refusées hors « Heures précises ») ; la limite de 31 jours d'un rendez-vous ne s'applique pas à une étape (elle reste dans `validate`).
- **Alternatives considered** : copier les règles dans `worksites` (deux textes qui divergent) ; construire un `Appointment` pour une étape (refuserait les étapes de plus de 31 jours).

## R3. La partie du jour couverte par un moment

- **Decision** : une règle unique dans `interventions/appointments.py`, à côté du vocabulaire et des textes des créneaux (revue technique, RV5), `StepMoment.window(day_hours)` → (début, fin) en minutes :
  - « Toute la journée » : tout le jour ;
  - « Matin » : du début du jour à la **séparation** ; « Après-midi » : de la séparation à la fin du jour ;
  - « Heures précises » : ses heures.

  La séparation d'un jour est la fin de la plage du matin des horaires de l'entreprise pour ce jour de la semaine, sinon le début de celle de l'après-midi, sinon midi (horaires pas encore saisis), comme le disent l'hypothèse et le cas limite de la spécification. La règle reçoit les horaires en valeurs : elle ne les relit jamais (revue technique, RV8).
- **Rationale** : « le matin et l'après-midi sont bornés par les horaires de l'entreprise » ; toute séparation prise dans la pause de midi donne le même résultat sur les plages de travail, et midi quand les horaires manquent, comme les rendez-vous ; une seule règle pour le planning, la disponibilité, l'avertissement et les heures.
- **Alternatives considered** : midi partout (une matinée de 7:30 à 12:30 perdrait sa dernière demi-heure dans les heures du chantier) ; deux règles selon l'écran (résultats qui se contredisent).

## R4. Jours occupés selon le moment (FR-008)

- **Decision** : `planning.site_days` reçoit le moment : un jour ouvert n'est occupé par une étape « Matin » que si l'entreprise a une plage du matin ce jour de la semaine, par une étape « Après-midi » que si elle a une plage de l'après-midi ; « Toute la journée » et « Heures précises » occupent tous les jours ouverts, comme aujourd'hui (D-271) ; sans horaires saisis, tous les jours ouverts. Les plages par jour de la semaine viennent de la même lecture des horaires que `open_days` (fonction `opening(first, last)` qui rend les jours ouverts et les demi-journées ouvertes) : aucune requête de plus.
- **Rationale** : un seul endroit dit quels jours une étape occupe (planning, accueil, heures, avertissement) ; les demi-journées d'une personne (lot F4) ne changent pas l'occupation (cas limite de la spécification) : elles comptent seulement dans ses heures et sa disponibilité.
- **Alternatives considered** : filtrer à l'affichage (les heures et l'avertissement diraient autre chose).

## R5. Barres de la semaine à la demi-journée (FR-009)

- **Decision** : « Toute la journée » : une barre continue du premier au dernier jour occupé, comme aujourd'hui. Autres moments : une barre par jour occupé montré, sur la ou les moitiés que le moment touche (même règle que les barres d'un rendez-vous : commence l'après-midi si son début est à la séparation ou après, finit le matin si sa fin est à la séparation ou avant) ; le libellé écrit le moment (« Matin », « 10:00–15:30 ») et s'abrège faute de place, l'infobulle garde le texte entier ; les flèches « avant » et « après » restent sur la première et la dernière barre. Une barre d'étape partielle a sa largeur exacte (les demi-journées couvertes) : elle ne s'allonge jamais dans la place libre pour écrire son libellé, comme le font les autres barres (revue technique, RV1).
- **Rationale** : la maquette s1-13 et le scénario 1 de l'US2 : l'après-midi des jours d'une étape du matin doit rester libre à l'œil, pour une autre barre.
- **Alternatives considered** : une barre continue du premier matin au dernier matin (couvrirait les après-midi entre deux, comme le font aujourd'hui les rendez-vous de plusieurs jours).

## R6. Vue du jour, disponibilité et mois (FR-010, FR-011)

- **Decision** : `DaySite` reçoit la fenêtre du moment et son texte ; `lines_for` range les lignes « Sur chantier » et « En intervention » dans l'ordre de la journée ; la ligne écrit le moment (« Sur chantier le matin : … », « Sur chantier 10:00–15:30 : … », sans mot pour « Toute la journée ») ; `free_ranges` retire la fenêtre de chaque étape comme un rendez-vous ; le retour anticipé « une étape → pas de Disponible » ne vaut plus que pour « Toute la journée ». La règle d'aujourd'hui pour un rendez-vous sans heure précise (pas de « Disponible ») ne change pas. Au mois, le détail du jour écrit le moment à côté du nom (« sur chantier : Noé Rivière (matin) »).
- **Rationale** : FR-011 et le scénario 3 de l'US2 ; SC-002 (« Disponible » l'après-midi dans tous les cas où il le serait sans l'étape).
- **Alternatives considered** : traiter une étape partielle comme un rendez-vous sans heure (jamais « Disponible », contraire à la demande).

## R7. Accueil et planning du terrain (FR-012)

- **Decision** : les cartes d'étape du jour et les dépannages du jour forment une seule liste triée par la clé des rendez-vous (début, fin, numéro) ; une étape « Toute la journée » prend la clé de tête (comme les barres : les étapes sans heure d'abord) ; à clé égale, l'étape passe avant. Même tri pour chaque jour du planning du technicien et pour l'accueil du sous-traitant (`site_lists`). La carte écrit le moment (« Matin », « 10:00–15:30 »), rien pour « Toute la journée ».
- **Rationale** : scénarios 1 et 2 de l'US3 ; une seule règle d'ordre pour le jour.
- **Alternatives considered** : garder les étapes en tête quel que soit leur moment (l'étape de 13:30 passerait avant le dépannage de 8:00).

## R8. Heures d'un chantier selon le moment (FR-014, D-498)

- **Decision** : la journée comptée d'une personne reste la quantité à répartir : `worked = max(0, base − inside)`, validée ou calculée, exactement comme aujourd'hui. Elle se répartit entre les chantiers du jour au prorata des **plages libres** de la journée de base (plages de base, arrêtées à l'instant pour aujourd'hui, moins les heures d'intervention saisies) : les plages libres sont découpées aux bornes des fenêtres des moments ; chaque morceau va, à parts égales, aux chantiers dont une étape de la personne couvre ce morceau ; un morceau qu'aucun moment ne couvre ne va à aucun chantier. `DayCount` reçoit `free` (ces plages, calculées par `rules.count_day`) ; une journée tirée d'une semaine validée garde son total et se répartit selon les plages de son calcul du moment (`live`) ; sans plage libre, partage à parts égales comme aujourd'hui. Les horaires sont ceux que la feuille lit déjà (`days.read`, `company_hours_by_weekday`) : aucune requête de plus (revue technique, RV8).
- **Rationale** : « Toute la journée » donne exactement le résultat d'aujourd'hui (tous les morceaux vont aux mêmes chantiers : `worked / k`), semaines validées comprises ; aucun chantier ne reçoit plus que la journée ; les valeurs de l'US4 (4 h 30 le matin, 3 h 30 l'après-midi, rien pour une étape « Après-midi » d'une personne qui ne travaille que le matin) ; une intervention de l'après-midi ne réduit pas la part du matin ; les durées sans heure, qui n'ont pas de place dans la journée, réduisent chaque morceau au prorata.
- **Alternatives considered** : recalculer chaque part à la minute depuis les saisies (une semaine validée changerait de total) ; partager la journée à parts égales quel que soit le moment (contraire à FR-014).

## R9. Porte des messages d'équipe (FR-015 à FR-020, D-499)

- **Decision** : `apps/worksites/notify.py`, sur le modèle de `apps/timesheets/notify.py` :
  - `register(listener)` : l'app des notifications s'inscrit au démarrage (`apps.py`) ; `worksites` ne l'importe pas ;
  - `record(actor)` : contexte d'un enregistrement (variable de contexte) ; les vues qui appellent plusieurs services pour un seul envoi (« Nouveau chantier » et ses étapes) l'ouvrent ; un service appelé hors d'un enregistrement ouvre le sien ; imbriqué, il rejoint celui du dessus ;
  - chaque service suit les étapes qu'il touche, sous le verrou du chantier qu'il prend déjà : `watch(step)` (gestionnaire de contexte : état d'avant à l'entrée, état d'après à la sortie ; équipe, dates, moment, terminée, retirée) pour une modification ou un retrait, `added(step)` pour une création ; `cancel` et `restore` relèvent les étapes actives du chantier. Chaque relevé est confié par le service à `transaction.on_commit` : un relevé fait dans un point de sauvegarde défait disparaît avec lui (Django abandonne ces appels) ; il garde l'enregistrement qu'il vise et ne relit pas la variable de contexte à la validation (revue technique, RV2, RV3) ;
  - à la sortie sans erreur, l'enregistrement confie en dernier l'envoi groupé à `transaction.on_commit` : à la validation, les relevés arrivent d'abord (ordre d'inscription), puis l'envoi calcule un changement par personne (type le plus fort : annulé, réactivé, retrait, ajout, déplacée ; chaque étape listée) et le donne aux auditeurs ; une erreur d'un auditeur est journalisée par son type seulement et ne défait rien (l'enregistrement est validé) ; un enregistrement défait n'envoie rien.
- **Rationale** : un seul message par personne et par enregistrement (FR-016) ; aucun message pour un enregistrement refusé ; frontière respectée ; même forme que les autres portes (heures, dépôt).
- **Alternatives considered** : auditeur appelé dans chaque service (un message par étape) ; le signal `team_changed` (envoyé pendant le geste, sans état d'avant, pas pour des dates seules ; il reste pour les groupes des sous-traitants).

## R10. Qui est prévenu, de quoi (FR-015, FR-017, D-496)

- **Decision** :
  - ajout : personne nouvelle dans l'équipe d'une étape (étape créée avec elle comprise) ;
  - retrait : personne sortie de l'équipe, ou étape retirée ;
  - étape déplacée : personne restée dans l'équipe d'une étape dont le début, la fin ou le moment change ;
  - chantier annulé, réactivé : l'équipe de chaque étape active (non retirée, non terminée) du chantier ;
  - rien pour une étape terminée au moment du geste, ni pour une étape dont la fin est avant aujourd'hui avant comme après le changement (pour un ajout, l'état d'après ; pour un retrait, l'état d'avant) ; rien pour l'auteur (déjà écarté par `notify`) ; rien pour les autres changements (libellé, fin annoncée, terminer, rouvrir, équipe par défaut, responsable) ;
  - destinataires : comptes joignables ce jour (`reachable`, qui écarte les comptes désactivés et les sous-traitants à l'accès fermé) ; les sous-traitants sont admis pour ces cinq sortes seulement.
- **Rationale** : FR-015 à FR-017 et D-496 ; « aujourd'hui » est la date locale du geste.

## R11. Textes et liens (FR-018, FR-019, D-095, D-495)

- **Decision** : cinq sortes (24 caractères au plus) : `crew_added` « Ajout à une étape », `crew_removed` « Retrait d'une étape », `crew_moved` « Étape déplacée », `site_cancelled` « Chantier annulé », `site_restored` « Chantier réactivé ». Vers l'appareil : « Ajout à une étape, chantier n° {number} », « Retrait d'une étape, chantier n° {number} », « Étape déplacée, chantier n° {number} », « Chantier annulé n° {number} », « Chantier réactivé n° {number} ». Cloche : le même début, puis « : » et les étapes concernées, composées par `worksites` (« étape 2 « Gros œuvre », du 14.12 au 18.12.2026, le matin » ; plusieurs changements : chacun précédé de son mot, « retrait : … ; ajout : … ») ; les faits connaissent leur place (200 caractères moins le début du texte) et passent au nombre d'étapes par changement (« 3 étapes ajoutées ») avant d'atteindre la limite : `notify` ne les coupe jamais (revue technique, RV6). La liste des notifications n'ajoute ni le nom ni la rue du chantier pour ces sortes. Cible : la fiche du chantier, seulement si la personne la voit encore (`worksites_visible_to`), sinon aucun lien.
- **Rationale** : D-095 et D-495 ; le libellé d'une étape (texte libre du bureau) ne part jamais vers l'appareil (TM-104).
- **Alternatives considered** : le nom du chantier dans la cloche (refusé par D-495).

## R12. Formulaires, droits, historique et essais

- **Decision** :
  - `StepForm` : « Moment » (boutons radio des rendez-vous, aide « Il vaut pour chaque jour de l'étape. »), « Heure de début », « Heure de fin » (aide « Seulement avec « Heures précises ». ») ; quand l'étape a commencé, l'aide de FR-002 sous le champ ; aucune ligne de script ;
  - `PlannedStepForm` (« Nouveau chantier », lot L5) : « Moment » en liste déroulante par ligne et les deux heures ; les lignes passent à la ligne sous 820 px ;
  - droits : les vues d'étape sont déjà en politique `office` ; essais négatifs du technicien et du sous-traitant (403, rien ne change) ; pages du terrain relues pour les prix, la facturation et les noms de régie (essais existants étendus à une étape « Matin ») ;
  - journal : `worksite.step_update`, champ `moment`, valeurs en toutes lettres (« toute la journée » → « le matin ») ; historique « Moment de l'étape « … » modifié : … » ;
  - essais : dates et heures fixées ; nombres de requêtes inchangés ; libellés E2E sans ambiguïté (« Début » exact).
- **Rationale** : FR-002, FR-003, FR-006, FR-007, FR-021, FR-022 ; SC-001 (un seul choix dans le formulaire).
