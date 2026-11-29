SELECT json_build_object(
    'node', current_setting('pgxc_node_name'),
    'port', inet_server_port(),
    'exists', to_regclass('@SCHEMA@.rollback_probe') IS NOT NULL
);
