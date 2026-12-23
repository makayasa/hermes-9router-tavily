from __future__ import annotations

from pathlib import Path
import time

import httpx
import pytest

BASE = "http://router.test:20128/v1"
PLUGIN_ROOT = Path(__file__).resolve().parents[1]


class FakeRouter:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict, dict]] = []
        self.respond = lambda url, body: httpx.Response(200, json={"results": []})

    def __call__(self, url, *, json, headers, timeout):
        self.calls.append((url, headers, json))
        return self.respond(url, json)


@pytest.fixture
def router(monkeypatch):
    fake = FakeRouter()
    monkeypatch.setattr(httpx, "post", fake)
    return fake


@pytest.fixture
def env_connection(monkeypatch):
    monkeypatch.setenv("NINEROUTER_BASE_URL", BASE + "/")
    monkeypatch.setenv("NINEROUTER_API_KEY", "router-key")


def write_provider_entry(home, **entry):
    lines = "".join(f"      {k}: {v}\n" for k, v in entry.items())
    (home / "config.yaml").write_text(f"providers:\n  9router:\n{lines}")


def test_search_sends_capped_query_and_maps_snippets(provider, router, env_connection):
    router.respond = lambda url, body: httpx.Response(200, json={"results": [
        {"title": "Hermes", "url": "https://a.test", "snippet": "first", "position": 1},
        {"title": None, "url": "https://b.test", "snippet": "second", "position": 2},
    ]})

    result = provider.search("hermes agent", limit=50)

    assert len(router.calls) == 1
    url, headers, body = router.calls[0]
    assert url == f"{BASE}/search"
    assert headers.get("Authorization") == "Bearer router-key"
    assert body == {"provider": "tavily", "query": "hermes agent", "max_results": 20}
    assert result == {"success": True, "data": {"web": [
        {"title": "Hermes", "url": "https://a.test", "description": "first", "position": 1},
        {"title": "", "url": "https://b.test", "description": "second", "position": 2},
    ]}}


def test_extract_keeps_input_order_when_the_first_url_finishes_last(provider, router, env_connection):
    def respond(url, body):
        if body["url"] == "https://private.test":
            return httpx.Response(400, json={"error": {"message": "private URL not allowed", "type": "invalid_request", "code": 400}})
        time.sleep(0.1)
        return httpx.Response(200, json={"url": body["url"], "title": None, "content": {"format": "markdown", "text": "page body", "length": 9}})

    router.respond = respond

    pages = provider.extract(["https://public.test", "https://private.test"])

    assert sorted((url, body["url"], body["provider"]) for url, _, body in router.calls) == [
        (f"{BASE}/web/fetch", "https://private.test", "tavily"),
        (f"{BASE}/web/fetch", "https://public.test", "tavily"),
    ]
    assert [p["url"] for p in pages] == ["https://public.test", "https://private.test"]
    assert (pages[0]["title"], pages[0]["content"], pages[0].get("error")) == ("", "page body", None)
    assert pages[1]["content"] == ""
    assert "400" in pages[1]["error"] and "private URL not allowed" in pages[1]["error"]


def test_extract_timeout_fails_only_that_url(provider, router, env_connection):
    def respond(url, body):
        if body["url"] == "https://slow.test":
            raise httpx.ReadTimeout("timed out")
        return httpx.Response(200, json={"url": body["url"], "title": "Public", "content": {"text": "page body"}})

    router.respond = respond

    pages = provider.extract(["https://slow.test", "https://public.test"])

    assert [(p["url"], p["title"], p["content"]) for p in pages] == [
        ("https://slow.test", "", ""), ("https://public.test", "Public", "page body"),
    ]
    assert "9router" in pages[0]["error"] and "timed out" in pages[0]["error"]
    assert "router.test" not in pages[0]["error"]
    assert sorted(body["url"] for _, _, body in router.calls) == ["https://public.test", "https://slow.test"]


def test_search_retries_once_after_connect_error(provider, router, env_connection):
    def respond(url, body):
        if len(router.calls) == 1:
            raise httpx.ConnectError("[Errno 65] No route to host")
        return httpx.Response(200, json={"results": [{"title": "Hermes", "url": "https://a.test", "snippet": "first"}]})

    router.respond = respond

    result = provider.search("hermes")

    assert result == {"success": True, "data": {"web": [
        {"title": "Hermes", "url": "https://a.test", "description": "first", "position": 1},
    ]}}
    assert len(router.calls) == 2 and router.calls[0] == router.calls[1]


def test_search_fails_after_two_connect_errors(provider, router, env_connection):
    def respond(url, body):
        raise httpx.ConnectError("[Errno 65] No route to host")

    router.respond = respond

    result = provider.search("hermes")

    assert len(router.calls) == 2
    assert result["success"] is False
    assert "9router" in result["error"] and "No route to host" in result["error"]


def test_search_http_error_reaches_the_model(provider, router, env_connection):
    router.respond = lambda url, body: httpx.Response(429, json={"error": {"message": "All tavily keys are rate limited", "type": "rate_limit", "code": 429}})

    result = provider.search("hermes")

    assert result["success"] is False
    assert "9router" in result["error"] and "429" in result["error"]
    assert "All tavily keys are rate limited" in result["error"]


def test_search_unexpected_error_becomes_a_failure_result(provider, router, env_connection):
    def respond(url, body):
        raise RuntimeError("socket closed")

    router.respond = respond

    result = provider.search("hermes")

    assert result == {"success": False, "error": "9router search failed: socket closed"}


def test_install_prompt_answers_configure_the_provider(provider, router, hermes_home):
    from hermes_cli.plugins_cmd import _missing_env_specs, _read_manifest

    prompts = [spec["name"] for spec in _missing_env_specs(_read_manifest(PLUGIN_ROOT))]
    assert prompts == ["NINEROUTER_BASE_URL", "NINEROUTER_API_KEY"]
    url_var, key_var = prompts
    (hermes_home / ".env").write_text(f"{url_var}={BASE}\n{key_var}=router-key\n")

    provider.search("hermes")

    url, headers, _ = router.calls[0]
    assert url == f"{BASE}/search"
    assert headers.get("Authorization") == "Bearer router-key"


def test_env_beats_provider_entry(provider, router, hermes_home, monkeypatch):
    write_provider_entry(hermes_home, base_url="http://entry.test/v1", api_key="entry-key")
    monkeypatch.setenv("NINEROUTER_BASE_URL", BASE)
    monkeypatch.setenv("NINEROUTER_API_KEY", "env-key")

    provider.search("hermes")

    url, headers, _ = router.calls[0]
    assert url == f"{BASE}/search"
    assert headers.get("Authorization") == "Bearer env-key"


@pytest.mark.parametrize("key_field", ["key_env", "api_key_env", "api_key"])
def test_provider_entry_is_used_when_env_is_empty(provider, router, hermes_home, key_field):
    if key_field == "api_key":
        write_provider_entry(hermes_home, base_url="http://entry.test/v1/", api_key="entry-key")
    else:
        write_provider_entry(hermes_home, base_url="http://entry.test/v1/", **{key_field: "NINEROUTER_TEST_ENTRY_KEY"})
        (hermes_home / ".env").write_text("NINEROUTER_TEST_ENTRY_KEY=entry-key\n")

    assert provider.is_available()
    provider.search("hermes")

    url, headers, _ = router.calls[0]
    assert url == "http://entry.test/v1/search"
    assert headers.get("Authorization") == "Bearer entry-key"


@pytest.mark.parametrize("pasted_url", ["http://router.test:20128", "http://router.test:20128/"])
def test_base_url_without_a_path_gets_v1(provider, router, monkeypatch, pasted_url):
    monkeypatch.setenv("NINEROUTER_BASE_URL", pasted_url)

    provider.search("hermes")

    url, _, _ = router.calls[0]
    assert url == "http://router.test:20128/v1/search"


def test_base_url_without_key_sends_no_authorization(provider, router, monkeypatch):
    monkeypatch.setenv("NINEROUTER_BASE_URL", BASE)

    assert provider.is_available()
    provider.search("hermes")

    _, headers, _ = router.calls[0]
    assert "Authorization" not in headers


def test_unconfigured_is_unavailable_and_explains_setup(provider, router, hermes_home):
    write_provider_entry(hermes_home, api_key="orphan-key")

    assert not provider.is_available()
    result = provider.search("hermes")
    pages = provider.extract(["https://public.test"])

    assert router.calls == []
    assert result["success"] is False
    assert "`9router`" in result["error"] and "NINEROUTER_BASE_URL" in result["error"]
    assert [(p["url"], p["error"]) for p in pages] == [("https://public.test", result["error"])]


def test_upstream_provider_override(provider, router, env_connection, monkeypatch):
    monkeypatch.setenv("NINEROUTER_WEB_PROVIDER", "exa")
    router.respond = lambda url, body: httpx.Response(200, json={"results": [], "url": "https://public.test", "content": {"text": ""}})

    provider.search("hermes")
    provider.extract(["https://public.test"])

    assert [body["provider"] for _, _, body in router.calls] == ["exa", "exa"]


def test_registers_one_search_and_extract_backend(registered):
    assert [(p.name, p.supports_search(), p.supports_extract()) for p in registered] == [("9router", True, True)]
