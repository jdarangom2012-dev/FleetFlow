-- Prepara el PostgreSQL instalado en la VM para FleetFlow AI (una sola vez). Mismo esquema de roles que
-- postgres/01-roles.sh (ADR-004): la aplicación entra con un rol SIN superusuario, SIN BYPASSRLS y SIN crear bases;
-- solo las copias de seguridad usan el rol administrador.
--
-- Uso en la VM (los valores salen de .env.prod):
--   sudo -u postgres psql -v admin_user=fleetflow_admin -v admin_pass='...' \
--        -v app_user=fleetflow_app -v app_pass='...' -v app_db=fleetflow -f preparar-base-externa.sql
\set ON_ERROR_STOP on

CREATE ROLE :"admin_user" LOGIN SUPERUSER PASSWORD :'admin_pass';
CREATE ROLE :"app_user" LOGIN PASSWORD :'app_pass' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
CREATE DATABASE :"app_db" OWNER :"app_user" TEMPLATE template0;

\c :"app_db"
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS btree_gist;

SELECT 'Base ' || current_database() || ' lista con PostGIS ' || postgis_lib_version() AS resultado;
