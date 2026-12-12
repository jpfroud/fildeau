# ADR-0003 — Rapport PDF : ReportLab et police embarquée, sans bibliothèque système

Statut : proposé (D-052)
Date : 2026-12-12 ; auteur : Claude (session de la livraison L5, sur délégation de JP : « fais les choix recommandés ») ; validateur : à compléter (JP)

## Contexte et contraintes

L5 produit le rapport PDF d'une intervention (FR-049, US6-2) : nom et logo de l'entreprise, numéro, demandeur, lieu, description, heures, matériel, compte rendu et photos, sans prix. Le plan prévoyait WeasyPrint et ses bibliothèques système dans l'image.

Depuis la PR 9 (T112), l'image d'exécution est minimale : base distroless Debian 13, sans shell ni gestionnaire de paquets ; les bibliothèques nécessaires y sont copiées une à une avec leur fiche dpkg. Le contrôle Trivy de la CI bloque toute faille élevée ou critique, **même sans correctif** (plus de `--ignore-unfixed`) : JP a choisi en T112 de ne pas avoir d'exceptions à accepter.

Exigences du rapport : accents et caractères suisses justes (noms de régies, de rues, de locataires et d'intervenants : é, è, à, ä, ö, ü, ç, « », ’, mais aussi č, ć, ł, ş…), photos incluses, mémoire raisonnable (3 processus × 4 fils sur un petit serveur), test de fumée de l'image qui produit un vrai PDF.

## Options et compromis (coût, exploitation, sécurité, réversibilité)

- **WeasyPrint** (HTML et CSS vers PDF) : très bon rendu, gabarits HTML. Il lui faut Pango, HarfBuzz, fontconfig, FreeType, GLib et des polices. Essai jetable le 12.12.2026 (image `python:3.14-slim-trixie` de la CI, paquets de la documentation de WeasyPrint pour Debian, `--no-install-recommends`) : **20 paquets système de plus**, dont `libexpat1` (dépendance de fontconfig) avec **5 failles élevées sans correctif** selon Trivy 0.77.0 (base du jour) ; la CI serait bloquée aujourd'hui et le resterait à chaque nouvelle faille sans correctif de cette pile. Il faudrait aussi copier ces bibliothèques dans l'image distroless, à la main, et la mise en page HTML consomme beaucoup de mémoire avec des photos → écarté.
- **fpdf2** (pur Python, LGPL-3.0) : simple, pas de langage de balises par défaut. API de bas niveau pour un document qui s'écoule sur plusieurs pages (tableaux, grille de photos) ; licence plus contraignante que BSD → écarté de peu.
- **ReportLab** (pur Python, BSD, maintenu depuis 2000, version 5.1.3) : mise en page par blocs (paragraphes, tableaux qui se poursuivent sur la page suivante avec leurs en-têtes, images), polices TrueType embarquées par sous-ensembles, Pillow (déjà dans l'image) pour les images. Risque connu : les paragraphes acceptent un petit langage de balises (failles passées CVE-2019-17626 et CVE-2023-33733 venaient de l'évaluation d'attributs de ces balises) → aucune saisie n'y entre sans échappement.
- Polices : l'image distroless n'en a aucune, et les polices standard du PDF ne couvrent que le jeu Windows-1252 (ni č ni ł). Une police TrueType est donc embarquée. DejaVu Sans couvre le latin étendu, le grec et le cyrillique ; sa licence (Bitstream Vera, modifications DejaVu dans le domaine public) permet de la redistribuer et de l'embarquer.

## Décision et raisons

- ReportLab pour le PDF, openpyxl pour le tableur (prévu au plan, pur Python, MIT), aucun paquet système ajouté à l'image.
- Police DejaVu Sans, normale et grasse, copiée du paquet Debian `fonts-dejavu-core` 2.37-8 (fichiers vérifiés avec les sommes du paquet), avec sa licence et sa provenance, dans `apps/exports/fonts/` : la même police en test (Windows, CI) et dans l'image, sans dépendre des polices du système.
- Données du rapport lues d'abord (`apps/exports/report.py` : droits, lignes actives, photos visibles réduites), puis mise en page seule (`apps/exports/pdf.py`) : la mise en page se teste sans base, et le test de fumée de l'image l'appelle.
- Tout texte saisi passe par une seule fonction qui échappe `&`, `<` et `>`, normalise le texte (NFC) et ôte les caractères de contrôle ; les retours à la ligne deviennent des sauts de ligne. Aucun fichier ni adresse n'est jamais lu depuis un texte.
- Photos : décodées une à une, réduites à 1280 px et réenregistrées en JPEG pour le rapport (fichier léger à envoyer par e-mail, mémoire bornée).

## Conséquences, risques et mesures compensatoires

- Le rendu est construit en Python plutôt qu'en HTML : un changement de mise en page passe par `apps/exports/pdf.py` et ses tests.
- 1,4 Mo de police dans le dépôt (`*.ttf` marqué binaire). Mise à jour : recopier depuis le paquet Debian et noter la nouvelle version dans `apps/exports/fonts/README.md`.
- Un caractère absent de la police (un émoji, par exemple) s'affiche comme un carré vide, sans erreur.
- Nouvelles dépendances surveillées comme les autres : pip-audit (job `security`), Trivy sur l'image, Dependabot.

## Validation / preuve / mécanisme de rollback

Tests du rapport relus avec pypdf (texte, accents, images, absence des données de facturation, balises rendues telles quelles), E2E qui télécharge et relit le PDF, test de fumée de l'image qui produit un PDF avec police embarquée et photo JPEG, Trivy strict sur l'image. Retour arrière : version précédente par le bouton (aucune migration en L5) ; changer de bibliothèque ne touche que `apps/exports/pdf.py`.

## Liens vers specs et ADR associés

`specs/001-v1-intervention-complete/spec.md` (US6, FR-049), `plan.md` (L5), `tasks.md` (T162, T164, T166), `docs/project/decisions.md` (D-052, D-055), ADR-0001, ADR-0002, T112 (image minimale).
