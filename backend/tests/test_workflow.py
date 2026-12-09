from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main
from app.db import get_db
from app.providers import Product, ProviderError


@pytest.fixture
def client(tmp_path, monkeypatch):
    database = tmp_path / "test.db"
    url = f"sqlite:///{database}"
    engine = create_engine(url, connect_args={"check_same_thread": False})
    monkeypatch.setattr("app.db.engine", engine)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
    command.upgrade(config, "head")
    sessions = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with sessions() as db:
            yield db

    main.app.dependency_overrides[get_db] = override
    with TestClient(main.app, base_url="http://localhost:8000") as test_client:
        yield test_client, engine, database
    main.app.dependency_overrides.clear()
    engine.dispose()


def create_occasion(client):
    person = client.post("/api/people", json={
        "name": "Private Name", "preferences": ["coffee"], "brands": ["Acme"], "notes": "private note",
    })
    assert person.status_code == 201
    occasion = client.post("/api/occasions", json={
        "person_id": person.json()["id"], "title": "Birthday", "date": "2027-01-03", "budget_cents": 5000,
    })
    assert occasion.status_code == 201
    return occasion.json()["id"]


def test_search_save_more_complete_and_persist(client, monkeypatch):
    c, engine, database = client
    oid = create_occasion(c)
    products = [Product(f"Gift {i}", f"https://www.fnac.pt/product/{i}") for i in range(13)]
    calls = []

    class Discovery:
        async def search(self, terms, include_amazon, excluded):
            calls.append((terms, include_amazon, excluded))
            return [p for p in products if p.url not in excluded]

    class Ranker:
        async def rank(self, preferences, brands, candidates):
            assert preferences == ["coffee"] and brands == ["Acme"]
            return list(range(len(candidates)))

    monkeypatch.setattr(main, "discovery", Discovery())
    monkeypatch.setattr(main, "ranker", Ranker())
    first = c.post(f"/api/occasions/{oid}/search", json={})
    assert first.status_code == 200 and len(first.json()["results"]) == 10
    assert first.json()["message"] is None
    assert c.get(f"/api/occasions/{oid}/gifts").json() == []
    assert calls[0][:2] == (["coffee", "Acme"], False)
    chosen = first.json()["results"][0]
    saved = c.post(f"/api/occasions/{oid}/gifts", json={"candidate_id": chosen["id"]})
    assert saved.status_code == 201
    assert c.post(f"/api/occasions/{oid}/gifts", json={"candidate_id": chosen["id"]}).status_code == 409
    more = c.post(f"/api/occasions/{oid}/search", json={"include_amazon": True})
    assert len(more.json()["results"]) == 3
    assert "3 of 10" in more.json()["message"]
    assert calls[1][1] is True and len(calls[1][2]) == 10
    assert c.patch(f"/api/occasions/{oid}/gifts/{saved.json()['id']}", json={"purchased": True}).json()["purchased"]
    assert c.post(f"/api/occasions/{oid}/complete").json()["completed"]
    assert c.post(f"/api/occasions/{oid}/search", json={}).status_code == 409
    assert c.patch(f"/api/occasions/{oid}/gifts/{saved.json()['id']}", json={"purchased": False}).status_code == 409
    assert c.get(f"/api/occasions/{oid}/gifts").json()[0]["purchased"]
    engine.dispose()
    reopened = create_engine(f"sqlite:///{database}")
    with reopened.connect() as conn:
        from sqlalchemy import text
        assert conn.execute(text("select completed from occasions")).scalar() == 1
        assert conn.execute(text("select purchased from gifts")).scalar() == 1
        assert conn.execute(text("select version_num from alembic_version")).scalar() == "0001"
    reopened.dispose()


def test_candidate_boundary_and_provider_errors(client, monkeypatch):
    c, _, _ = client
    oid = create_occasion(c)

    class Discovery:
        async def search(self, terms, include_amazon, excluded):
            return [Product("allowed", "https://fnac.pt/a"), Product("amazon", "https://www.amazon.es/b"),
                    Product("fake", "https://fnac.pt.attacker.example/c")]

    class Ranker:
        async def rank(self, preferences, brands, candidates):
            assert [p.title for p in candidates] == ["allowed"]
            return [99]

    monkeypatch.setattr(main, "discovery", Discovery())
    monkeypatch.setattr(main, "ranker", Ranker())
    response = c.post(f"/api/occasions/{oid}/search", json={})
    assert response.status_code == 502 and "invalid candidate" in response.json()["detail"]
    assert c.get(f"/api/occasions/{oid}/gifts").json() == []
    assert c.post(f"/api/occasions/{oid}/gifts", json={"candidate_id": 999}).status_code == 404

    class Failure:
        async def search(self, *args):
            raise ProviderError("Brave unavailable")

    monkeypatch.setattr(main, "discovery", Failure())
    response = c.post(f"/api/occasions/{oid}/search", json={})
    assert response.status_code == 502 and response.json()["detail"] == "Brave unavailable"


def test_validation_and_origin(client):
    c, _, _ = client
    assert c.post("/api/people", json={"name": " "}).status_code == 422
    assert c.post("/api/occasions", json={"person_id": 999, "title": "x"}).status_code == 404
    assert c.get("/api/people", headers={"Origin": "https://attacker.example"}).status_code == 403
    assert c.get("/api/people", headers={"Host": "attacker.example"}).status_code == 400
