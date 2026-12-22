"""Place des messages après un enregistrement (defauts.md F8 et G12, D-365).

Le message (« Véhicule enregistré. ») se lit juste après l'en-tête de la page (retour, titre et sa
date), jamais avant lui : avant, il prenait la ligne du titre à côté de la barre du haut, et le
titre descendait sous lui. Le contenu de la page est écrit par chaque gabarit ; la fin de son
en-tête est cherchée dans le texte rendu. Un en-tête qui ne suit pas le modèle commun (la
conversation d'un groupe : retour, avatar, titre, membres et outils) porte « data-page-head ».

L'accueil du bureau a deux en-têtes, l'un pour l'ordinateur (« Tableau de bord ») et l'autre pour
le téléphone (« Bonjour » et la date), chacun montré à sa largeur : le message est répété après le
second, marqué « data-phone-head », pour se lire sous « Bonjour » au téléphone (passage final du
lot L2). Une page qui n'a qu'un en-tête (l'accueil du technicien) n'a qu'un message.
"""

from html.parser import HTMLParser

# L'en-tête est en haut du contenu : il n'est cherché que dans ses premiers caractères.
WINDOW = 20_000
# En-tête de l'accueil du téléphone dans l'accueil du bureau, après tout le tableau de bord.
PHONE_HEAD = "data-phone-head"


class _HeadEnd(HTMLParser):
    """Fin de l'en-tête : le premier élément marqué « data-page-head » ou « div.page-head », ou,
    sans eux, le premier « h1 » ; une date (« .page-date ») qui le suit immédiatement en fait
    partie."""

    def __init__(self, marker: str | None = None):
        super().__init__(convert_charrefs=False)
        self.marker = marker  # seul un élément qui porte cet attribut ouvre l'en-tête
        self.tag = None
        self.depth = 0
        self.end = None
        self.after = False
        self.done = False

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        given = dict(attrs)
        classes = (given.get("class") or "").split()
        if self.tag is None:
            if self.marker is not None:
                opens = self.marker in given
            else:
                marked = "data-page-head" in given
                opens = marked or (tag == "div" and "page-head" in classes) or tag == "h1"
            if opens:
                self.tag, self.depth = tag, 1
        elif self.after:
            if "page-date" in classes:
                self.tag, self.depth, self.after = tag, 1, False
            else:
                self.done = True
        elif tag == self.tag:
            self.depth += 1

    def handle_endtag(self, tag):
        if self.done or self.after or tag != self.tag:
            return
        self.depth -= 1
        if self.depth == 0:
            self.end = self.getpos()
            self.after = True


def _offset(text: str, line: int, column: int) -> int:
    start = 0
    for _ in range(line - 1):
        start = text.index("\n", start) + 1
    return start + column


def _close(html: str, *, marker: str | None = None, window: int = WINDOW) -> int | None:
    """Position juste après la fin de l'en-tête de ``html`` ; aucune sans en-tête."""
    parser = _HeadEnd(marker)
    parser.feed(html[:window])
    if parser.end is None:
        return None
    return html.index(">", _offset(html, *parser.end)) + 1


def insert_after_head(html: str, block: str) -> str:
    """``html`` avec ``block`` juste après son en-tête ; au début quand la page n'en a pas. Après
    l'en-tête du téléphone de l'accueil du bureau aussi, quand la page en a un plus bas."""
    close = _close(html)
    if close is None:
        return block + html
    html = html[:close] + block + html[close:]
    after = close + len(block)
    rest = html[after:]
    # Lu jusqu'au bout seulement quand le repère y figure (l'accueil du bureau, après un message).
    second = _close(rest, marker=PHONE_HEAD, window=len(rest)) if PHONE_HEAD in rest else None
    if second is None:
        return html
    return html[: after + second] + block + html[after + second :]
