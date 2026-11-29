SELECT current_database(), current_setting('pgxc_node_name') AS local_node,
       r.rolname, r.rolsuper, c.relacl, a.attname, a.attacl,
       has_table_privilege(r.oid, c.oid, 'SELECT') AS can_read_table,
       has_column_privilege(r.oid, c.oid, a.attnum, 'SELECT') AS can_read_column
FROM pg_catalog.pg_roles r
CROSS JOIN pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid
WHERE r.rolname = :'reader' AND n.nspname = 'audit_values'
  AND c.relname = 'json_value' AND a.attnum > 0 AND NOT a.attisdropped
ORDER BY a.attnum;
