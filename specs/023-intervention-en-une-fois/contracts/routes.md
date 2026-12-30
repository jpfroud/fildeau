# Contract: routes et paramètres d'adresse

Tous les points d'entrée sont réservés au Bureau et à la Direction (`access_policy("office")`) : visiteur non connecté → page de connexion ; technicien et sous-traitant → 403, rien n'est créé (FR-017).

## `GET /interventions/nouvelle/` (`interventions:create`)

Page « Nouvelle intervention ». Sans paramètre : comme avant, la partie « Rendez-vous » fermée. N'écrit jamais rien.

### Paramètres d'adresse (FR-013, contrat avec le lot L4b)

| Paramètre | Forme | Effet | Valeur fausse |
|---|---|---|---|
| `jour` | `AAAA-MM-JJ`, dans les années du planning | premier jour | ignorée |
| `personne` | identifiant d'un compte, répétable | intervenant coché (compte actif qui intervient sur le terrain) | ignorée, les autres restent |
| `moment` | `matin`, `apres_midi`, `journee`, `heure` | moment choisi | ignorée |
| `debut`, `fin` | `HH:MM` | heures de début et de fin, avec `moment=heure` seulement | ignorée |

Règles : la première valeur valide d'un paramètre répété compte (sauf `personne`, toutes comptent) ; les valeurs valides remplissent la partie « Rendez-vous », toujours ouverte (D-467) ; aucune erreur n'est montrée pour une valeur fausse. Exemple : `/interventions/nouvelle/?jour=2026-12-28&personne=12&moment=matin`.

## `POST /interventions/nouvelle/`

Champs de la demande et des pièces jointes (inchangés), plus, facultatifs :

| Champ | Forme | Remarque |
|---|---|---|
| `start_date`, `end_date` | `AAAA-MM-JJ` | dernier jour vide = premier jour |
| `slot` | `matin`, `apres_midi`, `journee`, `heure` | |
| `start_time`, `end_time` | `HH:MM` | avec `heure` |
| `workers` | identifiants, répétables | comptes actifs du terrain |
| `counted_h`, `counted_min` | « 2 » et « 30 », ou « 2,5 » dans les heures seules | durée comptée, déplacement compris (D-262), en deux cases (D-545) ; `counted` seul (page ouverte avant la mise en ligne) est encore lu |
| `already_done` | case | « Travail déjà fait » |
| `contact_is_requester` | case | « C'est le demandeur » (D-735) : le contact sur place est le demandeur, choisi ou écrit ; `contact_id`, `contact_name` et `contact_phone` ne comptent plus. Absente : le contact est celui de ces trois champs, comme avant. Même champ dans la modification et dans « Créer l'intervention » d'un bon |
| `contact2_id`, `contact2_name`, `contact2_phone`, `contact2_role`, `contact2_remove`, et ainsi de suite jusqu'à `contact5_…` | comme `contact_…` ; `_remove` : case | contacts sur place après le premier (FR-033, D-872) ; `_remove` coché : ce contact ne compte plus. Les fragments `/repertoire/…/personnes/` acceptent `prefixe=contact2` à `contact5` ; sans préfixe, le premier, comme avant |
| `token` | UUID | jeton d'envoi, mis par la page ; absent (page ouverte avant une mise en ligne) : un jeton neuf, sans protection du double envoi pour cet envoi (D-466) ; abîmé : refusé |

Réponses :

- succès → 302 vers la fiche, avec un message (tableau ci-dessous) puis une alerte par chevauchement et par absence ;
- erreur → 200, la page avec tout ce qui était saisi (sauf les fichiers, que la page demande de choisir à nouveau), chaque erreur sous son champ, une partie repliée rouverte si elle a une erreur ou une valeur (D-468) ; rien n'est créé ;
- même jeton une seconde fois, même simultanément (D-465) → 302 vers la fiche de l'intervention déjà créée, même message, rien de plus n'est créé ; jeton d'un autre compte → 200 avec « Ce formulaire a déjà servi : rechargez la page, puis recommencez. ».

| Issue | Message |
|---|---|
| Sans rendez-vous | « Intervention 2026-0145 enregistrée[, avec N pièces jointes]. » |
| Planifiée | « Intervention 2026-0145 enregistrée et planifiée : lundi 28.12.2026, le matin, avec … » |
| Jour sans intervenant, ou intervenant sans jour | « Intervention 2026-0145 enregistrée : elle reste à planifier, il manque … » |
| Travail déjà fait | « Intervention 2026-0145 enregistrée et terminée : elle est dans « À facturer ». » |

## `GET /interventions/intervenants-du-jour/` (`interventions:workers_day`, nouvelle)

Fragment HTML de la liste des intervenants avec la journée de chacun (FR-009 à FR-011), demandé par HTMX quand le premier jour change, sur « Nouvelle intervention » et sur « Planifier ».

| Paramètre | Forme | Effet |
|---|---|---|
| `start_date` | `AAAA-MM-JJ` | jour dont on montre la journée ; faux ou absent → noms seuls |
| `workers` | identifiants, répétables | cases cochées gardées |
| `intervention` | numéro, facultatif | « Planifier » : garde dans la liste les intervenants déjà affectés, même désactivés |

N'écrit jamais rien ; jamais de motif d'absence (D-462).
