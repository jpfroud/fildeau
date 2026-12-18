# Routes : Bon de travail signé

Toutes les vues déclarent leur politique d'accès (`apps/core/policies.py`) ; l'inventaire des routes (`tests/test_access_inventory.py`) le vérifie. Aucune route publique ; aucune adresse ne sert l'image de la signature au terrain.

## Terrain (`field`, intervenant affecté seulement : sinon 404, comme en V1)

| Nom | Adresse | Méthodes | Politique | Réponses |
|---|---|---|---|---|
| `field:end` (modifiée) | `/mes-interventions/<numéro>/fin/` | GET, POST | field | 302 vers `field:visit`, sans rien enregistrer (une page de la V1 restée ouverte ne termine plus sans preuve, R11) |
| `field:visit` | `/mes-interventions/<numéro>/terminer/` | GET, POST | field | GET : 200 « Rapport d'intervention » (récapitulatif, empreinte, issue, preuve) ; intervention close : 302 vers la fiche avec le message de la V1. POST valable : passage enregistré, 302 vers `field:detail` avec « Rapport envoyé au bureau » ; jeton déjà reçu : 302 avec « déjà enregistré » ; erreurs (preuve incomplète, nom manquant, signature trop courte, motif manquant, traits refusés) : 200 avec les messages, les saisies et les traits ; récapitulatif changé : 200 avec le nouveau récapitulatif et la signature effacée ; close entre-temps : 302 avec le message de la V1 |
| `field:detail` (modifiée) | `/mes-interventions/<numéro>/` | GET | field | 200 ; objet en titre ; passages : issue et « Signé par <nom> le <date> » ou la mention, jamais l'image |
| `field:report` (modifiée) | `/mes-interventions/<numéro>/compte-rendu/` | GET, POST | field | POST `phrase=<id>` : la phrase active est ajoutée au texte envoyé (nouvelle ligne), enregistrement par la règle de D-039 ; phrase inconnue ou inactive : 200 avec un message, texte gardé ; trop long : 200 avec un message, texte inchangé |
| `field:photos` (modifiée) | `/mes-interventions/<numéro>/photos/` | GET, POST | field | POST : champ `label` facultatif (`avant`, `pendant`, `apres`) pour les photos de l'envoi |
| `field:photo_label` | `/mes-interventions/<numéro>/photos/<id>/etiquette/` | POST | field | intervention ouverte et photo visible par le terrain : 302 vers `field:photos` ; close : message de la V1 ; photo d'une autre intervention : 404 |
| `field:hours_remove`, `field:material_remove` (modifiées) | `/mes-interventions/<numéro>/heures/<id>/retirer/`, `/materiel/<id>/retirer/` | POST | field | ligne couverte par un passage : 302 avec « Ces heures font partie d'un passage signé : seul le bureau peut les corriger. » (matériel : « Ce matériel… »), rien retiré |

Champs de `field:visit` : `token` (D-040), `shown` (empreinte du récapitulatif montré), `outcome`, `continue_reason_kind`, `continue_reason`, `continue_access`, `continue_photo` (fichier facultatif, règles de T1), `proof`, `signer_name`, `remark`, `strokes` (JSON des traits, 100 000 caractères au plus).

## Bureau (`office`, sauf mention)

| Nom | Adresse | Méthodes | Politique | Réponses |
|---|---|---|---|---|
| `interventions:create`, `interventions:update` (modifiées) | `/interventions/nouvelle/`, `/interventions/<numéro>/modifier/` | GET, POST | office | champ `subject` (80 caractères au plus) |
| `interventions:detail` (modifiée) | `/interventions/<numéro>/` | GET | office | section « Passages et signatures » : ordre, issue, preuve, nom, remarque, motif, intervenant, date, image (par `interventions:visit_signature`), marque « corrigé après signature » (calculée, R13) ; lignes « ajouté après le dernier passage » (R14) ; nombre de requêtes fixe (R10) |
| `interventions:visit_signature` | `/interventions/<numéro>/passages/<id>/signature.png` | GET | office | 200 `image/png`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff` ; passage d'une autre intervention ou sans signature : 404 ; technicien : 403 |
| `interventions:hours_correct`, `hours_remove`, `material_correct`, `material_remove` (modifiées) | adresses de la V1 | POST | office | ligne couverte : l'ancienne est retirée, la nouvelle garde le passage ; la marque « corrigé par le bureau après la signature » se calcule (R13) ; aucune écriture sur le passage |
| `attachments:label` | `/pieces-jointes/<id>/etiquette/` | POST | office | photo : 302 vers la fiche ; autre pièce jointe : 404 ; à tout statut ; journal `attachment.label` |
| `exports:report_pdf` (modifiée) | `/interventions/<numéro>/rapport.pdf` | GET | office | section des passages (issue, preuve, nom, date, image, marque de correction ; ni remarque ni motif), lignes « ajouté après le dernier passage », étiquettes des photos, objet en titre |
| `exports:list_xlsx`, `exports:list_csv` (modifiées) | `/exports/liste.xlsx`, `/exports/liste.csv` | GET | office | colonne « Objet » (objet saisi seulement), neutralisée |

## Direction (`direction`)

| Nom | Adresse | Méthodes | Politique | Réponses |
|---|---|---|---|---|
| `phrases:list` | `/reglages/phrases-types/` | GET, POST | direction | liste dans l'ordre ; POST `text` : 302 après l'ajout, 200 avec l'erreur (vide, trop long, 100 actives) |
| `phrases:update` | `/reglages/phrases-types/<id>/` | GET, POST | direction | 302 après la modification ; 404 inconnue |
| `phrases:move` | `/reglages/phrases-types/<id>/deplacer/` | POST | direction | `direction=up` ou `down` : 302 ; première ou dernière : rien |
| `phrases:deactivate`, `phrases:reactivate` | `/reglages/phrases-types/<id>/desactiver/`, `/reactiver/` | POST | direction | 302 ; réactiver au-delà de 100 actives : 302 avec l'erreur |

La rubrique « Paramètres » (`/reglages/`, partie C1 du look) gagne un onglet « Phrases types » (nom de route dans `apps/core/sections.py`, aucune importation de `apps/interventions` dans `apps/core`).
