"""Give every bot test its own initialized database: posting records deliveries."""

import pytest

from src.core import config


@pytest.fixture(autouse=True)
def bot_db(initialized_db, monkeypatch) -> str:
    monkeypatch.setattr(config, "DB_PATH", initialized_db)
    return initialized_db
