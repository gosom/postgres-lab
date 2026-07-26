#!/usr/bin/env python3

import time

from common import PASSWORD, cleanup, psql, start_cluster

start_cluster()

try:
    print("\n1. Create the partitioned table and first partition on both databases.")
    table_sql = """
        CREATE TABLE orders_root_false (
            id integer NOT NULL,
            ordered_on date NOT NULL,
            description text NOT NULL
        ) PARTITION BY RANGE (ordered_on);

        CREATE TABLE orders_root_false_2026_q1
            PARTITION OF orders_root_false
            FOR VALUES FROM ('2026-01-01') TO ('2026-04-01');
    """
    psql("publisher", table_sql)
    psql("subscriber", table_sql)

    print("\n2. Publish all tables using each leaf partition's identity.")
    psql(
        "publisher",
        """
        CREATE PUBLICATION partition_root_false_pub
            FOR ALL TABLES
            WITH (publish_via_partition_root = false);
        """,
    )
    psql(
        "subscriber",
        f"""
        CREATE SUBSCRIPTION partition_root_false_sub
            CONNECTION 'host=haproxy port=5000 dbname=postgres user=postgres password={PASSWORD}'
            PUBLICATION partition_root_false_pub;
        """,
    )

    print("\n3. Insert into the existing Q1 partition. It is replicated normally.")
    psql(
        "publisher",
        "INSERT INTO orders_root_false VALUES (1, '2026-02-01', 'first partition');",
    )
    time.sleep(2)
    psql("subscriber", "SELECT * FROM orders_root_false ORDER BY id;")

    print("\n4. Create Q2 on both databases and insert on the publisher.")
    q2_sql = """
        CREATE TABLE orders_root_false_2026_q2
            PARTITION OF orders_root_false
            FOR VALUES FROM ('2026-04-01') TO ('2026-07-01');
    """
    psql("subscriber", q2_sql)
    psql("publisher", q2_sql)
    psql(
        "publisher",
        "INSERT INTO orders_root_false VALUES (2, '2026-05-01', 'Q2 before refresh');",
    )
    time.sleep(2)

    print("\nQ2 is already part of the FOR ALL TABLES publication:")
    psql(
        "publisher",
        """
        SELECT tablename
        FROM pg_publication_tables
        WHERE pubname = 'partition_root_false_pub'
        ORDER BY tablename;
        """,
    )
    print("But the Q2 row is not on the subscriber yet:")
    psql("subscriber", "SELECT * FROM orders_root_false ORDER BY id;")

    print("\n5. Refresh the subscription. The Q2 row is now copied.")
    psql(
        "subscriber",
        "ALTER SUBSCRIPTION partition_root_false_sub REFRESH PUBLICATION;",
    )
    time.sleep(2)
    psql("subscriber", "SELECT * FROM orders_root_false ORDER BY id;")

    print("\n6. Repeat with Q3: no row before refresh, row after refresh.")
    q3_sql = """
        CREATE TABLE orders_root_false_2026_q3
            PARTITION OF orders_root_false
            FOR VALUES FROM ('2026-07-01') TO ('2026-10-01');
    """
    psql("subscriber", q3_sql)
    psql("publisher", q3_sql)
    psql(
        "publisher",
        "INSERT INTO orders_root_false VALUES (3, '2026-08-01', 'Q3 before refresh');",
    )
    time.sleep(2)
    print("Before refresh:")
    psql("subscriber", "SELECT * FROM orders_root_false ORDER BY id;")

    psql(
        "subscriber",
        "ALTER SUBSCRIPTION partition_root_false_sub REFRESH PUBLICATION;",
    )
    time.sleep(2)
    print("After refresh:")
    psql(
        "subscriber",
        """
        SELECT tableoid::regclass AS partition, id, ordered_on, description
        FROM orders_root_false
        ORDER BY id;
        """,
    )

    print("\n7. Truncate Q3 directly on the publisher.")
    psql("publisher", "TRUNCATE orders_root_false_2026_q3;")
    time.sleep(2)

    print("\nRows on the subscriber after the leaf partition TRUNCATE:")
    psql(
        "subscriber",
        """
        SELECT tableoid::regclass AS partition, id, ordered_on, description
        FROM orders_root_false
        ORDER BY id;
        """,
    )
    print("The Q3 row was removed because the leaf partition TRUNCATE was replicated.")

    print("\n8. Truncate the partitioned table on the publisher.")
    psql("publisher", "TRUNCATE orders_root_false;")
    time.sleep(2)

    print("\nRows on the subscriber after the root table TRUNCATE:")
    psql(
        "subscriber",
        """
        SELECT tableoid::regclass AS partition, id, ordered_on, description
        FROM orders_root_false
        ORDER BY id;
        """,
    )
    print("All rows were removed from the subscriber.")
finally:
    cleanup(
        "partition_root_false_sub",
        "partition_root_false_pub",
        "orders_root_false",
    )
