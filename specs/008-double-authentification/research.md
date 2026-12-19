# Research: Double authentification

Choix techniques du lot T2, faits le 18.12.2026 sans attendre de réponse (consigne de JP) ; décisions D-160 à D-169. Sources consultées : métadonnées et attestations de provenance de PyPI (lues le 18.12.2026), code des versions installées (pyotp 2.12.5, ReportLab 5.1.3), journal des changements de pyotp, OWASP ASVS 4.0.3 (V2.6, V2.8) et NIST SP 800-63B d'après leur contenu connu de l'agent (non relus en ligne pour ce lot).

## R1. Bibliothèques (D-160)

- **Décision** : `pyotp` 2.12.5 pour les codes TOTP ; `cryptography` 51.0.1 pour le chiffrement ; encodeur QR de ReportLab (5.1.3, déjà une dépendance) pour le code QR.
- **Vérifications** :
  - pyotp : licence MIT (fichier de licence de la roue) ; aucune dépendance ; publié depuis le dépôt `pyauth/pyotp` par son workflow `release.yml` (attestations de provenance PyPI de la roue et des sources) ; série de versions de durcissement en novembre et décembre 2026 (secrets d'au moins 112 bits par défaut, période de 120 s au plus, `verify_and_get_timecode` pour refuser le rejeu, comparaison bornée contre CVE-2026-3276, encodage du nom dans l'adresse `otpauth`) ; 2.12.5 les contient toutes.
  - cryptography : Apache-2.0 ou BSD-3-Clause ; projet PyCA ; roues publiées par `pyca/cryptography` (`pypi-publish.yml`, attestations) ; dépend de `cffi`, déjà présent ; module compilé (`_rust.abi3.so`) chargé par le test de fumée de l'image.
  - ReportLab : déjà vérifié et épinglé (rapport PDF, L5) ; son encodeur QR (`reportlab.graphics.barcode.qrencoder`) est celui de son widget QR.
  - Toutes : épinglées par `uv.lock` avec leurs empreintes ; `pip-audit` (CI, toutes les dépendances verrouillées) et Trivy (image) les contrôlent ; Dependabot propose les mises à jour.
- **Alternatives écartées** :
  - django-otp 1.8.1 (Unlicense) : cadre complet, mais secrets et codes de secours gardés en clair dans ses modèles ; il aurait fallu écrire nos propres modèles autour, sans rien gagner sur l'algorithme.
  - django-two-factor-auth : parcours complet mais lourd (formtools, numéros de téléphone en option), gabarits et vue de connexion à remplacer, ce qui aurait contourné les limites et le cookie d'appareil de T111.
  - segno (BSD) pour le code QR : excellent, mais une dépendance de plus sans attestation de provenance, alors que ReportLab encode déjà les codes QR.
  - Code maison : interdit pour un facteur d'authentification (`docs/security/policy.md`).

## R2. Clé de chiffrement dérivée de la clé secrète Django (D-161)

- **Décision** : `HKDF(SHA-256, 32 octets, sel vide, info="fildeau/two-factor/totp-secret/v1")` appliqué à `SECRET_KEY` → clé Fernet (AES-128-CBC et HMAC-SHA256, jeton versionné) ; clés Fernet essayées dans l'ordre, celle de `SECRET_KEY` puis celles de `SECRET_KEY_FALLBACKS` (une liste plutôt que `MultiFernet`, qui ne dit pas quelle clé a lu le secret) ; un secret relu avec une ancienne clé est rechiffré avec la courante.
- **Pourquoi** : aucun nouveau secret à créer ni à sauvegarder pour JP (consigne) ; la clé n'est jamais dans la base ni dans ses copies : une sauvegarde, un export ou une injection SQL ne livrent pas de quoi fabriquer des codes (ASVS 2.8.2). HKDF sépare les usages (chiffrement, empreinte des codes de secours, signatures de Django) : la clé dérivée ne révèle pas `SECRET_KEY`.
- **Conséquence** : changer `DJANGO_SECRET_KEY` sans garder l'ancienne rend les secrets et les codes de secours illisibles (chaque compte serait à réinitialiser). Procédure : garder l'ancienne dans `DJANGO_SECRET_KEY_FALLBACKS` (lue par `settings.py`, passée par `deploy/compose.yaml`, vide d'habitude, effective sur le serveur après l'étape `files`) le temps que chacun se reconnecte (runbook, « Secrets »).
- **Alternatives** : secret dédié dans `config/.env` (nouveau secret pour JP, écarté par la consigne) ; secrets en clair (écarté, ASVS 2.8.2).

## R3. Codes de secours (D-163)

- **Décision** : 10 codes de 10 caractères tirés par `secrets` dans `23456789ABCDEFGHJKMNPQRSTVWXYZ` (30 caractères, sans 0, O, 1, I, L, U ; 49 bits), affichés `XXXXX-XXXXX` ; gardés en `HMAC-SHA256(clé dérivée « recovery-code/v1 », sel + code)` avec un sel aléatoire de 128 bits par code ; usage unique par mise à jour conditionnelle.
- **Pourquoi** : ASVS 2.6.2 demande 112 bits ou une empreinte salée ; l'empreinte dépend en plus d'une clé hors de la base : une copie de la base ne permet pas de les retrouver par force brute. 10 caractères restent faciles à recopier ; les limites d'essais rendent la force brute en ligne inutile.

## R4. Code TOTP et rejeu (D-169)

- **Décision** : HMAC-SHA1, 6 chiffres, 30 s (les seuls réglages lus par toutes les applications) ; secret de 160 bits (`secrets.token_bytes(20)`, recommandation de la RFC 4226) ; tolérance d'une période de chaque côté ; dernière période acceptée gardée par compte, toute période inférieure ou égale refusée (ASVS 2.8.4). HMAC-SHA1 reste admis pour les HMAC et les OTP (NIST).

## R5. Code QR affiché par le serveur (D-169)

- **Décision** : matrice de ReportLab rendue en SVG intégré dans la page (fond blanc, marge de 4 modules, un seul `path`), sans `style` : compatible avec la CSP stricte (`style-src 'self'`), sans requête de plus ni service externe. Alternatives textuelles : clé groupée par 4 caractères et lien `otpauth://` (application sur le même téléphone, lecteur d'écran).
- **Vérification** : un code QR produit par ce module est décodé par un décodeur indépendant (zxing-cpp, dans un conteneur jetable, hors du projet) et redonne exactement l'adresse `otpauth://` (preuve dans `current.md`).

## R6. Délai, rappel et refus (D-162)

- **Décision** : date limite fixée à la première connexion par mot de passe d'un compte du bureau sans application ; rappel à la connexion puis une fois par jour ; refus des nouvelles connexions après la date ; une session ouverte pendant le délai ne sert plus qu'à l'activation après la date. Pas de page imposée pendant le délai : les parcours existants (et leurs tests) restent identiques.
- **Limites acceptées** : un compte du bureau jamais connecté depuis la mise en ligne n'a pas encore de date limite (la Direction voit l'état dans la liste des comptes et désactive les comptes inutilisés) ; les sessions ouvertes avant la mise en ligne continuent, leur délai partant de leur première requête (converge : une session vit jusqu'à 30 jours après la connexion, sans rappel sinon) ; la Direction peut les fermer pour imposer la double authentification tout de suite.

## R7. Limites d'essais (D-165)

- **Décision** : par compte (ligne verrouillée), tous appareils et adresses confondus : 5 codes faux libres, puis attente de 15 minutes × 2^(n − 5) après le dernier, 24 heures au plus ; remise à zéro par un code juste ou une réinitialisation. Au plus 11 codes examinés les premières 24 heures, puis 1 par jour (environ 3 chances sur un million par essai avec la tolérance) ; une personne qui se trompe 5 fois attend 15 minutes, comme pour le mot de passe. Les limites du mot de passe (django-axes et T111) restent devant.
- **Alternative** : verrou définitif après N codes faux (déni de service trop facile, et la Direction aurait à intervenir à chaque fois).

## R8. Appareil reconnu (D-164)

- **Décision** : cookie `fildeau_2fa_appareil`, signé (`django.core.signing`, sel propre), `HttpOnly`, `Secure`, `SameSite=Lax`, chemin `/connexion/`, 30 jours ; contenu : [identifiant interne, date] pour 5 comptes au plus (poste partagé). Valable seulement si la date est postérieure à l'activation de l'application et à `sessions_revoked_at` du compte, et si le compte est actif. Aucune table : rien à purger ; la révocation passe par ces dates.
- **Limite acceptée** : un cookie copié depuis le navigateur dispense du code son détenteur pendant 30 jours au plus (le mot de passe reste demandé) ; la fermeture des sessions par la Direction l'annule.
