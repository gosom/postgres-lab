import os
import subprocess
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
LAB_DIR = Path(__file__).resolve().parent
PASSWORD = os.environ.get("POSTGRES_SUPERUSER_PASSWORD", "postgres")
COMPOSE = [
    "docker",
    "compose",
    "--project-name",
    "postgres-lab",
    "-f",
    str(REPOSITORY_ROOT / "compose.yaml"),
    "-f",
    str(LAB_DIR / "compose.yaml"),
]


def compose(*arguments):
    subprocess.run([*COMPOSE, *arguments], cwd=REPOSITORY_ROOT, check=True)


def psql(database, sql, check=True):
    connection = ["-h", "haproxy", "-p", "5000"] if database == "publisher" else []
    subprocess.run(
        [
            *COMPOSE,
            "exec",
            "-T",
            "-e",
            f"PGPASSWORD={PASSWORD}",
            "logical-subscriber",
            "psql",
            "-X",
            *connection,
            "-U",
            "postgres",
            "-d",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            sql,
        ],
        cwd=REPOSITORY_ROOT,
        check=check,
    )


def start_cluster():
    print("Starting the PostgreSQL cluster and logical subscriber...")
    compose("build", "postgres1")
    compose("up", "-d", "--wait")


def cleanup(subscription, publication, table):
    print("\nCleaning up the demonstration...")
    psql("subscriber", f"DROP SUBSCRIPTION IF EXISTS {subscription};", check=False)
    psql("subscriber", f"DROP TABLE IF EXISTS {table} CASCADE;", check=False)
    psql("publisher", f"DROP PUBLICATION IF EXISTS {publication};", check=False)
    psql("publisher", f"DROP TABLE IF EXISTS {table} CASCADE;", check=False)
