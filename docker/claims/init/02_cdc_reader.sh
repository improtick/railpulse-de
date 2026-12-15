#!/bin/sh
# Least privilege: the extract logs in as cdc_reader, which can only read the change table.
# MAINTAIN lets it take the short SHARE lock that makes the high-water mark safe (ADR-0005).
set -eu
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v pw="$CLAIMS_CDC_PASSWORD" <<'SQL'
CREATE ROLE cdc_reader LOGIN PASSWORD :'pw';
GRANT USAGE ON SCHEMA claims TO cdc_reader;
GRANT SELECT, MAINTAIN ON claims.change_log TO cdc_reader;
SQL
