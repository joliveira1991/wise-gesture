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

    class NoEnrichment:
        async def enrich(self, products, domains, include_amazon):
            return products

    monkeypatch.setattr(main, "enricher", NoEnrichment())
    main.app.dependency_overrides[get_db] = override
    with TestClient(main.app, base_url="http://localhost:8000") as test_client:
        yield test_client, engine, database
    main.app.dependency_overrides.clear()
    engine.dispose()


def create_occasion(client):
    person = client.post("/api/people", json={
        "name": "Private Name", "preferences": ["coffee"], "brands": ["Acme"], "notes": "private note", "age": 34,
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
    products = [Product(f"Gift {i}", f"https://www.fnac.pt/product/{i}", price="10,00 €") for i in range(13)]
    calls = []

    class Discovery:
        async def search(self, terms, include_amazon, excluded):
            calls.append((terms, include_amazon, excluded))
            return [p for p in products if p.url not in excluded]

    class Ranker:
        async def ideas(self, preferences, brands, age, budget_eur=None):
            assert age == 34
            return ["espresso machine"]

        async def rank(self, preferences, brands, candidates, age, budget_eur=None):
            assert preferences == ["coffee"] and brands == ["Acme"] and age == 34
            return list(range(len(candidates)))

    monkeypatch.setattr(main, "discovery", Discovery())
    monkeypatch.setattr(main, "ranker", Ranker())
    first = c.post(f"/api/occasions/{oid}/search", json={})
    assert first.status_code == 200 and len(first.json()["results"]) == 10
    assert first.json()["message"] is None
    assert c.get(f"/api/occasions/{oid}/gifts").json() == []
    assert calls[0][:2] == (["espresso machine"], False)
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
        assert conn.execute(text("select version_num from alembic_version")).scalar() == "0002"
    reopened.dispose()


def test_candidate_boundary_and_provider_errors(client, monkeypatch):
    c, _, _ = client
    oid = create_occasion(c)

    class Discovery:
        async def search(self, terms, include_amazon, excluded):
            return [Product("allowed", "https://fnac.pt/a", price="10,00 €"), Product("amazon", "https://www.amazon.es/b"),
                    Product("fake", "https://fnac.pt.attacker.example/c")]

    class Ranker:
        async def ideas(self, preferences, brands, age, budget_eur=None):
            return []

        async def rank(self, preferences, brands, candidates, age, budget_eur=None):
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


def test_search_saves_preview_and_drops_listing_pages(client, monkeypatch):
    c, _, _ = client
    oid = create_occasion(c)

    class Discovery:
        async def search(self, terms, include_amazon, excluded):
            return [Product("Espresso machine", "https://fnac.pt/p/1"), Product("Coffee category", "https://fnac.pt/c/2")]

    class Enricher:
        async def enrich(self, products, domains, include_amazon):
            return [Product("Espresso machine X", products[0].url, "https://cdn.fnac.pt/1.jpg", "39,99 €", None, True),
                    Product("Coffee category", products[1].url, None, None, None, False)]

    class Ranker:
        async def ideas(self, preferences, brands, age, budget_eur=None):
            return ["espresso machine"]

        async def rank(self, preferences, brands, candidates, age, budget_eur=None):
            assert [p.title for p in candidates] == ["Espresso machine X"]
            return [0]

    monkeypatch.setattr(main, "discovery", Discovery())
    monkeypatch.setattr(main, "enricher", Enricher())
    monkeypatch.setattr(main, "ranker", Ranker())
    result = c.post(f"/api/occasions/{oid}/search", json={}).json()["results"]
    assert [(r["title"], r["image_url"], r["price"]) for r in result] == [("Espresso machine X", "https://cdn.fnac.pt/1.jpg", "39,99 €")]
    saved = c.post(f"/api/occasions/{oid}/gifts", json={"candidate_id": result[0]["id"]}).json()
    assert saved["candidate"]["image_url"] == "https://cdn.fnac.pt/1.jpg"


def test_search_passes_focus_to_ai(client, monkeypatch):
    c, _, _ = client
    oid = create_occasion(c)
    seen = []

    class Discovery:
        async def search(self, terms, include_amazon, excluded):
            return []

    class Enricher:
        async def enrich(self, products, domains, include_amazon):
            return products

    class Ranker:
        async def ideas(self, preferences, brands, age, budget_eur=None, focus=None):
            seen.append((focus, preferences, brands))
            return ["x"]

        async def rank(self, preferences, brands, candidates, age, budget_eur=None, focus=None):
            return []

    monkeypatch.setattr(main, "discovery", Discovery())
    monkeypatch.setattr(main, "enricher", Enricher())
    monkeypatch.setattr(main, "ranker", Ranker())
    assert c.post(f"/api/occasions/{oid}/search", json={"focus": "  a winter jacket "}).status_code == 200
    assert c.post(f"/api/occasions/{oid}/search", json={"focus": "x" * 201}).status_code == 422
    assert seen == [("a winter jacket", [], [])]


def test_person_age_validation(client):
    c, _, _ = client
    assert c.post("/api/people", json={"name": "A", "age": -1}).status_code == 422
    assert c.post("/api/people", json={"name": "A", "age": 121}).status_code == 422
    person = c.post("/api/people", json={"name": "A", "age": 8}).json()
    assert person["age"] == 8
    assert c.put(f"/api/people/{person['id']}", json={"name": "A"}).json()["age"] is None


def test_search_drops_products_over_budget(client, monkeypatch):
    c, _, _ = client
    oid = create_occasion(c)
    seen = {}

    class Discovery:
        async def search(self, terms, include_amazon, excluded):
            return [Product("Cheap", "https://fnac.pt/p/1"), Product("Luxury", "https://fnac.pt/p/2"), Product("Unknown", "https://fnac.pt/p/3", description="Desde 1.290,00 €"), Product("No price", "https://fnac.pt/p/4")]

    class Enricher:
        async def enrich(self, products, domains, include_amazon):
            from dataclasses import replace
            return [replace(products[0], price="39,90 €"), replace(products[1], price="190 €"), products[2], products[3]]

    class Ranker:
        async def ideas(self, preferences, brands, age, budget_eur=None):
            seen["ideas"] = budget_eur
            return ["x"]

        async def rank(self, preferences, brands, candidates, age, budget_eur=None):
            seen["rank"] = budget_eur
            return list(range(len(candidates)))

    monkeypatch.setattr(main, "discovery", Discovery())
    monkeypatch.setattr(main, "enricher", Enricher())
    monkeypatch.setattr(main, "ranker", Ranker())
    results = c.post(f"/api/occasions/{oid}/search", json={}).json()["results"]
    assert [r["title"] for r in results] == ["Cheap"]  # luxury, over-budget hint and unknown prices are dropped
    assert seen == {"ideas": 50, "rank": 50}


def test_preview_and_add_from_url(client, monkeypatch):
    c, _, _ = client
    oid = create_occasion(c)

    class Enricher:
        async def preview(self, url, domains, include_amazon):
            return Product("Sweat", url, "https://cdn.example/x.jpg", "44,50 €", None, True) if "sweat" in url else None

    monkeypatch.setattr(main, "enricher", Enricher())
    url = "https://www.fnac.pt/products/sweat?variant=1"
    assert c.post("/api/product-preview", json={"url": url}).json()["price"] == "44,50 €"
    assert c.post("/api/product-preview", json={"url": "https://www.fnac.pt/products/none"}).json()["found"] is False
    assert c.post("/api/product-preview", json={"url": "http://www.fnac.pt/p"}).status_code == 422
    assert c.post("/api/product-preview", json={"url": "https://evil.example/p"}).status_code == 422
    gift = c.post(f"/api/occasions/{oid}/gifts/from-url", json={"url": url, "title": "Sweat", "price": "39.9", "image_url": "https://cdn.example/x.jpg"})
    assert gift.status_code == 201 and gift.json()["candidate"]["price"] == "39,9 €"
    assert c.post(f"/api/occasions/{oid}/gifts/from-url", json={"url": url, "title": "Sweat"}).status_code == 409
    assert c.post(f"/api/occasions/{oid}/gifts/from-url", json={"url": "https://evil.example/p", "title": "x"}).status_code == 422
    assert len(c.get(f"/api/occasions/{oid}/gifts").json()) == 1


def test_remove_gift(client, monkeypatch):
    c, _, _ = client
    oid = create_occasion(c)

    class Enricher:
        async def preview(self, url, domains, include_amazon):
            return Product("Sweater", url, None, "20,00 €", None, True)

    monkeypatch.setattr(main, "enricher", Enricher())
    gift = c.post(f"/api/occasions/{oid}/gifts/from-url", json={"url": "https://www.fnac.pt/p/1", "title": "Sweater"}).json()
    assert c.delete(f"/api/occasions/{oid}/gifts/{gift['id']}").json() == {"removed": True}
    assert c.get(f"/api/occasions/{oid}/gifts").json() == []
    assert c.delete(f"/api/occasions/{oid}/gifts/{gift['id']}").status_code == 404
