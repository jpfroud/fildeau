# Contrats : routes, commande et points d'extension (spécification 014)

Toutes les routes sont réservées au bureau (`access_policy("office")`) : un technicien reçoit 403, un visiteur non connecté est renvoyé à la connexion (intergiciel de connexion). Chaque route est déclarée dans l'inventaire des accès (`test_access_inventory`). Les actions qui modifient (POST) portent le jeton CSRF et la version de l'entretien.

## Routes (`apps/maintenance/urls.py`, préfixe `entretiens/`, espace de noms `maintenance`)

| Nom | Méthodes | Adresse | Rôle | Réponses |
|---|---|---|---|---|
| `maintenance:list` | GET | `entretiens/` | liste, filtre `?etat=actifs` (défaut), `suspendus`, `arretes` | 200 ; filtre inconnu : actifs |
| `maintenance:create` | GET, POST | `entretiens/nouveau/` | formulaire ; `?lieu=<id>` choisit le lieu (fiche du lieu) ; sans lieu, seule l'étape du lieu s'affiche : recherche par adresse `?adresse=<texte>` parmi les lieux du répertoire (rien n'y est créé, amendement de l'implémentation, tasks.md §Convergence) | 200 (formulaire, erreurs) ; 302 vers la fiche après enregistrement ; lieu inconnu : étape du lieu |
| `maintenance:preview` | GET | `entretiens/apercu/` | fragment : rythme en toutes lettres, trois prochaines échéances, jour de création ; paramètres : les cinq champs du rythme seulement (`every`, `unit`, `next_due`, `ends_on`, `lead_days`, envoyés par `hx-include`), la vue ne lit que ces clés : ni objet, ni description, ni jeton dans l'adresse (revue technique, R15) ; sur la page de modification, en plus, `entretien=<id>` : rythme et prochaine échéance inchangés, l'aperçu garde le départ de la série, comme l'enregistrement (amendement de l'implémentation) | 200 (fragment, message simple si les valeurs sont incomplètes ou fausses) |
| `maintenance:detail` | GET | `entretiens/<int:pk>/` | fiche : état, rythme, prochaines échéances, demandes créées, journal | 200 ; 404 inconnu |
| `maintenance:edit` | GET, POST | `entretiens/<int:pk>/modifier/` | modification (`active`, `suspended`) ; `?changer=1` montre l'étape du lieu, `?lieu=<id>` change de lieu | 200 ; 302 vers la fiche ; entretien arrêté : 302 vers la fiche avec un message ; version périmée : formulaire avec un message, rien d'écrasé |
| `maintenance:suspend` | POST | `entretiens/<int:pk>/suspendre/` | suspendre | 302 vers la fiche ; GET : 405 ; état ou version qui ne convient pas : message, rien ne change |
| `maintenance:resume` | POST | `entretiens/<int:pk>/reprendre/` | reprendre (`counts_from` = aujourd'hui) | idem |
| `maintenance:stop` | GET, POST | `entretiens/<int:pk>/arreter/` | GET : page de confirmation ; POST : arrêt définitif | 200 ; 302 vers la fiche |

Écrans existants touchés :

- `directory:location` (fiche d'un lieu) : bloc « Entretiens » inscrit par `apps/directory/history.register` (liste des entretiens du lieu, « Ajouter un entretien » vers `maintenance:create?lieu=<id>`) ; rien sur la fiche d'un immeuble.
- `interventions:detail` (fiche du bureau) : encadré « Entretien périodique » inscrit par `extensions.register_detail_box` (objet de l'entretien, échéance, lien vers `maintenance:detail`) ; rien sur la fiche du technicien ni pour une demande qui n'est pas un entretien (aucune lecture de plus pour une fiche de la V1).
- `planning:plan` : intervenants habituels cochés quand la demande n'a encore aucun intervenant (nouveau point d'extension, ci-dessous) ; le lecteur ne lit rien pour une demande qui n'est pas un entretien.
- Rubrique « Demandes » : onglet « Entretiens » après « À planifier » (`apps/core/sections.py`).
- Nature de chaque demande (« Entretien », « Dépannage » inchangé) : `planning/_week.html` (planning et tableau de bord), `planning/day.html`, `field/_entry.html` (accueil du téléphone, listes, semaine), `field/detail.html`. Pastille « Entretien » pour les demandes d'entretien seulement (ces écrans ne montrent pas la nature aujourd'hui) : `interventions/planning/to_plan.html`, liste et fiche des demandes du bureau.

## Commande de gestion

```text
python manage.py create_maintenance_requests [--date AAAA-MM-JJ] [--dry-run]
```

- Sans option : jour suisse courant (`timezone.localdate()`).
- `--date` : traite ce jour (essais, rattrapage manuel) ; jamais une date future de plus d'un jour (refus, code 2).
- `--dry-run` : n'écrit rien, affiche les échéances qui seraient servies (numéro d'entretien, échéance, jour de création), sans objet, lieu ni demandeur.
- Sortie : une ligne de résumé, nombres seulement, `RESULT maintenance created=N deferred=N errors=N` ; code 0 sans erreur, 1 si au moins un entretien a échoué (les autres sont traités).
- Serveur : `fildeau recurring-requests` (`deploy/bin/fildeau.py` ; « maintenance » y désigne déjà la page de maintenance), comme `notifications-tick` : sautée pendant la page de maintenance, « absent » si la version en service n'a pas la commande ; la ligne `RESULT` de la commande est lue même avec le code 1, l'heure et le nombre d'erreurs sont notés dans `state/recurring-requests` ; sans erreur : `RESULT recurring-requests ok created=N deferred=N errors=N` ; avec des erreurs : `RESULT recurring-requests failed step=… durations=…` et code 13 (`RECURRING_FAILED`), les nombres dans le journal du serveur (« passage des entretiens avec erreurs : created=… », amendement de l'implémentation) ; sautée ou « absent » : l'heure est notée avec 0 erreur ; sans ligne `RESULT` (plantage) ou avec un code autre que 0 et 1 : rien de noté, code 13. Minuteur `fildeau-recurring.timer` à 07:00 chaque jour, `Persistent=true`, unité `fildeau-recurring.service` (`TimeoutStartSec=10min`), installés par l'étape `files` (étape serveur de JP, note de relais `fildeau-F14-entretiens.md`).
- Surveillance : motif « entretiens » de `fildeau watch` (dernière passe en erreur, notée avant le code 13, ou plus de 26 heures sans passe réussie ; rien tant que le minuteur n'a jamais tourné) ; `fildeau watch --essai entretiens`.

## Points d'extension

- `apps/maintenance/notify.py` (nouveau, sans dépendance) : `register(event, fn)` ; `requests_created(interventions)` en fin de passage quand des demandes ont été créées ; `requests_failed(rules)` en fin de passage pour les entretiens dont une échéance vient d'échouer pour la première fois (échec noté sous le verrou de l'entretien). Inscrit par `apps/notifications/maintenance.py` au démarrage, qui appelle `notify(office_accounts(), …, actor=None)` (l'auteur de l'entretien est prévenu) avec les cibles `TO_TO_PLAN` et `TO_MAINTENANCE` ; seule porte de `notifications` vers `maintenance` (`MAINTENANCE_DOORS`, `tests/test_boundaries.py`).
- `apps/interventions/extensions.py` : `register_suggested_workers(reader)` et `suggested_workers(intervention) -> list[int]` ; `use(...)` sauve et remet aussi ces lecteurs (tests).
