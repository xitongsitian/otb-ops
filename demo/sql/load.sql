EXPLAIN (VERBOSE, COSTS OFF)
INSERT INTO @SCHEMA@.explicit_dn VALUES (1, 'single-row VALUES');
INSERT INTO @SCHEMA@.explicit_dn VALUES (1, 'single-row VALUES');

EXPLAIN (VERBOSE, COSTS OFF)
WITH ids AS (SELECT generate_series(2, 3) AS id)
INSERT INTO @SCHEMA@.explicit_dn
SELECT id, 'CN INSERT SELECT ' || id::text FROM ids;
WITH ids AS (SELECT generate_series(2, 3) AS id)
INSERT INTO @SCHEMA@.explicit_dn
SELECT id, 'CN INSERT SELECT ' || id::text FROM ids;

INSERT INTO @SCHEMA@.group_replica VALUES (1, NULL), (2, 'unchanged');
INSERT INTO @SCHEMA@.duplicate_replica
VALUES (1, 'twice'), (1, 'twice'), (1, 'once');
INSERT INTO @SCHEMA@.sharded_data VALUES (1, 'sharded');
