import sqlite3

import pytest

from parking_bot.db import connect, init_db


def test_init_db_seeds_reference_data(conn):
    assert conn.execute("SELECT COUNT(*) FROM working_hours").fetchone()[0] == 7
    assert conn.execute("SELECT COUNT(*) FROM prices").fetchone()[0] == 6
    assert conn.execute("SELECT COUNT(*) FROM parking_spaces").fetchone()[0] == 60


def test_init_db_is_idempotent(conn):
    init_db(conn)
    init_db(conn)

    assert conn.execute("SELECT COUNT(*) FROM parking_spaces").fetchone()[0] == 60
    assert conn.execute("SELECT COUNT(*) FROM prices").fetchone()[0] == 6


def test_init_db_without_seed_creates_empty_tables():
    connection = connect(":memory:")
    init_db(connection, seed=False)

    assert connection.execute("SELECT COUNT(*) FROM prices").fetchone()[0] == 0


def test_schema_rejects_inverted_period(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO reservations (first_name, last_name, car_number, space_id, "
            "start_at, end_at, created_at) VALUES ('A', 'B', 'AA1234BB', 1, "
            "'2030-01-02T10:00', '2030-01-01T10:00', '2030-01-01T00:00')"
        )


def test_connect_creates_parent_directory(tmp_path):
    path = tmp_path / "nested" / "parking.db"
    connection = connect(path)
    init_db(connection)
    connection.close()

    assert path.exists()
