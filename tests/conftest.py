from __future__ import annotations

import pytest

from parking_bot.db import ParkingRepository, connect, init_db


@pytest.fixture
def conn():
    connection = connect(":memory:")
    init_db(connection)
    yield connection
    connection.close()


@pytest.fixture
def repo(conn) -> ParkingRepository:
    return ParkingRepository(conn)
