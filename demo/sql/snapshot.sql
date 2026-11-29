SELECT json_build_object(
    'node', current_setting('pgxc_node_name'),
    'port', inet_server_port(),
    'database', current_database(),
    'explicit_dn', (
        SELECT coalesce(json_agg(row_to_json(t) ORDER BY t.id), '[]'::json)
        FROM ONLY @SCHEMA@.explicit_dn AS t
    ),
    'group_replica', (
        SELECT coalesce(json_agg(row_to_json(t) ORDER BY t.id), '[]'::json)
        FROM ONLY @SCHEMA@.group_replica AS t
    ),
    'empty_replica', (
        SELECT coalesce(json_agg(row_to_json(t) ORDER BY t.id), '[]'::json)
        FROM ONLY @SCHEMA@.empty_replica AS t
    ),
    'duplicate_replica', (
        SELECT coalesce(json_agg(row_to_json(t) ORDER BY t.bucket, t.payload), '[]'::json)
        FROM ONLY @SCHEMA@.duplicate_replica AS t
    )
);
