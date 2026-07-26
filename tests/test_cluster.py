import json
import os
import subprocess
import time
import unittest
from pathlib import Path
from typing import Callable


ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILE = Path(os.environ.get("COMPOSE_FILE", ROOT / "compose.yaml"))
SUPERUSER_PASSWORD = os.environ.get("POSTGRES_SUPERUSER_PASSWORD", "postgres")
RUN_CLUSTER_TESTS = os.environ.get("RUN_CLUSTER_TESTS") == "1"


class ComposeCluster:
    nodes = ("postgres1", "postgres2", "postgres3")

    def compose(
        self,
        *args: str,
        timeout: int = 60,
        check: bool = True,
    ) -> str:
        result = subprocess.run(
            ["docker", "compose", "-f", str(COMPOSE_FILE), *args],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        if check and result.returncode != 0:
            command = " ".join(result.args)
            raise RuntimeError(
                f"command failed ({result.returncode}): {command}\n"
                f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            )
        return result.stdout.strip()

    def control_node(self) -> str:
        running = set(self.compose("ps", "--status", "running", "--services").splitlines())
        for node in self.nodes:
            if node in running:
                return node
        raise RuntimeError("no running Patroni node is available")

    def members(self) -> list[dict[str, object]]:
        output = self.compose(
            "exec",
            "-T",
            self.control_node(),
            "patronictl",
            "-c",
            "/etc/patroni/patroni.yml",
            "list",
            "-f",
            "json",
        )
        return json.loads(output)

    def topology_ready(self) -> bool:
        members = self.members()
        leaders = [
            member
            for member in members
            if member["Role"] == "Leader" and member["State"] == "running"
        ]
        replicas = [
            member
            for member in members
            if member["Role"] != "Leader" and member["State"] == "streaming"
        ]
        return len(leaders) == 1 and len(replicas) == 2

    def leader(self) -> str:
        for member in self.members():
            if member["Role"] == "Leader" and member["State"] == "running":
                return str(member["Member"])
        raise RuntimeError("Patroni reports no running leader")

    def replicas(self) -> list[str]:
        return [
            str(member["Member"])
            for member in self.members()
            if member["Role"] != "Leader" and member["State"] == "streaming"
        ]

    def query_writer(self, sql: str) -> str:
        return self.compose(
            "exec",
            "-T",
            "-e",
            f"PGPASSWORD={SUPERUSER_PASSWORD}",
            "-e",
            "PGCONNECT_TIMEOUT=5",
            "-e",
            "PGOPTIONS=-c statement_timeout=10000",
            self.control_node(),
            "psql",
            "-X",
            "-h",
            "haproxy",
            "-p",
            "5000",
            "-U",
            "postgres",
            "-d",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            "-Atc",
            sql,
            timeout=30,
        )

    def query_node(self, node: str, sql: str) -> str:
        return self.compose(
            "exec",
            "-T",
            node,
            "psql",
            "-X",
            "-U",
            "postgres",
            "-d",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            "-Atc",
            sql,
            timeout=30,
        )

    def writer_ready(self) -> bool:
        return self.query_writer("select 1") == "1"

    def quorum_ready(self) -> bool:
        result = self.query_writer(
            "select current_setting('synchronous_standby_names');"
            "select count(*) from pg_stat_replication where state = 'streaming';"
            "select count(*) from pg_stat_replication where sync_state = 'quorum';"
        ).splitlines()
        return (
            len(result) == 3
            and result[0].startswith("ANY 1 (")
            and result[1:] == ["2", "2"]
        )

    def single_replica_quorum_ready(self) -> bool:
        result = self.query_writer(
            "select current_setting('synchronous_standby_names');"
            "select count(*) from pg_stat_replication "
            "where state = 'streaming' and sync_state = 'quorum';"
        ).splitlines()
        return (
            len(result) == 2
            and result[0].startswith("ANY 1 (")
            and result[1] == "1"
        )

    def node_has_marker(self, node: str, marker: str) -> bool:
        count = self.query_node(
            node,
            f"select count(*) from public.ha_smoke_test where id = '{marker}';",
        )
        return count == "1"

    def wait_for(
        self,
        description: str,
        predicate: Callable[[], bool],
        timeout: int,
    ) -> None:
        deadline = time.monotonic() + timeout
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            try:
                if predicate():
                    return
            except (json.JSONDecodeError, RuntimeError, subprocess.TimeoutExpired) as error:
                last_error = error
            time.sleep(2)

        detail = f"; last error: {last_error}" if last_error else ""
        raise AssertionError(f"timed out waiting for {description}{detail}")


@unittest.skipUnless(
    RUN_CLUSTER_TESTS,
    "set RUN_CLUSTER_TESTS=1 to run disruptive Docker cluster tests",
)
class ClusterIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cluster = ComposeCluster()
        self.stopped_services: list[str] = []
        self.table_created = False

    def tearDown(self) -> None:
        for service in self.stopped_services.copy():
            try:
                self.cluster.compose("start", service, timeout=60)
                self.stopped_services.remove(service)
            except (RuntimeError, subprocess.TimeoutExpired):
                pass

        if self.table_created:
            try:
                self.cluster.wait_for("writer cleanup", self.cluster.writer_ready, 60)
                self.cluster.query_writer("drop table if exists public.ha_smoke_test;")
            except (AssertionError, RuntimeError, subprocess.TimeoutExpired):
                pass

    def stop(self, service: str) -> None:
        self.cluster.compose("stop", "-t", "0", service, timeout=60)
        self.stopped_services.append(service)

    def start(self, service: str) -> None:
        self.cluster.compose("start", service, timeout=60)
        self.stopped_services.remove(service)

    def test_quorum_replication_failover_and_rejoin(self) -> None:
        self.cluster.wait_for("one leader and two replicas", self.cluster.topology_ready, 120)
        self.cluster.wait_for("HAProxy writer", self.cluster.writer_ready, 30)
        self.cluster.wait_for("ANY 1 quorum", self.cluster.quorum_ready, 60)

        initial_leader = self.cluster.leader()
        initial_replicas = self.cluster.replicas()
        self.assertEqual(len(initial_replicas), 2)

        marker = f"verify-{int(time.time())}-{os.getpid()}"
        initial_marker = f"{marker}-initial"
        degraded_marker = f"{marker}-degraded"
        failover_marker = f"{marker}-failover"

        self.cluster.query_writer(
            "create table if not exists public.ha_smoke_test "
            "(id text primary key, created_at timestamptz not null default now());"
            f"insert into public.ha_smoke_test (id) values ('{initial_marker}');"
        )
        self.table_created = True
        for replica in initial_replicas:
            self.cluster.wait_for(
                f"initial marker on {replica}",
                lambda replica=replica: self.cluster.node_has_marker(replica, initial_marker),
                30,
            )

        stopped_replica, remaining_replica = initial_replicas
        self.stop(stopped_replica)
        self.cluster.wait_for(
            "one remaining quorum standby",
            self.cluster.single_replica_quorum_ready,
            60,
        )
        self.cluster.query_writer(
            f"insert into public.ha_smoke_test (id) values ('{degraded_marker}');"
        )
        self.cluster.wait_for(
            f"degraded marker on {remaining_replica}",
            lambda: self.cluster.node_has_marker(remaining_replica, degraded_marker),
            30,
        )

        self.start(stopped_replica)
        self.cluster.wait_for("restored topology", self.cluster.topology_ready, 120)
        self.cluster.wait_for("restored quorum", self.cluster.quorum_ready, 60)
        self.cluster.wait_for(
            f"replica catch-up on {stopped_replica}",
            lambda: self.cluster.node_has_marker(stopped_replica, degraded_marker),
            60,
        )

        old_leader = self.cluster.leader()
        self.assertEqual(old_leader, initial_leader)
        self.cluster.query_writer(
            f"insert into public.ha_smoke_test (id) values ('{failover_marker}');"
        )
        self.stop(old_leader)
        self.cluster.wait_for(
            "a different leader",
            lambda: self.cluster.leader() != old_leader,
            120,
        )
        self.cluster.wait_for("HAProxy writer rerouting", self.cluster.writer_ready, 60)
        self.assertEqual(
            self.cluster.query_writer(
                f"select count(*) from public.ha_smoke_test where id = '{failover_marker}';"
            ),
            "1",
        )

        self.start(old_leader)
        self.cluster.wait_for("former leader rejoin", self.cluster.topology_ready, 180)
        self.cluster.wait_for("rejoined quorum", self.cluster.quorum_ready, 60)
        self.cluster.wait_for(
            f"failover marker on former leader {old_leader}",
            lambda: self.cluster.node_has_marker(old_leader, failover_marker),
            60,
        )

        self.cluster.query_writer("drop table public.ha_smoke_test;")
        self.table_created = False


if __name__ == "__main__":
    unittest.main()
