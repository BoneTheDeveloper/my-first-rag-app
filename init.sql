-- Runs once, on the first boot of an empty Postgres data volume.
-- Alembic's first migration also issues this statement, so a database provisioned
-- outside Docker still gets the extension.
CREATE EXTENSION IF NOT EXISTS vector;
