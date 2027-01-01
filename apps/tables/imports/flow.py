"""Déroulé de l'import (US6, T036, research.md R4, D-346, revue R2, TM-088).

    « Vérifier » : fichier lu (reading) ─► chaque ligne contrôlée (sorte.check)
        ─► doublons du fichier (« déjà plus haut dans ce fichier, ligne N »)
        ─► existence par lots (sorte.look_up)
        ─► import à blanc : chaque ligne nouvelle dans un point de reprise, annulé aussitôt
           après l'essai (aucun verrou gardé d'une ligne à l'autre)
        ─► aperçu : à créer, déjà présentes, colonnes non reprises, annonces, erreurs (200
           montrées, avec le total)
        ─► jeton signé (sorte, compte, empreinte du fichier ; 2 heures), seulement sans erreur

    « Importer » : jeton vérifié ─► fichier relu et revérifié par le même chemin, dans une
        transaction sous le verrou propre à l'import ─► créations ─► journal ``import.done``

Refus du jeton (rien n'est importé, l'aperçu revient) : absent, faux ou d'un autre compte,
expiré, d'une autre sorte, d'un autre fichier.
"""

import hashlib
from dataclasses import dataclass, field

from django.core import signing
from django.core.exceptions import ValidationError
from django.db import connection, transaction

from apps.core.audit import record

from . import articles, directory, interventions, reading, values, worksites
from .base import FILLED, NEW, Kind, Line, Problem, at_lines

KINDS = {
    kind.slug: kind for kind in (directory.KIND, worksites.KIND, articles.KIND, interventions.KIND)
}
SHOWN = 200
IGNORED = 12  # colonnes non reprises nommées à l'aperçu (R56-12, D-734)
FIRST = 5  # lignes montrées telles qu'elles seront enregistrées (R56-6, D-733)
SALT = "apps.tables.imports"
MAX_AGE = 2 * 60 * 60
# Chaque refus revient avec l'aperçu refait à l'instant (D-736) : rien à vérifier de nouveau.
NOT_VERIFIED = "Rien n'est importé : relisez d'abord cet aperçu."
INVALID_PREVIEW = "Cet aperçu n'était pas valable : rien n'est importé, en voici un nouveau."
EXPIRED = "L'aperçu datait de plus de 2 heures : rien n'est importé, le voici à jour."
OTHER_KIND = (
    "L'aperçu portait sur une autre sorte de fichier : rien n'est importé, voici le nouveau."
)
OTHER_FILE = "Ce fichier n'est pas celui de l'aperçu : rien n'est importé, voici le sien."
CHANGED = "Fildeau a changé depuis l'aperçu : rien n'est importé, voici l'aperçu à jour."
LOCK = (0x46494C44, 0x494D5054)  # « FILD », « IMPT » : un import à la fois


def grouped(number: int) -> str:
    """« 5 000 » : par milliers, comme les limites écrites sur la page."""
    return f"{number:_}".replace("_", "\u202f")


def counted(number: int, noun: str) -> str:
    """« 1 ligne », « 0 erreur », « 5 000 lignes » : le pluriel commence à deux."""
    return f"{grouped(number)} {noun}{'s' if number > 1 else ''}"


def lines_read(number: int) -> str:
    return f"{counted(number, 'ligne')} lue{'s' if number > 1 else ''}"


def summary(kind: Kind, created: int, present: int, filled: int = 0) -> str:
    """« 20 articles créés, 0 déjà présent » : des nombres, jamais une valeur du fichier ; au
    besoin, « 3 fiches complétées par leur adresse » (R56-1, D-731)."""
    ending = "e" if kind.feminine else ""

    def plural(number: int) -> str:
        return "" if number < 2 else "s"

    noun = kind.one if created < 2 else kind.many
    completed = ""
    if filled:
        sheets = "fiche complétée par son" if filled == 1 else "fiches complétées par leur"
        completed = f", {filled} {sheets} adresse"
    return (
        f"{created} {noun} créé{ending}{plural(created)}, "
        f"{present} déjà présent{ending}{plural(present)}{completed}"
    )


def above(number: int) -> str:
    return f"Déjà plus haut dans ce fichier, ligne {number}."


@dataclass(frozen=True)
class Error:
    number: int
    column: str
    reason: str
    # Tels que lus dans le fichier, et coupés : qui, le titre de la colonne et la valeur (R56-7).
    who: str = field(default="", compare=False)
    title: str = field(default="", compare=False)
    value: str = field(default="", compare=False)

    @property
    def text(self) -> str:
        """« Ligne 6 · M. Modèle · NPA « 12O5 » : quatre chiffres attendus (cinq en France) »."""
        cell = f"{self.title} « {self.value} »" if self.value else self.title
        where = " · ".join(part for part in (f"Ligne {self.number}", self.who, cell) if part)
        return f"{where} : {after_colon(self.reason)}"


def after_colon(reason: str) -> str:
    """Une raison écrite après « : » : ni majuscule, sauf « NPA », ni point final."""
    written = reason.removesuffix(".")
    return written if written[1:2].isupper() else written[:1].lower() + written[1:]


@dataclass
class Preview:
    kind: Kind
    lines: list[Line] = field(default_factory=list)
    new: list[Line] = field(default_factory=list)
    completed: list[Line] = field(default_factory=list)  # déjà là, il manque l'adresse
    present: list[Line] = field(default_factory=list)
    announced: list[str] = field(default_factory=list)
    first: list[tuple[str, ...]] = field(default_factory=list)  # telles qu'enregistrées (R56-6)
    stopped: bool = False  # lecture arrêtée après 1 000 lignes vides de suite
    file_error: str = ""
    missing: bool = False  # il manque des colonnes : le modèle est proposé (R56-12, D-734)
    ignored: list[str] = field(default_factory=list)  # colonnes non reprises
    left: list[str] = field(default_factory=list)  # ce qui n'est pas repris de certaines lignes
    token: str = ""
    refusal: str = ""  # raison du refus du jeton, à l'import
    name: str = ""  # le fichier, nommé avec son résultat (R56-9), coupé

    @property
    def ready(self) -> bool:
        """Vérifié, sans erreur, avec au moins une ligne à écrire : « Importer » est proposé."""
        return bool(self.token and self.written)

    @property
    def heading(self) -> str:
        """Le résultat en un titre (R56-9, D-736)."""
        if self.errors:
            return f"À corriger : {counted(len(self.errors), 'erreur')}"
        if self.written:
            return f"Prêt à importer : {self.lines_text}"
        return "Rien à importer : tout est déjà dans Fildeau"

    @property
    def lines_text(self) -> str:
        """« 6 lignes » : celles que l'import écrit, dites par le titre et par le bouton."""
        return counted(len(self.written), "ligne")

    @property
    def counts(self) -> list[tuple[str, str, str]]:
        """Les trois tuiles : la couleur, le nombre et son nom. Vert pour ce qui est prêt, rouge
        pour les erreurs (R56-11)."""
        created, wrong = len(self.new), len(self.errors)
        return [
            ("ready" if self.ready and created else "new", grouped(created), "À créer"),
            ("known", grouped(self.already), "Déjà présentes"),
            ("wrong" if wrong else "none", grouped(wrong), "Erreurs"),
        ]

    @property
    def errors(self) -> list[Error]:
        return [self._error(line, problem) for line in self.lines for problem in line.problems]

    def _error(self, line: Line, problem: Problem) -> Error:
        """La colonne sous le titre qu'elle a dans le fichier ; celle du nom n'est pas dite deux
        fois : « Ligne 3 · Nom du client « Essai » : … »."""
        column, named = problem.column, self.kind.named
        who = "" if column == named else values.quoted(line.cells.get(named))
        title, value = line.origins.get(column, column), values.quoted(line.cells.get(column))
        return Error(line.number, column, problem.reason, who, title, value)

    @property
    def shown(self) -> list[Error]:
        return self.errors[:SHOWN]

    @property
    def ignored_text(self) -> str:
        """« Colonnes non reprises : « Anniversaire », « Groupe ». » ; « » s'il n'y en a pas."""
        if not self.ignored:
            return ""
        rest = len(self.ignored) - IGNORED
        more = f" et {rest} autre{'s' if rest > 1 else ''}" if rest > 0 else ""
        plural = "s" if self.ignored[1:] else ""
        names = ", ".join(self.ignored[:IGNORED])
        return f"Colonne{plural} non reprise{plural} : {names}{more}."

    @property
    def ok(self) -> bool:
        return not self.file_error and not self.errors

    @property
    def written(self) -> list[Line]:
        """Les lignes que l'import écrit, dans l'ordre du fichier : la première adresse d'un
        client est la sienne."""
        return sorted([*self.new, *self.completed], key=lambda line: line.number)

    @property
    def rows(self) -> list[list[tuple[str, str]]]:
        """Ces lignes pour la page : chaque valeur avec le titre de sa colonne."""
        return [list(zip(self.kind.shown, row, strict=True)) for row in self.first]

    @property
    def first_title(self) -> str:
        """« Les 5 premières lignes sur 7, telles qu'elles seront enregistrées »."""
        shown, total = len(self.first), len(self.written)
        if total == 1:
            return "La ligne, telle qu'elle sera enregistrée"
        lines = counted(total, "ligne")
        if total > shown:
            lines = f"{shown} premières lignes sur {grouped(total)}"
        return f"Les {lines}, telles qu'elles seront enregistrées"

    @property
    def read_text(self) -> str:
        """« 12 lignes lues » : un fichier lu en partie se voit tout de suite (D-890)."""
        return lines_read(len(self.lines))

    @property
    def already(self) -> int:
        """Lignes déjà présentes, dont celles qui complètent une fiche."""
        return len(self.present) + len(self.completed)

    @property
    def filled(self) -> int:
        """Fiches déjà là qui reçoivent leur adresse, avec ou sans immeuble à créer."""
        return sum(1 for line in self.written if FILLED in line.marks)


def fingerprint(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def sign(kind: Kind, user, content: bytes, new: int, filled: int = 0) -> str:
    """Jeton de l'aperçu ; ``new`` : le nombre de lignes à créer qu'il promet, ``filled`` : celui
    des fiches complétées."""
    data = {"kind": kind.slug, "user": user.pk, "sha256": fingerprint(content), "new": new}
    return signing.dumps(data | {"filled": filled}, salt=SALT)


def token_problem(token: str, kind: Kind, user, content: bytes) -> str:
    """« » si le jeton vaut pour cette sorte, ce compte et ce fichier ; sinon la raison."""
    if not token:
        return NOT_VERIFIED
    try:
        data = signing.loads(token, salt=SALT, max_age=MAX_AGE)
    except signing.SignatureExpired:
        return EXPIRED
    except signing.BadSignature:
        return INVALID_PREVIEW
    if not isinstance(data, dict) or data.get("user") != user.pk:
        return INVALID_PREVIEW
    if data.get("kind") != kind.slug:
        return OTHER_KIND
    return "" if data.get("sha256") == fingerprint(content) else OTHER_FILE


PARTS = {2: "deux", 3: "trois"}


def too_long(kind: Kind, count: int) -> str:
    """Un fichier plus long que sa sorte n'en prend (D-646) : en combien de fichiers le partager."""
    parts = -(-count // kind.max_rows)
    return (
        f"Ce fichier a {count:_} lignes ; « {kind.title} » en prend {kind.max_rows:_} au plus "
        f"par fichier : partagez-le en {PARTS.get(parts, parts)} fichiers, puis importez-les "
        "l'un après l'autre."
    ).replace("_", "\u202f")


def check(kind: Kind, name: str, content: bytes) -> Preview:
    """Lecture, contrôle de chaque ligne, doublons du fichier et existence ; rien n'est écrit."""
    preview = Preview(kind, name=values.quoted(name))
    try:
        sheet = reading.read(name, content, reading.ranked(kind.names, kind.needed))
        places = reading.match(sheet.headings, kind.names, kind.needed)
    except reading.Unreadable as error:
        preview.file_error, preview.missing = str(error), isinstance(error, reading.Missing)
        return preview
    if len(sheet.rows) > kind.max_rows:
        preview.file_error = too_long(kind, len(sheet.rows))
        return preview
    preview.stopped = sheet.stopped
    preview.ignored = reading.left_out(sheet, places)
    titles = [values.cut(title, values.QUOTED) for title in sheet.headings]
    seen: dict[tuple, int] = {}
    for number, cells in sheet.rows:
        line = Line(number, {})
        for title, indexes in places.items():
            _fill(line, title, [(titles[i], cells[i]) for i in indexes if i < len(cells)])
        kind.check(line)
        preview.lines.append(line)
        if not line.problems:
            key = kind.key(line.values)
            if key in seen:
                line.refuse("", above(seen[key]))
            else:
                seen[key] = number
    valid = [line for line in preview.lines if not line.problems]
    for line, state in zip(valid, kind.look_up(valid) if valid else [], strict=True):
        if isinstance(state, Problem):
            line.problems.append(state)
        elif state == NEW:
            preview.new.append(line)
        else:
            (preview.completed if FILLED in line.marks else preview.present).append(line)
    preview.left = _left(preview.lines)
    return preview


def _fill(line: Line, title: str, found: list[tuple[str, object]]) -> None:
    """La cellule d'un titre du modèle : la première remplie de ses colonnes (« Téléphone », puis
    « Natel ») ; une autre valeur laissée de côté se dit, jamais perdue en silence."""
    filled = [(name, cell) for name, cell in found if values.text(cell)]
    line.cells[title] = filled[0][1] if filled else None
    if filled:
        line.origins[title] = filled[0][0]
    for name, cell in filled[1:]:
        if values.text(cell) != values.text(filled[0][1]):
            line.leave(name, f"« {filled[0][0]} » a déjà une valeur")


def _left(lines: list[Line]) -> list[str]:
    """Ce qui n'est pas repris, une phrase pour toutes les lignes qui l'ont."""
    found: dict[str, list[int]] = {}
    for line in lines:
        for said in line.left:
            found.setdefault(said, []).append(line.number)
    return [f"{at_lines(numbers)} : {said}" for said, numbers in found.items()]


class _Undo(Exception):
    """Annule le point de reprise d'un essai réussi."""


def dry_run(preview: Preview, actor) -> None:
    """Import à blanc (revue R2) : les règles des apps donnent les mêmes erreurs qu'à l'import."""
    for line in preview.written:
        try:
            with transaction.atomic():
                preview.kind.create(line.values, actor=actor)
                raise _Undo
        except _Undo:
            pass
        except ValidationError as error:
            line.problems.extend(preview.kind.problems(error))
    preview.new = [line for line in preview.new if not line.problems]
    preview.completed = [line for line in preview.completed if not line.problems]


def verify(kind: Kind, name: str, content: bytes, user) -> Preview:
    """« Vérifier » : l'aperçu complet ; le jeton seulement sans aucune erreur."""
    preview = check(kind, name, content)
    if preview.file_error:
        return preview
    dry_run(preview, user)
    preview.announced = kind.announce(preview.written, preview.present)
    if preview.ok:
        preview.first = [kind.show(line) for line in preview.written[:FIRST]]
        preview.token = sign(kind, user, content, len(preview.new), preview.filled)
    return preview


@dataclass(frozen=True)
class Done:
    kind: Kind
    created: int
    present: int
    filled: int = 0
    lines: int = 0  # lignes lues dans le fichier

    @property
    def summary(self) -> str:
        return summary(self.kind, self.created, self.present, self.filled)


def run(kind: Kind, name: str, content: bytes, user, token: str) -> Preview | Done:
    """« Importer » : tout ou rien, sous le verrou propre à l'import ; refus : l'aperçu revient."""
    refusal = token_problem(token, kind, user, content)
    if refusal:
        preview = verify(kind, name, content, user)
        preview.refusal = refusal
        return preview
    data = signing.loads(token, salt=SALT, max_age=MAX_AGE)
    # Un aperçu fait juste avant une mise en ligne ne promet aucune fiche complétée (D-071).
    promised = (data.get("new"), data.get("filled", 0))
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", LOCK)
        preview = check(kind, name, content)
        if preview.ok and (len(preview.new), preview.filled) == promised:
            for line in preview.written:
                try:
                    with transaction.atomic():
                        kind.create(line.values, actor=user)
                except ValidationError as error:
                    line.problems.extend(kind.problems(error))
            if preview.ok:
                done = Done(
                    kind, len(preview.new), preview.already, preview.filled, len(preview.lines)
                )
                record(
                    "import.done",
                    actor=user,
                    object_type="import",
                    object_id=kind.slug,
                    new_value=done.summary,
                )
                return done
        transaction.set_rollback(True)
    preview = verify(kind, name, content, user)
    preview.refusal = CHANGED
    return preview
