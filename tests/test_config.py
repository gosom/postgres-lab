import json
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ConfigurationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        result = subprocess.run(
            ["docker", "compose", "-f", str(ROOT / "compose.yaml"), "config", "--format", "json"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"docker compose config failed:\n{result.stderr}")
        cls.compose = json.loads(result.stdout)

    def test_repository_contains_python_test_layout(self) -> None:
        expected = [
            ROOT / "tests" / "test_config.py",
            ROOT / "tests" / "test_cluster.py",
            ROOT / "docker" / "patroni" / "Dockerfile",
            ROOT / "docker" / "patroni" / "patroni.yml",
            ROOT / "docker" / "haproxy" / "haproxy.cfg",
            ROOT / ".env",
            ROOT / ".gitignore",
        ]
        for path in expected:
            with self.subTest(path=path.relative_to(ROOT)):
                self.assertTrue(path.is_file())

        self.assertFalse((ROOT / "tests" / "config_test.sh").exists())
        self.assertFalse((ROOT / "scripts" / "verify-cluster.sh").exists())

    def test_compose_defines_only_the_expected_services(self) -> None:
        expected = {
            "etcd1",
            "etcd2",
            "etcd3",
            "postgres1",
            "postgres2",
            "postgres3",
            "haproxy",
        }
        self.assertEqual(set(self.compose["services"]), expected)

    def test_compose_uses_only_the_default_network(self) -> None:
        self.assertEqual(set(self.compose.get("networks", {})), {"default"})

    def test_database_and_etcd_nodes_use_persistent_volumes(self) -> None:
        services = self.compose["services"]
        for name in ("postgres1", "postgres2", "postgres3"):
            with self.subTest(service=name):
                self.assertIn("build", services[name])
                self.assertTrue(services[name].get("volumes"))

        for name in ("etcd1", "etcd2", "etcd3"):
            with self.subTest(service=name):
                self.assertTrue(services[name].get("volumes"))

    def test_haproxy_publishes_writer_and_replica_endpoints(self) -> None:
        ports = self.compose["services"]["haproxy"].get("ports", [])
        self.assertGreaterEqual(len(ports), 2)

    def test_patroni_uses_strict_any_one_quorum_replication(self) -> None:
        config = (ROOT / "docker" / "patroni" / "patroni.yml").read_text()
        expected = [
            "synchronous_mode: quorum",
            "synchronous_node_count: 1",
            "synchronous_mode_strict: true",
            'synchronous_commit: "on"',
            "wal_level: logical",
            "use_pg_rewind: true",
            "data-checksums",
            "etcd3:",
        ]
        for value in expected:
            with self.subTest(value=value):
                self.assertIn(value, config)

    def test_haproxy_uses_patroni_role_health_checks(self) -> None:
        config = (ROOT / "docker" / "haproxy" / "haproxy.cfg").read_text()
        self.assertIn("option httpchk GET /primary", config)
        self.assertIn("option httpchk GET /replica", config)

    def test_obsolete_etcd_api_environment_variable_is_absent(self) -> None:
        self.assertNotIn("ETCDCTL_API", (ROOT / "compose.yaml").read_text())

    def test_demo_environment_is_committed_and_python_cache_is_ignored(self) -> None:
        ignored = (ROOT / ".gitignore").read_text().splitlines()
        self.assertNotIn(".env", ignored)
        self.assertIn("__pycache__/", ignored)
        self.assertIn("*.py[cod]", ignored)

if __name__ == "__main__":
    unittest.main()
