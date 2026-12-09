import json
from types import SimpleNamespace

import httpx
import pytest

from app import providers
from app.providers import BraveDiscovery, CopilotRanker, Product, ProviderError, allowed_url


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
async def test_copilot_prompt_and_invalid_output(monkeypatch):
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "not-a-real-key")
    captured = {}

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def send_and_wait(self, prompt, **kwargs):
            captured["prompt"] = json.loads(prompt)
            captured["send_options"] = kwargs
            return SimpleNamespace(data=SimpleNamespace(content=captured.get("response", "[0]")))

    class Client:
        def __init__(self, **kwargs):
            captured["client"] = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def create_session(self, **kwargs):
            captured["session"] = kwargs
            return Session()

    monkeypatch.setattr(providers, "CopilotClient", Client)
    candidate = Product("Coffee machine", "https://fnac.pt/a")
    assert await CopilotRanker().rank(["coffee"], ["Acme"], [candidate]) == [0]
    assert captured["session"]["tools"] == {"available_tools": []}
    assert captured["send_options"]["max_tool_turns"] == 1
    assert captured["client"]["github"]["use_logged_in_user"] is False
    assert "Private Name" not in json.dumps(captured["prompt"])
    assert "private note" not in json.dumps(captured["prompt"])
    assert candidate.url not in json.dumps(captured["prompt"])
    captured["response"] = "[42]"
    with pytest.raises(ProviderError, match="invalid output"):
        await CopilotRanker().rank(["coffee"], ["Acme"], [candidate])


@pytest.mark.asyncio
async def test_missing_credentials(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("COPILOT_GITHUB_TOKEN", raising=False)
    with pytest.raises(ProviderError, match="BRAVE_API_KEY"):
        await BraveDiscovery().search(["coffee"], False, set())
    with pytest.raises(ProviderError, match="COPILOT_GITHUB_TOKEN"):
        await CopilotRanker().rank(["coffee"], [], [Product("Coffee", "https://fnac.pt/a")])
