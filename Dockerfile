# syntax=docker/dockerfile:1
# Image unique de Fildeau : construite et testée par la CI, déployée telle quelle par digest.
# Images de base épinglées par digest ; Dependabot propose les mises à jour.

FROM ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 AS uv

FROM python:3.14-slim-trixie@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY manage.py ./
COPY config ./config
COPY apps ./apps
RUN /app/.venv/bin/python -m compileall -q config apps \
    && FILDEAU_STATIC_ROOT=/app/staticfiles /app/.venv/bin/python manage.py collectstatic --noinput -v 0

FROM python:3.14-slim-trixie@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS runtime
ARG FILDEAU_VERSION=unknown
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FILDEAU_VERSION=${FILDEAU_VERSION} \
    FILDEAU_STATIC_ROOT=/app/staticfiles \
    FILDEAU_MEDIA_ROOT=/data/media
# pip est inutile à l'exécution (environnement installé par uv) : retiré de l'image.
RUN python -m pip uninstall --yes --quiet pip \
    && rm -rf /usr/local/lib/python3.14/ensurepip/_bundled \
    && groupadd --system --gid 10001 fildeau \
    && useradd --system --uid 10001 --gid fildeau --no-create-home --home-dir /nonexistent \
       --shell /usr/sbin/nologin fildeau \
    && mkdir -p /data/media \
    && chown fildeau:fildeau /data/media
WORKDIR /app
# Code en lecture seule pour l'application (propriétaire root).
COPY --from=build /app /app
LABEL org.opencontainers.image.title="fildeau" \
      org.opencontainers.image.source="https://github.com/jpfroud/fildeau" \
      org.opencontainers.image.revision="${FILDEAU_VERSION}"
USER 10001:10001
EXPOSE 8000
# Fils d'exécution (gthread) : l'envoi lent d'un fichier de 20 Mo depuis un téléphone n'arrête
# pas le processus au bout du délai (D-028) ; 3 processus × 4 fils.
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", \
     "--worker-class", "gthread", "--threads", "4", \
     "--timeout", "60", "--graceful-timeout", "30", "--no-control-socket"]
