SELECT current_database(), current_setting('pgxc_node_name') AS local_node,
       inet_server_port() AS local_port, version();
SELECT t.id, t.value IS NULL AS sql_null,
       t.value IS NOT DISTINCT FROM 'null'::jsonb AS is_json_literal_null,
       row_to_json(t) AS json_output, t::text AS record_output
FROM ONLY audit_values.json_value AS t;
SELECT t.id, array_dims(t.value) AS valid_subscripts,
       t.value = '[1:2]={10,20}'::integer[] AS equals_default_bounds,
       row_to_json(t) AS json_output, t::text AS record_output
FROM ONLY audit_values.array_value AS t;
