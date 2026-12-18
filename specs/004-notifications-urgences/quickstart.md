# Quickstart: valider les notifications et les urgences

Données fictives seulement, instance locale ; aucune clé du serveur, aucun vrai téléphone nécessaire pour les tests automatiques.

## Prérequis

- Base PostgreSQL éphémère et environnement Python du dépôt (`uv sync --frozen`).
- Clés de test créées par `python manage.py push_keys` pour l'instance locale (jamais celles du serveur).

## Tests automatiques

```text
pytest tests/notifications tests/ops/test_notifications.py tests/test_boundaries.py tests/test_access_inventory.py
pytest -m e2e tests/e2e/test_notifications.py
```

Les envois vers les appareils sont essayés contre un faux service de notification en mémoire (réponses 201, 404, 410, 500, délai dépassé) ; le chiffrement contre les valeurs de l'annexe A de la RFC 8291 ; l'alerte au bureau avec une horloge passée en paramètre.

## Parcours à la main (bureau 1280×800, puis téléphone 390×844)

1. Compte Bureau : une demande « À planifier » ; « Envoyer en urgence » à un technicien fictif, début maintenant, 1 h : elle passe « Planifiée » aujourd'hui, « Urgente ».
2. Compte Technicien (autre navigateur) : la cloche montre 1 ; la notification ouvre la fiche de l'urgence ; « J'ai pris connaissance » ; le bureau voit « Prise en compte par … à … » sur la fiche, au planning du jour et au tableau de bord.
3. Une autre demande : « Proposer à l'équipe » ; deux techniciens touchent « Je la prends » : un seul l'obtient, l'autre lit « Déjà prise par … ».
4. Une troisième : envoi sans réponse ; `python manage.py notifications_tick` après le délai : chaque compte du bureau reçoit une alerte, une seule ; le tableau de bord la montre « Sans réponse » en tête.
5. Planning : déplacer une intervention d'un technicien : il reçoit « Intervention n° … déplacée » ; changer la description : rien.
6. Profil, « Notifications de mes appareils » : activer dans un navigateur de bureau (Chrome ou Firefox) ; la notification d'essai s'affiche ; retirer l'appareil.
7. Paramètres, « Notifications » (Direction) : délai à 20 minutes ; 3 ou 61 refusés.
8. Compte Technicien : `/urgences/<numéro>/envoyer/`, `/reglages/notifications/` → 403 ; la fiche d'une urgence qu'il n'a pas reçue → 404.

## Résultat attendu

Tous les tests verts ; aucune violation axe ; aucun nom, adresse, objet ni prix dans les textes envoyés aux appareils (test SC-004) ; aucune clé dans la sortie des commandes.
