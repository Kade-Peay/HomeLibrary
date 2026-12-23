from sqlmodel import Session

from app.db import engine
from app.seed import seed_if_empty


def test_seed_only_fills_an_empty_catalog(client):
    with Session(engine) as session:
        assert seed_if_empty(session) == 5
        assert seed_if_empty(session) == 0
    assert len(client.get("/api/books").json()) == 5

