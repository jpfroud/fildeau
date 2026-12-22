# Contrat de la porte des messages d'équipe (`apps/worksites/notify.py`)

La porte par laquelle les chantiers disent aux apps du dessus ce qu'un enregistrement change pour les équipes de leurs étapes (D-499). `worksites` ne connaît pas ses auditeurs ; `notifications` s'inscrit au démarrage. Contrôlé par `tests/test_boundaries.py` (porte nommée dans les frontières, comme celles des heures et du dépôt).

## Interface

```text
register(listener) -> listener
    listener(changes: list[CrewChange], actor) ; inscrit une seule fois par fonction.

record(actor)  (gestionnaire de contexte)
    ouvre un enregistrement ; imbriqué, rejoint celui du dessus ; à la sortie sans erreur,
    confie en dernier l'envoi groupé à transaction.on_commit ; à la sortie sur erreur, rien.

relevés faits par les services (sous le verrou du chantier) :
    watch(step)    (gestionnaire de contexte) # modification ou retrait : avant à l'entrée, après à la sortie
    added(step)                               # étape créée (rien avant)
    worksite_cancelled(worksite) / worksite_restored(worksite)
    chaque relevé est confié à transaction.on_commit dans la transaction du service :
    un point de sauvegarde défait l'emporte avec lui ; il garde l'enregistrement qu'il vise.
```

À la validation, Django lance les appels dans l'ordre de leur inscription : les relevés d'abord, l'envoi groupé ensuite. Tout service qui envoie `team_changed` fait aussi ses relevés : un essai dérive la liste de ces services de celle de `tests/subcontractors/test_signals.py` (revue technique, RV2, RV3).

Un service appelé hors d'un enregistrement en ouvre un pour lui seul. Les vues qui font plusieurs gestes pour un seul envoi l'ouvrent autour de ces gestes : « Nouveau chantier » (le chantier et ses étapes proposées).

## CrewChange

Voir [data-model.md](../data-model.md#crewchange-appsworksitesnotifypy-en-mémoire). Un par personne et par chantier touché par l'enregistrement ; jamais pour l'auteur.

## Règles

| Cas | Type | Prévenus |
|---|---|---|
| personne ajoutée à l'équipe d'une étape, ou étape créée avec elle | `crew_added` | elle |
| personne sortie de l'équipe, ou étape retirée | `crew_removed` | elle |
| début, fin ou moment changé (revenue à « Toute la journée », la cloche écrit « toute la journée ») | `crew_moved` | l'équipe restée |
| chantier annulé | `site_cancelled` | équipes des étapes actives |
| chantier réactivé | `site_restored` | équipes des étapes actives |
| étape terminée au moment du geste ; fin avant aujourd'hui avant et après ; libellé, fin annoncée, terminer, rouvrir, équipe par défaut, responsable | — | personne |

Prévenus retenus : comptes joignables qui vont encore sur le terrain (`is_field_worker`) et sous-traitants à l'accès ouvert ; jamais l'auteur du geste (revue de sécurité, M1). Le rang d'une étape est celui de la fiche ; « Nouveau chantier » crée ses étapes dans cet ordre.

Plusieurs changements pour une personne : type le plus fort (`site_cancelled` > `site_restored` > `crew_removed` > `crew_added` > `crew_moved`) ; la cloche les liste tous.

## Textes

| Type | Appareil | Cloche (exemple, données fictives) |
|---|---|---|
| `crew_added` | Ajout à une étape, chantier n° {number} | Ajout à une étape, chantier n° {number} : étape 2 « Gros œuvre », du 14.12 au 18.12.2026, le matin |
| `crew_removed` | Retrait d'une étape, chantier n° {number} | Retrait d'une étape, chantier n° {number} : étape 1 « Dépose » |
| `crew_moved` | Étape déplacée, chantier n° {number} | Étape déplacée, chantier n° {number} : étape 2 « Gros œuvre », du 15.12 au 19.12.2026, de 10:00 à 15:30 |
| `site_cancelled` | Chantier annulé n° {number} | Chantier annulé n° {number} : étapes 2 et 3 |
| `site_restored` | Chantier réactivé n° {number} | Chantier réactivé n° {number} : étape 2 « Gros œuvre », du 14.12 au 18.12.2026 |

Jamais : nom du chantier, adresse, nom du client, d'une régie ou d'une personne, prix, état de facturation. Au-delà de 200 caractères, la cloche donne le nombre d'étapes par changement. Vérifié automatiquement sur chaque type avec des noms, rues et montants distinctifs (SC-005).

## Erreurs

Un auditeur qui lève est journalisé par le type de l'erreur seulement ; l'enregistrement reste validé ; les autres auditeurs sont appelés. De même pour la composition des messages et pour chaque relevé confié à `on_commit`. Dans l'auditeur des notifications, une personne en erreur ne prive pas les suivantes, et les envois vers les appareils partent ensemble, en un seul fil (revue de sécurité, M3 et M4).
