SET allow_dml_on_datanode = on;
BEGIN;
UPDATE audit_values.json_value SET value = 'null'::jsonb WHERE id = 1;
UPDATE audit_values.array_value SET value = '[0:1]={10,20}'::integer[] WHERE id = 1;
COMMIT;
