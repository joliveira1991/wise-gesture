import json

import httpx
import pytest

from app import providers
from app.providers import BraveDiscovery, OpenAIRanker, Product, ProviderError, allowed_url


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
    assert await OpenAIRanker().rank(["coffee"], ["Acme"], [candidate]) == [0]
    request = captured["request"]
    body = json.loads(captured["body"])
    assert request.url == "https://api.openai.com/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer not-a-real-key"
    assert body["model"] == "test-model"
    assert body["response_format"] == {"type": "json_object"}
    prompt = body["messages"][1]["content"]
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
