# Research: Entretiens périodiques (spécification 014, lot F14)

Choix techniques du plan, avec leurs raisons et les solutions écartées. Les décisions métier sont D-250 à D-259 (`docs/project/decisions.md`).

## R1. Calcul des échéances sans glissement (D-250, FR-003)

- **Decision**: une fonction pure `due(rule, k)` donne l'échéance n° k (k = 0 pour la première) depuis la première échéance de la série (`first_due`) : jours et semaines par `timedelta(days=k × N)` ou `timedelta(weeks=k × N)` ; mois et années par `add_months(first_due, k × N)` (années : `12 × k × N` mois), qui garde le jour du mois ou prend le dernier jour du mois cible (`calendar.monthrange`). Jamais `due(k) = due(k − 1) + rythme`.
- **Rationale**: c'est la seule façon de garder « le 31 » (31.01 → 28.02 → 31.03, pas 28.03) et « le 29 février » (28.02 les années ordinaires, 29.02 les bissextiles). La fonction ne lit ni l'heure ni la base : elle se teste sur des centaines de cas, dont toutes les fins de mois de 2027 à 2032.
- **Alternatives considered**: `dateutil.relativedelta` (même résultat, mais une dépendance de plus pour 10 lignes) ; règles RRULE (iCalendar, `BYMONTHDAY=-1`…) : plus riches que le besoin, et le 29 février y est sauté les années ordinaires au lieu d'être ramené au 28.

## R2. Jour de création et rang de départ (D-251, D-252, FR-004, FR-005)

- **Decision**: `creation_day(k) = due(k) − délai` pour k = 0, et `max(due(k) − délai, due(k − 1))` ensuite. La tâche cherche le premier rang k₀ dont l'échéance est au moins `counts_from` (jour d'enregistrement, de reprise, ou de changement du rythme ou de la prochaine échéance), puis avance tant que `creation_day(k) ≤ aujourd'hui` et que l'échéance ne dépasse pas la fin ; elle crée chaque échéance qui n'a pas encore de demande. Le rang de départ se trouve en temps constant (division pour les jours et les semaines, estimation en mois puis ajustement d'un rang pour les mois et les années). Garde-fou : au plus 50 demandes par entretien et par passage (le reste au passage suivant, noté au journal du serveur).
- **Rationale**: `counts_from` porte à lui seul « pas de rattrapage » (D-252) ; la condition « pas avant l'échéance précédente » borne les demandes d'avance à une (D-251). Le garde-fou ne joue qu'après une longue panne avec un rythme de quelques jours.
- **Alternatives considered**: mémoriser la « prochaine échéance » dans la règle et l'avancer à chaque création : un état de plus à garder juste, qui glisse si on l'avance depuis une date raccourcie ; recalculer depuis la dernière demande créée : même risque, et faux après un changement de rythme.

## R3. Une seule demande par échéance, même en double passage (FR-005, SC-001)

- **Decision**: table `Occurrence` (échéance servie) avec une contrainte d'unicité `(rule, due_date)` en base. Pour chaque entretien, une transaction : verrou de la ligne de l'entretien (`select_for_update`), relecture de l'état, création de la demande par le service de la V1 puis de l'occurrence. Un second passage, ou un passage simultané, attend le verrou puis voit l'occurrence et ne crée rien ; la contrainte reste le dernier rempart (une violation annule la transaction de cet entretien, sans demande orpheline).
- **Rationale**: le verrou rend la tâche sûre même si le minuteur la lance pendant qu'un passage manuel tourne ; la transaction commune garantit qu'il n'existe jamais de demande sans occurrence ni l'inverse. Une modification, une suspension ou un arrêt depuis l'écran prennent le même verrou : l'un passe avant l'autre, jamais un mélange.
- **Alternatives considered**: verrou consultatif PostgreSQL pour toute la tâche (protège la tâche contre elle-même mais pas contre l'écran) ; fichier verrou sur le serveur (perdu au redémarrage du conteneur, inutile avec la contrainte en base).

## R4. Demande créée par le service de la V1 (FR-006, D-253)

- **Decision**: la tâche appelle `apps.interventions.services.create_intervention` (même numérotation, même journal), avec la nature « Entretien », l'échéance et l'auteur de l'entretien comme auteur. Le journal de la demande reçoit en plus l'entrée `intervention.maintenance` (« Créée par l'entretien périodique »), sans auteur (action du système, `apps/core/audit.py`).
- **Rationale**: la consigne du lot (« par le service de la V1 ») ; aucune deuxième façon de créer une demande.
- **Alternatives considered**: `Intervention.objects.create` dans l'app (contourne numérotation et journal) ; passer par le formulaire de la V1 (dépend de la requête HTTP et de l'utilisateur connecté).

## R5. Nature et échéance portées par la demande (FR-013, FR-012)

- **Decision**: deux colonnes nouvelles sur `Intervention` : `kind` (« depannage » ou « entretien », valeur par défaut « depannage » posée aussi dans la base) et `due_date` (date facultative). `kind_label` devient la propriété `get_kind_display()` ; chaque écran qui disait « Dépannage » en dur lit la nature de l'intervention. L'encadré « Entretien périodique » de la fiche du bureau (objet de l'entretien, échéance, lien) est inscrit par `maintenance` dans `extensions.register_detail_box`.
- **Rationale**: la pastille doit s'afficher sur des listes de dizaines de demandes sans lecture de plus ; une colonne filtrable servira aussi à F15 (« entretiens à venir »). Les colonnes ont une valeur par défaut dans la base : la version en service, qui ne les connaît pas, continue d'insérer des demandes (D-071).
- **Alternatives considered**: déduire la nature d'une occurrence liée (lecture ou jointure en plus sur chaque liste, et `interventions` devrait connaître une relation d'une app du dessus) ; registre comme les étapes de chantier de F5 (`sites.py`) : utile pour des objets qui ne sont pas des interventions, superflu ici puisque la demande d'entretien en est une.

## R6. Intervenants habituels proposés au planning (FR-016, D-258)

- **Decision**: nouveau point d'extension `extensions.register_suggested_workers(reader)` ; `PlanForm` coche, quand la demande n'a encore aucun intervenant, ceux que les lecteurs inscrits proposent (comptes actifs du terrain seulement). `maintenance` inscrit un lecteur qui renvoie les intervenants habituels de l'entretien de la demande.
- **Rationale**: affecter les intervenants dès la création préviendrait chaque technicien « Affectation n° … : date à fixer » trente jours d'avance (`apps/notifications/planning.py`, `changes`) et l'affectation sans date reste un choix du bureau ; la suggestion ne change rien tant que le bureau n'enregistre pas.
- **Alternatives considered**: affectation à la création (notifications prématurées) ; copier les noms dans la description (texte figé, pas de case cochée).

## R7. Tâche quotidienne (FR-005, FR-017)

- **Decision**: commande de gestion `python manage.py create_maintenance_requests`, lancée chaque jour à 05:30 (heure suisse) par un minuteur systemd du serveur, comme la relève de la boîte des bons de F3 (`Persistent=true` : un passage manqué, serveur éteint, est fait au démarrage). La commande prend `--date AAAA-MM-JJ` (essais) et `--dry-run` (rien n'est écrit, la liste est affichée sans données de clients : numéros d'entretien et dates). Résumé en une ligne, nombres seulement : `RESULT maintenance created=N deferred=N errors=N` (demandes créées, échéances reportées par le garde-fou, entretiens en erreur) ; code de sortie 1 si un entretien a échoué. Côté serveur, `fildeau maintenance-requests` suit le patron de `notifications-tick` (F2) : passage sauté pendant la page de maintenance (le lendemain le reprend), version en service sans la commande (retour arrière) : « absent », ligne `RESULT` seule lue, heure et nombre d'erreurs de la dernière passe notés dans `state/maintenance-requests` ; motif « entretiens » de `fildeau-watch` quand la dernière passe compte une erreur ou date de plus de 26 heures (rien tant qu'elle n'a jamais tourné), essai possible (`fildeau watch --essai entretiens`). Le jour suisse vient de `timezone.localdate()` (`TIME_ZONE = Europe/Zurich`) ; le serveur est réglé sur Europe/Zurich (`deploy/server/bootstrap.sh`), donc `OnCalendar=*-*-* 05:30:00` est l'heure suisse, loin des changements d'heure (02:00 et 03:00).
- **Rationale**: aucun service permanent de plus (pas de Celery ni de planificateur dans l'application) ; l'idempotence (R3) rend sans effet un passage en double, au changement d'heure ou au redémarrage.
- **Alternatives considered**: planificateur dans le processus web (lancé par chaque fil de gunicorn, doublons) ; cron dans le conteneur (image distroless, en lecture seule) ; création « à la volée » à l'ouverture de « À planifier » (rien n'arrive si personne n'ouvre la page, et pas de notification).

## R8. Notifications (FR-007, FR-018, D-254)

- **Decision**: deux types nouveaux après `worksite_late` (migration `notifications.0005`, renumérotée si un autre lot l'a prise) : `maintenance_due` (« Entretien à planifier ») et `maintenance_failed` (« Entretien non créé »). Point d'appel `apps/maintenance/notify.py` (`register` / `requests_created(interventions)` / `requests_failed(rules)`), appelé une fois en fin de passage pour chaque type (une notification par passage et par type ; un échec n'est signalé que la première fois pour une échéance, d'après le journal de l'entretien) ; `apps/notifications/maintenance.py` inscrit l'auditeur au démarrage et prévient chaque compte actif du bureau et de la Direction. Le texte vers l'appareil est le libellé du type seulement.
- **Rationale**: même patron que `intake/notify.py` (bon reçu, D-239) : une notification par passage, une erreur de notification n'empêche jamais la création de la demande (journal sans données). La lecture tolérante des types (`kind_info`, `UNKNOWN_KIND`) est déjà dans `main` : un retour arrière vers une version sans ces types affiche « Notification » sans lien au lieu d'une erreur.
- **Alternatives considered**: une notification par demande (cloche chargée) ; un seul type pour la création et l'échec (libellé faux vers l'appareil).

## R9. Compatibilité et retour arrière (D-071, SC-007)

- **Decision**: migrations additives seulement : `interventions.0009` (deux colonnes avec valeur par défaut en base ou vide permis), `maintenance.0001` (tables nouvelles), `notifications.0005` (choix de types élargis ; contrainte refaite comme `0004`). Retour arrière vers la version d'avant : les colonnes et tables restent, la version d'avant les ignore ; le minuteur échoue tant que la commande n'existe pas (code 1, signalé par la surveillance) : l'arrêter le temps du retour arrière (runbook). Les notifications des nouveaux types s'affichent « Notification » sans lien (lecture tolérante).
- **Rationale**: règle du programme (déploiement progressif, version précédente encore en service).
- **Alternatives considered**: aucune (une migration destructive demanderait deux temps et l'accord de JP).

## R10. Écrans et place dans le menu (FR-014, D-256)

- **Decision**: onglet « Entretiens » dans la rubrique « Demandes » (après « À planifier »), réservé au bureau ; fiche d'un entretien ; formulaire (création, modification) ; bloc « Entretiens » sur la fiche d'un lieu du répertoire, avec « Ajouter un entretien » (lieu déjà choisi). Aucune maquette ne montre les entretiens : rangées de la liste « Employés » (s1-16), formulaire et fiche au style des fiches du bureau, pastille « Entretien » de la famille « Dépannage » / « Chantier » (même forme, couleur propre).
- **Rationale**: un entretien produit des demandes ; il se range avec elles. Le bloc du lieu répond à « règles par lieu » sans nouvelle rubrique au menu final approuvé (s1-16).
- **Alternatives considered**: rubrique de premier niveau au menu (le menu final de la maquette n'en a pas) ; seulement dans la fiche du lieu (pas de vue d'ensemble des prochaines échéances).
