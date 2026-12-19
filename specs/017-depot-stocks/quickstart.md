# Quickstart : valider le dépôt (spécification 017)

Parcours de validation sur une instance locale jetable (kit du lot, port 8802, données fictives), jamais sur le dev partagé.

## Prérequis

- Copie de travail `fildeau-f9`, image `fildeau-dev`, kit `.local/kit-f9` (base et application jetables, comptes de démonstration `bureau.demo`, `direction.demo`, `technicien.demo` ; mot de passe lu dans un fichier du kit, jamais affiché).
- `bash .local/kit-f9/look.sh start` puis http://localhost:8802/connexion/.

## Tests automatiques

```bash
bash .local/kit-f9/dev.sh sh -c "cd /src && uv run --frozen pytest -q -m 'not e2e' tests/stock tests/notifications/test_stock.py tests/test_boundaries.py -p no:cacheprovider"
bash .local/kit-f9/e2e-run.sh tests/e2e/test_stock.py
```

Attendu : tous verts ; les E2E tournent dans l'image aux polices de la CI (`fildeau-dev-cifonts`).

## Parcours

1. **Articles (bureau)** : `bureau.demo` ouvre « Dépôt » (menu, après « Documents »), crée la famille « Raccords », puis l'article « Joint 40 mm » (pce, 10, seuil 5, « Étagère 3 »). Attendu : la rangée montre 10 pce, sans pastille ; le journal note la création ; la recherche globale « joint » montre le groupe « Dépôt » avec l'article.
2. **Prise depuis une intervention (téléphone, 390 et 320 px)** : `technicien.demo` ouvre une intervention « Planifiée » qui lui est affectée, touche « J'ai pris au dépôt » (après « Matériel »), tape « joint », choisit l'article, écrit 2, enregistre. Attendu : message « C'est noté », « Mes prises du jour » montre la prise ; l'écran « Matériel » de l'intervention montre « 2 pce Joint 40 mm » ; au bureau, le stock est à 8 et « Mouvements » montre la prise. Toucher deux fois « Enregistrer la prise » très vite : une seule prise, aucune page d'erreur.
3. **Notification** : `direction.demo` ouvre la cloche. Attendu : « Prise au dépôt : 2 pce Joint 40 mm (… ) » ; une deuxième prise donne « 2 prises au dépôt » sur la même ligne.
4. **Seuil** : prise de 3 pce (stock 8 → 5). Attendu : alerte « À racheter : Joint 40 mm, 5 pce » une seule fois ; une prise de plus n'en envoie pas d'autre ; la liste montre « À racheter ».
5. **Annulation** : le technicien annule une prise dans « Mes prises du jour ». Attendu : stock remonté, ligne retirée de l'intervention, mouvement « Prise annulée ». Retirer une autre ligne venue du dépôt depuis l'écran « Matériel » : même effet.
6. **Entrée et inventaire** : au bureau, entrée de 20 pce « Livraison », puis inventaire à 21. Attendu : stock 21, mouvements « Entrée » et « Inventaire » (écart noté). Ouvrir l'inventaire, faire une prise dans un autre onglet, enregistrer l'inventaire : refusé avec le nouveau stock. Ouvrir la modification de l'article, faire une prise, changer l'emplacement : accepté.
7. **Chantier** : depuis la fiche d'un chantier « En cours » dont le technicien fait partie, « J'ai pris au dépôt ». Attendu : l'encadré « Matériel pris au dépôt » de la fiche montre la prise.
8. **Droits** : le technicien ouvre `/depot/`, `/depot/mouvements/`, `/depot/articles/nouveau/`, `/depot/reglages/`. Attendu : 403 pour chacune ; sa tuile et son menu « Dépôt » mènent à « J'ai pris au dépôt » (`/depot/pris/`). Aucun prix, montant ni « à facturer » sur aucune page.
9. **Réglage** : `direction.demo` coupe « Prévenir la Direction à chaque prise » (Paramètres › Dépôt). Attendu : plus de notification de prise ; l'alerte « À racheter » part encore.
10. **Look** : planches côte à côte (`.local/recette-look/planches-f9`) : liste face à s1-16, fiche face à s1-14, téléphone face à s1-07 et s1-08 ; à 320 px, aucun défilement de côté avec un nom d'article très long.

## Fin

`bash .local/kit-f9/look.sh stop`.
