# Adresses : rendez-vous simples (spécification 025)

Toutes sous `planning/rendez-vous/` (espace de noms `planning`). Le sous-traitant n'en a aucune dans
sa liste fermée : 403 par l'intergiciel, quelle que soit la méthode. Sans connexion : page de
connexion.

| Nom | Adresse | Méthodes | Qui | Réponses |
|---|---|---|---|---|
| `planning:meeting_new` | `planning/rendez-vous/nouveau/` | GET, POST | bureau, Direction | 200 ; POST valide : 302 vers la fiche, alertes de chevauchement en messages ; erreurs : 200 avec les messages à côté des champs. `?jour=AAAA-MM-JJ` remplit le jour, `?personne=<id>` coche la personne (valeur invalide ignorée), `?sorte=offre` choisit l'offre. Terrain : 403. |
| `planning:meeting` | `planning/rendez-vous/<id>/` | GET | bureau, Direction ; personne du rendez-vous | 200 ; retiré : 404 « n'existe plus » pour qui pouvait le voir ; terrain hors du rendez-vous, offre, numéro inconnu : 403. |
| `planning:meeting_edit` | `planning/rendez-vous/<id>/modifier/` | GET, POST | bureau, Direction | 200 ; POST valide : 302 vers la fiche ; version dépassée : 200 avec le message, rien d'écrit ; retiré ou inconnu : 404. Terrain : 403. |
| `planning:meeting_remove` | `planning/rendez-vous/<id>/retirer/` | GET, POST | bureau, Direction | GET : confirmation ; POST : 302 vers la semaine du rendez-vous ; déjà retiré ou inconnu : 404. Terrain : 403. |
| `planning:meeting_handed` | `planning/rendez-vous/<id>/rendue/` | POST | bureau, Direction | `rendue=1` ou `0` et `version` ; 302 vers la fiche ; pas une offre : 404. GET : 405. Terrain : 403. |

Champs du formulaire : `title`, `kind`, `start_date`, `end_date` (vide : le premier jour), `slot`,
`start_time`, `end_time`, `people` (identifiants), `place`, `note`, `version` (modification).
Une personne hors de la liste proposée (sous-traitant, compte désactivé, inconnu) est refusée par
le champ.

Boutons « Nouveau rendez-vous » : à droite de la date du planning (semaine, mois, jour ;
« Nouvelle intervention » reste dans la barre ; relecture de f4 n° 19), avec `?jour=` venu du jour
et `?personne=` venu du planning d'une personne ; case vide d'une ligne du bureau ou de la
Direction à la semaine, avec `?jour=`, `?personne=` et `?moment=matin` ou `apres_midi` (relecture
de f4 n° 12). Liens vers la fiche : barres de la semaine
et du tableau de bord, liste du jour, cartes du terrain, « Mes rendez-vous », « Échéances
chantiers », notifications (selon les droits du moment).
