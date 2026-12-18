# Quickstart: valider la double authentification

Sur une instance locale jetable uniquement, avec des données fictives ; jamais sur le dev partagé.

## Prérequis

- Outillage du projet : image `fildeau-dev`, base PostgreSQL jetable (`docs/plans/current.md`, outillage local ; `.github/workflows/ci.yml` pour les commandes).
- Comptes fictifs de `seed_demo` (Direction, Bureau, techniciens) ; une application d'authentification sur un téléphone de test, ou `pyotp` pour calculer les codes (les tests le font).

## Tests automatiques

- Rapides : `uv run pytest -m "not e2e" tests/accounts/` (chiffrement, codes, limites, parcours, réinitialisation, journaux sans secret, concurrence).
- Complets : `uv run pytest -m "not e2e" --cov` (seuil de la CI), puis `uv run pytest -m e2e tests/e2e/test_two_factor.py` contre un serveur local, et le reste de l'E2E (les connexions du bureau ne changent pas pendant le délai).
- Compatibilité des migrations : `uv run pytest tests/test_migration_safety.py tests/test_data_intact.py` ; `uv run python manage.py makemigrations --check --dry-run`.
- Inventaire des routes et frontières : `uv run pytest tests/test_access_inventory.py tests/test_boundaries.py`.

## Parcours à la main (téléphone 390×844, puis bureau 1280×800)

1. Bureau, connexion par mot de passe : rappel « Activez la double authentification avant le … » avec un lien ; la page demandée s'ouvre normalement.
2. « Profil » → « Double authentification » : code QR, clé groupée par 4, lien vers l'application ; un code faux est refusé ; le code juste affiche dix codes de secours, une seule fois.
3. Déconnexion, reconnexion : mot de passe puis page « Code » ; code faux, puis juste ; le même code une seconde fois est refusé.
4. Connexion avec la case « Ne plus demander de code sur cet appareil » : la connexion suivante ne demande que le mot de passe.
5. « Utiliser un code de secours » : un code de secours ouvre la session ; le même code est refusé ensuite ; le nombre de codes restants est juste.
6. Six codes faux : la page dit l'heure de reprise (réponse 429) ; un code juste pendant l'attente est refusé aussi.
7. Direction : liste et fiche des comptes montrent l'état ; « Réinitialiser la double authentification » sur le compte Bureau ; la session du Bureau est fermée ; la fiche montre la date et l'auteur de la réinitialisation (lue au journal) ; sur son propre compte, la Direction est renvoyée vers une autre personne de la direction.
8. Délai dépassé (date limite reculée en base de test) : connexion du Bureau refusée avec le message pour la direction ; une session ouverte avant ne mène plus qu'à l'activation.
9. Technicien : rien d'imposé ; « Profil » propose l'activation ; une fois activée, le code est demandé à la connexion.
10. Direction, création d'un compte : le rôle ne propose plus « --------- » ; Technicien est choisi d'avance.
11. Contrôles visuels : aucun défilement horizontal, cibles de 44 px, focus visible, aucune erreur de CSP dans la console, axe sans violation.

## Résultat attendu

Tous les tests verts ; les onze points vérifiés aux deux tailles ; aucun secret, code ni clé dans les journaux ou les captures (captures avec données fictives seulement).
