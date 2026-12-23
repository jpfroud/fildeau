# Contract: adresses du lot F13 (bexio)

Toutes les adresses du lot vivent dans `apps/bexio` (espace de noms `bexio`). Chaque vue déclare sa politique (`access_policy`) ; sans activation (R2), chacune répond 404 après le contrôle du rôle. Un technicien et un sous-traitant reçoivent 403 partout, activé ou non (FR-062). Les vues ne sont pas dans la transaction de la requête (R5). Un geste qui appelle bexio se termine en 15 secondes au plus (FR-050).

## Paramètres, onglet « bexio » (Direction)

| Méthode | Adresse | Nom | Effet |
|---|---|---|---|
| GET | `/reglages/bexio/` | `bexio:settings` | état : non relié (droits demandés en français, « Relier bexio ») ; relié (compte, par qui, depuis quand, dernière relecture réussie, dernier problème, article de main-d'œuvre, « Déconnecter ») ; à renouveler ; seule page dont la politique de contenu admet en plus, dans `form-action`, l'origine d'autorisation de bexio (revue RV1) |
| POST | `/reglages/bexio/relier/` | `bexio:connect` | sans compte relié ou « à renouveler » seulement (relié : message « Déconnectez d'abord », analyse de la checklist CHK010) ; prépare `state` et PKCE dans la session, 302 vers la page d'autorisation de bexio |
| GET | `/reglages/bexio/retour/` | `bexio:callback` | contrôle le compte, `state`, le délai ; échange le code ; lit l'utilisateur et l'entreprise ; enregistre ; 302 vers l'onglet avec un message |
| POST | `/reglages/bexio/deconnecter/` | `bexio:disconnect` | révocation essayée (5 s), ligne effacée, journal ; 302 vers l'onglet |
| GET | `/reglages/bexio/articles/?q=` | `bexio:articles` | onglet rechargé avec 20 articles au plus (sans HTMX : marche sans JavaScript) au plus dont le code ou le nom contient `q` |
| POST | `/reglages/bexio/article/` | `bexio:article` | `article` = identifiant ; relu dans bexio avant d'être gardé ; journal |

## Bureau et Direction (`office`)

| Méthode | Adresse | Nom | Effet |
|---|---|---|---|
| GET | `/bexio/demandeurs/<id>/contact/?q=` | `bexio:contact_search` | page : contacts bexio de ce nom (20 au plus : numéro, nom, adresse, e-mail), homonymes signalés |
| POST | `/bexio/demandeurs/<id>/contact/` | `bexio:contact_link` | `contact` = identifiant, relu dans bexio ; lien enregistré, journal ; 302 vers la fiche du demandeur |
| POST | `/bexio/demandeurs/<id>/contact/retirer/` | `bexio:contact_unlink` | lien effacé, journal |
| GET, POST | `/bexio/demandeurs/<id>/contact/nouveau/` | `bexio:contact_create` | formulaire pré-rempli depuis la fiche (type, nom, rue, numéro, NPA, localité, e-mail, téléphone) ; POST : homonymes cherchés d'abord, création, lien, journal |
| GET, POST | `/bexio/interventions/<numéro>/facture/` | `bexio:intervention_draft` | GET : ce qui sera envoyé (contact, heures, matériel, rappel), brouillon existant et ses signaux, lien « Rapport PDF » ; POST : prépare le brouillon sans doublon (R7), 302 vers « À facturer » avec le numéro |
| GET, POST | `/bexio/chantiers/<numéro>/facture/` | `bexio:worksite_draft` | même chose pour un chantier terminé non facturé |
| POST | `/bexio/relire/` | `bexio:refresh` | relecture bornée (15 s, 30 lectures) ; 302 vers « À facturer » avec le résultat |
| GET | `/bexio/devis/` | `bexio:quotes` | fragment chargé par la page « Nouveau chantier » : 20 devis acceptés non liés au plus, ou « Devis bexio indisponibles pour le moment » |

## Pages existantes qui reçoivent un élément bexio (activé et relié seulement)

| Page | Élément | Registre |
|---|---|---|
| « À facturer » | en tête : « Relire bexio maintenant », dernière relecture ; sous chaque ligne d'intervention, sur toute la largeur : « Préparer dans bexio » ou « Brouillon n° … du … par … » et ses signaux | `interventions.extensions` |
| « À facturer », encadré « Chantiers terminés » | même note par chantier | `worksites.boxes` |
| Fiche d'un chantier, carte « Suivi financier » | état bexio de chaque acompte qui porte une référence (dernière lecture) | `worksites.boxes` |
| « Nouveau chantier » | bloc des devis acceptés (chargé après la page) ; la page accepte `?nom=&devis=&montant=&client=` comme valeurs de départ | `worksites.boxes` et vue existante |
| Fiche d'un demandeur | « Contact bexio », juste après les coordonnées : relié (numéro, nom, par qui, quand ; « Changer », « Défaire le lien ») ou « Relier un contact » | `directory.history` |
| Paramètres | onglet « bexio » (Direction) | `core.sections` (onglet soumis à `BEXIO_ENABLED`) |

## Commande et serveur

| Commande | Effet |
|---|---|
| `manage.py bexio_sync` | relecture de nuit (R9), 10 minutes au plus (revue RV5) ; dernière ligne : `RESULT bexio off` (sans activation, ou aucun compte relié), `RESULT bexio renew`, `RESULT bexio paused`, ou `RESULT bexio read=<n> invoiced=<n> problems=<n>` ; code 0 dans tous ces cas |
| `fildeau bexio-sync` | commande « production seulement » (liste fermée D-242) ; lancée à 05:30 par `fildeau-bexio.timer` (`TimeoutStartSec=20min`) ; exécute la commande dans un conteneur jetable de la version en service, lit la seule ligne `RESULT` ; sans ligne `RESULT`, code d'erreur et rien d'autre dans le journal du serveur |
