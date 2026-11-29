BEGIN;
CREATE TABLE audit_values.rls_empty (id integer)
    DISTRIBUTE BY REPLICATION TO GROUP default_group;
GRANT SELECT ON audit_values.rls_empty TO :"reader";
ALTER TABLE audit_values.rls_empty ENABLE ROW LEVEL SECURITY;
CREATE SCHEMA audit_no_usage;
CREATE TABLE audit_no_usage.empty_table (id integer)
    DISTRIBUTE BY REPLICATION TO GROUP default_group;
GRANT SELECT ON audit_no_usage.empty_table TO :"reader";
COMMIT;
