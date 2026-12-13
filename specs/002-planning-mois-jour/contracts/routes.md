# Routes: Planning par mois et par jour

Toutes exigent une session ; une personne non connectée est renvoyée vers `/connexion/?next=…` (GET et POST, `tests/test_access_inventory.py`). Un compte connecté sans le droit reçoit 403 (page « Accès refusé »). Les formulaires portent le jeton CSRF ; les envois réussis redirigent (POST → 302 → GET).

| Adresse | Nom | Méthodes | Politique | Rôle |
|---|---|---|---|---|
| `/planning/mois/?mois=AAAA-MM` | `planning:month` | GET | `office` | Vue du mois ; sans paramètre ou invalide : mois en cours |
| `/planning/jour/?jour=AAAA-MM-JJ` | `planning:day` | GET | `office` | Vue du jour ; sans paramètre ou invalide : aujourd'hui |
| `/planning/absences/?jour=AAAA-MM-JJ` | `planning:absences` | GET, POST | `office` | Liste et formulaire ; `jour` préremplit les dates ; POST ajoute |
| `/planning/absences/<id>/retirer/` | `planning:absence_remove` | POST | `office` | Retire une absence en vigueur ; 404 si elle n'existe pas |
| `/reglages/horaires/` | `working_hours` | GET, POST | `direction` | Horaires de l'entreprise et confirmation des absences |
| `/planning/` | `planning:week` | GET | `office` | Inchangée (semaine), têtes de ligne avec repères |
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

- Pour chaque jour `d` de 0 à 6 : `d-morning_start`, `d-morning_end`, `d-afternoon_start`, `d-afternoon_end` (heures `HH:MM`, facultatives) ; `absences_tracked` (case).
- Erreurs : une seule heure d'une plage ; fin ≤ début ; après-midi commençant avant la fin du matin ; aucune plage dans la semaine (« Indiquez les horaires d'au moins un jour. »). Rien n'est enregistré tant qu'un jour est faux.
- Réussite : « Horaires enregistrés. » ou « Aucune modification. »
