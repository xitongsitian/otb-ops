SELECT json_build_object(
    'role', current_user,
    'schema_usage', has_schema_privilege(current_user, '@SCHEMA@', 'USAGE'),
    'select', has_table_privilege(current_user, '@SCHEMA@.explicit_dn', 'SELECT'),
    'insert', has_table_privilege(current_user, '@SCHEMA@.explicit_dn', 'INSERT'),
    'rows', (SELECT count(*) FROM @SCHEMA@.explicit_dn)
);
