# Research: Intervention en une fois

Recherche faite dans le code de la branche `l4a-interventions` le 22.12.2026 (aucune source extérieure).

## R1. Planifier à la création : le cœur de « Planifier »

- **Decision**: la création appelle `services.plan_intervention` (verrou, `appointment.validate()`, `_plan_locked`) sur l'intervention qu'elle vient de créer, dans la même transaction.
- **Rationale**: mêmes règles de statut (« Planifiée » avec un jour et un intervenant, sinon « À planifier »), même contrôle des comptes du terrain, même journal (« intervention.appointment », « assignment.add », « intervention.status »), mêmes alertes de chevauchement et d'absence, mêmes notifications. FR-005 à FR-008 tiennent sans code nouveau.
- **Alternatives considered**: écrire le rendez-vous et les affectations à la création (chemin parallèle, règles à tenir en double) ; enchaîner deux requêtes depuis le navigateur (pas de « tout ou rien »).

## R2. Un seul enregistrement par formulaire : le jeton d'envoi existant

- **Decision**: un jeton UUID neuf à chaque affichage ; il est écrit dans `FieldSubmission` (D-040, clé primaire) à la fin de la création. Un jeton déjà vu rend l'intervention qu'il a créée (même auteur) ou refuse (autre auteur). Deux envois simultanés : le second bute sur la clé, son point de sauvegarde annule tout ce qu'il a fait, puis il rend l'intervention du premier (comme `stock.services`, revue GStack du 19.12.2026).
- **Rationale**: aucune migration, mécanisme déjà éprouvé par les essais de concurrence du terrain et du stock ; la table ne garde que le jeton, l'intervention, l'auteur et l'heure.
- **Alternatives considered**: une colonne unique facultative sur `Intervention` (migration, et un champ de plus sur un modèle central) ; un jeton en session (course entre deux requêtes, perdu à la déconnexion) ; désactiver le bouton en JavaScript seulement (pas de garantie au serveur).

## R3. « Travail déjà fait » sans notification : une cause

- **Decision**: `extensions.ALREADY_DONE` passée par la création au cœur de la planification ; `notifications.planning.changes()` ne rend rien pour elle, comme pour une urgence. Le passage à « Terminée » (`billing.apply`) ne notifie déjà personne.
- **Rationale**: la cause est le moyen prévu pour dire aux écouteurs d'où vient un changement (revue technique R6 de la spéc. 004) ; aucune notification n'est créée puis effacée.
- **Alternatives considered**: ne pas appeler les écouteurs (contourne le registre) ; effacer les notifications après coup (fenêtre où elles existent, essais fragiles).

## R4. La journée de chacun : la vue du jour, sans motif

- **Decision**: `agenda.worker_lines(day, reasons=False)`, extraite de `agenda.day()` qui l'appelle avec les motifs. Les lignes viennent de `availability.lines_for` : absences avec leur moment, rendez-vous, étapes de chantier, « Disponible » avec ses plages aux seules conditions de la spéc. 002 (horaires saisis, absences suivies, jours fériés connus, heures précises).
- **Rationale**: une seule règle pour la vue du jour et la liste (D-077 : jamais deviner) ; une lecture par source quel que soit le nombre d'intervenants (SC-005).
- **Alternatives considered**: une requête propre à la liste (deux règles qui divergent) ; montrer le motif (la semaine et le tableau de bord le taisent, D-053).

## R5. Mise à jour quand le jour change : un fragment HTMX

- **Decision**: `GET /interventions/intervenants-du-jour/?start_date=…&workers=…` rend la liste ; le champ du premier jour la recharge (`hx-get`, `hx-trigger="change"`, `hx-include` des cases cochées, `hx-target` la liste).
- **Rationale**: HTMX est déjà chargé par chaque page, sous la CSP actuelle et sa configuration stricte ; aucun script nouveau ; sans script, la page reste utilisable (la journée est celle du jour affiché à l'ouverture).
- **Alternatives considered**: JSON et script propre (script nouveau à maintenir) ; recharger toute la page (perd les fichiers choisis).

## R6. Paramètres d'adresse : lus strictement, ignorés sans bruit

- **Decision**: `jour` par la lecture de `agenda.day_from` sans repli (années du planning), `personne` contre les comptes actifs du terrain, `moment` contre `AppointmentSlot`, `debut` et `fin` en HH:MM avec `heure` seulement ; première valeur valide d'un paramètre répété ; la partie s'ouvre s'il reste au moins une valeur valide.
- **Rationale**: le planning (lot L4b) ne produit que des valeurs valides ; une adresse retouchée ou ancienne ne doit ni gêner ni rien enregistrer. Les valeurs ne servent que de valeurs initiales du formulaire, contrôlées de nouveau à l'envoi.
- **Alternatives considered**: refuser la page (bruit pour une adresse ancienne) ; recopier les valeurs telles quelles (injection dans la page).

## R7. Mise en page

- **Decision**: la partie « Rendez-vous » est un `details` (« Rendez-vous », facultatif), fermé par défaut ; ses rangées passent à la ligne d'elles-mêmes ; la liste des intervenants est une colonne au téléphone et une grille qui se remplit au bureau ; cibles de 44 px au téléphone.
- **Rationale**: la page reste courte pour le cas courant (saisie sans rendez-vous) ; consigne du 22.12.2026 : corriger un débordement par la mise en page, jamais au pixel, la police de l'application devant changer.
- **Alternatives considered**: une seconde page ou un assistant en étapes (deux écrans, ce que la demande A10 veut éviter).
