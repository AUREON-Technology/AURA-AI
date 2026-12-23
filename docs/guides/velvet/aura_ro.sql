-- The ONLY change VELVET needs: a read-only database role for AURA.
-- Run once as a VELVET database owner. psql -v pw="'<generated password>'" -v db=velvet_db -f aura_ro.sql
-- It grants SELECT on every public table EXCEPT credentials, tokens, sessions, audit data, ALL payments_* tables
-- (gateway tokens, checkout links, raw gateway JSON, card details) and adminapi_platformsetting (free-form
-- key/value rows that could hold a secret). Table names are mixed case in VELVET, so each is quoted.
-- No VELVET code, migration or setting changes.

CREATE ROLE aura_ro LOGIN PASSWORD :pw NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;          -- PostgreSQL < 15 default
GRANT CONNECT ON DATABASE :"db" TO aura_ro;
REVOKE CREATE ON DATABASE :"db" FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO aura_ro;

DO $$
DECLARE t text;
BEGIN
  FOR t IN
    SELECT quote_ident(table_name) FROM information_schema.tables
     WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
       AND table_name !~* '(^auth_|^django_|session|passwordreset|devicetoken|auditlog|^payments_|platformsetting|token|secret)'
  LOOP
    EXECUTE format('GRANT SELECT ON public.%s TO aura_ro', t);
  END LOOP;
END $$;

-- Review what was granted, and what was left out:
--   SELECT table_name FROM information_schema.role_table_grants WHERE grantee = 'aura_ro' ORDER BY 1;
