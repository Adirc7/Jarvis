"""The provider-mediated web boundary validates stored URLs and bounds data."""

import json
from dataclasses import FrozenInstanceError

import pytest

import jarvis.knowledge.web_reader as web_reader
from jarvis.knowledge.web_reader import (
    AddressRejected,
    ExtractFailed,
    SearchFailed,
    SearchResult,
    extract_tavily,
    tavily_search,
    validate_public_url,
)

PUBLIC = "8.8.8.8"


def public(_host):
    return [PUBLIC]


class Response:
    def __init__(self, body=b"", *, status=200, headers=None):
        self.body = body
        self.status = status
        self.headers = dict(headers or {})
        self.offset = 0
        self.closed = False

    def read(self, n=-1):
        if n < 0:
            n = len(self.body) - self.offset
        out = self.body[self.offset:self.offset + n]
        self.offset += len(out)
        return out

    def close(self):
        self.closed = True


class Pages:
    def __init__(self, pages):
        self.pages = pages
        self.requests = []
        self.timeouts = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        self.timeouts.append(timeout)
        value = self.pages[request.full_url]
        return value() if callable(value) else value


def result(url="https://news.example/story#comments"):
    return SearchResult("A useful result", url, "news.example", "A short provider snippet")


def test_result_is_frozen_bounded_and_fragment_free():
    item = SearchResult("  A\n" + "title " * 100, "https://Example.COM/a?q=1#private",
                        " source " * 50, " snippet " * 100)
    assert len(item.title) == 180 and len(item.source) == 100 and len(item.snippet) == 320
    assert item.url == "https://example.com/a?q=1"
    with pytest.raises(FrozenInstanceError):
        item.title = "changed"


@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "javascript:alert(1)",
    "https://user:secret@example.com/",
    "https://example.com:444/",
    "http://localhost/",
    "http://printer.local/",
    "http://127.0.0.1/",
    "http://10.0.0.4/",
    "http://[::1]/",
])
def test_result_rejects_syntactically_unsafe_destinations(url):
    with pytest.raises(AddressRejected):
        SearchResult("unsafe", url)


def test_dns_must_resolve_only_to_global_addresses():
    assert validate_public_url("https://example.com/a#x", public) == "https://example.com/a"
    with pytest.raises(AddressRejected, match="non_public_address"):
        validate_public_url("https://example.com/", lambda _host: [PUBLIC, "192.168.1.4"])
    with pytest.raises(AddressRejected, match="resolution_failed"):
        validate_public_url("https://example.com/", lambda _host: [])


def test_no_direct_arbitrary_url_transport_is_exposed_for_dns_rebinding():
    """Result URLs remain provider data; Jarvis has no direct URL fetch API."""
    assert not hasattr(web_reader, "SafeWebReader")
    assert "SafeWebReader" not in web_reader.__all__


def search_response(payload, *, status=200, headers=None):
    raw = json.dumps(payload).encode("utf-8") if not isinstance(payload, bytes) else payload
    return Response(raw, status=status, headers={"Content-Type": "application/json",
                                                  "Content-Length": str(len(raw)), **(headers or {})})


def test_tavily_search_uses_bounded_request_and_bearer_key():
    payload = {"results": [
        {"title": f"Result {n}", "url": f"https://site{n}.example/article", "content": "Useful snippet"}
        for n in range(1, 7)
    ]}
    response = search_response(payload)
    opened = Pages({"https://api.tavily.com/search": response})

    results = tavily_search("  orbital\nmechanics  ", key="PRIVATE-KEY", opener=opened, resolver=public)

    assert len(results) == 5 and results[0].title == "Result 1"
    assert response.closed and opened.timeouts == [8.0]
    request = opened.requests[0]
    headers = {key.lower(): value for key, value in request.header_items()}
    assert headers["authorization"] == "Bearer PRIVATE-KEY"
    assert "x-tavily-access-mode" not in headers
    body = json.loads(request.data.decode("utf-8"))
    assert body == {
        "query": "orbital mechanics", "search_depth": "basic", "chunks_per_source": 1,
        "max_results": 5, "topic": "general", "include_answer": False,
        "include_raw_content": False, "include_images": False, "safe_search": True,
    }


def test_tavily_keyless_access_is_explicit_and_uses_no_authorization():
    opened = Pages({"https://api.tavily.com/search": search_response({"results": []})})
    assert tavily_search("test", keyless=True, opener=opened, resolver=public) == []
    headers = {key.lower(): value for key, value in opened.requests[0].header_items()}
    assert headers["x-tavily-access-mode"] == "keyless"
    assert "authorization" not in headers

    with pytest.raises(SearchFailed, match="search_not_configured"):
        tavily_search("PRIVATE QUERY", opener=opened, resolver=public)


@pytest.mark.parametrize("key", ["KEY\r\nX-Evil: yes", "රහස්-යතුර", "KEY\tWITH-TAB"])
def test_tavily_search_rejects_non_header_safe_keys_without_echoing_them(key):
    with pytest.raises(SearchFailed, match="^search_invalid_configuration$") as failure:
        tavily_search("query", key=key, opener=lambda *_: None, resolver=public)
    assert key not in str(failure.value)


def test_tavily_discards_malformed_private_duplicate_and_unsafe_results():
    payload = {"results": [
        {"title": "loopback", "url": "http://127.0.0.1/admin", "content": "no"},
        {"title": "private dns", "url": "https://private.example/admin", "content": "no"},
        {"title": "bad scheme", "url": "file:///etc/passwd", "content": "no"},
        {"title": "good", "url": "https://public.example/a#fragment", "content": "snippet"},
        {"title": "duplicate", "url": "https://public.example/a", "content": "duplicate"},
        "not a result",
    ]}
    opened = Pages({"https://api.tavily.com/search": search_response(payload)})

    def selective(host):
        return ["192.168.1.2"] if host == "private.example" else [PUBLIC]

    results = tavily_search("safe", key="KEY", opener=opened, resolver=selective)
    assert results == [SearchResult("good", "https://public.example/a", "public.example", "snippet")]


@pytest.mark.parametrize("response, code", [
    (search_response({"error": "PRIVATE QUERY"}, status=429), "search_http_error"),
    (Response(b"{}", headers={"Content-Type": "text/html"}), "search_content_type_rejected"),
    (Response(b"not-json", headers={"Content-Type": "application/json"}), "search_invalid_json"),
    (Response(b"{}", headers={"Content-Type": "application/json",
                               "Content-Length": "1000001"}), "search_response_too_large"),
])
def test_tavily_failures_are_fixed_codes_without_private_data(response, code):
    opened = Pages({"https://api.tavily.com/search": response})
    with pytest.raises(SearchFailed, match=rf"^{code}$") as failure:
        tavily_search("PRIVATE QUERY", key="PRIVATE KEY", opener=opened, resolver=public)
    assert "PRIVATE" not in str(failure.value)
    assert response.closed


def test_tavily_streamed_oversize_and_transport_errors_are_safe():
    oversized = Response(b"x" * 1_000_001, headers={"Content-Type": "application/json"})
    opened = Pages({"https://api.tavily.com/search": oversized})
    with pytest.raises(SearchFailed, match="search_response_too_large"):
        tavily_search("query", key="KEY", opener=opened, resolver=public)

    def fail(_request, _timeout):
        raise OSError("PRIVATE KEY QUERY RESPONSE")

    with pytest.raises(SearchFailed, match="search_open_failed") as failure:
        tavily_search("PRIVATE QUERY", key="PRIVATE KEY", opener=fail, resolver=public)
    assert "PRIVATE" not in str(failure.value)


def test_tavily_extract_reads_only_the_stored_matching_result_with_key():
    selected = result("https://news.example/story")
    response = search_response({"results": [{
        "url": "https://news.example/story#provider-fragment",
        "raw_content": "Evidence from the selected public article.",
    }], "failed_results": []})
    opened = Pages({"https://api.tavily.com/extract": response})

    article = extract_tavily(selected, key="PRIVATE-KEY", query="  orbital\nmechanics  ",
                             opener=opened, resolver=public)

    assert article.title == selected.title and article.url == selected.url
    assert article.source == selected.source and article.text.startswith("Evidence from")
    assert response.closed and opened.timeouts == [12.0]
    request = opened.requests[0]
    headers = {key.lower(): value for key, value in request.header_items()}
    assert headers["authorization"] == "Bearer PRIVATE-KEY"
    assert "x-tavily-access-mode" not in headers
    assert json.loads(request.data.decode("utf-8")) == {
        "urls": [selected.url], "extract_depth": "basic", "format": "text",
        "include_images": False, "include_favicon": False,
        "include_published_date": False, "include_usage": False, "timeout": 8,
        "query": "orbital mechanics", "chunks_per_source": 3,
    }


def test_tavily_extract_keyless_is_explicit_and_omits_query_fields_when_empty():
    selected = result("https://news.example/story")
    response = search_response({"results": [{"url": selected.url, "raw_content": "Article text"}]})
    opened = Pages({"https://api.tavily.com/extract": response})

    assert extract_tavily(selected, keyless=True, opener=opened, resolver=public).text == "Article text"
    headers = {key.lower(): value for key, value in opened.requests[0].header_items()}
    assert headers["x-tavily-access-mode"] == "keyless" and "authorization" not in headers
    body = json.loads(opened.requests[0].data.decode("utf-8"))
    assert "query" not in body and "chunks_per_source" not in body

    with pytest.raises(ExtractFailed, match="extract_not_configured"):
        extract_tavily(selected, opener=opened, resolver=public)


@pytest.mark.parametrize("key", ["KEY\r\nX-Evil: yes", "රහස්-යතුර", "KEY\tWITH-TAB"])
def test_tavily_extract_rejects_non_header_safe_keys_without_echoing_them(key):
    with pytest.raises(ExtractFailed, match="^extract_invalid_configuration$") as failure:
        extract_tavily(result(), key=key, opener=lambda *_: None, resolver=public)
    assert key not in str(failure.value)


@pytest.mark.parametrize("payload", [
    {"results": []},
    {"results": [{"url": "https://other.example/article", "raw_content": "wrong page"}]},
    {"results": [{"url": "http://127.0.0.1/admin", "raw_content": "unsafe page"}]},
    {"results": [{"url": "https://news.example/story", "raw_content": ""}]},
    {"results": [{"url": "https://news.example/story", "raw_content": 123}]},
])
def test_tavily_extract_requires_one_matching_safe_nonempty_result(payload):
    selected = result("https://news.example/story")
    opened = Pages({"https://api.tavily.com/extract": search_response(payload)})
    with pytest.raises(ExtractFailed, match="extract_no_matching_result"):
        extract_tavily(selected, key="KEY", opener=opened, resolver=public)


def test_tavily_extract_bounds_raw_content_and_rejects_private_selected_dns():
    selected = result("https://news.example/story")
    content = "word " * 4_000
    opened = Pages({"https://api.tavily.com/extract": search_response({
        "results": [{"url": selected.url, "raw_content": content}],
    })})
    article = extract_tavily(selected, key="KEY", opener=opened, resolver=public)
    assert 11_900 <= len(article.text) <= 12_000

    private = SearchResult("private", "https://private.example/admin")
    with pytest.raises(AddressRejected, match="non_public_address"):
        extract_tavily(private, key="KEY", opener=opened,
                       resolver=lambda _host: ["192.168.1.5"])


@pytest.mark.parametrize("response, code", [
    (search_response({"error": "PRIVATE URL"}, status=429), "extract_http_error"),
    (Response(b"{}", headers={"Content-Type": "text/html"}), "extract_content_type_rejected"),
    (Response(b"not-json", headers={"Content-Type": "application/json"}), "extract_invalid_json"),
    (Response(b"{}", headers={"Content-Type": "application/json",
                               "Content-Length": "1000001"}), "extract_response_too_large"),
])
def test_tavily_extract_failures_are_fixed_codes_without_private_data(response, code):
    opened = Pages({"https://api.tavily.com/extract": response})
    with pytest.raises(ExtractFailed, match=rf"^{code}$") as failure:
        extract_tavily(result("https://news.example/story"), key="PRIVATE KEY",
                       query="PRIVATE QUERY", opener=opened, resolver=public)
    assert "PRIVATE" not in str(failure.value)
    assert response.closed


def test_tavily_extract_streamed_oversize_and_transport_errors_are_safe():
    oversized = Response(b"x" * 1_000_001, headers={"Content-Type": "application/json"})
    opened = Pages({"https://api.tavily.com/extract": oversized})
    with pytest.raises(ExtractFailed, match="extract_response_too_large"):
        extract_tavily(result(), key="KEY", opener=opened, resolver=public)

    def fail(_request, _timeout):
        raise OSError("PRIVATE KEY QUERY URL RESPONSE")

    with pytest.raises(ExtractFailed, match="extract_open_failed") as failure:
        extract_tavily(result(), key="PRIVATE KEY", query="PRIVATE QUERY",
                       opener=fail, resolver=public)
    assert "PRIVATE" not in str(failure.value)
