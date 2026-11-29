SELECT current_database(), current_setting('pgxc_node_name') AS local_node,
       n.nspname, c.relname, c.relrowsecurity, r.rolname, r.rolsuper, r.rolbypassrls,
       has_schema_privilege(r.oid, n.oid, 'USAGE') AS can_use_schema,
       has_table_privilege(r.oid, c.oid, 'SELECT') AS can_read_table,
       (SELECT count(*) FROM pg_catalog.pg_policy p WHERE p.polrelid = c.oid) AS policies
FROM pg_catalog.pg_roles r
CROSS JOIN pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE r.rolname = :'reader' AND (n.nspname, c.relname) IN
    (('audit_values', 'rls_empty'), ('audit_no_usage', 'empty_table'))
ORDER BY n.nspname;
