# Police du rapport PDF

DejaVu Sans, normale et grasse, embarquée dans chaque rapport PDF (ADR-0003, D-052) : accents
et caractères suisses justes, sans police installée sur le serveur (l'image n'en a aucune).

| Fichier | SHA-256 |
|---|---|
| `DejaVuSans.ttf` | `57f73e11f51999432bf7ab22ce55b6f945d5eca1bf824404cfa9ec2e3718c84e` |
| `DejaVuSans-Bold.ttf` | `a4c5bc453ca281d90ea079e596da7ae0dfeb5777497c29ec254e76d97ff6f890` |

Provenance : paquet Debian 13 `fonts-dejavu-core` 2.37-8 (`/usr/share/fonts/truetype/dejavu/`),
fichiers vérifiés avec les sommes du paquet le 12.12.2026. Licence : Bitstream Vera, les
modifications DejaVu sont dans le domaine public (`LICENSE`, à garder avec les polices).

Mise à jour : recopier les deux fichiers depuis le paquet Debian à jour, vérifier leurs sommes
avec celles du paquet (`/var/lib/dpkg/info/fonts-dejavu-core.md5sums`), puis mettre à jour ce
tableau et la version ci-dessus.
