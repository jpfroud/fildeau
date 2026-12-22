# Contrat de lecture : corps de l'e-mail et propositions (spéc. 026)

Contrat des fonctions pures que les essais exercent directement. Règles détaillées : `research.md` R1 à R5.

## `apps/intake/body.py`

| Fonction | Entrée | Sortie | Garanties |
|---|---|---|---|
| `body_of(message)` | message `email.message.Message` (relève, `compat32`) | `str` : texte du corps, 50 000 caractères au plus | 200 parties au plus ; `text/plain` avant `text/html` dans une alternative ; jamais une partie nommée ou jointe ; messages transférés compris ; aucune exception (texte vide en cas d'échec) ; aucun accès réseau. |
| `html_text(html)` | `str` HTML, lu jusqu'à 500 000 caractères | `str` texte | Scripts, styles, en-tête, modèles, SVG ignorés ; blocs en lignes ; cellules séparées ; entités converties ; aucune exception. |
| `clean(text, limit=5000)` | `str` | `(str, bool)` : texte, coupé ou non | Aucun caractère de contrôle, de format (bidirectionnel, largeur nulle), privé ou isolé ; une ligne vide au plus de suite ; coupé en fin de ligne si possible. |
| `message_part(text)` | `str` (texte gardé ou corps) | `str` | Sans lignes citées « > », sans ce qui suit « … a écrit : », « -- » ou la dernière formule de politesse suivie de 8 lignes au plus ; un message transféré n'est pas coupé. |

## `apps/intake/proposals.py`

| Fonction | Entrée | Sortie | Garanties |
|---|---|---|---|
| `contact_in(lines)` | lignes de `lines_of` | contact (nom, rôle, ligne) ou rien | Groupes par priorité (sur place, locataire, concierge) ; deux noms différents dans le groupe retenu : rien ; nom jamais vide ni mot vide. |
| `phones_in(lines, contact, requester)` | lignes, contact retenu ou rien, régie proposée ou rien | `str` (un ou deux numéros, « / ») ou `""` | Numéro bien formé, près du contact ou après un mot du téléphone qualifié ; jamais celui de la régie ni d'une ligne de régie, de bureau ou de fax ; plus de deux : rien. |
| `floor_in(lines)` | lignes | `str` ou `""` | Mot « étage » ou « rez-de-chaussée » requis ; deux étages différents : rien. |
| `problem_in(text)` | texte (lignes vides gardées) | `str` ou `""` | Mot en début de ligne suivi de deux-points ; 12 lignes ou 2 000 caractères par passage ; passages différents joints ; 5 000 caractères au plus. |
| `propose(text, sender, body="")` | texte du PDF (ou vide), expéditeur, corps (ou vide) | `Proposal` | Chaque proposition du texte d'abord, du corps (`message_part`) ensuite ; provenance par information personnelle ; `fields()` coupe chaque valeur à la longueur de sa colonne. |

## Relève (`apps/intake/mailbox.py`)

- `Fetcher.handle` tire le corps (`body.body_of`) d'un e-mail lu ; `Fetcher.store` le passe à `services.store` et `services.store_problem` seulement si l'e-mail donne un seul bon (un bon avec fichier, ou une ligne « aucune pièce jointe », D-449 ; `Received.reads_body`) (un fichier sans ligne, ou une ligne sans fichier) ; sinon le corps est oublié.
- `services.store_problem(problem, envelope=…, body="")` garde `body.clean(body)` dans `message_text` et `message_cut` et calcule les propositions sur le corps seul.
- Le corps ne passe jamais dans un message de journal, une exception remontée ou une notification.

## Corpus d'essai (`tests/intake/samples.py`, fictif)

Au moins six modèles où les quatre informations sont écrites (SC-001) et des pièges où rien de faux ne doit être proposé (SC-002) : noms, rues, numéros et régies inventés, numéros de téléphone dans des plages fictives (« 079 000 00 00 » et semblables).
