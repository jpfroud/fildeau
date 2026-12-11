# Brief produit — Fildeau (nom de travail)

Statut : **brief public consolidé le 11.12.2026 ; premier incrément validé par JP le 11.12.2026 (`cadrage-v1.md`, D-001).** Le contexte métier détaillé (client, sources, citations, coûts) est dans le dossier Drive privé « Fildeau — documents métier » et n'est jamais copié dans ce dépôt public.

- **Problème et résultat attendu** : une PME de sanitaire et gaz reçoit ses demandes d'intervention par e-mail, téléphone, papier et messagerie ; des informations se perdent et des travaux risquent de ne pas être facturés. Résultat attendu : chaque intervention est suivie de la demande à la facturation ; la direction sait ce qui est à planifier, qui intervient, ce qui a été fait et ce qui reste à facturer.
- **Utilisateurs et rôles** : une dizaine d'utilisateurs internes — direction, secrétariat, techniciens ; sous-traitants ponctuels plus tard. Rôles V1 : Direction, Bureau, Technicien (`cadrage-v1.md` §3).
- **Parcours prioritaires et succès** : demande → planification → intervention sur téléphone → contrôle → référence de facture bexio → export. Succès : le moins d'opérations et le plus d'automatisme ; technicien autonome sans formation ; aucune intervention terminée oubliée dans « À facturer ».
- **Exigences fonctionnelles et non-objectifs** : voir `cadrage-v1.md` (besoins détaillés B-xx dans la discovery, sur le Drive privé). Non-objectifs V1 : devis, facturation et clients complets (restent dans bexio), signature, circuit d'urgence, chronométrage avancé, chantiers en phases, stocks, congés, récurrences, sous-traitants, géolocalisation, messagerie, tableaux, IA, marque blanche, applications natives, hors-ligne.
- **Données / confidentialité / localisation** : données personnelles de locataires et contacts de régies (nLPD suisse), photos de logements, heures des employés. Aucune donnée réelle dans Git, les tests ou les outils IA. Hébergement : VPS OVH en France (D-008).
- **Intégrations et outils existants** : bexio conservé (référence de facture saisie à la main en V1, API plus tard) ; e-mail ; tableur.
- **Exigences non fonctionnelles** : français ; utilisable au bureau (écran large) et sur téléphone ; simple et rapide ; HTTPS, authentification, droits côté serveur ; données du dev partagé durables dès le départ (sauvegardes, restauration vérifiée, migrations sûres) ; accessibilité de base (contraste, tailles tactiles).
- **Hébergement, budget, exploitation** : VPS OVH ; abonnement Claude pour le développement ; autres besoins dans `cadrage-v1.md` §9. Exploitation et maintenance par JP pendant le développement et le pilote, puis par le client assisté par IA (§8 du cadrage).
- **Alternatives et décision build/buy** : logiciels du marché comparés (détails sur le Drive privé). Décision de JP : application sur mesure, simple et ciblée (D-007).
- **Premier incrément et critères** : `cadrage-v1.md` §2–4 (CA-1 à CA-12).
- **Sources, dates et validateurs** : inventaire des sources sur le Drive privé. Validateur technique : JP ; validateur métier : le client.
- **Questions ouvertes** : `decisions.md`.
- **Vision à long terme (non engagée)** : proposer l'outil à d'autres entreprises du bâtiment avec leur logo et leurs couleurs.

Validation humaine : JP, 11.12.2026, cadrage V1 et stack (D-001, D-002) ; validation métier par le client à obtenir lors de la présentation de L1.
