# Contrat des adresses : Heures

Application `timesheets` (`app_name = "timesheets"`), incluse dans `config/urls.py` avant les pages « Bientôt ». Chaque vue déclare sa politique (`apps.core.policies`, inventaire `tests/test_access_inventory.py`). `<id>` est la clé du compte de la personne.

**Paramètres communs**

- `?semaine=AAAA-MM-JJ` : un jour de la semaine voulue, ramené à son lundi, par `planning.week_from` (avec `today=` pour la semaine passée par défaut) et `planning.monday_of`, bornés par `planning.YEARS`. Valeur invalide ou hors bornes : semaine par défaut, sans erreur.
- `?mois=AAAA-MM` : le mois voulu, par `agenda.month_from`, borné de même. Valeur invalide ou hors bornes : mois en cours.

**Formulaires**

- Chaque POST porte le jeton CSRF. Les deux formulaires des heures supplémentaires portent aussi un jeton d'envoi caché (`token`) : renvoyé, le même formulaire ne compte qu'une fois (« Déjà enregistré », D-562).
- Un envoi refusé par une règle rend la page avec le message (200), sans rien changer.
- Un geste interdit au rôle rend 403. Un objet d'une autre personne pour un technicien rend 404.

## Adresses nouvelles

| Méthode | Adresse | Nom | Politique | Rôle |
|---|---|---|---|---|
| GET | `/heures/` | `timesheets:week` | office | semaine de tous ; semaine passée par défaut ; pour la Direction, boutons « Valider » et « Valider la semaine pour tous (n) » |
| POST | `/heures/valider/` | `timesheets:validate_all` | direction | champ `semaine` ; valide chaque personne de la semaine pas encore validée, sauf avant son entrée ou après son départ (D-611) ; message récapitulatif (validées, refusées avec leur raison) |
| GET | `/heures/<id>/` | `timesheets:person` | office + objet | fiche des heures d'une personne suivie ou qui l'a été (sinon 404) ; `?semaine=` (passée par défaut), `?mois=` (carte et export) ; historique de la semaine (validations et réouvertures) |
| POST | `/heures/<id>/valider/` | `timesheets:validate` | direction + objet | champ `semaine` ; refus avec la raison (pas terminée, horaires, canton, compte désactivé ou hors du terrain) ; déjà validée, avant l'entrée ou après le départ (D-611) : information |
| POST | `/heures/<id>/rouvrir/` | `timesheets:reopen` | direction + objet | champ `semaine` ; seulement une semaine validée ; refus pour un compte désactivé ou hors du terrain |
| GET, POST | `/heures/<id>/supplementaires/` | `timesheets:overtime_add` | office + objet | jour, durée, chantier facultatif, remarque |
| POST | `/heures/supplementaires/<pk>/retirer/` | `timesheets:overtime_remove` | office | heure supplémentaire gardée ; refus si sa semaine est validée |
| GET | `/heures/<id>/mois.xlsx` | `timesheets:month_xlsx` | office + objet | `?mois=` ; fichier `heures-AAAA-MM.xlsx` ; journal `export.hours` |
| GET | `/heures/<id>/mois.csv` | `timesheets:month_csv` | office + objet | `?mois=` ; fichier `heures-AAAA-MM.csv` ; journal `export.hours` |
| GET | `/heures/demandes/` | `timesheets:requests` | office | en attente d'abord, puis traitées et retirées (50 par page) |
| GET, POST | `/heures/demandes/<pk>/repondre/` | `timesheets:request_answer` | direction | GET : 403 pour le Bureau ; demande en attente seulement (sinon message et retour à la liste) |
| GET | `/profil/heures/` | `timesheets:mine` | field | « Mes heures » : semaine (en cours par défaut), `?mois=` (mois en cours par défaut), jours de travail, ses demandes |
| GET, POST | `/profil/heures/supplementaires/` | `timesheets:my_overtime_add` | field | pour soi seulement ; chantier parmi les siens |
| POST | `/profil/heures/supplementaires/<pk>/retirer/` | `timesheets:my_overtime_remove` | field + objet | ce qu'il a noté lui-même (sinon 404) |
| GET, POST | `/profil/heures/correction/` | `timesheets:my_request_new` | field | `?jour=` préremplit le jour ; message de 1 à 500 caractères ; au plus cinq demandes envoyées par jour |
| POST | `/profil/heures/correction/<pk>/retirer/` | `timesheets:my_request_withdraw` | field + objet | sa demande en attente (sinon 404 ou message) |

Dans `staff` :

| Méthode | Adresse | Nom | Politique | Rôle |
|---|---|---|---|---|
| GET, POST | `/employes/<id>/jours-de-travail/` | `staff:schedule` | direction | « à partir du » et quatorze cases ; le Bureau les lit sur la fiche des heures |

Dans `interventions` :

| Méthode | Adresse | Nom | Politique | Rôle |
|---|---|---|---|---|
| POST | `/interventions/<number>/heures/duree-comptee/` | `interventions:counted` | office + objet | durée (« 2 h 30 », vide pour effacer) et version ; refus si « Facturée » ; journal `intervention.counted` |
| POST | `/interventions/<number>/chronometre/arreter/` | `interventions:timer_stop` | office + objet | champ `timer` ; arrête le chronomètre sans heures ; démarrage qui ne tourne plus : information ; journal `assignment.stop` |
| POST | `/mes-interventions/<number>/arreter/` | `field:stop` | field + affecté | champ `timer` ; « Arrêter sans enregistrer », depuis la page « Terminer » ; mêmes règles |

## Adresses existantes touchées

| Adresse | Nom | Changement |
|---|---|---|
| `/` (accueil du téléphone) | `home` | « Heures du jour » : heures comptées jusqu'à l'instant, lien vers « Mes heures » (adresse donnée par le fournisseur) |
| `/mes-interventions/<number>/` | `field:detail` | chronomètre commun : « Démarrée par … à … », « Démarrer » caché s'il tourne, « Terminer » pour chaque intervenant affecté |
| `/mes-interventions/<number>/demarrer/` | `field:start` | un seul démarrage par intervention ; un second : information, rien n'est noté |
| `/mes-interventions/<number>/heures/` | `field:hours` | `?terminer=1` : toute l'équipe cochée, passé minuit (jour du démarrage, durée, marque) ; case « En dehors des heures de travail » ; champ caché `timer` ; au-delà de 24 h, aucune heure proposée ; bouton « Arrêter sans enregistrer » ; refus dans une semaine validée |
| `/mes-interventions/<number>/heures/<id>/retirer/` | `field:hours_remove` | refus dans une semaine validée |
| `/interventions/<number>/` | `interventions:detail` | durée comptée, heures facturables, dépassement, chronomètre qui tourne et « Arrêter le chronomètre » (bureau) |
| `/interventions/<number>/heures/` (et correction, retrait) | `interventions:hours`, `hours_correct`, `hours_remove` | formulaire de la durée comptée ; case de la marque ; refus dans une semaine validée |
| `/a-facturer/` | `billing:to_invoice` | « Heures facturables » et « Dépassement » ; « — » pour les lignes de chantier |
| `/planning/jour/` | `planning:day` | « Disponible » seulement dans les demi-journées de travail ; « Ne travaille pas » |
| `/chantiers/<number>/` | `worksites:detail` | panneau du bureau : « Heures jusqu'à maintenant », total et part par personne |
| `/employes/` | `staff:list` | tuile « Heures » → `timesheets:week` ; état « Ne travaille pas » |
| `/employes/<id>/` | `staff:detail` | tuile « Heures » → `timesheets:person` ; carte « Heures – <mois> » ; lien « Jours de travail » (Direction) |
| `/profil/` | `accounts:profile` | « Mes heures » pour une personne suivie |
| `/notifications/` | `notifications:list` | types `hours_request` et `hours_answer`, et leurs liens ; depuis le lot L6, `hours_changed` ouvre « Mes heures » sur la semaine changée |
| `/heures/` | `soon:heures` | route « Bientôt » retirée, comme celle des chantiers au lot F5 : l'adresse sert désormais `timesheets:week` |

Les noms exacts des routes existantes sont relus dans `apps/*/urls*.py` à l'implémentation ; ce tableau dit seulement ce qui change.

## Tests négatifs exigés (par adresse nouvelle)

- **Anonyme** : 302 vers la connexion.
- **Technicien** :
  - 403 sur chaque adresse `office` ou `direction` ;
  - 404 sur l'heure supplémentaire ou la demande d'une autre personne ;
  - aucun champ ne lui permet de noter ni de demander pour une autre personne (le champ `worker` envoyé est ignoré).
- **Bureau** : 403 sur `validate_all`, `validate`, `reopen`, `request_answer` et `staff:schedule` (POST et GET) ; il voit tout le reste.
- **Chronomètre** : technicien, 403 sur `interventions:timer_stop` ; technicien non affecté, 404 sur `field:stop`.
- **Compte non suivi** (Bureau qui n'intervient pas) : 403 sur `timesheets:mine` et ses gestes.
- **Fuites** : chaque réponse servie au terrain est relue pour « Durée comptée », « facturable », « Dépassement », « À facturer » et « CHF ». Les heures saisies des collègues d'une intervention partagée restent visibles à son équipe (FR-021) : ce n'est pas une fuite. Le texte est relu sans les champs cachés, pour ne pas lire le jeton CSRF. Cela couvre l'accueil, la fiche, les heures, « Mes heures », ses formulaires et la liste des notifications.
