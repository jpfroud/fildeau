# Research: Bons régie et demandes reçues

Choix faits sans attendre (consigne du 18.12.2026), consignés en décisions proposées D-170 à D-179.

## R1. Bibliothèque de lecture des PDF (D-170)

- **Retenu** : `pypdf` 7.3.1 (py-pdf, licence BSD-3-Clause, écrite en Python, publiée régulièrement, sans dépendance obligatoire). Elle est déjà épinglée dans `uv.lock` avec ses empreintes et contrôlée par `pip-audit` (tests des exports PDF) ; elle passe des dépendances de développement à celles de l'application, à la même version.
- Écrite en Python : ses défauts connus sont des boucles, de la mémoire ou des exceptions, pas des corruptions de mémoire. Elle a ses propres plafonds de décompression (75 Mo par flux), abaissés à 20 Mo dans le lecteur isolé (R2).
- PDF chiffré : pypdf ne déchiffre l'AES qu'avec `cryptography` ; un PDF chiffré sans mot de passe d'ouverture est essayé avec un mot de passe vide, sinon « illisible ». Aucune dépendance ajoutée pour cela : `cryptography` arrive avec le lot T2 (déjà sur `main`), donc après la fusion de `main` dans la branche, les PDF chiffrés en AES sans mot de passe d'ouverture deviennent lisibles ; avant, ils sont reçus « illisibles », sans jamais bloquer (revue technique du plan).
- **Écartés** : PyMuPDF (licence AGPL, code C) ; Poppler `pdftotext` (programme C à ajouter à l'image distroless) ; pdfminer.six et pdfplumber (meilleure mise en page, mais dépendances nouvelles et plus lourdes, pour un gain inutile ici : on cherche un nom, une référence et une adresse) ; reconnaissance de texte des photos (D-097).

## R2. Lecture isolée et bornée (D-170)

Le texte d'un PDF reçu (dépôt ou e-mail) est lu hors du processus web :

- `subprocess.run([sys.executable, "-I", "-B", <apps/intake/pdftext.py>], input=pdf, capture_output=True, timeout=15, env={})` : Python isolé (ni variables `PYTHON*`, ni dossier courant dans le chemin), aucune variable d'environnement transmise (ni clé, ni mot de passe de base), aucun shell, aucun `preexec_fn` (gunicorn a plusieurs fils).
- Le script se limite lui-même avant toute lecture : mémoire adressable 768 Mo (`RLIMIT_AS`), 10 s de processeur (`RLIMIT_CPU`), aucun fichier écrit (`RLIMIT_FSIZE` 0), pas de fichier `core` ; `oom_score_adj` à 1000 (premier tué si la mémoire du conteneur manque). Il lit au plus 5 pages, coupe le texte à 50 000 caractères et renvoie un JSON.
- Un seul décodage lourd à la fois dans le conteneur : même tour que les photos (`apps/interventions/photos.py`, sémaphore et verrou de fichier dans `/tmp`). Au dépôt, 20 s de lecture au plus pour tout l'envoi : au-delà, les PDF restants sont reçus « non lus ».
- **Écartés** : lecture dans le processus web (aucune limite de temps possible dans un fil, mémoire partagée avec l'application) ; service de lecture permanent (un conteneur de plus à exploiter).

## R3. Relève IMAP (D-171, D-179)

- Bibliothèque standard : `imaplib.IMAP4_SSL` avec `ssl.create_default_context()` (certificat et nom vérifiés), délai réseau de 30 s, `LOGIN`. Aucune bibliothèque ajoutée (`imap-tools` écartée).
- Lecture seule : `SELECT` en mode `readonly` (commande `EXAMINE`) et `BODY.PEEK[]` : aucun e-mail n'est marqué lu, déplacé ni effacé. Le bureau garde la boîte telle quelle dans sa messagerie.
- Suivi : UIDVALIDITY et dernier UID relevé, notés dans la base après chaque e-mail. Premier passage ou boîte recréée (UIDVALIDITY changé) : e-mails des 30 derniers jours (`SEARCH SINCE`) ; la clé de chaque e-mail (empreinte du `Message-ID`, à défaut de UIDVALIDITY et UID) empêche tout doublon (FR-006).
- E-mail qui fait échouer la relève (« e-mail poison ») : son UID et le nombre d'essais sont notés avant sa lecture. Un e-mail que Fildeau ne sait pas lire, ou que la boîte refuse alors qu'elle donne le suivant, devient tout de suite une ligne « à lire dans la boîte des bons » et la même relève continue : les suivants n'attendent pas (D-553). Une panne (réseau, boîte, disque, base, serveur occupé) arrête la relève sans avancer (l'e-mail est relu au passage suivant) ; au troisième essai manqué (panne ou processus tué), il devient la même ligne et la relève passe au suivant (revue technique du plan, R4).
- Bornes : 50 e-mails par passage, 300 par jour, 200 s par passage, 30 Mo par e-mail (taille `RFC822.SIZE` lue d'abord).
- Toutes les 5 minutes par un minuteur systemd qui lance la relève dans un conteneur éphémère de la version en service (`compose run`), comme la purge de nuit. **Écartés** : service permanent avec `IDLE` (un conteneur de plus, à remplacer à chaque mise en ligne, D-071), tâche dans le processus web (plusieurs processus gunicorn, aucune garantie), `cron` (absent de l'image distroless). POP3 écarté (pas de lecture seule fiable ni de suivi par numéro).

## R4. Lecture des e-mails (D-172)

- Analyse par `email.parser.BytesParser(policy=compat32)` : l'analyseur historique, simple et sans les coûts de l'analyseur moderne sur des en-têtes piégés. Chaque en-tête gardé (`From`, `Subject`, `Date`, `Message-ID`) est coupé à 2 000 caractères avant décodage (RFC 2047), puis nettoyé (caractères de contrôle retirés) et coupé à sa longueur de colonne. Une adresse invalide reste vide ; une date invalide ou peu plausible (avant le 1.1.2000, ou plus d'un jour après la relève) aussi : la fiche dit « Date inconnue », et la date de réception sert alors (D-553).
- Pièces jointes : parcours de 200 parties au plus, messages transférés en pièce jointe compris ; PDF et images (JPEG, PNG, WebP), reconnus sur leur contenu ; images de moins de 15 ko ignorées (logos de signature) ; HEIC et autres types : raison de la ligne sans fichier. Le nom du fichier n'est qu'affiché, assaini ; l'extension vient du contenu.
- Le corps du message n'est jamais enregistré ni journalisé ; il ne vit que dans la mémoire du processus de la relève.
- Un expéditeur peut être falsifié : il ne sert qu'à proposer une régie, toujours vérifiée par le bureau ; aucun droit n'en dépend.

## R5. Propositions (D-173)

- Régie : expéditeur retenu (sauf s'il a déjà servi pour deux régies différentes : adresse de transfert du client, par exemple), puis même adresse e-mail qu'une régie du répertoire, puis même domaine (hors messageries publiques : gmail.com, bluewin.ch, hotmail.com, outlook.com, icloud.com, gmx.ch, yahoo.com, sunrise.ch, hispeed.ch, protonmail.com, etc.), puis nom normalisé d'une régie trouvé dans le texte (le plus long, 4 caractères au moins).
- Référence : expressions régulières après « bon de travail », « ordre de travail », « bon n° », « n° de bon », « référence », « réf. », « commande n° », « BT » ; jeton de 3 à 30 caractères avec au moins un chiffre.
- Adresse suisse : « <type de voie> <nom> <numéro> », puis NPA (4 chiffres, 1000 à 9999) et localité sur la même ligne ou la suivante ; d'abord près des mots « immeuble », « adresse », « lieu », « objet », « concerne », « bâtiment », « logement », « appartement » ; jamais l'adresse de la régie proposée. Immeuble connu : même clé normalisée (`normalize.building_key`).
- Mesure : tests sur des bons fictifs de formes variées (tableau, texte libre, en-tête de régie, adresse sur deux lignes, sans adresse) ; le bureau corrige toujours dans le formulaire.

## R6. Activation, mot de passe, Microsoft 365 (D-178)

- `fildeau intake-setup --address … --server … [--port 993]` sur le serveur, par JP : mot de passe saisi sans écho (`getpass`), essayé par `intake_fetch --check` (connexion et ouverture de la boîte en lecture seule) avant d'être enregistré dans `/srv/fildeau/config/intake.env` (0600, compte deploy). Même modèle que `monitor-setup` et `offsite-setup`.
- Transmission : `fildeau intake-fetch` place les valeurs dans l'environnement du seul processus `docker compose run` et les nomme par `-e NOM` sans valeur : elles n'apparaissent dans aucun argument de commande (visible par `ps`) ni dans `deploy/compose.yaml`. Les conteneurs de l'application web ne les reçoivent jamais.
- Erreurs : codes simples (`auth`, `connection`, `certificate`, `limit`, `other`) dans `MailboxState` et la sortie ; jamais le texte du serveur, qui peut répéter l'identifiant.
- **Microsoft 365** : Microsoft a retiré la connexion IMAP par mot de passe à Exchange Online ; il faut OAuth 2.0 (`AUTHENTICATE XOAUTH2`), avec une application inscrite dans l'annuaire du client par son administrateur, la permission `IMAP.AccessAsApp` et l'accès à la boîte donné dans Exchange. Le code serait court (jeton demandé par `urllib`), mais l'inscription demande l'administrateur du client et ne peut pas être essayée sans son compte : **non construit**, inscrit en suite (« Suites » de la spec). Une boîte chez un autre hébergeur (mot de passe ou mot de passe d'application) marche dès maintenant.

## R7. Menu, onglets et purge (D-175, D-177)

- Pastille du menu : nombre de bons à traiter (D-097), calculé paresseusement par un processeur de contexte de `intake`, pour le bureau seulement (une requête de comptage indexée).
- Le nombre de demandes à planifier (D-144) passe dans l'onglet « À planifier » ; « Bons reçus » montre aussi le sien. `section_tabs` lit ces nombres dans le contexte, sans importer `intake`.
- Purge : la commande de nuit `purge_expired` (avant la sauvegarde) appelle la méthode `purge_expired()` de chaque application qui en a une ; `apps.core` n'importe pas `apps.intake` (`tests/test_boundaries.py`).
