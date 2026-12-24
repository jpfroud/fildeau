# Routes: Planning par mois et par jour

Toutes exigent une session ; une personne non connectée est renvoyée vers `/connexion/?next=…` (GET et POST, `tests/test_access_inventory.py`). Un compte connecté sans le droit reçoit 403 (page « Accès refusé »). Les formulaires portent le jeton CSRF ; les envois réussis redirigent (POST → 302 → GET).

| Adresse | Nom | Méthodes | Politique | Rôle |
|---|---|---|---|---|
| `/planning/mois/?mois=AAAA-MM` | `planning:month` | GET | `office` | Vue du mois ; sans paramètre ou invalide : mois en cours |
| `/planning/jour/?jour=AAAA-MM-JJ` | `planning:day` | GET | `office` | Vue du jour ; sans paramètre ou invalide : aujourd'hui |
| `/planning/absences/?jour=AAAA-MM-JJ` | `planning:absences` | GET, POST | `office` | Liste et formulaire ; `jour` préremplit les dates ; `ajouter` ouvre la saisie (R-33, R-118) ; `intervenant=<id>` la préremplit pour cette personne et y revient (E-G7) ; POST ajoute |
| `/planning/absences/<id>/retirer/` | `planning:absence_remove` | POST | `office` | Retire une absence en vigueur ; 404 si elle n'existe pas |
| `/reglages/horaires/` | `working_hours` | GET, POST | `direction` | Horaires de l'entreprise et confirmation des absences |
| `/planning/?semaine=AAAA-MM-JJ` | `planning:week` | GET | `office` | Semaine, têtes de ligne avec repères ; `personne=<id>` : le planning d'une seule personne (rang 15, D-483), gardé par le mois et le jour ; une case vide ouvre « Nouvelle intervention » pour un intervenant, « Nouveau rendez-vous » pour le bureau et la Direction, rien pour un sous-traitant (spécification 025 ; relecture de f4 n° 12 et 19) |
| `/` | `home` | GET | `authenticated` | Inchangée ; la tuile « Aujourd'hui » du bureau mène à `planning:day` |
| `/interventions/<numéro>/planifier/` | `interventions:plan` | GET, POST | `office` | Inchangée ; alerte d'absence en plus après l'enregistrement |

## Paramètres

- `mois` : `AAAA-MM`, année de 2000 à 2100 ; sinon le mois en cours (Zurich).
- `jour` : `AAAA-MM-JJ`, année de 2000 à 2100 ; sinon aujourd'hui (Zurich).
- Les liens « précédent » et « suivant » restent dans ces bornes (aucun lien au-delà).

## Formulaire d'absence (POST `planning:absences`)

| Champ | Règle | Message en cas d'erreur |
|---|---|---|
| `worker` | identifiant d'un compte actif qui intervient sur le terrain | « Choisissez un intervenant. » |
| `start_date` | date, 2000 à 2100 | « Indiquez le premier jour. » |
| `end_date` | date ≥ `start_date`, 366 jours au plus après | « Le dernier jour ne peut pas précéder le premier. » / « Une absence couvre 366 jours au plus : saisissez la suite à part. » |
| `period` | `journee`, `matin`, `apres_midi` | « Choisissez le moment. » |
| `reason` | `conge`, `formation`, `autre` | « Choisissez un motif. » |

Réussite : message « Absence enregistrée. » et une alerte par intervention touchée ; chevauchement : formulaire rendu avec « Une absence de X couvre déjà ces jours : retirez-la d'abord. »

## Formulaire des horaires (POST `working_hours`)

- `days` : les jours ouverts cochés, de 0 (lundi) à 6 (dimanche) ; `morning_start`, `morning_end`, `afternoon_start`, `afternoon_end` : les horaires habituels de ces jours (heures `HH:MM`, facultatives) ; pour chaque jour `d` de 0 à 6, d'autres horaires facultatifs : `d-morning_start`, `d-morning_end`, `d-afternoon_start`, `d-afternoon_end` ; `absences_tracked` (case). Retour de JP du 14.12.2026 : saisir une fois, pas sept.
- Un jour coché prend ses propres horaires s'il en a, sinon les horaires habituels ; un jour non coché est fermé et ses horaires affichés sont ignorés. Toujours sept lignes `WorkingDay` à l'enregistrement, lues par le planning comme avant.
- La page affichée part des sept jours enregistrés : les horaires les plus fréquents des jours ouverts deviennent les horaires habituels (à égalité, ceux du premier jour), les autres jours ouverts gardent les leurs ; renvoyée telle quelle, elle ne change rien.
- Erreurs : une seule heure d'une plage ; fin ≤ début ; après-midi commençant avant la fin du matin ; aucun jour coché (« Cochez au moins un jour ouvert. ») ; un jour coché sans horaires propres alors que les horaires habituels sont vides (« Indiquez les horaires habituels : une plage le matin, l'après-midi, ou les deux. ») ; des horaires saisis pour un jour non coché (« Ce jour n'est pas coché : cochez-le dans « Jours ouverts », ou videz ses horaires. ») ; une journée de plus de 12 h, sans la pause (« 23 h le lundi, 12 h au plus : vérifiez les heures. », « … par jour » pour les horaires habituels, D-714). Rien n'est enregistré tant qu'une erreur reste. Une page ouverte avant la mise à jour (sept jours, sans `days`) est refusée sans rien enregistrer.
- La page dit le total des horaires enregistrés : la journée la plus fréquente et la semaine entière. Réussite : « Horaires enregistrés : 8 h par jour, 41 h par semaine. » ou « Aucune modification. »
