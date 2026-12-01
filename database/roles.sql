-- =====================================================================
-- PaperZero :: roles.sql  (run FIRST, as a superuser)
-- Creates the PostgreSQL roles used for database-level authorization.
--   paperzero_owner  : owns every object, runs migrations / SECURITY DEFINER functions
--   paperzero_app    : the only LOGIN role used by the API; NOINHERIT. For every request the
--                      API does  SET LOCAL ROLE <paperzero_*>  so RLS + GRANTs apply.
-- Passwords here are DEVELOPMENT defaults; override via db_setup.py / env in real use.
-- =====================================================================
DO $$
DECLARE r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['paperzero_admin','paperzero_setter','paperzero_reviewer',
                           'paperzero_auditor','paperzero_release_authority','paperzero_readonly']
  LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN', r);
    END IF;
  END LOOP;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='paperzero_owner') THEN
    CREATE ROLE paperzero_owner LOGIN PASSWORD 'owner_dev_pw' NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='paperzero_app') THEN
    CREATE ROLE paperzero_app LOGIN PASSWORD 'app_dev_pw' NOINHERIT NOBYPASSRLS;
  END IF;
END $$;

GRANT paperzero_admin, paperzero_setter, paperzero_reviewer, paperzero_auditor,
      paperzero_release_authority, paperzero_readonly, paperzero_owner TO paperzero_app;
-- NOTE: paperzero_owner membership lets the *trusted application tier* run internal system
-- services (paper assembly, AI solver) that must read protected answer keys. It is never
-- selected from a user-controlled value.

DO $$ BEGIN
  EXECUTE format('GRANT CREATE, CONNECT ON DATABASE %I TO paperzero_owner', current_database());
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO paperzero_app', current_database());
END $$;
ALTER SCHEMA public OWNER TO paperzero_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO paperzero_admin, paperzero_setter, paperzero_reviewer, paperzero_auditor,
      paperzero_release_authority, paperzero_readonly, paperzero_app, paperzero_owner;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
