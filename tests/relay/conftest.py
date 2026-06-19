import pytest

from relay.server import RelayServer


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "relay.db"


@pytest.fixture
def relay_server(db_path):
    return RelayServer(host="localhost", port=0, db_path=db_path)


@pytest.fixture
def make_relay_server(db_path):
    def _make(**overrides):
        kwargs = {"host": "localhost", "port": 0, "db_path": db_path}
        kwargs.update(overrides)
        return RelayServer(**kwargs)
    return _make
