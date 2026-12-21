# Quickstart : valider le lot F11 (sous-traitants)

Sur une instance locale fictive seulement (jamais le dev partagé, qui contient des données réelles). Les comptes et le mot de passe de démonstration viennent du kit local (`.local/`), jamais du dépôt ; aucun nom tiré des maquettes.

## Prérequis

- Base PostgreSQL éphémère et environnement Python du dépôt (`uv sync --frozen`) ; comptes fictifs de `seed_demo`, plus un sous-traitant fictif et son entreprise créés par le kit (port 8803).
- Branche `f11-sous-traitants`, `main` fusionnée récemment (F6 et F9 touchent les chantiers et les écrans du terrain).
- Application d'authentification de test : le kit lit le secret de l'application activée dans la base locale pour calculer les codes (jamais sur le dev partagé).

## Tests automatiques

```text
pytest -m "not e2e" tests/subcontractors tests/accounts tests/worksites tests/chat tests/staff tests/directory tests/interventions tests/test_boundaries.py tests/test_access_inventory.py tests/test_migration_safety.py
pytest -m "not e2e"
pytest -m e2e tests/e2e/test_subcontractors.py
```

Attendu :

- le balayage de toutes les routes avec un sous-traitant prêt (mot de passe changé, application active, accès ouvert) répond 403 pour chaque route hors de la liste fermée, en GET, HEAD et POST, avec les valeurs d'exemple de `SAMPLE_VALUES` ;
- chaque route de la liste avec un objet répond 403 pour un objet d'un autre chantier ou d'un autre groupe et pour un objet absent ; une adresse inconnue ou mal formée répond 403 ; une adresse sans sa barre oblique finale garde sa redirection ; les mêmes adresses gardent leur 404 pour le bureau et le technicien ;
- le responsable et l'équipe par défaut d'un chantier ne proposent aucun sous-traitant, et un envoi forgé est refusé ;
- un sous-traitant ajouté à un groupe ne lit ni les messages ni les fichiers d'avant son arrivée ; un employé garde toute la conversation ;
- « Employés », « Congés » et la recherche globale ne montrent aucun sous-traitant ; sa fiche d'employé répond 404 ;
- les comportements gardés du contrat de non-régression (revue technique R8) passent sans changement de leurs tests ;
- aucune page ouverte ne contient un mot piégé (prix, montant, client, occupant, « facturé », « à facturer ») posé sur le chantier, ses étapes, ses documents à prix et ses interventions voisines ;
- le jour suivant la fin d'accès (horloge fixée), connexion refusée avec le message clair après un mot de passe juste, session ouverte fermée, connexion en attente du code refusée ;
- E2E au téléphone (390 × 844 et 320 px, pire cas fixe de texte, polices de la CI) et au bureau, axe sans violation.

## Parcours à la main (instance du kit, port 8803)

1. Bureau, grand écran : « Chantiers » → onglet « Sous-traitants » (liste au style de s1-16) → « Ajouter un sous-traitant » avec une entreprise nouvelle « Électricité Exemple SA », métier « Électricien », fin d'accès dans 30 jours.
2. Fiche d'un chantier → « Modifier » une étape → équipe : le sous-traitant apparaît après les techniciens, « Nom Prénom — Entreprise ». Enregistrer : le groupe « numéro · nom du chantier » se crée, avec la ligne « … a ajouté … ».
3. Sous-traitant, téléphone (390 × 844 puis 320 px) : connexion → changement du mot de passe → activation de la double authentification (impossible d'aller ailleurs avant) → accueil comme s1-07 (« Aujourd'hui », « À venir ») → fiche du chantier comme s1-08 et s1-10 → photo et observation sur son étape → « Annoncer la fin » (date, remarque) → message dans le groupe.
4. Adresses tapées par le sous-traitant : `/interventions/`, `/recherche/`, `/documents/`, `/planning/`, `/employes/`, la fiche d'un autre chantier, un numéro de chantier qui n'existe pas, une adresse inventée, un autre groupe → 403 partout ; aucun prix, client ni occupant nulle part ; dans le groupe, rien d'avant son arrivée.
5. Bureau : planning de la semaine et tableau de bord → ligne du sous-traitant après les employés, avec son entreprise et la barre de son étape ; mois et jour. « Employés » et « Congés » : aucun sous-traitant.
6. Bureau : « Mettre fin à l'accès » → la session du sous-traitant se ferme à sa page suivante, avec « Votre accès a pris fin le … » ; nouvelle date → il se reconnecte.
7. Bureau : retirer le sous-traitant de l'équipe de l'étape → il quitte le groupe (ligne d'information), le chantier disparaît de sa liste, l'adresse du chantier lui répond 403.

## Planches côte à côte

Captures à l'échelle des maquettes avec le kit (`.local/recette-look/outils-f11`, port 8803), planches dans `.local/recette-look/planches-f11` : accueil (s1-07), fiche d'un chantier (s1-08, s1-10), liste des sous-traitants et fiche d'une entreprise (s1-16). Chaque écart est justifié (WCAG AA, règle de sécurité, forme des données réelles) dans le compte rendu.
