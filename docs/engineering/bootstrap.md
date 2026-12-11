# Installation et validation de l'environnement

**Application multi-profils :** lire `docs/engineering/active-profile.md` et `starter.project.json`. Les adaptations explicites du profil actif prévalent sur les exigences Entreprise non pertinentes ; les contrôles de sécurité minimaux et les approbations restent obligatoires. Pour Codex, suivre `docs/engineering/codex.md` pour les installations, skills et revues ; ne pas exécuter les instructions Claude littéralement.

Ce document est une procédure exécutable par l'agent avec approbation, pas un script qui exécute à l'aveugle du code téléchargé. Les commandes de référence ont été vérifiées dans les docs officielles le 26/11/2026 ; relire les docs de la version retenue avant toute exécution.

## A. Diagnostic

- Python >= 3.11, Git, Node.js sur PATH, Bun compatible GStack (la doc actuelle recommande 1.4.2+), uv, Claude Code à jour ; selon l'OS, Git Bash/WSL ou outils natifs. GStack required nécessite Node sur tous les OS. La doc GStack indique que le comportement fail-closed de son hook en cas d'échec est pris en charge à partir de Claude Code 2.1.295 ; vérifier les versions actuelles et les hooks réellement supportés.
- Vérifier `claude --version`, `git --version`, `node --version`, `bun --version`, `uv --version`, `python3 --version`. Exécuter `scripts/preflight.py`.
- Examiner les configurations locales/globales sans afficher de secrets. Pour un projet existant, ne jamais initialiser en écrasant des modifications ; sauvegarde/commit préalable approuvé. Vérifier règles de confidentialité et permissions. Ne pas installer via `sudo` ou pipe curl→shell sans contrôle explicite.

## B. GStack (global + required au niveau du projet)

Référence https://github.com/garrytan/gstack/blob/main/docs/install.md et README officiel. Le chemin canonique ci-dessous est celui de l'installation standard. Pour une configuration personnalisée, utiliser le chemin détecté/documenté.

1. Sélectionner une release stable officielle (tag + SHA vérifié), examiner le script `setup`, les dépendances et hooks. Ne pas réutiliser une installation inconnue ; si déjà installée, identifier la version et vérifier l'intégrité et les autres projets affectés. Les commandes ci-dessous sont pour un shell POSIX.

```bash
# Remplacer TAG_VERIFIE par le vrai tag stable avant exécution.
git clone --branch TAG_VERIFIE --single-branch --depth 1 https://github.com/garrytan/gstack.git "$HOME/.claude/skills/gstack"
git -C "$HOME/.claude/skills/gstack" rev-parse HEAD
(cd "$HOME/.claude/skills/gstack" && ./setup --team)
# Depuis la racine d'un dépôt Git :
"$HOME/.claude/skills/gstack/bin/gstack-team-init" required
```

Ne pas cloner par-dessus un dossier existant. La procédure officielle team mode configure un auto-update du canal stable ; ce comportement est global, pas un verrouillage permanent du tag initial. Pour le profil Entreprise, préférer un cycle de mise à jour de l'outillage revu par l'équipe ; confirmer avec l'utilisateur si le mode stable auto-update est autorisé. Si non, choisir le mécanisme d'opt-out pris en charge par la version installée, sans neutraliser le hook required ni le routeur ; ne pas inventer de flag. Si aucune configuration ne satisfait les exigences, signaler le blocage avant de développer. Conserver les versions/références effectives au bootstrap et après mises à jour.

2. Avec accord pour ces réglages utilisateur, utiliser les clés documentées :

```bash
"$HOME/.claude/skills/gstack/bin/gstack-config" set telemetry off
"$HOME/.claude/skills/gstack/bin/gstack-config" set cross_project_learnings false
"$HOME/.claude/skills/gstack/bin/gstack-config" set proactive core
(cd "$HOME/.claude/skills/gstack" && ./setup --status)
```

Le mode core limite l'auto-invocation au cœur de GStack lorsqu'il cohabite avec d'autres packs ; les autres skills sont invoqués explicitement selon AGENTS.md. Garder le routage et les contrats de skills activés. Examiner les autres flux réseau et réglages facultatifs selon `docs/privacy.md`. Ne pas activer l'accès navigateur personnel, gbrain partagé, télémétrie ou cross-project learnings. Ne pas accepter les réglages globaux sans regarder leur effet sur d'autres dépôts.

Le garde-fou des commandes destructives de GStack (`destructive_guard`) est actif par défaut sur tout le poste. Il demande une confirmation pour chaque commande qui ressemble à une suppression (`rm -rf`, `dropdb`, `docker rm -f`…), même sur des ressources de test jetables, ce qui interrompt souvent le travail. Le garder ou le couper est le choix de la personne, jamais celui de l'agent : pour le couper, elle lance elle-même `"$HOME/.claude/skills/gstack/bin/gstack-config" set destructive_guard off`, réglage valable pour tous les projets du poste. L'agent ne lance jamais cette commande ; il la donne à la personne. Ce garde-fou ne remplace pas les protections du projet (droits, CI, sauvegardes testées).

3. Vérifier le diff de `.claude/`, `CLAUDE.md`, `AGENTS.md` et config globale (sans exposer le contenu privé). Conserver l'import `@AGENTS.md`, le hook enterprise-context, les hooks officiels, les règles de permissions. Ne pas ajouter un deuxième routeur GStack maison. Si l'outil team-init a remplacé un fichier, fusionner les entrées JSON sans écraser les autres handlers. Utiliser le hook `check-gstack` réellement généré (nom/extension selon version) et sa configuration officielle.

## C. Spec Kit (spécifications versionnées)

Références https://github.github.com/spec-kit/installation.html et https://github.github.com/spec-kit/integrations/claude.html. Installer la version stable officielle choisie et enregistrer sa provenance. Exemple documenté :

```bash
# Remplacer vX.Y.Z par la release stable officielle choisie.
uv tool install specify-cli --from 'git+https://github.com/github/spec-kit.git@vX.Y.Z'
specify version
# Dans le dépôt du starter, après backup/commit et revue des options :
specify init --here --force --non-interactive --integration claude --integration-options="--events false"
```

Si `specify` existe, ne pas le réinstaller automatiquement ; contrôler version et provenance. `--force` signifie fusion dans un dossier non vide : uniquement après sauvegarde et vérification du diff. La désactivation des événements d'intégration est volontaire pour éviter les dispatchs parallèles ; garder les skills modèle-invocables pour orchestrer le cycle automatiquement. Ne pas activer d'extensions supplémentaires à l'aveugle. Vérifier les skills `.claude/skills/speckit-*`, leur contenu et les règles de résolution de feature active (`.specify/feature.json` ou mécanisme de la version). Ne pas supposer que changer de branche suffit. L'agent doit invoquer réellement la constitution Spec Kit à partir de `constitution.md` ; la relire, vérifier qu'elle reflète le profil Entreprise et qu'elle ne génère pas une deuxième politique divergente.

## D. Preuves et test d'intégration dans Claude

Redémarrer une session si nécessaire. Utiliser `/memory`, `/hooks`, `/permissions` et le catalogue de skills ; si un nom change, mettre à jour la carte dans AGENTS.md sans inventer un alias. Exécuter le contrôle Python et le test de hook local. Vérifier dans un dépôt/compte de test, sans données client :

- prompt français « J'ai un bug : ... » → routage pertinent, invocation investigate (sur bug fictif ou exercice read-only autorisé) ; prompt de cadrage → office-hours ; demande de revue → review ; prompt explicite de spécification → Spec Kit ; question simple → exception annoncée. Enregistrer les résultats réels, ne pas créer de feature métier fictive dans le dépôt final.
- le hook contextuel injecte son rappel ; le routeur officiel injecte son conseil ; vérifier effectivement l'appel Skill. Le hook required bloque les appels de skills lorsque l'installation manque, **pas l'ensemble des écritures**. Tester l'absence dans un environnement isolé selon le fonctionnement réel ; ne pas déplacer l'installation globale de travail. Vérifier que l'échec du hook ne passe pas silencieusement. La CI/les droits distants restent la barrière de livraison.
- accès aux fichiers secrets refusé par les outils de fichier ; vérifier que le shell et le sandbox ne permettent pas un accès non voulu. Les règles Read ne sont pas une frontière contre toutes les lectures shell ; isoler le workspace, ne pas monter les secrets et activer sandbox/permissions appropriés à l'OS et aux règles de l'entreprise.
- un `ship` ne pousse/merge/déploie pas sans accord ; vérifier la configuration et utiliser des simulations locales non destructives. Ne pas invoquer un skill potentiellement déployant pour un test non autorisé.

Renseigner `docs/quality/bootstrap-report.md` et `starter.project.json`. Une fois le bootstrap prêt, attendre la description du produit. Aucun choix de métier, aucun pipeline prod ni aucun dépôt distant créé automatiquement.
