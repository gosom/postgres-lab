# Logical replication and partitions

This PostgreSQL 18 sub-lab shows which table identity logical replication uses for partitioned data. Both examples publish `FOR ALL TABLES`.

- With `publish_via_partition_root = true`, changes use the partitioned root identity. New partitions replicate without refreshing the subscription.
- With `publish_via_partition_root = false`, changes use leaf partition identities. New partitions are already published, but the subscription must be refreshed before their rows replicate.

Both examples also demonstrate two kinds of `TRUNCATE`:

- Truncating the partitioned root table is replicated with both settings.
- Truncating a leaf partition directly is not replicated with `true`, but it is replicated with `false` after the leaf is known by the subscription.

PostgreSQL does not replicate DDL. Both demonstrations create every partition on the publisher and subscriber.

## Requirements

- Docker Engine
- Docker Compose v2

## Run

From the repository root, run either independent scenario:

```bash
python3 labs/logical-replication-partitions/publish_via_root_true.py
```

```bash
python3 labs/logical-replication-partitions/publish_via_root_false.py
```

Each script starts the environment, prints every step and result, then removes the tables, publication, and subscription it created.

The subscriber is available at `127.0.0.1:5434` with the demo credentials from the root `.env` file.

## Stop

Stop the environment and keep its data:

```bash
docker compose --project-name postgres-lab \
  -f compose.yaml \
  -f labs/logical-replication-partitions/compose.yaml down
```

## PostgreSQL 18 documentation

- [CREATE PUBLICATION](https://www.postgresql.org/docs/18/sql-createpublication.html)
- [ALTER PUBLICATION](https://www.postgresql.org/docs/18/sql-alterpublication.html)
- [ALTER SUBSCRIPTION](https://www.postgresql.org/docs/18/sql-altersubscription.html)
- [Logical replication restrictions](https://www.postgresql.org/docs/18/logical-replication-restrictions.html)
