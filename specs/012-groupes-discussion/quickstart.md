# Quickstart: valider les groupes de discussion

Données fictives seulement, instance locale (port 8797) ; aucune clé du serveur ni vrai téléphone nécessaire pour les tests automatiques.

## Prérequis

- Base PostgreSQL éphémère et environnement Python du dépôt (`uv sync --frozen`).
- Comptes fictifs de `seed_demo` (Direction, Bureau, techniciens).

## Tests automatiques

```text
pytest tests/chat tests/notifications/test_chat.py tests/test_boundaries.py tests/test_access_inventory.py tests/test_migration_safety.py tests/test_data_intact.py
pytest -m e2e tests/e2e/test_chat.py
```

Les droits sont essayés adresse par adresse (non-membre, Direction non membre, technicien) ; l'ordre des messages avec deux envois simultanés en vraies transactions ; le nombre de lectures de la base avec 1 000 messages ; les envois aux appareils contre le faux service de notification de F2.

## Parcours à la main (bureau 1280×800, puis téléphone 390×844)

1. Compte Bureau : « Groupes de discussion », « Nouveau groupe » « Secrétariat » avec deux techniciens : la conversation montre « … a créé le groupe » et les ajouts ; chaque technicien a une notification « Ajout à un groupe ».
2. Compte Technicien (autre navigateur) : la liste montre « Secrétariat » ; il écrit « Bonjour » : chez le Bureau, la conversation ouverte le montre en 20 s au plus, sans notification ; la conversation fermée, un autre message donne une notification et la pastille rouge du menu.
3. Au téléphone : « Joindre », trois photos et un PDF : vignettes et document avec son nom ; une photo HEIC hors de la préparation du téléphone est refusée avec le conseil de la V1.
4. Le technicien coupe les notifications du groupe : un nouveau message ne le prévient plus, mais la pastille compte.
5. Retirer son propre message avec une photo : « Message retiré » chez tous ; l'adresse de la photo répond 404.
6. Compte Direction : « Tous les groupes » ; ouvrir la conversation d'un groupe dont elle n'est pas membre : 403 ; « M'ajouter » : elle lit et écrit. « Archiver » : le groupe passe sous « Groupes archivés », sans zone d'écriture ; « Réactiver ».
7. Compte Technicien : `/discussions/nouveau/`, les formulaires des membres → 403 ; la conversation d'un groupe dont il n'est pas membre → 403.
8. Groupe de 1 000 messages fictifs : la conversation s'ouvre en moins d'une seconde ; « Messages précédents » charge 50 messages.

## Résultat attendu

Tous les tests verts ; aucune violation axe ; aucun texte de message, nom de groupe ni nom de fichier dans les textes envoyés aux appareils ni au journal (SC-007) ; aucun défilement de côté de 320 à 1440 px.
