---
name: enterprise-bootstrap
description: Initialise ou répare le socle Entreprise, GStack et Spec Kit, sans développer le produit.
---
# Bootstrap du starter

1. Lire AGENTS.md, START-HERE.md, docs/engineering/bootstrap.md et constitution.md. Exécuter `python3 scripts/preflight.py`, `python3 scripts/check_starter.py` et `python3 -m unittest discover -s tests/starter -v` (adaptation du binaire Python sous Windows).
2. Identifier la plateforme, les versions, l'existence d'un dépôt et les configurations utilisateur/projet. Demander les autorisations nécessaires avant installation, hooks globaux ou utilisation réseau ; sauvegarder et examiner les fichiers modifiés. Ne pas créer de dépôt distant.
3. Suivre la procédure officielle actuelle de GStack et Spec Kit dans bootstrap.md. Vérifier la provenance/versions ; utiliser le mode required et le routeur natif GStack. Préserver le hook enterprise-context et l'import @AGENTS.md. Spec Kit gère les spécifications ; désactiver ses événements si le mode documenté le permet, pour éviter les hooks concurrents.
4. Mettre à jour starter.project.json avec les versions réellement observées et conserver les preuves dans docs/quality/bootstrap-report.md. Ne pas mettre stage=application tant que les gates applicatifs ne sont pas prêts.
5. Si le contexte n'a pas rechargé les skills, demander un redémarrage de Claude et reprendre avec /enterprise-resume. Tester le routage réel sur des demandes françaises, l'accès aux skills, les permissions et le refus du mode required en environnement jetable. Ne jamais provoquer un test destructif ou toucher une installation utilisée par d'autres projets.
6. Invoquer réellement /speckit-constitution avec la constitution du kit, sans inventer le métier. Relire le résultat et détecter toute contradiction. Les ambiguïtés de produit restent ouvertes jusqu'au brief. Tester l'intégration et le diff ; signaler les blocages. Attendre ensuite la description métier.
