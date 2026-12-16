-- AQUILA PostgreSQL Schema & Read-Only BI Mart Role Initialization
CREATE SCHEMA IF NOT EXISTS reference;
CREATE SCHEMA IF NOT EXISTS market;
CREATE SCHEMA IF NOT EXISTS research;
CREATE SCHEMA IF NOT EXISTS ai;
CREATE SCHEMA IF NOT EXISTS system;
CREATE SCHEMA IF NOT EXISTS mart;

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'aquila_bi_readonly') THEN
        CREATE ROLE aquila_bi_readonly NOLOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA mart TO aquila_bi_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA mart GRANT SELECT ON TABLES TO aquila_bi_readonly;
