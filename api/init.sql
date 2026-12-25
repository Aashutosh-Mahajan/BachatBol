\set ON_ERROR_STOP on
\getenv app_password APP_PASSWORD
CREATE ROLE bachatbol_api LOGIN PASSWORD :'app_password' NOSUPERUSER NOBYPASSRLS;
GRANT USAGE, CREATE ON SCHEMA public TO bachatbol_api;
