SELECT c.relname, x.pclocatortype, x.pgroup, g.group_name,
       array_agg(n.node_name ORDER BY n.node_name) AS declared_dns
FROM pgxc_class AS x
JOIN pg_class AS c ON c.oid = x.pcrelid
JOIN pg_namespace AS ns ON ns.oid = c.relnamespace
JOIN pgxc_node AS n ON n.oid = ANY (x.nodeoids)
LEFT JOIN pgxc_group AS g ON g.oid = x.pgroup
WHERE ns.nspname = '@SCHEMA@'
GROUP BY c.relname, x.pclocatortype, x.pgroup, g.group_name
ORDER BY c.relname;

EXPLAIN (ANALYZE, VERBOSE, COSTS OFF)
SELECT xc_node_id AS storage_node_id, id, payload FROM @SCHEMA@.explicit_dn ORDER BY id;
SELECT xc_node_id AS storage_node_id, id, payload FROM @SCHEMA@.explicit_dn ORDER BY id;
