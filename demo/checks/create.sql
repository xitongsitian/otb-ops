BEGIN;
CREATE SCHEMA audit_values;
CREATE TABLE audit_values.json_value (id integer PRIMARY KEY, value jsonb)
    DISTRIBUTE BY REPLICATION TO GROUP default_group;
CREATE TABLE audit_values.array_value (id integer PRIMARY KEY, value integer[])
    DISTRIBUTE BY REPLICATION TO GROUP default_group;
INSERT INTO audit_values.json_value VALUES (1, NULL);
INSERT INTO audit_values.array_value VALUES (1, '[1:2]={10,20}');
GRANT USAGE ON SCHEMA audit_values TO :"reader";
GRANT SELECT (id) ON audit_values.json_value TO :"reader";
COMMIT;
