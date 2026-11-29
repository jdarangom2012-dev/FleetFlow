#!/bin/sh
# Crea el rol de la aplicación SIN superusuario ni BYPASSRLS (aislamiento, ADR-004)
# y las extensiones en template1 para que las bases de prueba las hereden.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" <<SQL
CREATE ROLE ${APP_DB_USER} LOGIN PASSWORD '${APP_DB_PASSWORD}' NOSUPERUSER NOBYPASSRLS CREATEDB NOCREATEROLE;
\c template1
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS btree_gist;
\c postgres
CREATE DATABASE ${APP_DB_NAME} OWNER ${APP_DB_USER} TEMPLATE template1;
SQL
