# Research: Heures (lot F6)

Chaque point donne la décision, sa raison et les options écartées. Les décisions D-260 à D-264 viennent de la clarification ; D-265 à D-269 de ce plan (`docs/project/decisions.md`).

## R1. Couches et registres (D-265)

**Décision** : une app `apps/timesheets` au-dessus de `interventions`, `staff` et `worksites`. Elle lit aussi `apps/exports/spreadsheet.py`, des fonctions pures sans Django, par cette seule porte (revue technique, R2).

Frontières (`tests/test_boundaries.py`) :

- `timesheets` n'importe ni `intake`, ni `chat`, ni `notifications` ;
- `interventions`, `staff`, `worksites` et `exports` ne l'importent pas ;
- `timesheets` n'importe des exports que `apps.exports.spreadsheet` (`EXPORT_DOORS`, vérifiée par l'arbre de syntaxe comme `CHAT_DOORS`) ; aucune autre app n'importe les exports ;
- `notifications` l'importe seulement par sa porte `apps.timesheets.notify` (`TIMESHEET_DOORS`), comme `CHAT_DOORS` et `INTAKE_DOORS`.

Quatre registres, chacun inscrit au démarrage par l'app qui sait. Sans inscription, chacun garde le comportement d'avant :

| Registre | Inscrit par | Appelé par | Sans inscription |
|---|---|---|---|
| `apps/interventions/timekeeping.py` : `check_open`, `home` | `timesheets` | écritures d'heures du terrain et du bureau ; accueil du téléphone | rien n'est verrouillé ; minutes saisies du jour, sans lien |
| `apps/interventions/schedules.py` : `half_days` | `staff` | planning du jour | toutes les demi-journées |
| `apps/worksites/hours.py` : `of(worksite, now)` | `timesheets` | panneau du bureau d'un chantier | rien |
| `apps/staff/hours.py` : `month_card(person, now)` | `timesheets` | fiche d'un employé | pas de carte |

Les liens fixes vers les pages des heures (tuiles, profil, rubriques) passent par une liste `TIMESHEET_LINKS`. Le compteur de l'accueil reçoit son adresse de son fournisseur, comme les chantiers du lot F5.

**Raison** : la journée lit les horaires (`core`), les absences et les heures saisies (`interventions`), les jours fériés, l'entrée et les jours de travail (`staff`), et les étapes (`worksites`). Seule une app au-dessus des trois les lit sans casser les frontières. Les registres sont le motif déjà en place : `closures`, `sites`, `staff/notify.py`.

**Options écartées** :

- Tout dans `staff` : `staff` devrait lire `worksites`, son voisin interdit (les deux se croisent dans le planning et la fiche d'un employé).
- Calcul dans `interventions`, avec des registres pour les jours fériés, l'entrée et les jours de travail : `interventions` grossit d'un domaine qui n'est pas le sien, avec trois registres de plus.
- Export dans `exports` : `exports` dépendrait, par `timesheets`, de `worksites`, son voisin.

## R2. Règle de la journée (D-260)

**Décision** : fonctions pures (`apps/timesheets/rules.py`) en minutes depuis minuit, sur des intervalles demi-ouverts.

1. **Plages de base** `B` : les plages du jour de la semaine, limitées aux demi-journées de travail par `DayHours.limited(morning, afternoon).ranges()` (le matin pour la plage du matin, l'après-midi pour celle de l'après-midi). C'est la méthode que lit aussi le planning du jour (R6 ; revue technique, R3).
   - `B` est vide dans ces cas : avant l'entrée, jour férié observé (canton choisi), fermeture, jour fermé selon les horaires, aucune demi-journée travaillée, absence d'une journée.
   - `B` est vide aussi pour une personne désactivée ou qui n'intervient plus, sur un jour non validé.
   - Une absence du matin ou de l'après-midi retire sa plage.
   - Horaires non saisis : `B` vide, avec l'avis.
   - Sans date d'entrée : `B` vide avant la création du compte. Un jour à venir ne compte rien.
2. **Pause** `G` : l'intervalle entre la fin du matin et le début de l'après-midi, seulement si les deux plages sont dans `B`.
3. **Heures saisies avec leurs heures** : l'union `U` des intervalles du jour.
   - « Hors des heures » : |U \ (B ∪ G)|.
   - « Pendant les plages » : |U ∩ B|.
4. **Durées sans heures** : entières dans « hors des heures » si `B` est vide ou si elles portent la marque. Sinon dans « pendant les plages ».
5. **Total** :
   - `brut` = base + hors des heures + heures supplémentaires notées ;
   - `compté` = min(brut, 960), avec `surplus` = brut − compté ;
   - `en plus` = compté − base.
6. **Aujourd'hui** : `B` s'arrête à l'instant. Les heures saisies et notées comptent entières, puisqu'elles sont enregistrées après coup. Le chronomètre qui tourne ne compte pas.
7. **Type du jour**, dans cet ordre :
   - Avant l'entrée ;
   - Férié · nom ;
   - Fermé · nom (fermeture) ;
   - Non travaillé (jour fermé selon les horaires, ou aucune demi-journée travaillée) ;
   - Absence d'une journée, avec son motif (« Congé », « Formation », « Absence ») ;
   - Travail, avec la mention d'une demi-journée d'absence le cas échéant.
8. **Changement d'heure** : les plages suivent l'heure affichée ; la durée d'un chronomètre est le temps réellement écoulé (23 h ou 25 h ce jour-là).

Semaine fictive du critère SC-001 : horaires 07:30–12:00 et 13:00–16:30, étape du lundi au mercredi.

| Jour | Base | Pendant | Hors | Total | Part du chantier |
|---|---|---|---|---|---|
| Lundi | 480 | 0 | 0 | 480 | 480 |
| Mardi (urgence 10:00–11:30) | 480 | 90 | 0 | 480 | 390 |
| Mercredi (urgence 20:00–23:00) | 480 | 0 | 180 | 660 | 480 |
| Jeudi (congé) | 0 | 0 | 0 | 0 | — |
| Vendredi (férié) | 0 | 0 | 0 | 0 | — |

Total 1620 min (27 h), dont 180 en plus (3 h) ; 1350 min (22 h 30) au chantier.

Une saisie de 11:30 à 13:30 donne 30 + 30 min pendant les plages et rien hors des heures, puisque la pause ne compte pas.

**Raison** : des règles pures se testent jour par jour, sans base, avec les cas de la spécification. L'union des intervalles garantit qu'aucune minute ne compte deux fois, même si deux saisies se chevauchaient ; le terrain et le bureau refusent déjà le chevauchement à la saisie.

**Options écartées** :

- Compter les heures saisies seulement : contraire à « les heures se comptent seules » ([F66], [F72]).
- Base plus toutes les heures saisies : double compte ([F74]).
- Pause non comptée même quand une seule plage est travaillée : une personne absente le matin qui intervient à 12:30 perdrait des minutes réelles.

## R3. Verrou et relevé des semaines validées (D-261, D-266)

**Décision**.

**Relevé.** `WeekValidation(worker, monday, validated_by, validated_at, snapshot, reopened_at, reopened_by)`.

- `snapshot` est un JSON de version 1 : sept jours et les totaux de la semaine. Chaque jour a son type, son libellé, sa base, ses minutes pendant les plages et hors des heures, ses heures supplémentaires, son total, son surplus et ses interventions ; le schéma est dans `data-model.md`.
- Une seule validation active par personne et par semaine (index unique partiel sur `reopened_at IS NULL`).
- La réouverture remplit `reopened_at` et `reopened_by` ; la ligne reste. Une nouvelle validation crée une ligne.
- Le relevé ne garde que ce que la personne voit dans « Mes heures » ; d'une absence, seulement son type (« Congé », « Formation », « Absence »), jamais sa remarque.

**Garde.** `timesheets.guard.check_open(worker_ids, days)` :

1. verrouille d'un coup les lignes de tous les comptes concernés : `User.objects.select_for_update(of=("self",))`, filtrées et triées par clé croissante, sans `select_related` (les fiches se lisent ensuite). C'est le verrou que `fieldwork._locked_workers` et `corrections._locked_worker` prennent déjà ;
2. lit les validations actives des lundis concernés ;
3. refuse (`ValidationError`) avec « La semaine du 14 au 20.12.2026 de <nom> est validée : rien n'est enregistré. La Direction doit d'abord la rouvrir. » Pour soi, le message dit « Demandez une correction depuis « Mes heures ». »

Elle est inscrite dans `interventions.timekeeping` et appelée, dans leur transaction, par chaque écriture d'heures :

- `fieldwork.record_hours`, pour chaque personne cochée et le jour : refus entier si l'une est verrouillée ;
- `fieldwork.remove_time_entry` ;
- `corrections.add_hours` et `remove_hours` ;
- `corrections.correct_hours`, pour l'ancien et le nouveau jour ;
- les heures supplémentaires notées et retirées.

Absences, congés, jours fériés, fermetures, horaires et jours de travail ne l'appellent pas (FR-016).

**Validation et réouverture** prennent les mêmes verrous de comptes avant de lire et d'écrire. Pour une personne comme pour tous, elles verrouillent d'abord tous les comptes concernés d'un coup, par clé croissante, comme la saisie d'une équipe (`fieldwork._locked_workers`) : verrouiller personne par personne, dans l'ordre des noms, pourrait se bloquer contre une saisie à deux, et PostgreSQL arrêterait l'une des deux (revue technique, constat 1.3). Une saisie et une validation simultanées passent donc l'une après l'autre : ou la saisie est dans le relevé, ou elle est refusée. Deux validations simultanées : la seconde voit la validation active et s'arrête sans erreur. La réouverture est refusée pour un compte désactivé ou hors du terrain, puisque la semaine ne pourrait plus être validée : la Direction réactive d'abord le compte. Un membre de la Direction qui intervient valide aussi sa propre semaine : la Direction peut n'avoir qu'un compte. L'index unique sert de dernier filet : aucune `IntegrityError` n'est attrapée. Le verrou des comptes la rend inatteignable, et sous `ATOMIC_REQUESTS` une erreur attrapée sans point de sauvegarde casserait la transaction de la requête.

**Chronomètre de la semaine.** La validation d'une personne est refusée tant qu'un démarrage daté (heure de Zurich) d'un jour de la semaine tourne sur une intervention dont elle est intervenante affectée active : « Un chronomètre démarré le … tourne encore sur l'intervention n° … : terminez-le ou arrêtez-le d'abord. », avec le lien vers la fiche du bureau où l'arrêter (FR-024). `fieldwork.running_starts(worker_ids, start, end)` les lit en une requête pour toutes les personnes ; un démarrage d'avant le lot compte aussi. « Pour tous » saute la personne avec cette raison. Sans ce refus, « Terminer » proposerait ensuite le jour du démarrage, que la garde refuse (revue technique, R1).

**Écart.** La fiche des heures et la semaine de tous calculent aussi le jour du moment, pour une semaine validée. Une différence de type ou de minutes marque l'écart : « Écart avec le calcul du moment : mardi, jeudi ». Le relevé reste ce qui est affiché à la personne et exporté.

**Historique.** La fiche des heures liste les validations gardées de la semaine affichée : « Validée le … par … », « Rouverte le … par … ». L'application n'a pas de page de journal général ; le journal (`timesheet.validate`, `timesheet.reopen`) garde la même trace.

**Raison** : le verrou des comptes existe déjà sur ces chemins (contrôle du chevauchement). Le réutiliser ne demande aucun mécanisme nouveau, et il couvre aussi les heures supplémentaires, qui n'ont pas d'intervention. Le relevé est lu et écrit entier (affichage, export, écart) : un JSON lui convient.

**Options écartées** :

- Verrou consultatif PostgreSQL par personne et par semaine : second mécanisme pour les mêmes chemins.
- Déclencheur SQL : refusé par le contrôle des migrations (`RunSQL`), et la règle serait cachée hors du code.
- Drapeau « verrouillée » sur chaque ligne d'heures : migration de la plus grande table, et les heures supplémentaires et les jours sans saisie restent ouverts.
- Correction directe d'une semaine validée par la Direction : le journal ne dirait plus quand la semaine a changé.

## R4. Chronomètre commun (D-263, D-267)

**Décision** : sans migration.

1. **Un seul chronomètre par intervention.** Au plus un `Assignment.started_at` par intervention.
   - `fieldwork.start` garde son verrou de l'intervention (`_prepare`). Si une affectation de l'intervention a déjà un démarrage, il ne note rien et rend « L'intervention a déjà été démarrée par X à HH:MM ». La vue l'affiche comme une information, pas comme une erreur.
   - Le premier démarrage met toujours l'intervention « En cours ».
2. **Fiche du terrain** (`views_field.detail`) : le chronomètre de l'intervention (qui, depuis quand) remplace « mon démarrage ».
   - S'il tourne : « Démarrée à HH:MM » pour qui l'a démarré, « Démarrée par X à HH:MM » pour les autres, et « Terminer » pour chacun.
   - Sinon : « Démarrer l'intervention ».
3. **« Terminer »** (`views_field.hours?terminer=1`) :
   - le démarrage qui tourne est celui de la personne si elle en a un (chronomètre d'avant le lot), sinon le plus ancien de l'intervention ;
   - les personnes proposées sont tous les intervenants affectés actifs, cochés (D-036) ;
   - démarré aujourd'hui : jour, début et fin, comme avant ;
   - démarré un jour précédent : le jour du démarrage, la durée écoulée arrondie à la minute (24 h au plus ; au-delà, aucune heure n'est proposée : la saisie à la main, une fois enregistrée, arrête le chronomètre) et la marque ;
   - champ caché `timer` = clé de l'affectation et heure du démarrage.
4. **Enregistrement** : `record_hours(…, from_timer=True, timer=…)`.
   - Sous le verrou de l'intervention, il vérifie que ce démarrage tourne encore. Sinon : « Le chronomètre a déjà été arrêté : les heures de l'équipe sont enregistrées. Ajoutez les vôtres avec « Saisir des heures » si elles manquent. »
   - Il remet ce démarrage à zéro.
5. **Retrait ou désactivation.**
   - Retrait de l'intervenant qui a démarré : son affectation disparaît avec le démarrage, rien n'est enregistré, un autre peut démarrer.
   - Désactivation : un autre termine le chronomètre, et la personne désactivée n'est pas proposée.
6. **Fiche du bureau** (`fieldwork_summary`) : « Chronomètre démarré par X à HH:MM » (avec la date s'il date d'un autre jour).
7. **Arrêter sans enregistrer** : sur la page « Terminer », chaque intervenant affecté peut arrêter le chronomètre sans heures (`field:stop`) ; le bureau le peut depuis sa fiche (`interventions:timer_stop`). La demande porte la référence du démarrage ; sous le verrou de l'intervention, un démarrage qui ne tourne plus donne une information et rien ne change. Journal `assignment.stop` : qui l'avait démarré, et quand.
8. **Clôture.** « Fin de l'intervention » au terrain (`fieldwork._record_visit`) et « Terminée » ou « Annulée » au bureau (`billing`) effacent, comme avant le lot, tous les démarrages de l'intervention (`fieldwork._clear_starts`) : le chronomètre commun de toute l'équipe s'arrête sans heures, après l'avertissement (`end_warnings`). Un « Terminer » resté ouvert est ensuite refusé par l'étape 4, sans rien enregistrer (FR-023 ; revue technique, constat 1.5).

**Raison** : la clarification (D-263) veut un chronomètre commun sans réglage ni blocage. Le champ `started_at` existe déjà par affectation. N'en garder qu'un par intervention suffit, sans changer de table, et les démarrages d'avant le lot se terminent encore.

**Options écartées** :

- Responsable désigné par le bureau : un réglage de plus, et une équipe bloquée quand il manque.
- Colonne de chronomètre sur l'intervention : migration et double source pendant le déploiement (l'ancienne version écrit encore sur l'affectation).
- Un chronomètre par personne (statu quo) : doubles saisies, contraire à [F84] et [F88].
- Aucun arrêt sans heures : un chronomètre oublié ou démarré par erreur empêcherait toute l'équipe de démarrer.

## R5. Durée comptée, heures facturables, marque d'une durée (D-262, D-267)

**Décision** : migration `interventions/0010` (après `0009_kind_due_date` du lot F14).

- `Intervention.counted_minutes` : `PositiveIntegerField`, facultatif. Contrôle : vide, ou de 5 à 5995 par 5.
- `TimeEntry.outside_hours` : `BooleanField(default=False, db_default=False)`. Contrôle : faux, ou une durée sans heures.

**Service.** `corrections.set_counted(intervention, *, actor, version, minutes)` :

- Bureau ou Direction ;
- contrôle de version, comme les autres corrections ;
- refus si l'intervention est « Facturée » ;
- journal `intervention.counted`, avec l'ancienne et la nouvelle valeur. Une valeur vide efface.

La saisie se fait en deux cases, « h » et « min » (D-545, 22.12.2026) ; « 2.5 » et « 2 h 30 » restent acceptés dans la première. Hors des multiples de 5 min, elle est refusée.

**Calcul.** `apps/interventions/counted.py` : `billable(entries, counted) -> Billable(entered, counted, billable, overrun)`.

- Les heures facturables sont la durée comptée, sinon les heures saisies gardées.
- Le dépassement vaut saisies moins comptée, s'il est positif.

Il n'est appelé que par les vues du bureau : la fiche (`detail_page`), la page des heures et « À facturer ». Aucune notification.

**Marque.** Le formulaire du terrain et ceux du bureau (ajout, correction) proposent la case « En dehors des heures de travail », prise en compte seulement avec une durée sans heures. `correct_hours` compare aussi la marque pour savoir si rien ne change.

**Raison** : deux colonnes lues avec l'intervention et la ligne d'heures. `db_default` garde les saisies de la version précédente valides pendant le déploiement.

**Options écartées** :

- Table « durée comptée » à part : une jointure de plus à chaque calcul.
- Durée comptée par personne : le patron compte l'intervention entière, déplacement compris ([F76], [F78]).
- Notifier le dépassement : refusé par [F82].

## R6. Jours de travail (D-268)

**Décision** : `staff.WorkSchedule(employee, valid_from, monday_morning … sunday_afternoon, created_by, created_at)`.

- Quatorze booleans explicites ; une seule ligne par personne et par date (unique).
- Les jours de travail d'un jour sont ceux de la ligne la plus récente dont `valid_from` ≤ jour. Sans ligne : toutes les demi-journées.
- Changer le réglage d'une date existante met à jour la ligne (ancienne valeur au journal) ; une nouvelle date crée une ligne. L'historique reste.
- Une date passée change les semaines non validées seulement.

**Page.** `staff:schedule`, pour la Direction : « à partir du », sept jours et deux cases chacun, cochées comme le réglage en vigueur. Elle est liée depuis la fiche des heures et la fiche d'un employé ; journal `work_schedule.set`.

**Lecture.** `staff/schedules.py` :

- `half_days(worker_ids, start, end)` lit en une requête les lignes de ces personnes jusqu'à `end`, puis répond jour par jour ;
- elle est inscrite dans `interventions.schedules` et lue directement par `timesheets` et `staff/presence.py`.

**Planning du jour.**

- `agenda.day` lit les jours de travail du jour pour toutes les personnes (une requête). Il passe à `lines_for` la `DayHours` limitée par `DayHours.limited(morning, afternoon)`, la méthode que lisent aussi les heures (R2), et un drapeau « ne travaille pas ce jour ».
- `lines_for` : une ligne « Ne travaille pas », sauf si un jour férié, une fermeture, une absence, une intervention ou une étape s'affiche déjà. « Disponible » seulement dans les plages travaillées (`free_ranges` sur la `DayHours` limitée).

**État des employés.** `presence.py` ajoute « Ne travaille pas » (ton « off ») entre « Fermé » et « En poste ».

**Raison** : la donnée est celle d'un employé : la Direction la règle comme la fiche. `staff` est déjà la source des jours fériés et des fermetures pour le planning. Quatorze colonnes sont explicites, lisibles dans la base et dans le formulaire.

**Options écartées** :

- Masque de bits : illisible.
- JSON : sans contrôle de la base, alors qu'il s'agit de quatorze valeurs fixes.
- Taux d'activité : il ne dit pas quels jours.
- Jours de travail dans `timesheets` : `staff/presence.py` et le planning devraient passer par un registre de plus.

## R7. Heures d'un chantier (D-264)

**Décision** : `apps/timesheets/sites.py`, inscrit dans `worksites.hours`.

1. Étapes gardées du chantier, avec leurs équipes (une requête). Jours qu'elles occupent (D-271 : jours d'ouverture moins jours fermés), de leur début au plus petit de leur fin et d'aujourd'hui. Pour un chantier annulé, avant le jour de son annulation.
2. Pour chaque personne et chaque jour : le nombre de chantiers de ce jour. Ce sont les étapes gardées d'autres chantiers non annulés ce jour-là qui l'ont dans leur équipe (une requête sur la période).
3. Les journées comptées de ces personnes sur la période (`days.py`, lecture groupée). Un jour d'une semaine validée se lit dans son relevé. Part du jour = max(0, base écoulée − pendant les plages) ÷ nombre de chantiers.
4. Plus les heures supplémentaires gardées notées pour ce chantier. Le total n'est pas plafonné à 16 h par jour : il additionne des parts de journées et des heures notées.
5. Le résultat : `WorksiteHours(total, people=((nom, libellé), …))`, rendu dans le panneau du bureau (« Heures jusqu'à maintenant »). Le terrain ne le reçoit jamais : le panneau n'existe que dans le contexte du bureau (D-221).

**Raison** : la règle de la clarification, calculée avec les mêmes journées que les feuilles d'heures. Elle reste stable pour les semaines validées.

**Options écartées** :

- Compter seulement les heures saisies : le chantier n'a pas de saisie ([F120]).
- Garder un total stocké : il faudrait le recalculer à chaque absence, saisie ou étape.

## R8. Heures supplémentaires, demandes de correction et notifications

**Décision**.

**Heures supplémentaires** (`apps/timesheets/overtime.py`).

- Noter :
  - personne suivie, jour (aujourd'hui ou passé, pas avant l'entrée), minutes de 5 à 720 par 5, chantier facultatif, remarque de 200 caractères au plus ;
  - chantier permis seulement si une étape gardée d'un chantier non annulé occupe ce jour et compte la personne dans son équipe. Le choix liste ses chantiers des 31 derniers jours ; la règle est revérifiée à l'envoi.
- Retirer : par l'auteur ou le bureau ; un technicien ne retire que ce qu'il a noté.
- Garde unique de R3 ; journal `overtime.add` et `overtime.remove`.

**Demandes** (`apps/timesheets/corrections.py`).

- Créer : jour ≤ aujourd'hui, message de 1 à 500 caractères ; une seule en attente par jour (index unique partiel, relu comme « déjà en attente ») ; au plus cinq demandes envoyées par personne et par jour, retirées comprises. Le formulaire rappelle de n'écrire aucune raison de santé (D-564).
- Retirer : par la personne, si elle est en attente.
- Répondre : par la Direction, 0 à 500 caractères, si elle est en attente → « Traitée ».
- Journal `hours_request.add`, `.withdraw`, `.answer` : le jour et l'état, jamais le message ni la réponse.

**Notifications.**

- `apps/timesheets/notify.py` : `register(listener)` et `notify_request(request, event, actor)`, avec les événements `request` et `answer`. Appelé après la validation de la transaction, comme `staff/notify.py`.
- `apps/notifications/hours.py` l'écoute :
  - `hours_request` vers chaque compte actif de la Direction, avec à la cloche « Demande de correction des heures · <nom>, <jour> » ;
  - `hours_answer` vers la personne, avec à la cloche « Réponse à votre demande de correction · <jour> » ;
  - vers l'appareil : seulement « Demande de correction des heures » ou « Réponse à votre demande de correction » ; jamais urgent.
- Cibles :
  - `TO_HOURS_REVIEW` → `timesheets:requests`, pour la Direction ;
  - `TO_MY_HOURS` → `timesheets:mine`, si la personne intervient encore.
- Migration `notifications/0005` : choix du type et contrainte refaite (motif de `0004`). Après `worksite_late`. La branche du lot F14 porte déjà `0005_maintenance.py` : si elle fusionne avant, la nôtre devient `0006`, régénérée par `makemigrations` sur le modèle fusionné, jamais renommée à la main (revue technique, constat 1.4).

**Raison** : le motif des congés (point d'appel, auditeur, porte) est déjà revu et en service. Le lecteur tolérant (D-270) rend un type nouveau sans risque au retour arrière.

**Options écartées** :

- Notifier au retrait d'une demande : la demande retirée se lit dans la liste ; une notification de plus serait du bruit.
- Mettre le message dans la notification : contraire à FR-029 vers l'appareil. La cloche n'en a pas besoin ; la page le montre.

## R9. Export mensuel (D-269)

**Décision**.

**Lignes** (`apps/timesheets/export.py`) : une par jour du mois, du 1er au dernier.

| Colonne | Contenu |
|---|---|
| Date | vraie date au format `DD.MM.YYYY` |
| Jour | lundi, mardi… |
| Type | libellé du type du jour |
| Journée de base, Hors des heures, Heures supplémentaires notées, Total, En plus, Au-delà de 16 h | heures décimales : valeurs exactes (minutes ÷ 60) au format `0.00` ; « En plus » = total − journée de base (FR-006) |
| Semaine validée | « Validée le JJ.MM.AAAA par … », ou vide |
| Personne | nom affiché |

Dernière ligne : « Total du mois », calculé sur les minutes, puis converti. Les jours d'une semaine validée viennent de son relevé. Un mois futur ou d'avant l'entrée est permis, avec des zéros ; le mois en cours compte jusqu'à aujourd'hui.

**Tableur.** `apps/exports/spreadsheet.py` est généralisé ; `timesheets` le lit par sa seule porte (R1) :

- `xlsx_bytes(columns, rows, *, sheet_title, title, widths)` ;
- les cellules acceptent `Decimal` (format `0.00`) en plus de `str` et `date` ;
- les valeurs par défaut gardent les exports existants à l'identique.

Feuille « Heures AAAA-MM », en-têtes figés, filtre.

**CSV.** Même colonnes et mêmes lignes : point-virgule, BOM, CRLF, valeurs neutralisées. Nombres à deux décimales avec un point décimal (« 8.50 », réglage suisse) ; le total du mois, calculé sur les minutes, peut différer d'un centième de la somme des lignes arrondies.

**Fichiers.** `heures-AAAA-MM.xlsx` et `heures-AAAA-MM.csv`, sans nom de personne, jamais en cache (`download`). Journal `export.hours`, avec la personne et le mois.

**Raison** : la paie multiplie des heures décimales ; des nombres s'additionnent. Les dates sont de vraies dates pour Excel. La personne figure dans le fichier, pas dans son nom.

**Options écartées** :

- Durées Excel `[h]:mm` : lisibles, mais à multiplier par 24, et leur affichage piège au-delà de 24 h.
- Un fichier pour toute l'équipe : pas demandé, possible plus tard.
- Export dans `exports` : voir R1.

## R10. Écrans (look)

**Décision**.

**Maquettes qui montrent des heures** (relues le 19.12.2026) :

- s1-16 : tuile « Heures » de « Employés ».
- s1-14 : onglet « Heures » et carte « Heures – Novembre 2026 ». La carte affiche « Heures effectuées 96 h » et « Heures supplémentaires + 6 h » en vert.
- s1-07 : mini-tuile « Heures du jour ».
- s1-09 : cartes « Durée 1 h 25 » et « Heures » du « Rapport d'intervention » (lot F1), qui restent les heures saisies, sans changement.

Aucune maquette pour la semaine de tous, la fiche des heures ni « Mes heures » : style s1-16 (lignes à avatar, pastilles d'état) et C2 (cartes à titre et icône).

**Composants** préfixés `ts-` : barre de semaine (‹ Semaine du … au … ›), grille des sept jours, ligne d'une personne, carte du mois, pastilles d'état.

- « À valider » : ton « warn ».
- « Validée » : ton « ok ».
- « En cours » : ton « live ».
- « Écart » : ton « warn ».

**Téléphone.** La grille des jours passe sous le nom, sept cases de 2,6 rem au plus, avec les libellés courts : « Lu 8 h », « Férié », « Congé », « Abs. », « — ». Dans chaque enfant de flex ou de grille : `min-width: 0`, et `overflow-wrap: anywhere` sur les noms, les remarques et les messages.

**Accessibilité.** Le tableau de la semaine a de vrais en-têtes de ligne et de colonne au bureau. Au téléphone, une liste de jours avec leur nom complet en texte caché.

**Raison** : consigne du programme : maquettes partagées d'abord, sinon s1-16 et C2. Le pire cas fixe de 320 px est une leçon du lot F5.

**Options écartées** :

- Un tableau de sept colonnes au téléphone : défilement horizontal.
- Un calendrier mensuel des heures : pas demandé, et plus lourd à lire que la semaine.

## R11. Données de démonstration et kit de recette

**Décision** : commande `seed_demo_hours`, fictive. Elle refuse sur une base protégée, comme les autres `seed_demo_*`.

- Horaires 07:30–12:00 et 13:00–16:30, du lundi au vendredi, canton choisi.
- La semaine fictive de SC-001 pour un technicien.
- Un temps partiel du lundi au jeudi.
- Une semaine passée validée, une demande en attente, une durée comptée avec dépassement.

Relancée, elle ne duplique rien.

Kit local `outils-f6`, port 8800 : `look_seed.py` et `capture.py` repris pour les écrans des heures, et planches côte à côte s1-16, s1-14 et s1-07.

**Raison** : le critère du lot se voit au navigateur avec les mêmes données que le test ; aucune donnée réelle.

## R12. Performance

**Décision** : `days.py` lit, pour un ensemble de personnes et une période, en un nombre fixe de requêtes :

- horaires de l'entreprise ;
- réglage des jours fériés ;
- fermetures ;
- absences ;
- jours de travail ;
- heures saisies gardées ;
- heures supplémentaires gardées ;
- relevés actifs ;
- comptes et fiches (date d'entrée) ;
- pour la semaine de tous, les demandes en attente.

Les tests comptent les requêtes, pour 2 et pour 8 personnes : même nombre. Le compteur de l'accueil lit seulement la personne et aujourd'hui, sans relevé (une semaine en cours n'est jamais validée) : environ sept requêtes de plus que l'accueil d'avant le lot [estimated] (horaires, jours fériés et fermetures, absences, jours de travail, fiche, heures notées ; les heures saisies remplacent la lecture d'avant). Le nombre est épinglé par un test, sans étape à venir et avec une étape à venir (revue technique, constat 4.1).

**Raison** : SC-008 (vingt personnes en moins de 2 s) ; le motif « nombre fixe de requêtes » des lots précédents.
