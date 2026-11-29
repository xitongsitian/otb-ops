CREATE TABLE @SCHEMA@.rollback_probe (id integer PRIMARY KEY)
    DISTRIBUTE BY REPLICATION TO GROUP default_group;

SELECT 1 / 0;
