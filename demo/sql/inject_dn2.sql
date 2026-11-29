SET allow_dml_on_datanode = on;
SHOW allow_dml_on_datanode;
BEGIN;

UPDATE @SCHEMA@.group_replica
SET payload = ''
WHERE id = 1;

UPDATE @SCHEMA@.duplicate_replica
SET payload = CASE payload WHEN 'twice' THEN 'once' WHEN 'once' THEN 'twice' END
WHERE bucket = 1 AND payload IN ('twice', 'once');
COMMIT;
