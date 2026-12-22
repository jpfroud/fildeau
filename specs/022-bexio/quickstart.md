# Quickstart: valider le lot F13 (bexio)

Tout se fait contre le faux serveur bexio : aucun essai ne joint bexio (garde automatique des tests). Comptes et données fictifs seulement.

## Essais automatiques

Dans le conteneur d'outillage du kit (`outils-f13`, base du kit) :

```bash
bash dev.sh uv run --frozen pytest tests/bexio -q
bash dev.sh uv run --frozen pytest -m "not e2e" -q
```

Attendu : tout passe ; couverture totale au-dessus du seuil (85 %).

| Scénario | Où | Attendu |
|---|---|---|
| Sans secrets | `tests/bexio/test_disabled.py` | chaque adresse du lot en 404 ; « À facturer », fiche d'un demandeur, « Nouveau chantier », fiche d'un chantier et Paramètres identiques à aujourd'hui (même HTML utile, même nombre de requêtes) ; aucune demande au faux bexio |
| Connexion | `tests/bexio/test_connect.py` | relier, refuser chez bexio, `state` faux, expiré, d'un autre compte, droits incomplets ; jetons chiffrés en base ; aucun jeton dans les pages, les messages, le journal et les journaux techniques |
| Déconnexion | idem | ligne effacée, révocation essayée, plus aucune demande ensuite |
| Renouvellement | `tests/bexio/test_tokens.py` | renouvelé avant la fin ; deux processus en même temps : un seul renouvellement ; `invalid_grant` : « Connexion à renouveler » |
| Contacts | `tests/bexio/test_contacts.py` | zéro, un, plusieurs résultats ; homonymes signalés ; lien seulement après choix ; création pré-remplie ; contact disparu |
| Brouillon d'une intervention | `tests/bexio/test_drafts.py` | lignes reçues par le faux (contact, rappel, heures au centième, matériel en texte, aucun prix venant de Fildeau) ; deux clics, deux personnes, réponse perdue : un seul brouillon ; modification signalée ; sans contact ou sans article : refus clair |
| Brouillon d'un chantier | idem | travaux « À facturer » seuls, acomptes en texte sans montant |
| Relecture | `tests/bexio/test_sync.py` | 8, 9, 16, 31 → « Facturée » avec le numéro (journal « Facturée d'après bexio ») ; 7 rien ; 19 et 404 signalés, nouvel essai possible ; référence à la main jamais écrasée ; remise en brouillon signalée ; acomptes rapprochés |
| Pannes | `tests/bexio/test_failures.py` | lent, injoignable, 503, 429 (pause commune, aucune demande avant la fin), 401 : message en 15 s au plus, autres pages intactes |
| Droits | `tests/bexio/test_access.py` | technicien et sous-traitant : 403 sur chaque adresse, aucun élément bexio sur leurs pages ; Bureau : 403 sur l'onglet de Paramètres |
| Contrat | `tests/bexio/test_contract.py` | chaque demande au faux : méthode, chemin, en-têtes, champs de [contracts/bexio-api.md](contracts/bexio-api.md), contrôlée aussi après chaque essai du dossier |
| Serveur | `tests/ops/` | `fildeau bexio-sync` lit la ligne `RESULT`, refuse une sortie sans elle ; minuteur à 05:30 |
| Parcours E2E | `tests/e2e/test_bexio.py` (`bash e2e-run.sh -k test_bexio` au kit ; en CI, job e2e) | la Direction relie le faux sans refus de la politique de contenu et choisit l'article ; le bureau relie un contact, prépare le brouillon et lit son numéro ; axe-core au bureau et au téléphone, rien qui dépasse à 320 px (contact au nom de 30 lettres) ; déconnexion à la fin |

## Dans le navigateur (kit, port 8807)

1. `bash look.sh start` dans le kit `outils-f13` (README du kit) : il démarre le faux bexio du dépôt (`tests/bexio_fake.py`, conteneur `fildeau-f13-bexio`, page d'autorisation sur http://localhost:8808), puis l'application sur le port 8807 avec des identifiants visiblement factices, `BEXIO_KIT_ORIGIN` et `BEXIO_KIT_BROWSER_ORIGIN`. Pilotage du faux : `/_kit/mode?value=down` (ou `slow`, `maintenance`, `rate_limited`, rien pour revenir), `/_kit/status?id=…&value=9`, `/_kit/invoices`, `/_kit/contact?name=…`.
2. Direction (Camille Exemple) : Paramètres → « bexio » → « Relier bexio » → page d'autorisation du faux → « Autoriser » ; l'onglet montre « Relié à Exemple Sanitaire SA » ; choisir l'article de main-d'œuvre.
3. Bureau (Sacha Exemple) : fiche du demandeur « Exemple Gérance SA » → « Relier à un contact bexio » → choisir le contact → « Relier à ce contact » ; « À facturer » → « Préparer dans bexio » → relire ce qui sera envoyé → « Préparer dans bexio » ; la ligne montre le numéro du brouillon.
4. Faire passer le brouillon à « émise » dans le faux, puis « Relire bexio maintenant » : l'intervention passe « Facturée » avec le numéro.
5. Régler le faux sur « en panne » : « Préparer » répond en 15 secondes au plus avec un message clair ; « Planning » et la fiche d'une intervention s'ouvrent normalement.
6. Technicien (Noé Rivière) : aucune trace de bexio ; chaque adresse du lot répond 403.
7. Direction : « Déconnecter » : « Non relié » ; plus aucune demande au faux (son registre).
8. Au téléphone (375 × 812) et sur l'iPhone simulé : onglet « bexio », page de préparation et fiche d'un demandeur lisibles, sans défilement horizontal à 320 px.
