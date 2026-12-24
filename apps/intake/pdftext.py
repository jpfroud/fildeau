"""Lecteur isolé du texte d'un PDF reçu (spec 009, FR-009, D-170, research.md R2).

Lancé par ``apps.intake.reading`` dans un processus à part : ``python -I -B pdftext.py``
(ni variables PYTHON*, ni dossier courant ou dossier du script dans le chemin, ni site de
l'utilisateur), avec un environnement vide. Ce script n'importe que la bibliothèque standard
et pypdf, jamais Django ni le code de l'application.

Entrée standard : le PDF. Sortie standard : un JSON
``{"status": "found" | "no_text" | "unreadable", "pages": n, "text": "…"}``, et
``"protected": true`` pour un PDF qu'un mot de passe ouvre.
Avant de lire, le processus se limite lui-même : mémoire, temps de processeur, aucun fichier
écrit, pas de fichier core, premier tué si la mémoire du conteneur manque.
"""

import io
import json
import logging
import os
import sys
import warnings

MEMORY = 768 * 1024 * 1024
CPU_SECONDS = 10
MAX_INPUT = 21 * 1024 * 1024  # 20 Mo (contrôle du dépôt) et une marge
MAX_PAGES = 5
MAX_CHARS = 50_000
PAGE = "\f"  # entre deux pages : la description d'un bon s'arrête à la fin de sa page
# Plafonds de décompression de pypdf (75 Mo par défaut), abaissés : un bon tient en 20 Mo.
DECOMPRESSED = 20_000_000
LIMITS = {
    "maximum_declared_stream_length": DECOMPRESSED,
    "array_based_stream_maximum_output_length": DECOMPRESSED,
    "jbig2_maximum_output_length": DECOMPRESSED,
    "lzw_maximum_output_length": DECOMPRESSED,
    "run_length_maximum_output_length": DECOMPRESSED,
    "zlib_maximum_output_length": DECOMPRESSED,
    "brotli_maximum_output_length": DECOMPRESSED,
    "image_maximum_buffer_size": DECOMPRESSED,
    "stream_decoding_work_maximum_length": 3 * DECOMPRESSED,
    # Jamais de programme externe sur un fichier reçu (jbig2dec, s'il était installé).
    "jbig2dec_binary": None,
    "disable_legacy_handling": True,
}

FOUND, NO_TEXT, UNREADABLE = "found", "no_text", "unreadable"


def limit_process() -> None:
    """Limites du processus (Linux) ; sans le module resource (Windows), aucune."""
    try:
        import resource
    except ImportError:
        return
    try:
        # Premier tué si la mémoire du conteneur manque : jamais le processus web.
        with open("/proc/self/oom_score_adj", "w", encoding="ascii") as handle:
            handle.write("1000")
    except OSError:
        pass
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def quiet() -> None:
    """Ni journal ni avertissement : la sortie d'erreur est jetée, rien ne s'y accumule."""
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("ignore")


def read(data: bytes) -> dict:
    import pypdf

    pypdf.overwrite_configuration(**LIMITS)
    result = {"status": UNREADABLE, "pages": 0, "text": ""}
    reader = pypdf.PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted and not reader.decrypt(""):
        # Mot de passe d'ouverture : illisible, le bon est reçu quand même, et sa page le dit.
        return result | {"protected": True}
    pages = len(reader.pages)
    parts: list[str] = []
    size = 0
    for index in range(min(pages, MAX_PAGES)):
        text = (reader.pages[index].extract_text() or "").replace(PAGE, "\n")
        parts.append(text[: MAX_CHARS - size])
        size += len(parts[-1])
        if size >= MAX_CHARS:
            break
    text = PAGE.join(parts)[:MAX_CHARS]
    result.update(pages=pages, text=text, status=FOUND if text.strip() else NO_TEXT)
    return result


def main() -> int:
    # La sortie standard ne reçoit que le JSON final : tout autre écrit (même d'une
    # bibliothèque) part vers la sortie d'erreur, jetée par le processus web.
    answer = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    quiet()
    limit_process()
    data = sys.stdin.buffer.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        result = {"status": UNREADABLE, "pages": 0, "text": ""}
    else:
        try:
            result = read(data)
        except Exception:  # noqa: BLE001 — tout défaut du fichier : illisible, jamais bloquant.
            result = {"status": UNREADABLE, "pages": 0, "text": ""}
    with answer:
        answer.write(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
