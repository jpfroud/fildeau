# Contrat du contrôle de santé

`GET /healthz` — sans authentification, sans cookie de session créé, sans journalisation de l'adresse appelante au-delà du journal d'accès habituel.

| Cas | Code | Corps (JSON) |
|---|---|---|
| Application et base disponibles | 200 | `{"status": "ok", "version": "<commit>"}` |
| Base injoignable | 503 | `{"status": "unavailable"}` |

- `version` : commit de l'image (`FILDEAU_VERSION`), public comme le dépôt ; `unknown` en local.
- Aucune donnée métier, aucun compteur, aucune information de configuration.
- En-têtes : `Cache-Control: no-store`.
- Utilisé par : le smoke test du job `build`, le contrôle après déploiement (la version doit être celle attendue), la surveillance externe (FR-054).
