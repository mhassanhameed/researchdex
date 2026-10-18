-- Runs once, on first start of an empty Postgres volume.
-- Alembic migrations also run `CREATE EXTENSION IF NOT EXISTS vector`, so a database
-- created any other way (CI service container, managed Postgres) still works.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;  -- gen_random_uuid() for primary keys
