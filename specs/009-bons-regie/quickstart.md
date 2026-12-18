# Quickstart: valider les bons reçus

Données fictives seulement, instance locale ; aucun compte e-mail réel, aucun mot de passe réel.

## Prérequis

- Base PostgreSQL éphémère et environnement Python du dépôt (`uv sync --frozen`).
- Bons fictifs : produits par les tests (`tests/intake/samples.py`, ReportLab), jamais de vrai bon.

## Tests automatiques

```text
pytest tests/intake tests/ops/test_intake.py tests/test_boundaries.py tests/test_access_inventory.py
pytest -m e2e tests/e2e/test_intake.py
```

La relève est essayée contre une boîte IMAP simulée en mémoire (`tests/intake/fake_imap.py`) : e-mails, UID, UIDVALIDITY, erreurs de connexion et d'identifiant ; aucun réseau.

## Parcours à la main (bureau 1280×800, puis téléphone 390×844)

1. Bureau : « Bons régie / Demandes » s'ouvre sur « Bons reçus » ; la pastille compte les bons à traiter.
2. « Déposer un bon » : un PDF fictif avec une régie du répertoire, une référence et une adresse ; la fiche montre les trois propositions.
3. « Créer la demande » : le formulaire est prérempli ; ajouter une description, enregistrer : la demande a le bon en pièce jointe « Bon de travail », non visible par un technicien ; le bon est « Demande créée » (moins d'une minute en tout).
4. Déposer le même PDF : « Déjà reçu le … ».
5. Un second bon : « Rattacher à une demande » à la demande créée, avec une référence.
6. Un troisième : « Classer sans suite » avec un motif, puis « Remettre à traiter ».
7. Téléphone, compte Direction : déposer une photo JPEG fictive ; elle arrive sans lecture du texte ; aucune page ne défile à l'horizontale.
8. « Paramètres », « Bons régie » : « La relève n'est pas activée », avec la marche à suivre ; le dépôt manuel marche.
9. Compte Technicien : chaque adresse `/bons/…` et `/reglages/bons/` répond 403.

## Résultat attendu

Tous les tests verts ; parcours E2E chronométré sous une minute ; analyse axe sans violation ; aucune adresse, aucun objet ni texte de bon dans la sortie de la relève.
