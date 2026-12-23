# syntax=docker/dockerfile:1
# Image unique de Fildeau : construite et testée par la CI, déployée telle quelle par digest.
# Images de base épinglées par digest ; Dependabot propose les mises à jour.

FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

# Base de l'image finale : Debian 13 « distroless », sans shell ni gestionnaire de paquets
# (glibc, OpenSSL, zlib, zstd, bibliothèques C et C++, certificats, fuseaux horaires).
FROM gcr.io/distroless/cc-debian13:latest@sha256:d3060f1f46d2e4b2e11b5dfc1244df4402ec9f3e3cc2ecca5eae6bd1ee76890a AS distroless

FROM python:3.14-slim-trixie@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
# Exception EXC-03 (GHSA-rr9w-vmjp-9cg9, D-358) : dans Pillow jusqu'à 13.0.0, la division et le
# modulo entiers d'ImageMath font tomber le processus sur une image en mode I piégée. Ni
# l'application (import refusé par ruff) ni ses bibliothèques n'utilisent ImageMath : son module
# compilé est retiré, `import PIL.ImageMath` échoue dans l'image ; Pillow lit toujours les
# images. Le test de fumée vérifie l'effet (scripts/smoke_image.py). À retirer à la clôture de
# l'exception.
RUN set -eu; \
    set -- /app/.venv/lib/python3.*/site-packages/PIL/_imagingmath.*.so; \
    if [ "$#" -ne 1 ] || [ ! -f "$1" ]; then \
        echo "un seul module _imagingmath attendu : $*" >&2; exit 1; \
    fi; \
    rm -- "$1"
COPY manage.py ./
COPY config ./config
COPY apps ./apps
RUN /app/.venv/bin/python -m compileall -q config apps \
    && FILDEAU_STATIC_ROOT=/app/staticfiles /app/.venv/bin/python manage.py collectstatic --noinput -v 0

# Fichiers de l'image finale, préparés ici avec un shell qu'elle n'a pas : CPython de l'image
# officielle, bibliothèques absentes de la base, utilisateur et dossier des fichiers envoyés.
FROM python:3.14-slim-trixie@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS runtime-files
COPY --from=distroless /etc/passwd /etc/group /rootfs/etc/
# pip est inutile à l'exécution (environnement installé par uv) : retiré de l'image, comme les
# fichiers de compilation. Modules compilés retirés : ceux dont les bibliothèques ne sont pas
# dans l'image (SQLite, ncurses, readline, Berkeley DB, GDBM, Tk, libuuid ; l'application
# n'utilise que PostgreSQL et uuid fonctionne sans _uuid) et ceux des tests de CPython.
RUN python -m pip uninstall --yes --quiet pip \
    && rm -rf /usr/local/lib/python3.14/ensurepip/_bundled /usr/local/include \
       /usr/local/lib/pkgconfig /usr/local/bin/python*-config \
    && cd /usr/local/lib/python3.14/lib-dynload \
    && rm _curses*.so _dbm.*.so _gdbm.*.so _sqlite3.*.so _tkinter.*.so _uuid.*.so \
       readline.*.so _test*.so _ctypes_test.*.so _xxtestfuzz.*.so xx*.so
# Bibliothèques chargées par les modules restants et absentes de la base (bz2, ctypes, lzma) :
# copiées avec leur licence et leur fiche dpkg, pour que Trivy et l'inventaire (SBOM) les voient.
# Paramètres régionaux C.UTF-8 (données de la glibc, même version que la base) : LANG garde
# le même effet qu'avec l'image python officielle.
RUN set -eu; \
    mkdir -p /rootfs/var/lib/dpkg/status.d; \
    for package in libbz2-1.0 libffi8 liblzma5; do \
        dpkg-query --status "$package" > "/rootfs/var/lib/dpkg/status.d/$package"; \
        for file in $(dpkg-query --listfiles "$package"); do \
            case "$file" in */lib/*.so*|*/doc/*/copyright) cp -a --parents "$file" /rootfs ;; esac; \
        done; \
    done; \
    cp -a --parents /usr/lib/locale/C.utf8 /rootfs
# Utilisateur de l'application (uid et gid 10001, propriétaire des fichiers envoyés sur le
# serveur) ajouté à ceux de la base.
RUN echo 'fildeau:x:10001:10001::/nonexistent:/usr/sbin/nologin' >> /rootfs/etc/passwd \
    && echo 'fildeau:x:10001:' >> /rootfs/etc/group \
    && mkdir -p /rootfs/data/media \
    && chown 10001:10001 /rootfs/data/media

FROM distroless AS runtime
ARG FILDEAU_VERSION=unknown
# MALLOC_ARENA_MAX : la glibc tient sinon une réserve de mémoire par fil, et chacune garde la place
# des photos déjà traitées. 24 envois de dix photos ensemble : 600 Mio au plus, contre 1,6 Gio
# (D-550).
ENV PATH="/app/.venv/bin:${PATH}" \
    LANG=C.UTF-8 \
    MALLOC_ARENA_MAX=2 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FILDEAU_VERSION=${FILDEAU_VERSION} \
    FILDEAU_STATIC_ROOT=/app/staticfiles \
    FILDEAU_MEDIA_ROOT=/data/media
COPY --from=runtime-files /usr/local /usr/local
COPY --from=runtime-files /rootfs /
# Exception EXC-02 (CVE-2026-146838, D-135) : dans la glibc de la base, MB_CUR_MAX vaut 1 pour
# les jeux de caractères CP1255 et CP1258, et wcrtomb ou wcsrtombs peuvent alors déborder d'un
# tampon. Mitigation : leurs modules de conversion (gconv), dont l'application n'a pas besoin
# (Python a ses propres codecs), sont retirés ; l'image n'a que la locale C.UTF-8 (la seule
# locale en CP1255, yi_US, est absente). Sans shell : Python de l'image, en forme exec. Le test
# de fumée vérifie l'effet (scripts/smoke_image.py). À retirer à la clôture de l'exception.
RUN ["/usr/local/bin/python3", "-I", "-B", "-c", "import glob, os, sys\nmodules = sorted(glob.glob('/usr/lib/*-linux-gnu/gconv/CP125[58].so'))\nif len(modules) != 2:\n    sys.exit(f'modules gconv CP1255 et CP1258 attendus : {modules}')\nfor module in modules:\n    os.remove(module)"]
WORKDIR /app
# Code en lecture seule pour l'application (propriétaire root).
COPY --from=build /app /app
LABEL org.opencontainers.image.title="fildeau" \
      org.opencontainers.image.source="https://github.com/jpfroud/fildeau" \
      org.opencontainers.image.revision="${FILDEAU_VERSION}"
USER 10001:10001
EXPOSE 8000
# Fils d'exécution (gthread) : l'envoi lent d'un fichier de 20 Mo depuis un téléphone n'arrête
# pas le processus au bout du délai (D-028) ; 3 processus × 8 fils : douze envois lents ensemble
# laissent des fils aux autres pages (D-550). Chaque fil garde sa connexion à la base : 24, et 48
# avec les deux copies d'un déploiement, sur les 100 que PostgreSQL accepte. Signes de vie des
# processus en mémoire (/dev/shm) : /tmp est sur le disque (D-067), conseil de gunicorn pour Docker.
# Arrêt demandé (SIGTERM, déploiement sans interruption, D-071) : plus aucune nouvelle requête,
# celles en cours, envois lents compris, ont 120 s pour finir (stop_grace_period de Compose
# au-delà).
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", \
     "--worker-class", "gthread", "--threads", "8", "--worker-tmp-dir", "/dev/shm", \
     "--timeout", "60", "--graceful-timeout", "120", "--no-control-socket"]
