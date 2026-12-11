# Démarrer le projet
Ce projet provient d'AI Production Starter 0.2.1. Ouvre la racine dans Codex ou Claude Code selon `starter.project.json`. Dans un terminal, exécute `python3 scripts/check_starter.py` puis `python3 -m unittest discover -s tests/starter -v`. Si Node est disponible, `node scripts/test_hook.cjs` vérifie le contrat Claude en isolation.

Dans Codex, invoque `$starter-bootstrap` ; dans Claude Code, `/starter-bootstrap`. Si le skill ne s'affiche pas, envoie « Lis FIRST-PROMPT.md et applique-le ». Il n'y a pas de produit ni de stack préchoisis. L'agent fait les installations après autorisation, teste les mécanismes natifs, consigne les preuves et te demande la description du produit. Le simple fait d'ouvrir le dossier ne prouve pas que GStack fonctionne.

Pour reprendre une session : `$starter-resume` (Codex) ou `/starter-resume` (Claude). Pour un autre produit, utilise le lanceur global du kit ou le skill `ai-starter`. Ne copie pas ce projet avec ses données et décisions métier dans un autre projet.

Windows : si le terminal natif rencontre des incompatibilités d'outillage, utiliser WSL2 ; garder les installations globales séparées par environnement. Ne jamais autoriser d'accès à des secrets de production. Voir docs/engineering/codex.md ou bootstrap.md selon agent.
