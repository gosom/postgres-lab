#!/usr/bin/env python3

import time

from common import PASSWORD, cleanup, psql, start_cluster

start_cluster()

try:
    print("\n1. Create the partitioned table and first partition on both databases.")
    table_sql = """
        CREATE TABLE orders_root_true (
            id integer NOT NULL,
            ordered_on date NOT NULL,
            description text NOT NULL
        ) PARTITION BY RANGE (ordered_on);

        CREATE TABLE orders_root_true_2026_q1
            PARTITION OF orders_root_true
            FOR VALUES FROM ('2026-01-01') TO ('2026-04-01');
    """
    psql("publisher", table_sql)
    psql("subscriber", table_sql)

    print("\n2. Publish all tables using the partitioned root identity.")
    psql(
        "publisher",
        """
        CREATE PUBLICATION partition_root_true_pub
            FOR ALL TABLES
            WITH (publish_via_partition_root = true);
        """,
    )
    psql(
        "subscriber",
        f"""
        CREATE SUBSCRIPTION partition_root_true_sub
            CONNECTION 'host=haproxy port=5000 dbname=postgres user=postgres password={PASSWORD}'
            PUBLICATION partition_root_true_pub;
        """,
    )

    print("\n3. Insert into the existing partition.")
    psql(
        "publisher",
        "INSERT INTO orders_root_true VALUES (1, '2026-02-01', 'first partition');",
    )
    time.sleep(2)

    print("\n4. Create Q2 on both databases, then insert on the publisher.")
    q2_sql = """
        CREATE TABLE orders_root_true_2026_q2
            PARTITION OF orders_root_true
            FOR VALUES FROM ('2026-04-01') TO ('2026-07-01');
    """
    psql("subscriber", q2_sql)
    psql("publisher", q2_sql)
    psql(
        "publisher",
        "INSERT INTO orders_root_true VALUES (2, '2026-05-01', 'new Q2 partition');",
    )
    time.sleep(2)

    print("\n5. Create Q3 and insert again. No subscription refresh is needed.")
    q3_sql = """
        CREATE TABLE orders_root_true_2026_q3
            PARTITION OF orders_root_true
            FOR VALUES FROM ('2026-07-01') TO ('2026-10-01');
    """
    psql("subscriber", q3_sql)
    psql("publisher", q3_sql)
    psql(
        "publisher",
        "INSERT INTO orders_root_true VALUES (3, '2026-08-01', 'new Q3 partition');",
    )
    time.sleep(2)

    print("\nRows on the subscriber:")
    psql(
        "subscriber",
        """
        SELECT tableoid::regclass AS partition, id, ordered_on, description
        FROM orders_root_true
        ORDER BY id;
        """,
    )
    print("All three rows were replicated through the root table identity.")

    print("\n6. Truncate Q3 directly on the publisher.")
    psql("publisher", "TRUNCATE orders_root_true_2026_q3;")
    time.sleep(2)

    print("\nRows on the subscriber after the leaf partition TRUNCATE:")
    psql(
        "subscriber",
        """
        SELECT tableoid::regclass AS partition, id, ordered_on, description
        FROM orders_root_true
        ORDER BY id;
        """,
    )
    print("The Q3 row remains because the leaf partition TRUNCATE was not replicated.")

    print("\n7. Truncate the partitioned table on the publisher.")
    psql("publisher", "TRUNCATE orders_root_true;")
    time.sleep(2)

    print("\nRows on the subscriber after the root table TRUNCATE:")
    psql(
        "subscriber",
        """
        SELECT tableoid::regclass AS partition, id, ordered_on, description
        FROM orders_root_true
        ORDER BY id;
        """,
    )
    print("All rows were removed from the subscriber.")
finally:
    cleanup(
        "partition_root_true_sub",
        "partition_root_true_pub",
        "orders_root_true",
    )
