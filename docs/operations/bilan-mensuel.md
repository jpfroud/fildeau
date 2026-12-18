# Bilan mensuel d'exploitation (D-115, D-126)

Chaque mois, un bilan en français simple du fonctionnement du dev partagé : pannes et alertes, mises en ligne, sécurité, sauvegardes, coûts, et ce qui reste à faire. Il est écrit dans la fiche « Exploitation » du dossier Drive privé, onglet « Bilans mensuels », un sous-onglet par mois. **Jamais dans ce dépôt public** : ni ticket, ni PR, ni commentaire, ni résumé de run.

## Qui l'écrit, et quand

- **Une tâche planifiée de Claude dans le cloud** (D-126), le 1er de chaque mois à 8 h, heure suisse, pour le mois écoulé. Elle ne dépend pas du poste de JP. Elle lit Gmail (alertes de Healthchecks) et l'API publique de GitHub, sans jeton, puis écrit avec Google Docs : connecteurs du compte claude.ai de JP. Aucun secret, aucun accès au serveur, aucun clone du dépôt.
- **Secours** : la même consigne en tâche planifiée de l'application Claude sur le poste de JP. Elle ne tourne que si le poste est allumé et l'application ouverte ; un mois manqué est rattrapé au lancement suivant (moins de 7 jours de retard).
- **Création** de l'une ou de l'autre par Claude, **avec l'accord de JP**. La fiche et l'onglet « Bilans mensuels » sont désignés par leurs identifiants Google, notés dans la note privée de création, jamais ici.

Réglages de la tâche du cloud : environnement « Default » (cloud d'Anthropic), modèle Sonnet, `CRON_TZ=Europe/Zurich 0 8 1 * *`, sans dépôt, connecteurs du compte (Gmail, Google Drive, Google Docs). Secours : `create_scheduled_task` de l'application, `0 8 1 * *` (heure du poste), même consigne.

## Essai du 18.12.2026

Bilan d'essai écrit par Claude avec la méthode ci-dessous, à la main, sans tâche planifiée : sous-onglet « Décembre 2026 (essai) », période du 1er au 18 décembre. Chiffres pris dans Gmail et l'API publique de GitHub, recoupés ; onglet créé puis rempli sans lire le reste de la fiche (elle contient l'adresse du serveur). L'essai sert aussi de répétition à vide du secours : même consigne, même poste.

## Consigne de la tâche

Texte à donner tel quel ; remplacer les deux identifiants entre chevrons.

```text
Tu écris le bilan mensuel d'exploitation de Fildeau, application web de gestion d'une entreprise de sanitaire. Son serveur de développement partagé contient des données réelles. Le code est dans le dépôt GitHub public jpfroud/fildeau.

Période : le mois civil qui vient de se terminer, en heure suisse (lancé le 1er février 2027 : bilan de janvier 2027). Ci-dessous, DEBUT et FIN sont le premier et le dernier jour de ce mois (AAAA-MM-JJ), SUIVANT le premier jour du mois suivant.

Règles absolues :
- Tu écris seulement dans la fiche Google Docs indiquée à l'étape 6, dans un nouvel onglet. Rien d'autre : pas de commit, de ticket, de PR ni de commentaire sur GitHub, pas d'e-mail envoyé, pas de partage de fichier.
- N'utilise jamais read_doc sur cette fiche : elle contient l'adresse du serveur, et tu n'en as pas besoin.
- Le bilan ne contient jamais de nom de serveur, d'adresse IP, d'adresse e-mail, de nom de client ni de donnée réelle. Les e-mails d'alerte contiennent l'adresse IP du serveur : ne recopie jamais leur texte.
- Chaque chiffre vient d'une source lue pendant cette exécution. Une source qui ne répond pas : écris « non vérifié » pour ce point, sans deviner.

1. Alertes (Gmail). Cherche from:healthchecks.io after:DEBUT before:SUIVANT (dates au format AAAA/MM/JJ). L'objet dit « DOWN » ou « UP » et le contrôle : « Fildeau sauvegarde » (sauvegarde de la nuit, copie hors du serveur, test de restauration du dimanche) ou « Fildeau application » (site injoignable, ou motif écrit dans le texte du signal : disque rempli, certificat bientôt expiré, erreurs répétées du serveur, contrôle de sécurité quotidien manquant). Un essai voulu se reconnaît au texte du signal qui commence par « ESSAI (aucune panne) ». Pour chaque alerte réelle : date, contrôle, durée jusqu'au « UP », motif en quelques mots de toi.

2. Mises en ligne (GitHub). curl -s "https://api.github.com/repos/jpfroud/fildeau/actions/workflows/deploy.yml/runs?per_page=100&created=DEBUT..FIN" : compte les runs « success » et « failure » (ignore « skipped » : CI sans mise en ligne). Événement « workflow_run » : automatique ; « workflow_dispatch » : bouton.

3. Contrôle de sécurité quotidien (GitHub). curl -s "https://api.github.com/repos/jpfroud/fildeau/actions/workflows/ci.yml/runs?event=schedule&branch=main&per_page=100&created=DEBUT..FIN". Un jour (date UTC de created_at) est couvert si un run de ce jour a réussi, ou si son job « build » a réussi (https://api.github.com/repos/jpfroud/fildeau/actions/runs/ID/jobs). Donne les jours couverts sur les jours du mois et les jours manquants. Si des runs ont échoué sur un autre job, dis-le en une phrase.

4. Mises à jour et code (GitHub).
   - PR fusionnées : https://api.github.com/search/issues?q=repo:jpfroud/fildeau+is:pr+is:merged+merged:DEBUT..FIN (total_count).
   - Mises à jour des dépendances (Dependabot) : même recherche avec +author:app/dependabot ; en attente : q=repo:jpfroud/fildeau+is:pr+is:open+author:app/dependabot.
   - Analyse du code (CodeQL) : dernier run de la CI sur main (https://api.github.com/repos/jpfroud/fildeau/actions/workflows/ci.yml/runs?branch=main&event=push&per_page=1, puis ses jobs) ; dans les jobs dont le nom commence par « codeql », l'étape « Seuil (aucune alerte), tableau dans le résumé du job » : réussie, aucune alerte ; en échec, alerte à traiter (« À faire ») ; absente, « non vérifié ».

5. Coûts. Lis https://docs.github.com/en/billing/concepts/product-billing/github-packages. Si le stockage des images de conteneur y est toujours dit gratuit (« currently free »), écris « aucun coût ; rien n'a été supprimé ». Sinon, dans « À faire » : « GitHub annonce une facturation du registre des images : appliquer, avec l'accord de JP, la procédure du runbook (section Registre des images) ».

Si curl est refusé (réseau), utilise l'outil WebFetch sur les mêmes adresses ; si rien ne marche, « non vérifié » pour les points GitHub.

6. Écris le bilan.
   a. update_doc sur la fiche <identifiant de la fiche>, une seule requête : {"addDocumentTab": {"tabProperties": {"title": "<Mois> <année>", "parentTabId": "<identifiant de l'onglet Bilans mensuels>"}}}. La réponse donne l'identifiant du nouvel onglet et un requiredRevisionId.
   b. Le nouvel onglet contient un seul paragraphe vide. Construis le texte complet (paragraphes séparés par un retour à la ligne, sans retour final) et insère-le à l'index 1 de cet onglet (insertText, location {index: 1, tabId}). Avec un petit script Python, calcule la plage de chaque paragraphe : il commence où finit le précédent (le premier à 1) et occupe sa longueur en unités UTF-16 plus 1. Dans le même appel, après l'insertion, sur des plages qui s'arrêtent avant le retour à la ligne du paragraphe (fin - 1), toutes avec ce tabId : updateParagraphStyle HEADING_1 pour le titre et HEADING_2 pour chaque titre de section (fields "namedStyleType") ; createParagraphBullets BULLET_DISC_CIRCLE_SQUARE sur chaque liste ; spaceBelow de 8 PT (fields "spaceBelow") sous chaque paragraphe de texte et sous le dernier point de chaque liste. writeControl : {"requiredRevisionId": celui de l'étape a}. Si la révision est refusée, renvoie le même appel sans writeControl : l'onglet est neuf, les positions restent justes.

Contenu, dans cet ordre :
- titre « Bilan de <mois> <année> » ;
- une phrase : période couverte et date d'écriture ;
- « En bref » : la conclusion d'abord, en deux ou trois phrases (tout va bien, ou ce qui demande une action) ;
- « Pannes et alertes », « Mises en ligne », « Sécurité », « Sauvegardes » (aucune alerte « Fildeau sauvegarde » : sauvegardes, copie et tests de restauration réussis), « Coûts » : quelques points courts avec les chiffres ;
- « À faire » : ce que JP ou Claude doivent faire, ou « Rien. ».
Français simple, phrases courtes, dates au format JJ.MM.AAAA, sans jargon (« contrôle de sécurité quotidien », pas « scan Trivy »).

7. Termine par une ligne : « Bilan de <mois> <année> écrit », ou ce qui a échoué. Ne publie rien d'autre.
```

## Vérifier

- Le 1er du mois, après 9 h : un nouveau sous-onglet sous « Bilans mensuels ».
- Sinon, la tâche n'a pas tourné ou a échoué : Claude lit ses exécutions (`RemoteTrigger`, `list_runs` puis `get_run_log`) et lance le secours si besoin.
- Un nom de serveur ou une adresse IP dans un bilan : les retirer de la fiche et corriger la consigne.
- Une tâche relancée à la main pour le même mois ajoute un second sous-onglet : supprimer l'un des deux dans la fiche.
