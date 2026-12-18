# Research: Bon de travail signé

Choix techniques du lot F1, faits le 18.12.2026 sans attendre de réponse (consigne de JP : construire en autonomie) ; décisions D-190 à D-199, revue technique R1 à R10 dans `plan.md`. Sources : code du dépôt (lu), extraits de résultats de recherche web du 18.12.2026 (pages non relues en entier, contenu non fiable, cités pour mémoire).

## 1. Zone de signature sans bibliothèque (D-192)

- **Décision** : composant `core/signature.js` d'environ 150 lignes : `canvas` au rapport fixe 5:2 (`aspect-ratio`, hauteur jamais calculée par le script), événements de pointeur, segments droits à bouts ronds, dessin à l'échelle de `devicePixelRatio`, traits gardés en coordonnées normalisées et redessinés à chaque changement de taille, `touch-action: none` et écouteurs tactiles non passifs dans la zone seulement (R3), « Effacer ».
- **Pourquoi** : besoins réduits (un tracé lisible, pas de lissage par courbes) ; aucune dépendance à faire entrer, vérifier et suivre ; CSP stricte respectée (fichier statique, aucun style en ligne).
- **Pièges relevés** ([signature_pad, README](https://github.com/szimek/signature_pad/blob/master/README.md), [MDN, Pointer Events](https://developer.mozilla.org/en-US/docs/Web/API/Pointer_events/Using_Pointer_Events)) : une zone non mise à l'échelle de `devicePixelRatio` est floue ; changer la taille d'un `canvas` l'efface ; une hauteur calculée fait rétrécir la zone à chaque redimensionnement ; sans `touch-action: none` la page défile pendant le tracé ; sur iOS, Scribble et le défilement peuvent avaler des événements de pointeur (d'où R3).
- **Écarté** : signature_pad (MIT) : robuste et lissé, mais une dépendance JavaScript de plus pour un gain de rendu sans effet sur la preuve.

## 2. Traits reçus, image dessinée par le serveur (D-192)

- **Décision** : le téléphone envoie les traits (JSON borné) ; le serveur les lit strictement (R4) et dessine l'image avec Pillow (1000 × 400 réduite à 500 × 200, niveaux de gris, PNG optimisé) ; aucune image venue du téléphone n'est décodée ; seule l'image est gardée, avec son SHA-256 au journal (R16).
- **Pourquoi** : surface d'attaque réduite (pas de décodage d'image non fiable, pas de bombe de décompression) ; taille connue d'avance. Les sources sur la preuve des signatures conseillent de garder vecteurs, heure et empreinte ([Scriptel](https://scriptel.com/datasheets/Scriptel_Understanding_Biometrics_and_Electronic_Signature_Capture.pdf), [jSignature](https://app.unpkg.com/jsignature@2.1.3/files/README.md), [Fenwick](https://www.fenwick.com/insights/publications/using-e-signatures-in-court-the-value-of-an-audit-trail)) ; elles visent des tablettes qui mesurent aussi la pression et la vitesse. Nos traits n'ont que des points : ils n'ajoutent rien à la preuve, mais ils sont une copie réutilisable de la signature à toute taille. Avis extérieur de la revue (O6) : image seule, moins de données personnelles gardées.
- **Écarté** : image PNG envoyée en `data:` par le téléphone : à décoder et à valider, taille variable, rien de plus pour la preuve.

## 3. Passages en ajout seul (D-191)

- **Décision** : garde du modèle et du gestionnaire (`save`, `delete`, `update`, `delete` et `bulk_update` en masse refusés, sans exception) ; marque de correction calculée à la lecture, aucune colonne modifiable (R13) ; empreintes du texte du récapitulatif et de l'image au journal (R2) ; base en ajout seul avec D-070 (TODO D14).
- **Pourquoi** : la garantie forte est dans la base (déclencheur ou retrait des droits de modification) ([django-pgtrigger, cookbook](https://django-pgtrigger.readthedocs.io/en/4.8.0/cookbook/), [wefa, immutability](https://n-side-dev.github.io/wefa/django/api/nside_wefa.audit.immutability.html), [django-moo, AppendOnlyQuerySet](https://django-moo.readthedocs.io/en/latest/generated/moo.core.models.acl.AppendOnlyQuerySet.html)) ; mais un déclencheur passe par `RunSQL`, que la règle de D-071 compte comme destructif (`apps/core/migration_safety.py:15`), et le retrait des droits demande le rôle de migration séparé prévu par D-070.
- **Écarté** : django-pgtrigger (dépendance et `RunSQL`) ; aucune garde (la spec exige l'immuabilité, FR-015).

## 4. Empreinte du récapitulatif montré (D-193)

- **Décision** : SHA-256 du JSON canonique (clés triées, séparateurs sans espaces, UTF-8) de la partie attestée par le client (R20) ; recalculée sous le verrou à l'envoi ; différente : rien n'est enregistré. Le récapitulatif enregistré est le texte JSON exact, pas du `jsonb`, qui réordonne les clés et réécrit les nombres (R17).
- **Pourquoi** : même principe que l'empreinte du compte rendu (D-039, `apps/interventions/fieldwork.py:107-109`) ; protège contre une saisie d'un collègue ou une correction du bureau pendant la signature.

## 5. Dictée (D-198)

- **Décision** : aucune reconnaissance vocale dans l'application ; l'icône du micro rappelle la dictée du clavier du téléphone.
- **Pourquoi** : la reconnaissance du navigateur demande l'accès au micro (`Permissions-Policy: microphone=()`, `apps/core/middleware.py:15`) et envoie la voix à un service tiers ; la dictée du clavier d'iOS et d'Android fonctionne dans tout champ de texte.

## 6. PDF (D-195, R7)

- **Décision** : image lue dans la base et posée par ReportLab depuis les octets ; caractères absents de la police DejaVu remplacés par « ? » (contrôle par la table des caractères de la police) ; une image illisible laisse une mention.
- **Pourquoi** : le PDF ne passe jamais par une adresse (aucun droit à vérifier deux fois) ; un emoji de l'objet sortirait en carré vide.
