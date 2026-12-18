#!/bin/sh
# Runs once, the first time the db container starts with an empty volume. It gives OpenMAIC (the AI course
# generator) its own login and database on the same PostgreSQL server, so Minet needs only one database server.
# On a volume that already exists this does not run; create them by hand (see README, "Docker").
set -e
: "${OPENMAIC_DB_PASSWORD:?Set OPENMAIC_DB_PASSWORD in .env}"
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<SQL
CREATE ROLE openmaic LOGIN PASSWORD '${OPENMAIC_DB_PASSWORD}';
CREATE DATABASE openmaic OWNER openmaic;
SQL
