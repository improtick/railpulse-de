# Claims back office: Postgres with the schema and CDC triggers baked in.
# 18.x, not 19.0: a year of patch releases matters more than new features here.
FROM postgres:18.7-alpine

ENV TZ=UTC PGTZ=UTC
COPY --chmod=0755 init/ /docker-entrypoint-initdb.d/

# TCP, not the socket: during first-start init only the socket is up, so the DB is not ready yet.
HEALTHCHECK --interval=5s --timeout=3s --retries=12 \
  CMD pg_isready -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" || exit 1
