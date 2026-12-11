#!/bin/sh
# Crée le rôle applicatif fildeau_app (non superutilisateur) et sa base (revue D10).
# Exécuté une seule fois par l'image postgres, à l'initialisation d'un dossier de données vide.
# Variables : FILDEAU_APP_DB_PASSWORD (obligatoire), FILDEAU_DB_NAME (par défaut fildeau).
# POSTGRES_DB doit rester à sa valeur par défaut (postgres) : sinon la base existerait déjà.
set -e

if [ -z "${FILDEAU_APP_DB_PASSWORD:-}" ]; then
    echo "FILDEAU_APP_DB_PASSWORD manquant : rôle applicatif non créé." >&2
    exit 1
fi

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v app_password="$FILDEAU_APP_DB_PASSWORD" \
    -v db_name="${FILDEAU_DB_NAME:-fildeau}" <<'SQL'
CREATE ROLE fildeau_app LOGIN PASSWORD :'app_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
CREATE DATABASE :"db_name" OWNER fildeau_app;
REVOKE ALL ON DATABASE :"db_name" FROM PUBLIC;
SQL
