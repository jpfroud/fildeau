# Quickstart: Bons par e-mail : ce qu'il faut retaper

Vérification à la main sur une instance locale avec des données fictives (`seed_demo`), jamais sur le dev partagé ni avec un vrai bon (dépôt public : bons, noms et numéros inventés).

## Prérequis

- Une base PostgreSQL 18 jetable et l'image de développement du projet ; données fictives de `seed_demo` ; un compte Bureau et un compte technicien de démonstration.
- Un PDF fictif avec du texte (le corpus de `tests/intake/samples.py` en produit) et, pour le bon sans fichier, une ligne créée sur l'instance locale par `services.store_problem` avec un corps fictif (la relève d'une vraie boîte n'est pas nécessaire).

## Parcours à la main

1. **PDF avec les quatre informations** (US1) : Bureau → « Bons reçus » → déposer le PDF fictif (« Locataire : M. Exemple », « Tél. : 079 000 00 00 », « Étage : 3e », « Travaux : fuite sous l'évier »). Attendu : sur la fiche, « Contact sur place », « Téléphone du contact », « Étage » et « Problème » remplis, chacun « · lu dans le PDF » ; « Créer l'intervention » : nom, téléphone, rôle « Occupant », étage et description remplis et modifiables ; après correction et « Enregistrer », l'intervention porte les valeurs corrigées.
2. **Rien d'inventé** (US1, pièges) : déposer un PDF avec deux locataires, puis un PDF dont seul l'en-tête porte un téléphone. Attendu : aucun nom dans le premier cas, aucun téléphone dans le second.
3. **Photo ou PDF scanné** : déposer une photo de bon. Attendu : aucune proposition de contact, de téléphone, d'étage ni de problème.
4. **E-mail sans pièce jointe** (US2) : ouvrir le bon sans fichier créé avec un corps fictif. Attendu : listé à traiter avec l'objet pour titre et « E-mail sans pièce jointe » ; la fiche montre « Texte de l'e-mail » (texte seul : une balise `<b>` ou un lien du corps s'affichent comme du texte), « Créer l'intervention » et « Classer sans suite », pas « Rattacher ». « Créer l'intervention » : le texte au-dessus du formulaire, repliable ; pas de « Ouvrir le bon » ; description = problème lu ou texte du message sans la signature. « Enregistrer » : « Intervention <numéro> enregistrée. », aucune pièce jointe « Bon de travail ».
5. **Effacement** (US3) : rouvrir la fiche du bon traité. Attendu : statut « Demande créée », plus de texte de l'e-mail ni de propositions de contact, de téléphone ou de problème. Un autre bon sans fichier « Classer sans suite » puis « Remettre à traiter » : le texte est toujours là.
6. **Droits** : connecté en technicien, ouvrir la fiche et « Créer l'intervention » de ces bons. Attendu : 403 partout, rien du texte.
7. **Journal** : dans le journal, les lignes de ces bons ne contiennent ni le texte, ni le nom, ni le téléphone, ni le problème.
8. **Tailles** : fiche du bon et « Créer l'intervention » d'un bon sans fichier au texte long, à 390, 820, 1180, 1280 et 1440 px : aucune page ne défile de côté ; au téléphone, chaque cible fait au moins 44 px.
9. **Ligne écartée et doublons** (D-449) : une ligne fictive « photo HEIC » n'a que « Classer sans suite », sans texte gardé, et « Créer l'intervention » forgé est refusé ; la fiche de la ligne « aucune pièce jointe » montre « Déjà une intervention ? » avec les interventions du même immeuble, sinon de la même régie (cinq au plus), ou rien.

## Essais automatiques

- Unitaires et intégration : `pytest tests/intake` (nouveaux `test_body.py`, corpus de `test_proposals.py`, relève de `test_mailbox.py`, services, vues) et `pytest tests/test_migration_safety.py`.
- E2E : `pytest tests/e2e/test_intake.py` dans l'image aux polices de la CI (390 et 1280 px) : dépôt d'un PDF fictif avec les quatre informations et « Créer l'intervention » prérempli.
- La suite complète et tous les E2E passent par la CI de la PR ; la compatibilité de la migration avec la version en service y est contrôlée (code 10 sinon).
