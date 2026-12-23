import os
import tempfile

# Point the app at a throwaway database before anything imports it.
os.environ["DATABASE_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["RUN_SCHEDULER"] = "false"  # tests call process_loans() directly

import shutil  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, SQLModel  # noqa: E402

from app import covers  # noqa: E402
from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests never reach Open Library: cover downloads fail like the network is down, unless a test
    swaps in its own fake. Saved covers are cleared between tests."""
    def offline(url):
        raise OSError("no network in tests")
    monkeypatch.setattr(covers, "_download", offline)
    shutil.rmtree(covers.COVERS_DIR, ignore_errors=True)


@pytest.fixture
def client():
    """A client with an empty database, not logged in."""
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    with TestClient(app, base_url="http://localhost") as c:
        yield c


def make_user(name: str, email: str) -> None:
    with Session(engine) as session:
        session.add(User(name=name, email=email, password_hash=hash_password(PASSWORD)))
        session.commit()


@pytest.fixture
def admin(client):
    """The same client, logged in as Kade."""
    make_user("Kade", "kade@example.com")
    r = client.post("/api/auth/login", json={"email": "kade@example.com", "password": PASSWORD})
    assert r.status_code == 200
    return client
