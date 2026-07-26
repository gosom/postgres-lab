# postgres-lab

## Why this repository exists

PostgreSQL is easy to start, but some behavior is difficult to understand only from documentation. High availability, replication, failover, WAL, and recovery are good examples.

This repository provides small environments where we can see this behavior. We can start PostgreSQL, stop services, change configuration, and check what happens. The goal is learning. This is not a production deployment template.

The first lab is in the repository root. It demonstrates PostgreSQL high availability. Future labs will be added in separate subfolders and will focus on one subject at a time.

## What this lab teaches

This lab starts a PostgreSQL 18 cluster with:

- one primary database;
- two physical replicas;
- synchronous replication with `ANY 1` quorum;
- automatic failover;
- automatic rejoin of the old primary;
- one address for writes and one address for replica reads.

The three database containers have the same role configuration. A container is not always the primary. Patroni decides the current role of each container.

## Why each component exists

| Component | Why we use it |
| --- | --- |
| PostgreSQL | It stores the data and sends changes from the primary to the physical replicas. We use the real PostgreSQL replication features. |
| Patroni | PostgreSQL does not choose a new primary by itself. Patroni checks the database nodes, promotes a safe replica, and helps the old primary join again. |
| etcd | All Patroni nodes need shared information about the cluster. etcd stores this information and helps Patroni make one leader decision. We use three etcd nodes, so one etcd node can fail without losing the majority. |
| HAProxy | The primary can change after failover. Applications need one stable address. HAProxy sends write connections to the current primary and read connections to the replicas. |
| Docker Compose | It starts the complete environment on one computer. It also makes the lab easy to reset and run again. |
| Python tests | They repeat the important failure scenarios and check that the lab returns to a healthy state. |

## How quorum replication works

The important Patroni settings are:

```yaml
synchronous_mode: quorum
synchronous_node_count: 1
synchronous_mode_strict: true
```

PostgreSQL will show a value similar to:

```text
ANY 1 (postgres1,postgres3)
```

For a successful commit, the primary waits until any one physical replica confirms the write. It does not wait for both replicas.

- If one replica is down, the other replica can confirm the write.
- If both replicas are down, writes wait. Strict mode does not silently change to asynchronous replication.
- If the primary is down, Patroni can promote a safe replica.

## Requirements

- Docker Engine
- Docker Compose v2 or later
- Python 3.10 or later for the tests
- Around 1 GB of free memory
- `psql` is optional if you want to connect from the host

## Start the lab

The demo passwords and ports are in the committed `.env` file. You can edit this file before starting the lab.

Start all services:

```bash
docker compose up -d --build
docker compose ps
```

The first build can take a few minutes. Wait until all services are healthy.

Check the cluster roles:

```bash
docker compose exec postgres1 \
  patronictl -c /etc/patroni/patroni.yml list
```

The expected result is one `Leader` and two `Quorum Standby` nodes.

## Connect to PostgreSQL

| Purpose | Host | Port |
| --- | --- | ---: |
| Writes to the current primary | `127.0.0.1` | `5432` |
| Reads from a replica | `127.0.0.1` | `5433` |
| HAProxy status page | `http://127.0.0.1:7000/` | `7000` |

Connect to the primary:

```bash
PGPASSWORD=postgres psql -h 127.0.0.1 -p 5432 -U postgres -d postgres
```

Connect to a replica:

```bash
PGPASSWORD=postgres psql -h 127.0.0.1 -p 5433 -U postgres -d postgres
```

The connection to port `5433` is read-only. HAProxy can choose any healthy replica for a new connection.

## What to try

Always run `patronictl list` first. The primary may be a different container after every failover.

### Stop one replica

If `postgres1` is currently a replica:

```bash
docker compose stop -t 0 postgres1
```

Writes should continue because the second replica can confirm them. Start the replica again:

```bash
docker compose start postgres1
```

Patroni should make it join the cluster again.

### Stop the primary

If `postgres2` is currently the primary:

```bash
docker compose stop -t 0 postgres2
```

Use another running node to check the cluster:

```bash
docker compose exec postgres1 \
  patronictl -c /etc/patroni/patroni.yml list
```

One replica should become the new primary. Start the old primary again:

```bash
docker compose start postgres2
```

It should return as a replica.

### Stop both replicas

With `synchronous_mode_strict: true`, a write will wait when both replicas are down. Use a client timeout for this experiment. Restart at least one replica to allow writes again.

## Run the tests

Run the fast configuration tests:

```bash
python3 -m unittest tests.test_config
```

The integration test stops database nodes. Run it only when it is safe to change the lab state:

```bash
RUN_CLUSTER_TESTS=1 python3 -m unittest tests.test_cluster -v
```

Normal test discovery skips the integration test. The integration test checks writes with one failed replica, primary failover, data after failover, and rejoin of the old primary.

## Stop or reset the lab

Stop the containers and keep the data:

```bash
docker compose down
```

Delete the containers and all lab data:

```bash
docker compose down -v
```

Use `down -v` when you need a completely new cluster. Some Patroni configuration is stored in etcd and stays there when normal containers restart.

## Important limitations

All containers run on one Docker host. This means the lab does not protect against failure of the host. It also does not include TLS, backups, monitoring, external secret management, connection pooling.

These missing parts are important in production. They are not included here because this lab focuses on understanding PostgreSQL replication and failover.

## Future labs

- [Logical replication with partitioned tables](labs/logical-replication-partitions/README.md)

New subfolders will demonstrate specific PostgreSQL behavior. Possible subjects are logical replication, replication slots, WAL, backup and recovery, locking, isolation levels, and performance behavior.

Each lab should be small, runnable, and focused on explaining why PostgreSQL behaves in a specific way.
