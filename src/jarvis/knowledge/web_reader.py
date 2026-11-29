"""A narrow, SSRF-resistant reader for user-selected public web pages.

This module is deliberately separate from :mod:`jarvis.knowledge.fetch`.
The latter talks to service URLs chosen by Jarvis; this reader is for an
arbitrary result returned by a search provider, so every destination and
redirect is resolved and checked before it is opened.

The caller owns the search-result list and passes the selected ``SearchResult``
back here.  A model should never be allowed to supply a URL directly.
"""

from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any

from .fetch import USER_AGENT

MAX_URL_CHARS = 2_048
MAX_TITLE_CHARS = 180
MAX_SOURCE_CHARS = 100
MAX_SNIPPET_CHARS = 320
MAX_ARTICLE_CHARS = 12_000
DEFAULT_MAX_BYTES = 1_000_000
MAX_SEARCH_RESPONSE_BYTES = 1_000_000
MAX_EXTRACT_RESPONSE_BYTES = 1_000_000
MAX_SEARCH_QUERY_CHARS = 300
TAVILY_SEARCH_URL = "https://api.tavily.com/search"
TAVILY_EXTRACT_URL = "https://api.tavily.com/extract"
_REDIRECTS = {301, 302, 303, 307, 308}
_ALLOWED_TYPES = {"text/html", "text/plain"}
_IGNORED_TAGS = {"script", "style", "noscript", "nav", "header", "footer", "aside", "svg", "form"}
_BLOCK_TAGS = {"article", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "li", "p", "pre"}

Resolver = Callable[[str], Iterable[str]]
Opener = Callable[[urllib.request.Request, float], Any]
RobotsPolicy = Callable[[str, str], bool]
Cancelled = Callable[[], bool]


class WebReadError(RuntimeError):
    """A safe, fixed-code failure; messages never contain a URL or page text."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class AddressRejected(WebReadError):
    pass


class RobotsDenied(WebReadError):
    pass


class ContentRejected(WebReadError):
    pass


class PageTooLarge(WebReadError):
    pass


class RedirectRejected(WebReadError):
    pass


class ReadCancelled(WebReadError):
    pass


class ReadTimedOut(WebReadError):
    pass


class FetchFailed(WebReadError):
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


class _MainText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ignored = 0
        self.blocks: list[str] = []
        self.current: list[str] | None = None
        self.title: list[str] = []
        self.in_title = False

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag in _IGNORED_TAGS:
            self.ignored += 1
            return
        if self.ignored:
            return
        if tag == "title":
            self.in_title = True
        if tag in _BLOCK_TAGS and self.current is None:
            self.current = []

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _IGNORED_TAGS:
            self.ignored = max(0, self.ignored - 1)
            return
        if self.ignored:
            return
        if tag == "title":
            self.in_title = False
        if tag in _BLOCK_TAGS and self.current is not None:
            text = _plain(" ".join(self.current), MAX_ARTICLE_CHARS)
            if text:
                self.blocks.append(text)
            self.current = None

    def handle_data(self, data: str) -> None:
        if self.ignored:
            return
        if self.in_title:
            self.title.append(data)
        if self.current is not None:
            self.current.append(data)

    def result(self) -> tuple[str, str]:
        if self.current:
            text = _plain(" ".join(self.current), MAX_ARTICLE_CHARS)
            if text:
                self.blocks.append(text)
            self.current = None
        return _plain(" ".join(self.title), MAX_TITLE_CHARS), _plain("\n\n".join(self.blocks), MAX_ARTICLE_CHARS)


def extract_page(raw: str, content_type: str) -> tuple[str, str]:
    """Return a bounded ``(title, main text)`` pair from HTML or plain text."""
    if content_type == "text/plain":
        return "", _plain(raw, MAX_ARTICLE_CHARS)
    parser = _MainText()
    try:
        parser.feed(raw)
        parser.close()
    except (AssertionError, ValueError):
        raise ContentRejected("invalid_html") from None
    return parser.result()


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
            status = SafeWebReader._status(response)
        except FetchFailed:
            raise SearchFailed("search_invalid_response") from None
        if not 200 <= status < 300:
            raise SearchFailed("search_http_error")
        content_type = SafeWebReader._header(response, "Content-Type").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise SearchFailed("search_content_type_rejected")
        length = SafeWebReader._header(response, "Content-Length")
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
            status = SafeWebReader._status(response)
        except FetchFailed:
            raise ExtractFailed("extract_invalid_response") from None
        if not 200 <= status < 300:
            raise ExtractFailed("extract_http_error")
        content_type = SafeWebReader._header(response, "Content-Type").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise ExtractFailed("extract_content_type_rejected")
        length = SafeWebReader._header(response, "Content-Length")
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


class SafeWebReader:
    """Read one stored search result after DNS, redirect, robots and size checks."""

    def __init__(self, *, resolver: Resolver = _system_resolver, opener: Opener = _system_open,
                 robots: RobotsPolicy, timeout_s: float = 8.0, total_s: float = 15.0,
                 max_bytes: int = DEFAULT_MAX_BYTES, max_redirects: int = 3,
                 clock: Callable[[], float] = time.monotonic):
        if timeout_s <= 0 or total_s <= 0 or max_bytes <= 0 or max_redirects < 0:
            raise ValueError("reader limits must be positive")
        self.resolver = resolver
        self.opener = opener
        self.robots = robots
        self.timeout_s = float(timeout_s)
        self.total_s = float(total_s)
        self.max_bytes = int(max_bytes)
        self.max_redirects = int(max_redirects)
        self.clock = clock

    def _remaining(self, deadline: float, cancelled: Cancelled) -> float:
        if cancelled():
            raise ReadCancelled("cancelled")
        left = deadline - self.clock()
        if left <= 0:
            raise ReadTimedOut("deadline_exceeded")
        return min(self.timeout_s, left)

    @staticmethod
    def _status(response: Any) -> int:
        value = getattr(response, "status", None)
        if value is None and hasattr(response, "getcode"):
            value = response.getcode()
        try:
            return int(value)
        except (TypeError, ValueError):
            raise FetchFailed("missing_status") from None

    @staticmethod
    def _header(response: Any, name: str) -> str:
        headers = getattr(response, "headers", {})
        value = headers.get(name, "") if hasattr(headers, "get") else ""
        return str(value or "")

    def _read_body(self, response: Any, deadline: float, cancelled: Cancelled) -> bytes:
        length = self._header(response, "Content-Length")
        if length:
            try:
                declared = int(length)
            except ValueError:
                raise ContentRejected("invalid_content_length") from None
            if declared < 0 or declared > self.max_bytes:
                raise PageTooLarge("page_too_large")
        chunks: list[bytes] = []
        size = 0
        while True:
            self._remaining(deadline, cancelled)
            try:
                chunk = response.read(min(65_536, self.max_bytes + 1 - size))
            except (OSError, TimeoutError, urllib.error.URLError):
                raise FetchFailed("read_failed") from None
            if not chunk:
                break
            if not isinstance(chunk, bytes):
                raise FetchFailed("invalid_response")
            chunks.append(chunk)
            size += len(chunk)
            if size > self.max_bytes:
                raise PageTooLarge("page_too_large")
        return b"".join(chunks)

    def read(self, result: SearchResult, *, cancelled: Cancelled = lambda: False) -> Article:
        deadline = self.clock() + self.total_s
        url = result.url
        response = None
        for hop in range(self.max_redirects + 1):
            self._remaining(deadline, cancelled)
            url = validate_public_url(url, self.resolver)
            try:
                allowed = bool(self.robots(url, USER_AGENT))
            except Exception:
                raise RobotsDenied("robots_check_failed") from None
            if not allowed:
                raise RobotsDenied("robots_denied")
            request = urllib.request.Request(url, headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,text/plain;q=0.9",
                "Cache-Control": "no-cache",
            })
            try:
                response = self.opener(request, self._remaining(deadline, cancelled))
            except (OSError, TimeoutError, urllib.error.URLError, ValueError):
                raise FetchFailed("open_failed") from None
            try:
                status = self._status(response)
                if status in _REDIRECTS:
                    location = self._header(response, "Location")
                    if not location:
                        raise RedirectRejected("redirect_without_location")
                    if hop >= self.max_redirects:
                        raise RedirectRejected("too_many_redirects")
                    url = urllib.parse.urljoin(url, location)
                    continue
                if not 200 <= status < 300:
                    raise FetchFailed("http_error")
                content_type = self._header(response, "Content-Type").split(";", 1)[0].strip().lower()
                if content_type not in _ALLOWED_TYPES:
                    raise ContentRejected("content_type_rejected")
                body = self._read_body(response, deadline, cancelled)
                charset_match = re.search(r"charset\s*=\s*['\"]?([^;\s'\"]+)",
                                          self._header(response, "Content-Type"), re.IGNORECASE)
                charset = charset_match.group(1) if charset_match else "utf-8"
                try:
                    page = body.decode(charset, errors="replace")
                except LookupError:
                    page = body.decode("utf-8", errors="replace")
                title, text = extract_page(page, content_type)
                if not text:
                    raise ContentRejected("no_readable_text")
                host = urllib.parse.urlsplit(url).hostname or result.source
                return Article(title or result.title, url, host, text)
            finally:
                close = getattr(response, "close", None)
                if callable(close):
                    close()
                response = None
        raise RedirectRejected("too_many_redirects")


__all__ = [
    "AddressRejected", "Article", "ContentRejected", "ExtractFailed", "FetchFailed", "PageTooLarge",
    "ReadCancelled", "ReadTimedOut", "RedirectRejected", "RobotsDenied", "SafeWebReader",
    "SearchFailed", "SearchResult", "WebReadError", "extract_page", "extract_tavily", "tavily_search",
    "validate_public_url",
]
