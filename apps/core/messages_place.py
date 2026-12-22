"""Place des messages après un enregistrement (defauts.md F8 et G12, D-365).

Le message (« Véhicule enregistré. ») se lit juste après l'en-tête de la page (retour, titre et sa
date), jamais avant lui : avant, il prenait la ligne du titre à côté de la barre du haut, et le
titre descendait sous lui. Le contenu de la page est écrit par chaque gabarit ; la fin de son
en-tête est cherchée dans le texte rendu. Un en-tête qui ne suit pas le modèle commun (la
conversation d'un groupe : retour, avatar, titre, membres et outils) porte « data-page-head ».
"""

from html.parser import HTMLParser

# L'en-tête est en haut du contenu : il n'est cherché que dans ses premiers caractères.
WINDOW = 20_000


class _HeadEnd(HTMLParser):
    """Fin de l'en-tête : le premier élément marqué « data-page-head » ou « div.page-head », ou,
    sans eux, le premier « h1 » ; une date (« .page-date ») qui le suit immédiatement en fait
    partie."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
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
            marked = "data-page-head" in given
            if marked or (tag == "div" and "page-head" in classes) or tag == "h1":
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


def insert_after_head(html: str, block: str) -> str:
    """``html`` avec ``block`` juste après son en-tête ; au début quand la page n'en a pas."""
    parser = _HeadEnd()
    parser.feed(html[:WINDOW])
    if parser.end is None:
        return block + html
    close = html.index(">", _offset(html, *parser.end)) + 1
    return html[:close] + block + html[close:]
