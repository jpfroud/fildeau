# Contract: ce que Fildeau demande à bexio

Sous-ensemble de l'API de bexio utilisé par le lot, d'après la documentation publique lue le 22.12.2026 ([research.md](../research.md)). Le faux serveur des essais et du kit (`tests/bexio_fake.py`) répond exactement ainsi ; les tests de contrat vérifient chaque demande envoyée (méthode, chemin, en-têtes, champs). Toute requête : HTTPS, `Accept: application/json`, `Authorization: Bearer <jeton d'accès>` sauf le jeton ; corps JSON avec `Content-Type: application/json`. Hypothèses : H-01 à H-12 de research.md.

## Autorisation (hôte `auth.bexio.com`)

| Demande | Envoyé | Attendu |
|---|---|---|
| Navigateur → `GET /realms/bexio/protocol/openid-connect/auth` | `client_id`, `redirect_uri`, `response_type=code`, `scope` (R3), `state`, `code_challenge`, `code_challenge_method=S256` | retour vers `redirect_uri` avec `code` et `state`, ou `error` (`access_denied`…) |
| `POST /realms/bexio/protocol/openid-connect/token` (formulaire) | `grant_type=authorization_code`, `code`, `redirect_uri`, `client_id`, `client_secret`, `code_verifier` | 200 : `access_token`, `refresh_token`, `expires_in`, `token_type=Bearer`, `scope` |
| idem | `grant_type=refresh_token`, `refresh_token`, `client_id`, `client_secret` | 200 : nouveau couple ; 400 `invalid_grant` : connexion à renouveler |
| `POST /realms/bexio/protocol/openid-connect/revoke` (H-08) | `token` (jeton de rafraîchissement), `token_type_hint=refresh_token`, `client_id`, `client_secret` | 200 ; tout autre résultat est ignoré |

## API (hôte `api.bexio.com`)

| Demande | Envoyé | Lu |
|---|---|---|
| `GET /3.0/users/me` | — | `id` |
| `GET /2.0/company_profile` | — | `id`, `name` du premier profil |
| `POST /2.0/article/search?limit=20` | `[{field: intern_name, value, criteria: like}]` (puis `intern_code`) | `id`, `intern_code`, `intern_name` |
| `GET /2.0/article/<id>` | — | `id`, `intern_code`, `intern_name`, `sale_price`, `tax_id`, `unit_id` (prix jamais gardé) |
| `POST /2.0/contact/search?limit=20` | `[{field: name_1, value, criteria: like}]` | `id`, `nr`, `contact_type_id`, `name_1`, `name_2`, `street_name`, `house_number`, `postcode`, `city`, `mail` |
| `GET /2.0/contact/<id>` | — | mêmes champs ; 404 : contact introuvable |
| `POST /2.0/contact` | `contact_type_id` (1 entreprise, 2 personne), `name_1`, `user_id`, `owner_id`, `street_name`, `house_number`, `postcode`, `city`, `mail`, `phone_fixed` | 201 : `id`, `nr` |
| `POST /2.0/kb_invoice/search` | `[{field: api_reference, value, criteria: "="}]` ; pour un acompte `[{field: document_nr, value, criteria: "="}]` | `id`, `document_nr`, `kb_item_status_id`, `total`, `api_reference` |
| `POST /2.0/kb_invoice` | `contact_id`, `user_id`, `title`, `api_reference`, `positions` (ci-dessous) | 201 : `id`, `document_nr`, `kb_item_status_id` |
| `GET /2.0/kb_invoice/<id>` | — | `id`, `document_nr`, `kb_item_status_id` ; 404 : supprimée |
| `GET /2.0/kb_invoice/<id>/payment` | — | `date` de chaque paiement (le dernier est gardé) |
| `POST /2.0/kb_offer/search?limit=50` | `[{field: kb_item_status_id, value: 3, criteria: "="}]` | `id`, `document_nr`, `title`, `contact_id`, `total`, `is_valid_from` |

Lignes d'un brouillon (`positions`) :

- texte : `{"type": "KbPositionText", "text": "…", "show_pos_nr": false}` (1 000 caractères au plus, H-11) ;
- heures : `{"type": "KbPositionArticle", "article_id": …, "amount": "2.50", "unit_id": …, "unit_price": …, "tax_id": …}`, prix, unité et TVA repris de l'article lu juste avant (H-03) ;
- 150 lignes au plus.

## Réponses d'erreur et en-têtes

| Réponse | Sorte (R6) | Suite |
|---|---|---|
| délai dépassé, connexion refusée | injoignable ou lent | message, rien d'autre |
| 401 | accès refusé | un renouvellement puis une nouvelle demande, une fois ; ensuite « Connexion à renouveler » |
| 403 | droits insuffisants | message : l'utilisateur bexio qui a relié n'a pas ce droit |
| 404 | introuvable | selon le geste (contact, facture) |
| 400, 422 | refusé par bexio | message, rien d'autre ; le texte de bexio n'est jamais montré ni gardé |
| 429 | trop de requêtes | pause commune (`RateLimit-Reset`, `Retry-After`, sinon 60 s ; une heure au plus) |
| 503 | maintenance | message |
| 500 et autres | erreur de bexio | message |
| corps illisible ou de plus de 1 Mio | réponse illisible | message |

`RateLimit-Remaining: 0` sur une réponse réussie déclenche la même pause jusqu'à `RateLimit-Reset`.
