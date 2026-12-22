# Quickstart: Intervention en une fois

Vérification à la main sur une instance locale avec des données fictives (`seed_demo`), jamais sur le dev partagé.

## Prérequis

- Une base PostgreSQL 18 jetable et l'image de développement du projet ; données fictives de `seed_demo` ; un compte Bureau et un compte technicien de démonstration.
- Horaires de l'entreprise saisis et absences suivies, pour voir « Disponible » (spéc. 002).

## Parcours à la main

1. **Saisir et planifier** : Bureau → « Nouvelle intervention », remplir la demande ; dans « Rendez-vous », toujours ouverte (D-467), choisir demain, « Matin », un intervenant ; « Enregistrer ». Attendu : la fiche s'ouvre, « enregistrée et planifiée : … » ; statut « Planifiée » ; l'intervenant a sa notification ; le journal montre la création puis le rendez-vous.
2. **Sans rendez-vous** : même saisie, la partie « Rendez-vous » laissée vide. Attendu : « enregistrée », statut « À planifier », comme avant.
3. **Journée de chacun** : dans la partie, choisir un jour où un intervenant est absent le matin et un autre a un rendez-vous. Attendu : « Absent le matin » (sans motif) et « En intervention 08:00 – 10:00 » à côté de leur nom ; changer de jour met à jour les lignes sans rien perdre de la saisie. Même liste sur « Planifier » d'une intervention.
4. **Travail déjà fait** : cocher la case, hier, un intervenant, « 2 h 30 ». Attendu : « enregistrée et terminée », l'intervention est dans « À facturer » avec 2 h 30 ; aucune notification. Avec un jour de demain ou sans intervenant : refus, rien n'est créé, message sous le champ.
5. **Adresse préremplie** : ouvrir `/interventions/nouvelle/?jour=<demain>&personne=<id>&moment=matin`. Attendu : jour, « Matin » et la personne cochée dans la partie « Rendez-vous » ; rien d'enregistré. Avec `jour=2026-02-30` : la valeur est ignorée, sans message.
6. **Double clic** : envoyer deux fois le même formulaire (bouton « Retour » puis renvoi). Attendu : une seule intervention ; le second envoi ouvre sa fiche.
7. **Droits** : connecté en technicien, ouvrir la page, l'adresse préremplie et `/interventions/intervenants-du-jour/?start_date=<demain>`. Attendu : 403 partout.
8. **Tailles** : à 390, 820, 1180, 1280 et 1440 px, aucune page ne défile de côté ; au téléphone, chaque cible fait au moins 44 px.

## Essais automatiques

- Unitaires et intégration : `pytest tests/interventions/test_create_once.py tests/interventions/test_workers_day.py` et les essais existants de la planification, des notifications et de la facturation.
- E2E : `pytest tests/e2e/test_create_once.py` dans l'image aux polices de la CI (WebKit 390 px, Chromium 1280 px).
- La suite complète et tous les E2E passent par la CI de la PR.
