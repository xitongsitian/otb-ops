SELECT current_database() AS database_name,
       current_user AS login_role,
       current_setting('pgxc_node_name') AS node_name,
       inet_server_port() AS server_port,
       version();
SELECT node_name, node_type, node_id, node_host, node_port, node_forward_port,
       nodeis_preferred, nodeis_primary
FROM pgxc_node ORDER BY node_name;
SELECT oid, group_name, default_group, group_members
FROM pgxc_group ORDER BY group_name;
SHOW enable_fast_query_shipping;
