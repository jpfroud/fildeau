# Research: bexio (lot F13, spécification 022)

Décisions techniques du plan (D-385 à D-389), sources lues et hypothèses à contrôler à l'activation. Aucun compte bexio n'a été ouvert, même d'essai, et la vraie API n'a jamais été appelée : tout se développe et se recette contre un faux serveur bexio (R11).

## Sources lues le 22.12.2026

Documentation publique officielle de bexio, lue dans le navigateur : https://docs.bexio.com/ (page « bexio API (3.0.0) », spécification OpenAPI intégrée à la page ; dernière entrée du changelog : 2026-06-19). Sections lues :

| Section (ancre de la page) | Ce qui en est repris |
|---|---|
| `#section/First-steps` | compte et portail des développeurs (developer.bexio.com), application déclarée avec ses adresses de retour, identifiant et secret de l'application ; conditions d'utilisation (section 4.4, usage commercial, à lire par JP) |
| `#section/Authentication` | OpenID Connect ; émetteur `https://auth.bexio.com/realms/bexio`, autorisation `…/protocol/openid-connect/auth`, jeton `…/protocol/openid-connect/token` ; paramètres du jeton dans le corps seulement ; `idp.bexio.com` retiré le 31.03.2025 |
| `#section/Authentication/API-Scopes` | demander seulement les droits utiles ; un droit d'écriture donne la lecture ; liste des droits (R3) |
| Scopes and user access rights | l'API agit avec les droits de l'utilisateur bexio qui a donné l'accès |
| Authorization Code Flow, Refresh Token Flow | application côté serveur (secret) ; `offline_access` pour rester relié ; un an d'inactivité au plus ; toujours garder le NOUVEAU jeton de rafraîchissement rendu ; les droits ne changent pas au rafraîchissement |
| Redirect URL(s) | adresses de retour déclarées dans le portail (10 au plus) ; une adresse inconnue est refusée |
| Personal Access Tokens | tous les droits, 60 jours, usage personnel : écartés |
| `#section/API-basics` | hôte `https://api.bexio.com`, chemins `/2.0/…` et `/3.0/…` ; en-têtes `Accept: application/json` et `Authorization: Bearer` ; codes 200 à 503 ; erreur `{"error_code", "message"}` ; recherche `POST …/search` par critères |
| Rate Limiting | limite par entreprise et par minute ; 429 ; insister pendant un 429 entraîne un bannissement temporaire automatique ; en-têtes `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset` |
| FAQ | 6 décimales au plus pour un prix ou une quantité |
| Opérations | `/3.0/users/me`, `/2.0/company_profile`, contacts (`/2.0/contact`, recherche), factures (`/2.0/kb_invoice`, recherche, lecture, paiements), devis (`/2.0/kb_offer`, recherche), articles (`/2.0/article`, recherche), fichiers (`/3.0/files`, boîte de réception), commentaires |

Le détail des opérations utilisées, champ par champ, est dans [contracts/bexio-api.md](contracts/bexio-api.md).

## Hypothèses à contrôler à l'activation

Ce que la documentation publique ne dit pas, ou pas clairement. Chaque hypothèse a son contrôle, fait par JP pendant l'activation (runbook, « bexio : activation ») ou au premier usage ; un écart se corrige par une PR, jamais par un réglage.

| N° | Hypothèse | Ce que fait Fildeau | Contrôle |
|---|---|---|---|
| H-01 | L'offre bexio du client donne accès à l'API, à un coût connu | — | JP lit l'offre et la section 4.4 des conditions avant d'enregistrer l'application |
| H-02 | Une facture se crée avec `contact_id`, `user_id`, `title`, `api_reference` et ses lignes ; les autres champs (TVA, langue, monnaie, compte, conditions) prennent les valeurs de l'entreprise | n'envoie que ces champs | premier brouillon de l'activation, relu dans bexio par le bureau |
| H-03 | Une ligne d'article accepte `amount`, `unit_price`, `tax_id`, `unit_id` et `article_id` | reprend le prix, la TVA et l'unité de l'article tels que bexio les donne, lus juste avant (R8) | même brouillon : prix et TVA de la ligne d'heures |
| H-04 | La numérotation des factures est automatique ; un brouillon a un numéro (`document_nr`) dès sa création | montre ce numéro, sinon « Brouillon bexio n° (id) » | même brouillon |
| H-05 | `/3.0/users/me` et `/2.0/company_profile` répondent avec les droits demandés (R3) | lit l'utilisateur et l'entreprise à la connexion ; sinon la connexion échoue avec un message clair | connexion de l'activation |
| H-06 | `api_reference` se cherche avec le critère `=` et ne renvoie que la facture qui la porte | cherche avant chaque création (R7) | essai de l'activation : préparer deux fois le même brouillon |
| H-07 | Le jeton d'accès dure au moins quelques minutes (`expires_in`) ; le jeton de rafraîchissement change à chaque rafraîchissement | renouvelle 60 secondes avant la fin, garde toujours le nouveau (R5) | une journée d'usage : aucune « Connexion à renouveler » |
| H-08 | Le point de révocation de l'émetteur est `…/protocol/openid-connect/revoke` (lu dans `…/.well-known/openid-configuration`) | « Déconnecter » essaie d'y révoquer l'accès, sans attendre plus de 5 secondes ; l'accès est effacé dans Fildeau quoi qu'il arrive (R4) | JP lit le `.well-known` à l'activation ; sinon il retire l'application dans bexio à la main |
| H-09 | Le PKCE (S256) est accepté par l'émetteur (Keycloak) | envoie `code_challenge` | connexion de l'activation |
| H-10 | Le champ `total` d'un devis est le montant final du devis | pré-remplit le montant du devis avec `total` ; le bureau le relit avant d'enregistrer (R10) | premier chantier créé depuis un devis |
| H-11 | Un texte de ligne accepte au moins 1 000 caractères | coupe les textes à 1 000 caractères, avec « … » | premier brouillon |
| H-12 | Joindre un fichier à l'envoi d'une facture n'est pas possible par l'API | aucun dépôt de fichier, aucun droit `file` (D-380) | si bexio le permet, une PR pourra l'ajouter |
| H-13 | Les textes envoyés (titre, lignes de texte, texte d'une ligne d'article) sont du texte simple pour bexio : un « < » ou un « & » s'y affiche tel quel, sans HTML interprété (pages lues le 22.12.2026 : rien ne le dit ; constat H1 de la revue de sécurité dédiée) | envoie les textes du bureau et du rapport tels quels, sans les échapper (les échapper à l'aveugle doublerait les « &amp; » si bexio n'interprète rien) | activation, étape 3 : lire la description du champ `text` des positions dans la référence de l'API ; si elle parle de HTML, ne pas préparer de brouillon et l'écrire : une PR échappera les textes avant l'envoi ; étape 8 : le brouillon relu montre les textes tels qu'ils ont été saisis |

## R1 — Une app `bexio` en haut des couches (D-385)

- **Decision** : nouvelle app `apps/bexio`, dernière couche avec les sous-traitants : elle lit le répertoire, le planning et « À facturer », les chantiers et leurs acomptes ; aucune app ne l'importe. Elle s'inscrit au démarrage dans des registres des apps du dessous, comme les entretiens (lot F14) et les documents (lot F8) :
  - `apps/interventions/extensions.py` : une note par ligne d'« À facturer » et un encadré en tête de la page (nouveaux `register_invoice_notes`, `register_invoice_header`) ;
  - `apps/worksites/boxes.py` : une note par chantier terminé de l'encadré « Chantiers terminés », une note par acompte de la carte « Suivi financier », un bloc sur la page « Nouveau chantier » (nouveaux registres) ; la page « Nouveau chantier » accepte en plus des valeurs de départ dans son adresse (nom, référence et montant du devis, client), sans rien savoir de bexio ;
  - `apps/directory/history.py` : un bloc sur la fiche d'un demandeur (nouveau `register_requester`, comme `register_company`).
- Le passage à « Facturée » passe par les fonctions de la saisie à la main : une fonction système nouvelle dans `apps/interventions/billing.py` (mêmes règles que `apply`, sans compte connecté, réservée à la relecture de bexio par un test des frontières) et une fonction système nouvelle dans `apps/worksites/services.py`, `invoice_by_system(worksite, reference, *, prepared_by)` : mêmes règles que `set_invoice`, `invoiced_by` = la personne qui a préparé le brouillon (la contrainte de la fiche exige un nom), journal « Système » (revue RV2).
- Seule migration : `apps/bexio/migrations/0001_initial.py` (création de tables). Aucune migration ailleurs.
- **Rationale** : les frontières des apps (tests/test_boundaries.py) restent à sens unique ; sans bexio, les pages des apps du dessous restent exactement celles d'aujourd'hui.
- **Alternatives** : des champs bexio sur les interventions et les chantiers (migrations dans des apps du dessous, couplage, refusé par le backlog) ; des pages bexio séparées sans rien dans « À facturer » (le bureau devrait chercher chaque intervention deux fois).

## R2 — Activation par les secrets du serveur

- **Decision** : `BEXIO_CLIENT_ID` et `BEXIO_CLIENT_SECRET`, posés par JP dans `config/bexio.env` (0600), lus par chaque conteneur de l'application (`env_file`, `required: false`, comme `trackers.env`). `settings.BEXIO_ENABLED` est vrai seulement si les deux sont présents. Sans activation :
  - chaque adresse du lot répond « introuvable » (404), après le contrôle du rôle ;
  - chaque registre rend « rien » tout de suite, sans aucune requête à la base ;
  - l'onglet « bexio » de Paramètres n'est pas montré (un onglet peut dépendre d'un réglage) ;
  - la commande de nuit écrit `RESULT bexio off` et ne fait rien d'autre.
- Des secrets retirés alors qu'un compte était relié : Fildeau se comporte comme non activé et n'utilise plus l'accès gardé ; le runbook dit de déconnecter d'abord.
- **Rationale** : même mécanisme que les traceurs (lot F12) et les notifications ; rien dans Git ni dans la base.
- **Alternatives** : un interrupteur dans Paramètres (un secret serait quand même nécessaire) ; une variable `BEXIO_ENABLED` à part (deux réglages à garder d'accord).

## R3 — Autorisation OAuth 2 de bexio (D-386)

- **Decision** : « Authorization Code Flow » de bexio, avec `state` et PKCE (S256) :
  - droits demandés : `openid offline_access company_profile contact_edit kb_invoice_edit kb_offer_show article_show` (lecture et création des contacts, création et lecture des factures, lecture des devis et des articles, rester relié hors session, nom de l'entreprise) ; ni `file`, ni droits de comptabilité, de paiement, de projets ou de salaires ;
  - « Relier bexio » (POST, Direction) garde dans la session `state` (32 octets aléatoires), le vérificateur PKCE, l'adresse de retour et le compte qui a cliqué, pour 10 minutes et un seul usage, puis envoie le navigateur chez bexio ;
  - le retour (GET, Direction) n'accepte que le même compte, le même `state` (comparaison à temps constant), dans le délai ; il échange le code contre les jetons (POST, corps seulement), vérifie que tous les droits demandés sont accordés, lit l'utilisateur (`/3.0/users/me`) et l'entreprise (`/2.0/company_profile`), puis enregistre la connexion et le journal ;
  - adresse de retour : `https://<domaine>/reglages/bexio/retour/`, construite par Django sur l'hôte autorisé (`ALLOWED_HOSTS`) ; JP la déclare telle quelle dans le portail de bexio.
- Les adresses de bexio sont des constantes du code (`auth.bexio.com`, `api.bexio.com`) ; seule exception, le faux serveur du kit (R11).
- Politique de contenu : Chrome applique `form-action` à la redirection qui suit un formulaire. La vue de l'onglet « bexio », et elle seule, envoie `form-action 'self'` plus l'origine d'autorisation (constante, ou origine navigateur du faux au kit), par `content_security_policy(form_targets=…)`, comme la carte élargit `img-src` (D-319) ; toutes les autres pages gardent la politique actuelle (revue RV1).
- **Rationale** : flux prévu par bexio pour une application serveur ; `state` et PKCE empêchent qu'un retour forgé relie le compte bexio d'un tiers (TM-091).
- **Alternatives** : jeton personnel (tous les droits, 60 jours, écarté par bexio lui-même pour ce cas) ; `nonce` et lecture du jeton d'identité (inutiles : l'identité vient de `/3.0/users/me`).

## R4 — Jetons chiffrés, déconnexion

- **Decision** : jeton d'accès et jeton de rafraîchissement chiffrés par Fernet, avec une clé dérivée par HKDF de `SECRET_KEY` puis de chaque `SECRET_KEY_FALLBACKS`, sous une étiquette propre à bexio (comme `apps/accounts/two_factor.py`, D-161) : une rotation de la clé du serveur garde l'accès lisible ; une clé perdue donne « Connexion à renouveler ».
  - jamais dans un journal, une page, un message, une erreur, un export ; `sensitive_variables` sur les fonctions qui les manipulent ; les erreurs du client ne gardent ni corps de réponse ni en-tête ;
  - « Déconnecter » : essai de révocation chez bexio (H-08, 5 secondes au plus, résultat ignoré), puis effacement de la ligne de connexion dans la même requête, quoi qu'il arrive ; journal « bexio déconnecté » ;
  - le chiffrement passe par `apps/core/sealing.py` (`seal(label, text)`, `unseal(label, token)`, `Unreadable`), que la double authentification emploie aussi, avec son étiquette inchangée (revue RV6).
- **Rationale** : même protection que les secrets de la double authentification ; la base seule ne suffit pas à lire les jetons.
- **Alternatives** : jetons en clair (refusé) ; une clé à part dans `bexio.env` (une rotation de plus à documenter, sans gain réel sur ce serveur).

## R5 — Renouvellement du jeton, un seul à la fois

- **Decision** : le jeton d'accès se renouvelle 60 secondes avant sa fin. Le renouvellement prend un verrou sur la ligne de connexion (`select_for_update`) dans sa propre transaction, relit la date de fin (un autre processus a pu le faire), appelle bexio, enregistre le nouveau couple de jetons et valide aussitôt. Un refus (`invalid_grant`) efface les jetons et met la connexion « à renouveler » (journal système). Une réponse sans nouveau jeton de rafraîchissement garde l'ancien (revue RV4).
  - Les vues du lot ne sont pas dans la transaction de la requête (`non_atomic_requests`) : un échec plus tard dans la page ne peut pas annuler un jeton déjà renouvelé chez bexio. Leurs écritures se font en transactions courtes, après les appels à bexio.
- **Rationale** : bexio remplace le jeton de rafraîchissement à chaque usage (H-07) ; deux renouvellements en même temps feraient perdre la connexion.
- **Alternatives** : verrou consultatif de PostgreSQL (même effet, moins lisible) ; renouvellement à chaque appel (inutile et plus risqué).

## R6 — Client HTTP, délais et 429

- **Decision** : `http.client.HTTPSConnection`, comme la géolocalisation (aucune dépendance nouvelle) ; un seul point d'accès au réseau, `transport`, que les essais remplacent.
  - délai : 10 secondes par appel, 15 secondes par geste d'une personne (FR-050), compté de bout en bout ; réponse lue sur 1 Mio au plus ; JSON seulement ;
  - aucune nouvelle tentative automatique, sauf une seule après un 401, une fois le jeton renouvelé ;
  - 429 : pause commune à tous les processus, gardée en base sur la connexion, jusqu'à `RateLimit-Reset` ou `Retry-After` (60 secondes sans indication, une heure au plus) ; pendant la pause, aucune requête ne part et le message dit combien de temps attendre. `RateLimit-Remaining` à 0 donne la même pause sans attendre le 429 ;
  - chaque erreur devient une sorte connue (injoignable, lent, trop de requêtes, maintenance, accès refusé, droits insuffisants, introuvable, refusé par bexio, réponse illisible) et un message en français qui dit quoi faire ; le journal technique ne garde que la sorte, le code HTTP et l'opération.
- **Rationale** : bexio bannit qui insiste pendant un 429 ; aucune page sans rapport n'attend bexio.
- **Alternatives** : `requests` ou `httpx` (dépendance de plus, sans besoin) ; pause en mémoire du processus comme la géolocalisation (plusieurs processus insisteraient chacun).

## R7 — Brouillons sans doublon (D-387)

- **Decision** :
  - chaque brouillon porte dans bexio une référence Fildeau, `api_reference = fildeau-i<id>-<essai>` (intervention) ou `fildeau-c<id>-<essai>` (chantier), unique dans la base ;
  - au plus un brouillon ouvert (en préparation, brouillon, facturé) par intervention et par chantier, garanti par une contrainte unique partielle ; un brouillon annulé ou supprimé dans bexio libère la place, et l'essai suivant prend un nouveau numéro ;
  - le geste réserve la ligne pour 60 secondes par une mise à jour conditionnelle (`claimed_until`), sans verrou pendant les appels à bexio ; un second clic, ou une seconde personne, pendant la réservation lit « Préparation en cours » ;
  - avant toute création, Fildeau cherche la référence dans bexio (H-06) : trouvée, la facture est reprise ; sinon elle est créée. Une réponse perdue laisse la ligne « en préparation » ; le geste suivant cherche d'abord et ne crée jamais de second brouillon.
- **Rationale** : clics répétés, deux personnes et coupure réseau couverts par la base (concurrence) et par bexio (reprise).
- **Alternatives** : verrou de ligne pendant les appels (bloque les autres pages jusqu'à 15 secondes) ; clé d'idempotence HTTP (non documentée par bexio).

## R8 — Contenu des brouillons

- **Decision** :
  - intervention : contact relié au destinataire de la facture (`bill_to`) ; une ligne de texte de rappel (numéro, adresse du lieu, dates des travaux) ; une seule ligne d'article de main-d'œuvre (total des heures facturables du lot F6, en heures décimales au centième, D-384) si ce total n'est pas nul ; une ligne de texte par ligne de matériel encore présente (« 2 pce Joint 1/2" ») ;
  - chantier : contact relié au client ; ligne de rappel (numéro, nom, référence du devis) ; une ligne de texte par travail supplémentaire classé « À facturer » ; une ligne de texte par acompte enregistré (date et référence, sans montant) ;
  - la ligne d'heures reprend le prix, la TVA et l'unité de l'article de main-d'œuvre tels que bexio les donne, lus juste avant la création (H-03) : aucun prix ni montant gardé ou saisi dans Fildeau n'est envoyé ;
  - au-delà de 150 lignes, le reste du matériel tient en une dernière ligne de texte qui le dit ;
  - Fildeau garde le numéro, qui a préparé et quand, et un résumé de ce qui a été envoyé (heures en minutes, empreintes du matériel, des travaux et du destinataire) : « Modifiée depuis la préparation » se calcule en comparant ce résumé à l'état du moment, et dit ce qui a changé (D-381).
- **Rationale** : spec FR-021, FR-022, FR-025 ; prix et TVA restent l'affaire de bexio (D-110).
- **Alternatives** : envoyer la ligne d'article sans prix (dépend d'un comportement non documenté, H-03) ; matériel en lignes chiffrées (prix absents de Fildeau, refusé).

## R9 — Relecture des factures, de nuit et à la demande (D-388)

- **Decision** :
  - commande `bexio_sync`, lancée chaque nuit à 05:30 par `fildeau bexio-sync` (minuteur `fildeau-bexio.timer`, comme `fildeau-recurring`), et bouton « Relire bexio maintenant » en tête d'« À facturer » (Bureau et Direction ; même passe, bornée à 15 secondes et 30 lectures) ;
  - lit chaque brouillon ouvert, et chaque facture passée « Facturée » depuis moins de 60 jours (pour voir une remise en brouillon), les plus anciennement lus d'abord : 300 lectures au plus par nuit, en 10 minutes au plus (arrêt entre deux lectures ; la nuit suivante reprend par les plus anciennement lus ; service `TimeoutStartSec=20min`, revue RV5) ; une ligne « en préparation » dont la réservation est passée est cherchée par sa référence (`api_reference`) : une facture trouvée est reprise, plusieurs donnent « doublon », aucune laisse la ligne telle quelle (revue RV3) ;
  - états (D-382) : 8, 9, 16 ou 31 donnent « Facturée » avec le numéro de la facture, par les règles de la saisie à la main ; 7 ne change rien ; 19 et 404 signalent « annulée » ou « supprimée dans bexio » et libèrent la place ; une référence déjà saisie à la main n'est jamais écrasée, et une différence est signalée ; une intervention qui n'est plus « Terminée » est signalée, jamais changée ;
  - acomptes (D-383) : pour chaque acompte qui porte une référence, sur un chantier non annulé, Fildeau cherche la facture de même numéro (`document_nr =`) et garde ce qu'il lit (état, date du dernier paiement, montant lu, date de lecture) ; la carte « Suivi financier » montre la dernière lecture, sans appel à bexio ;
  - la ligne `RESULT bexio read=… invoiced=… problems=…` (ou `off`, `paused`, `renew`) est la seule sortie lue par le serveur ; la surveillance ne la suit pas : l'onglet « bexio » et « À facturer » montrent la dernière relecture réussie, et l'avertissement « Dernière relecture il y a plus d'un jour » quand bexio est relié.
- **Rationale** : SC-003 (le lendemain matin, ou une minute après « Relire ») ; les pages ne font aucun appel à bexio pour s'afficher.
- **Alternatives** : relecture à l'ouverture d'« À facturer » (la page attendrait bexio, FR-050) ; motif de la surveillance (une panne de bexio n'est pas une panne du serveur ; elle se lit dans l'application).

## R10 — Devis acceptés à la création d'un chantier

- **Decision** : la page « Nouveau chantier » reçoit un bloc chargé après la page (HTMX, `hx-trigger="load"`) : la page s'affiche sans attendre bexio. Le bloc cherche les devis à l'état 3 (accepté), garde ceux dont le numéro n'est la référence du devis d'aucun chantier (casse ignorée) et en montre 20, les plus récents d'abord (numéro, titre, contact, montant). « Utiliser ce devis » rouvre la page avec ses valeurs de départ : référence et montant (`total`, H-10), titre comme nom proposé, client si le contact bexio est relié à un demandeur. Rien n'est enregistré sans « Enregistrer ».
- Un devis « déjà lié » est simplement un devis dont le numéro est la référence d'un chantier : aucune table de plus.
- **Rationale** : FR-040, FR-041 ; panne de bexio sans effet sur la création (US6, scénario 3).
- **Alternatives** : liste lue chaque nuit (devis du jour absents) ; table des devis liés (doublon de la référence du devis).

## R11 — Faux serveur bexio (D-389)

- **Decision** :
  - essais : `tests/bexio_fake.py`, un faux bexio en mémoire qui répond comme l'API décrite dans [contracts/bexio-api.md](contracts/bexio-api.md) (jeton, utilisateur, entreprise, contacts, factures, devis, articles, paiements) et enregistre chaque demande ; une fixture le met à la place de `transport`, et une garde automatique fait échouer toute connexion réelle (comme la géolocalisation, revue R9 du lot F12). Le faux sait répondre lentement, en panne, en maintenance, « trop de requêtes », « jeton invalide », et perdre une réponse après avoir créé ;
  - kit : le même faux, servi par un petit serveur HTTP dans un conteneur du kit (`.local/recette-look/outils-f13/`, hors dépôt) ; l'application du kit le joint par `BEXIO_KIT_ORIGIN` (de serveur à serveur) et `BEXIO_KIT_BROWSER_ORIGIN` (page d'autorisation, côté navigateur). Ces deux variables sont refusées au démarrage sur un environnement protégé (`FILDEAU_DATA_PROTECTED=1`), comme `DJANGO_DEBUG`.
- **Rationale** : recette complète, autorisation comprise, sans jamais joindre bexio (cadre du lot).
- **Alternatives** : faux servi par Django lui-même (code de recette dans l'image) ; pas de recette de la connexion dans le navigateur (le geste le plus risqué ne serait pas vu).

## R12 — Écrans

- **Decision** : style « Noir Premium » des écrans existants, classes nouvelles préfixées `bx-` ; aide et erreurs sous les champs (gabarit de champ commun s'il est fusionné dans `main` avant ce lot, sinon le gabarit actuel des formulaires) ; messages courts en français qui disent quoi faire ; au téléphone, les pages du lot (bureau) restent lisibles à 320 px sans défilement horizontal.
- **Rationale** : même rendu que les autres pages du bureau ; contrôlé sur l'iPhone simulé avant la livraison.
