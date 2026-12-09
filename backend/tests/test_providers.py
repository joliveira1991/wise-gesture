import json

import httpx
import pytest

from app import providers
from app.providers import BraveDiscovery, OpenAIRanker, Product, ProviderError, allowed_url, life_phase, parse_product_page, site_queries


@pytest.mark.parametrize(("url", "include", "expected"), [
    ("https://fnac.pt/a", False, True),
    ("https://x.fnac.pt/a", False, True),
    ("https://fnac.pt.attacker.test/a", False, False),
    ("https://amazon.es/a", False, False),
    ("https://www.amazon.es/a", True, True),
    ("https://amazon.es.attacker.test/a", True, False),
    ("https://www.amazon.com.br/a", False, False),
    ("https://www.amazon.com.br/a", True, False),
    ("http://fnac.pt/a", False, False),
    ("https://fnac.pt@attacker.test/a", False, False),
    ("https://fnac.pt:444/a", False, False),
])
def test_url_allowlist(url, include, expected):
    assert allowed_url(url, ("fnac.pt",), include) is expected


@pytest.mark.asyncio
async def test_brave_query_privacy_and_filter(monkeypatch):
    monkeypatch.setenv("BRAVE_API_KEY", "not-a-real-key")
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"web": {"results": [
            {"title": "Coffee machine", "url": "https://fnac.pt/product/1"},
            {"title": "Amazon", "url": "https://www.amazon.es/product/2"},
            {"title": "Wrong host", "url": "https://fnac.pt.attacker.test/product/3"},
        ]}})

    real = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **kwargs: real(transport=httpx.MockTransport(handler), **kwargs))
    products = await BraveDiscovery().search(["coffee"], False, set())
    assert [p.title for p in products] == ["Coffee machine"]
    request = requests[0]
    assert request.url.params["country"] == "PT"
    assert request.url.params["search_lang"] == "pt-pt"
    assert "coffee" in request.url.params["q"]
    assert "amazon" not in request.url.params["q"]
    assert "Private Name" not in str(request.url) and "private note" not in str(request.url)
    assert [p.title for p in await BraveDiscovery().search(["coffee"], True, set())] == ["Coffee machine", "Amazon"]


@pytest.mark.asyncio
async def test_openai_prompt_and_invalid_output(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-key")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    captured = {"content": '{"indices":[0]}'}

    def handler(request):
        captured["request"] = request
        captured["body"] = request.read().decode()
        return httpx.Response(200, json={
            "choices": [{"message": {"content": captured["content"]}}],
        })

    real = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **kwargs: real(transport=httpx.MockTransport(handler), **kwargs))
    candidate = Product("Coffee machine", "https://fnac.pt/a")
    assert await OpenAIRanker().rank(["coffee"], ["Acme"], [candidate], age=8) == [0]
    request = captured["request"]
    body = json.loads(captured["body"])
    assert request.url == "https://api.openai.com/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer not-a-real-key"
    assert body["model"] == "test-model"
    assert body["response_format"] == {"type": "json_object"}
    prompt = body["messages"][1]["content"]
    assert '"age":8' in prompt and '"life_phase":"child"' in prompt
    assert "Private Name" not in prompt
    assert "private note" not in prompt
    assert candidate.url not in prompt
    captured["content"] = '{"indices":[42]}'
    with pytest.raises(ProviderError, match="invalid output"):
        await OpenAIRanker().rank(["coffee"], ["Acme"], [candidate])


@pytest.mark.asyncio
async def test_missing_credentials(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ProviderError, match="BRAVE_API_KEY"):
        await BraveDiscovery().search(["coffee"], False, set())
    with pytest.raises(ProviderError, match="OPENAI_API_KEY"):
        await OpenAIRanker().rank(["coffee"], [], [Product("Coffee", "https://fnac.pt/a")])


def test_site_queries_respect_brave_limits():
    domains = tuple(f"retailer{i}.example.com" for i in range(40))
    queries = site_queries("coffee machine", domains)
    assert len(queries) > 1
    assert all(len(q) <= 400 and len(q.split()) <= 50 for q in queries)
    assert {d for q in queries for d in domains if f"site:{d}" in q} == set(domains)


@pytest.mark.parametrize(("age", "phase"), [(None, None), (1, "baby"), (8, "child"), (15, "teenager"), (25, "young adult"), (40, "adult"), (70, "senior")])
def test_life_phase(age, phase):
    assert life_phase(age) == phase


PRODUCT_PAGE = """<html><head>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product","name":"Air Max 90","description":"<b>Classic</b> shoe",
"image":["/img/airmax.jpg"],"offers":{"@type":"Offer","price":"119.99","priceCurrency":"EUR"}}</script>
</head></html>"""
LISTING_PAGE = """<html><head><script type="application/ld+json">{"@graph":[{"@type":"CollectionPage"},{"@type":"ItemList"}]}</script></head></html>"""
OG_PAGE = """<html><head><meta property="og:type" content="product"><meta property="og:title" content="Bag">
<meta property="og:image" content="https://cdn.example.pt/bag.jpg"><meta property="product:price:amount" content="45.00">
<meta property="product:price:currency" content="EUR"></head></html>"""


def test_parse_product_page():
    product = parse_product_page(PRODUCT_PAGE, "https://shop.example.pt/p/1")
    assert (product.title, product.image_url, product.price, product.description, product.is_product) == (
        "Air Max 90", "https://shop.example.pt/img/airmax.jpg", "119,99 €", "Classic shoe", True)
    assert parse_product_page(LISTING_PAGE, "https://shop.example.pt/c").is_product is False
    og = parse_product_page(OG_PAGE, "https://shop.example.pt/p/2")
    assert (og.title, og.image_url, og.price, og.is_product) == ("Bag", "https://cdn.example.pt/bag.jpg", "45,00 €", True)
    assert parse_product_page("<html></html>", "https://shop.example.pt/x") is None


@pytest.mark.asyncio
async def test_openai_ideas(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-key")
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.read().decode()))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ideas":["Nike Air Max 90","Nike Air Max 90","  ",3]}'}}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **kwargs: real(transport=httpx.MockTransport(handler), **kwargs))
    assert await OpenAIRanker().ideas(["running"], ["Nike"], 70) == ["Nike Air Max 90"]
    prompt = bodies[0]["messages"][1]["content"]
    assert '"life_phase":"senior"' in prompt and "Private Name" not in prompt


@pytest.mark.parametrize(("text", "eur"), [("29,99 €", 29.99), ("€ 1.299,00", 1299.0), ("40 EUR", 40.0), ("9800 €", 9800.0), ("sem preço", None), (None, None)])
def test_price_eur(text, eur):
    from app.providers import price_eur
    assert price_eur(text) == eur


@pytest.mark.asyncio
async def test_shopify_product():
    from app.providers import shopify_product
    payload = {"title": "SWEAT", "price": 4450, "featured_image": "//cdn.shopify.com/a.jpg", "description": "<p>Soft</p>",
               "variants": [{"id": 1, "price": 4450, "available": False}, {"id": 2, "price": 3990, "available": True}]}
    seen = []

    def handler(request):
        seen.append(str(request.url))
        if "/products/sweat.js" in str(request.url):
            return httpx.Response(200, json=payload, headers={"content-type": "text/javascript"})
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        product = await shopify_product(client, "https://shop.example.pt/pt/products/sweat?variant=1")
        assert (product.title, product.price, product.image_url, product.description) == ("SWEAT", "44,50 €", "https://cdn.shopify.com/a.jpg", "Soft")
        assert seen == ["https://shop.example.pt/pt/products/sweat.js"]
        assert (await shopify_product(client, "https://shop.example.pt/pt/products/sweat")).price == "39,90 €"
        assert await shopify_product(client, "https://shop.example.pt/collections/x") is None
        assert await shopify_product(client, "https://shop.example.pt/products/other") is None
