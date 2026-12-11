# Threat model — à remplir avant données réelles

Statut : brouillon générique, aucun contrôle produit validé. Responsable / date / version : à définir.

## Actifs, acteurs et frontières

Décrire données, classification, utilisateurs, administrateurs, systèmes tiers, environnements, accès agents IA, flux, points d'entrée/sortie et frontières de confiance. Diagramme des flux à joindre. Identifier secrets et destinations externes. Ne pas mettre de données réelles dans ce document.

| ID | Actif / flux | Menace | Scénario / conséquence | Probabilité/impact | Contrôle + test | Risque résiduel / owner |
|---|---|---|---|---|---|---|
| TM-001 | À définir | Accès à un objet non autorisé | À détailler | À évaluer | Test négatif serveur | À définir |
| TM-002 | À définir | Fuite via logs / agent / intégration | À détailler | À évaluer | Contrôle de minimisation et egress | À définir |
| TM-003 | Build | Compromission d'une dépendance ou CI | À détailler | À évaluer | Scan, lockfile, provenance | À définir |

Évaluer aussi STRIDE (usurpation, altération, répudiation, divulgation, déni de service, élévation), disponibilité, confidentialité, intégrité, enjeux de données et défaillances métier. Rouvrir à chaque changement significatif de flux, droits, stockage ou intégration. Prioriser et obtenir validation des risques résiduels avant mise en service.
