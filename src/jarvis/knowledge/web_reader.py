"""Bounded Tavily search/extract adapters for selected public web results.

Jarvis connects only to the two fixed Tavily API endpoints.  A selected result
URL is validated, kept as data, and sent to Tavily for extraction; this process
never opens an arbitrary result URL directly.  The caller owns the stored
result list, and a model must never be allowed to supply a URL.
"""

from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from .fetch import USER_AGENT

MAX_URL_CHARS = 2_048
MAX_TITLE_CHARS = 180
MAX_SOURCE_CHARS = 100
MAX_SNIPPET_CHARS = 320
MAX_ARTICLE_CHARS = 12_000
MAX_SEARCH_RESPONSE_BYTES = 1_000_000
MAX_EXTRACT_RESPONSE_BYTES = 1_000_000
MAX_SEARCH_QUERY_CHARS = 300
TAVILY_SEARCH_URL = "https://api.tavily.com/search"
TAVILY_EXTRACT_URL = "https://api.tavily.com/extract"

Resolver = Callable[[str], Iterable[str]]
Opener = Callable[[urllib.request.Request, float], Any]


class WebReadError(RuntimeError):
    """A safe, fixed-code failure; messages never contain a URL or page text."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class AddressRejected(WebReadError):
    pass


class SearchFailed(WebReadError):
    pass


class ExtractFailed(WebReadError):
    pass


def _plain(value: object, limit: int) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _normalise_url(value: object) -> str:
    raw = str(value or "").strip()
    if not raw or len(raw) > MAX_URL_CHARS or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise AddressRejected("invalid_url")
    try:
        parts = urllib.parse.urlsplit(raw)
        port = parts.port
    except (TypeError, ValueError):
        raise AddressRejected("invalid_url") from None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise AddressRejected("unsupported_scheme")
    if parts.username is not None or parts.password is not None:
        raise AddressRejected("credentials_not_allowed")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise AddressRejected("missing_host")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        raise AddressRejected("invalid_host") from None
    default_port = 443 if scheme == "https" else 80
    if port not in (None, default_port):
        raise AddressRejected("port_not_allowed")
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
        raise AddressRejected("local_host")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and not literal.is_global:
        raise AddressRejected("non_public_address")
    display_host = f"[{host}]" if literal is not None and literal.version == 6 else host
    path = parts.path or "/"
    return urllib.parse.urlunsplit((scheme, display_host, path, parts.query, ""))


def _system_resolver(host: str) -> Iterable[str]:
    try:
        return {item[4][0] for item in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    except OSError:
        raise AddressRejected("resolution_failed") from None


def validate_public_url(value: object, resolver: Resolver = _system_resolver) -> str:
    """Return a canonical fragment-free URL whose every DNS answer is global."""
    url = _normalise_url(value)
    host = urllib.parse.urlsplit(url).hostname or ""
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        addresses = [str(literal)]
    else:
        try:
            addresses = list(resolver(host))
        except AddressRejected:
            raise
        except Exception:
            raise AddressRejected("resolution_failed") from None
    if not addresses:
        raise AddressRejected("resolution_failed")
    for address in addresses:
        try:
            parsed = ipaddress.ip_address(address)
        except ValueError:
            raise AddressRejected("invalid_resolution") from None
        if not parsed.is_global:
            raise AddressRejected("non_public_address")
    return url


@dataclass(frozen=True, slots=True)
class SearchResult:
    title: str
    url: str
    source: str = ""
    snippet: str = ""

    def __post_init__(self) -> None:
        canonical = _normalise_url(self.url)
        host = urllib.parse.urlsplit(canonical).hostname or ""
        object.__setattr__(self, "title", _plain(self.title, MAX_TITLE_CHARS) or host)
        object.__setattr__(self, "url", canonical)
        object.__setattr__(self, "source", _plain(self.source, MAX_SOURCE_CHARS) or host)
        object.__setattr__(self, "snippet", _plain(self.snippet, MAX_SNIPPET_CHARS))


@dataclass(frozen=True, slots=True)
class Article:
    title: str
    url: str
    source: str
    text: str

    def __post_init__(self) -> None:
        canonical = _normalise_url(self.url)
        host = urllib.parse.urlsplit(canonical).hostname or ""
        object.__setattr__(self, "title", _plain(self.title, MAX_TITLE_CHARS) or host)
        object.__setattr__(self, "url", canonical)
        object.__setattr__(self, "source", _plain(self.source, MAX_SOURCE_CHARS) or host)
        object.__setattr__(self, "text", _plain(self.text, MAX_ARTICLE_CHARS))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _system_open(request: urllib.request.Request, timeout: float):
    # No ProxyHandler environment lookup, cookie jar or authentication manager.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        return opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        return exc  # HTTPError carries the redirect/error status and headers.


def _response_status(response: Any) -> int:
    value = getattr(response, "status", None)
    if value is None and hasattr(response, "getcode"):
        value = response.getcode()
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError("missing_status") from None


def _response_header(response: Any, name: str) -> str:
    headers = getattr(response, "headers", {})
    value = headers.get(name, "") if hasattr(headers, "get") else ""
    return str(value or "")


def tavily_search(query: str, *, key: str = "", keyless: bool = False,
                   opener: Opener = _system_open, resolver: Resolver = _system_resolver,
                   timeout_s: float = 8.0) -> list[SearchResult]:
    """Return up to five validated Tavily results.

    Keyless access is never implicit: callers must opt in explicitly.  Failures
    use fixed codes so a query, credential or provider response cannot leak into
    logs or user-visible diagnostics.
    """
    words = _plain(query, MAX_SEARCH_QUERY_CHARS)
    secret = str(key or "").strip()
    if not words:
        raise SearchFailed("search_query_empty")
    if timeout_s <= 0:
        raise ValueError("search timeout must be positive")
    if not secret and not keyless:
        raise SearchFailed("search_not_configured")
    if secret and re.fullmatch(r"[\x20-\x7e]{1,512}", secret) is None:
        raise SearchFailed("search_invalid_configuration")

    payload = json.dumps({
        "query": words,
        "search_depth": "basic",
        "chunks_per_source": 1,
        "max_results": 5,
        "topic": "general",
        "include_answer": False,
        "include_raw_content": False,
        "include_images": False,
        "safe_search": True,
    }, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    if secret:
        headers["Authorization"] = f"Bearer {secret}"
    else:
        headers["X-Tavily-Access-Mode"] = "keyless"
    request = urllib.request.Request(TAVILY_SEARCH_URL, data=payload, headers=headers, method="POST")

    response = None
    try:
        try:
            response = opener(request, float(timeout_s))
        except (OSError, TimeoutError, urllib.error.URLError, ValueError):
            raise SearchFailed("search_open_failed") from None
        try:
            status = _response_status(response)
        except ValueError:
            raise SearchFailed("search_invalid_response") from None
        if not 200 <= status < 300:
            raise SearchFailed("search_http_error")
        content_type = _response_header(response, "Content-Type").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise SearchFailed("search_content_type_rejected")
        length = _response_header(response, "Content-Length")
        if length:
            try:
                declared = int(length)
            except ValueError:
                raise SearchFailed("search_invalid_response") from None
            if declared < 0 or declared > MAX_SEARCH_RESPONSE_BYTES:
                raise SearchFailed("search_response_too_large")
        try:
            raw = response.read(MAX_SEARCH_RESPONSE_BYTES + 1)
        except (OSError, TimeoutError, urllib.error.URLError):
            raise SearchFailed("search_read_failed") from None
        if not isinstance(raw, bytes):
            raise SearchFailed("search_invalid_response")
        if len(raw) > MAX_SEARCH_RESPONSE_BYTES:
            raise SearchFailed("search_response_too_large")
        try:
            decoded = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError):
            raise SearchFailed("search_invalid_json") from None
        items = decoded.get("results") if isinstance(decoded, dict) else None
        if not isinstance(items, list):
            raise SearchFailed("search_invalid_response")
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()

    results: list[SearchResult] = []
    seen: set[str] = set()
    # The request asks for five.  Bound validation work too if a malformed
    # provider response ignores that limit.
    for item in items[:5]:
        if not isinstance(item, dict):
            continue
        try:
            url = validate_public_url(item.get("url"), resolver)
        except AddressRejected:
            continue
        if url in seen:
            continue
        host = urllib.parse.urlsplit(url).hostname or ""
        try:
            result = SearchResult(item.get("title"), url, host, item.get("content"))
        except AddressRejected:
            continue
        seen.add(url)
        results.append(result)
        if len(results) == 5:
            break
    return results


def extract_tavily(result: SearchResult, *, key: str = "", keyless: bool = False,
                    query: str = "", opener: Opener = _system_open,
                    resolver: Resolver = _system_resolver, timeout_s: float = 12.0) -> Article:
    """Extract one stored Tavily search result as bounded untrusted article data.

    The selected URL comes only from ``SearchResult`` and the provider response
    must identify the same canonical public URL.  Keyless access is explicit.
    """
    if not isinstance(result, SearchResult):
        raise ExtractFailed("extract_invalid_result")
    selected_url = validate_public_url(result.url, resolver)
    secret = str(key or "").strip()
    if timeout_s <= 0:
        raise ValueError("extract timeout must be positive")
    if not secret and not keyless:
        raise ExtractFailed("extract_not_configured")
    if secret and re.fullmatch(r"[\x20-\x7e]{1,512}", secret) is None:
        raise ExtractFailed("extract_invalid_configuration")
    focus = _plain(query, MAX_SEARCH_QUERY_CHARS)
    body: dict[str, object] = {
        "urls": [selected_url],
        "extract_depth": "basic",
        "format": "text",
        "include_images": False,
        "include_favicon": False,
        "include_published_date": False,
        "include_usage": False,
        "timeout": 8,
    }
    if focus:
        body["query"] = focus
        body["chunks_per_source"] = 3
    payload = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    if secret:
        headers["Authorization"] = f"Bearer {secret}"
    else:
        headers["X-Tavily-Access-Mode"] = "keyless"
    request = urllib.request.Request(TAVILY_EXTRACT_URL, data=payload, headers=headers, method="POST")

    response = None
    try:
        try:
            response = opener(request, float(timeout_s))
        except (OSError, TimeoutError, urllib.error.URLError, ValueError):
            raise ExtractFailed("extract_open_failed") from None
        try:
            status = _response_status(response)
        except ValueError:
            raise ExtractFailed("extract_invalid_response") from None
        if not 200 <= status < 300:
            raise ExtractFailed("extract_http_error")
        content_type = _response_header(response, "Content-Type").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise ExtractFailed("extract_content_type_rejected")
        length = _response_header(response, "Content-Length")
        if length:
            try:
                declared = int(length)
            except ValueError:
                raise ExtractFailed("extract_invalid_response") from None
            if declared < 0 or declared > MAX_EXTRACT_RESPONSE_BYTES:
                raise ExtractFailed("extract_response_too_large")
        try:
            raw = response.read(MAX_EXTRACT_RESPONSE_BYTES + 1)
        except (OSError, TimeoutError, urllib.error.URLError):
            raise ExtractFailed("extract_read_failed") from None
        if not isinstance(raw, bytes):
            raise ExtractFailed("extract_invalid_response")
        if len(raw) > MAX_EXTRACT_RESPONSE_BYTES:
            raise ExtractFailed("extract_response_too_large")
        try:
            decoded = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError):
            raise ExtractFailed("extract_invalid_json") from None
        items = decoded.get("results") if isinstance(decoded, dict) else None
        if not isinstance(items, list):
            raise ExtractFailed("extract_invalid_response")
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()

    for item in items[:5]:
        if not isinstance(item, dict):
            continue
        try:
            returned_url = validate_public_url(item.get("url"), resolver)
        except AddressRejected:
            continue
        if returned_url != selected_url:
            continue
        content = item.get("raw_content")
        if not isinstance(content, str) or not content.strip():
            continue
        source = urllib.parse.urlsplit(selected_url).hostname or result.source
        return Article(result.title, selected_url, source, content[:MAX_ARTICLE_CHARS])
    raise ExtractFailed("extract_no_matching_result")


__all__ = [
    "AddressRejected", "Article", "ExtractFailed", "SearchFailed", "SearchResult", "WebReadError",
    "extract_tavily", "tavily_search", "validate_public_url",
]
