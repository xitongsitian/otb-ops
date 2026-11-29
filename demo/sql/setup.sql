CREATE SCHEMA @SCHEMA@;
CREATE ROLE @READER@ LOGIN;

CREATE TABLE @SCHEMA@.explicit_dn (
    id integer PRIMARY KEY,
    payload text
) DISTRIBUTE BY REPLICATION TO NODE (dn0001);

CREATE TABLE @SCHEMA@.group_replica (
    id integer PRIMARY KEY,
    payload text
) DISTRIBUTE BY REPLICATION TO GROUP default_group;

CREATE TABLE @SCHEMA@.empty_replica (
    id integer PRIMARY KEY,
    payload text
) DISTRIBUTE BY REPLICATION TO GROUP default_group;

CREATE TABLE @SCHEMA@.duplicate_replica (
    bucket integer,
    payload text
) DISTRIBUTE BY REPLICATION TO GROUP default_group;

CREATE TABLE @SCHEMA@.sharded_data (
    id integer PRIMARY KEY,
    payload text
) DISTRIBUTE BY SHARD (id) TO GROUP default_group;
