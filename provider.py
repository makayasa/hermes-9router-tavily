from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Optional
from urllib.parse import urlsplit

import httpx

from agent.web_search_provider import WebSearchProvider, get_provider_env
from hermes_cli.config import load_config_readonly

logger = logging.getLogger(__name__)

_SEARCH_LIMIT_CAP = 20

_NOT_CONFIGURED = (
    "9router is not configured. Run `hermes plugins config web-9router` to set NINEROUTER_BASE_URL, "
    "or add a Hermes provider entry named `9router` with a base_url."
)


def _connection() -> Optional[tuple[str, str]]:
    providers = load_config_readonly().get("providers")
    entry = providers.get("9router") if isinstance(providers, dict) else None
    entry = entry if isinstance(entry, dict) else {}
    base_url = get_provider_env("NINEROUTER_BASE_URL") or str(entry.get("base_url") or "").strip()
    if not base_url:
        return None
    key_env = str(entry.get("key_env") or entry.get("api_key_env") or "").strip()
    api_key = (
        get_provider_env("NINEROUTER_API_KEY") or (get_provider_env(key_env) if key_env else "")
        or str(entry.get("api_key") or "").strip()
    )
    base_url = base_url.rstrip("/")
    # A URL copied from the browser has no path. The 9router API lives under /v1.
    if not urlsplit(base_url).path:
        base_url += "/v1"
    return base_url, api_key


# Result shapes. Key order is part of the contract, because it reaches the model as JSON.
def _search_fail(error: str) -> dict[str, Any]:
    return {"success": False, "error": error}


def _hit(title: str, url: str, description: str, position: int) -> dict[str, Any]:
    return {"title": title, "url": url, "description": description, "position": position}


def _document(url: str, title: str, content: str) -> dict[str, Any]:
    return {
        "url": url, "title": title, "content": content, "raw_content": content,
        "metadata": {"sourceURL": url, "title": title},
    }


def _page_error(url: str, error: str) -> dict[str, Any]:
    return {"url": url, "title": "", "content": "", "error": error}


def _failure(kind: str, exc: Exception) -> str:
    # A ValueError already carries a message for the model: the setup hint or the router's HTTP reply.
    if isinstance(exc, ValueError):
        return str(exc)
    logger.warning("9router %s error: %s", kind, exc)
    return f"9router {kind} failed: {exc}"


def _upstream() -> str:
    return get_provider_env("NINEROUTER_WEB_PROVIDER") or "tavily"


def _router_request(base_url: str, api_key: str, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
    url = f"{base_url}/{endpoint}"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        try:
            response = httpx.post(url, json=payload, headers=headers, timeout=60)
        except httpx.ConnectError:
            # macOS briefly refuses LAN connects (EHOSTUNREACH); nothing was sent yet, so one retry is safe.
            time.sleep(0.5)
            response = httpx.post(url, json=payload, headers=headers, timeout=60)
    except httpx.HTTPError as exc:
        raise ValueError(f"9router request to /{endpoint} failed: {exc}") from exc
    if response.status_code >= 400:
        raise ValueError(f"9router returned HTTP {response.status_code}: {response.text.strip() or 'empty body'}")
    return response.json()


class NineRouterWebSearchProvider(WebSearchProvider):
    @property
    def name(self) -> str:
        return "9router"

    @property
    def display_name(self) -> str:
        return "9router"

    def is_available(self) -> bool:
        return _connection() is not None

    def supports_extract(self) -> bool:
        return True

    def search(self, query: str, limit: int = 5) -> dict[str, Any]:
        try:
            connection = _connection()
            if connection is None:
                return _search_fail(_NOT_CONFIGURED)
            logger.info("9router search: '%s' (limit=%d)", query, limit)
            payload = {"provider": _upstream(), "query": query, "max_results": min(limit, _SEARCH_LIMIT_CAP)}
            results = _router_request(*connection, "search", payload).get("results") or []
            return {"success": True, "data": {"web": [
                _hit(r.get("title") or "", r.get("url") or "", r.get("snippet") or "", i + 1)
                for i, r in enumerate(results)
            ]}}
        except Exception as exc:
            return _search_fail(_failure("search", exc))

    def extract(self, urls: list[str], **kwargs: Any) -> list[dict[str, Any]]:
        try:
            # Resolve here: Hermes binds the profile's secrets to this context, and pool threads do not inherit it.
            connection, upstream = _connection(), _upstream()
            if connection is None:
                return [_page_error(u, _NOT_CONFIGURED) for u in urls]
            logger.info("9router extract: %d URL(s)", len(urls))

            def _fetch(url: str) -> dict[str, Any]:
                try:
                    page = _router_request(*connection, "web/fetch", {"provider": upstream, "url": url})
                except ValueError as exc:
                    return _page_error(url, str(exc))
                return _document(page.get("url") or url, page.get("title") or "", (page.get("content") or {}).get("text") or "")

            with ThreadPoolExecutor() as pool:
                return list(pool.map(_fetch, urls))
        except Exception as exc:
            message = _failure("extract", exc)
            return [_page_error(u, message) for u in urls]

    def get_setup_schema(self) -> dict[str, Any]:
        return {
            "name": "9router", "badge": "self-hosted",
            "tag": "Search + extract through your 9router, which rotates your Tavily keys. "
            "Uses the `9router` provider entry or NINEROUTER_BASE_URL.",
            "env_vars": [],
        }
