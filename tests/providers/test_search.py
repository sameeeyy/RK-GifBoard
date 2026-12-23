import json
import logging

import httpx
import pytest

from rk_gifboard.providers import ContentFilter, GifResult, Giphy, Klipy, ProviderError

KEY = "cle-tres-secrete"


def giphy_item(i, **images):
    base = {
        "fixed_width_small": {"url": f"https://media.giphy.com/{i}/small.gif?cid=1", "width": "100", "height": "60"},
        "downsized_medium": {"url": f"https://media.giphy.com/{i}/medium.gif?cid=1", "width": "480", "height": "270"},
    }
    return {"id": str(i), "title": f"GIF {i}", "url": f"https://giphy.com/gifs/{i}", "images": base | images}


def klipy_item(i):
    def rendition(name, size):
        return {"gif": {"url": f"https://static.klipy.com/{i}/{name}.gif", "width": size, "height": size, "size": 1}}

    return {
        "id": i,
        "slug": f"s-{i}",
        "title": f"GIF {i}",
        "type": "gif",
        "file": {"hd": rendition("hd", 498), "sm": rendition("sm", 220)},
    }


class Server:
    def __init__(self, reply):
        self.requests, self.reply = [], reply

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handle))

    def handle(self, request):
        self.requests.append(request)
        reply = self.reply
        return reply(request) if callable(reply) else reply


def giphy(reply, **options):
    server = Server(reply)
    return Giphy(KEY, client=server.client(), **options), server


def klipy(reply, **options):
    server = Server(reply)
    return Klipy(KEY, client=server.client(), **options), server


def giphy_page(count, total, offset=0):
    items = [giphy_item(i) for i in range(count)]
    return httpx.Response(
        200, json={"data": items, "pagination": {"offset": offset, "count": count, "total_count": total}}
    )


def test_giphy_search():
    provider, server = giphy(giphy_page(24, 100))
    page = provider.search("chat noir", None)
    url = server.requests[0].url
    assert (url.host, url.path) == ("api.giphy.com", "/v1/gifs/search")
    assert dict(url.params) == {
        "api_key": KEY,
        "limit": "24",
        "offset": "0",
        "rating": "g",
        "q": "chat noir",
        "lang": "fr",
    }
    assert len(page.items) == 24 and page.next_cursor == "24"
    assert page.items[3] == GifResult(
        "3",
        "GIF 3",
        "https://media.giphy.com/3/small.gif?cid=1",
        "https://media.giphy.com/3/medium.gif?cid=1",
        "https://giphy.com/gifs/3",
        480,
        270,
    )


def test_giphy_prefers_the_original_unless_it_is_too_heavy():
    def chosen(size):
        original = {"url": "https://media.giphy.com/o.gif?cid=1", "width": "800", "height": "600", "size": size}
        provider, _ = giphy(httpx.Response(200, json={"data": giphy_item(1, original=original)}))
        return provider.by_id("1").gif_url

    assert chosen("9000000") == "https://media.giphy.com/o.gif?cid=1"
    assert chosen("30000000") == "https://media.giphy.com/1/medium.gif?cid=1"


def test_giphy_next_page_and_end():
    provider, server = giphy(giphy_page(4, 28, offset=24))
    assert provider.search("chat", "24").next_cursor is None
    assert server.requests[0].url.params["offset"] == "24"


def test_giphy_trending():
    provider, server = giphy(giphy_page(24, 5000))
    provider.trending(None)
    assert server.requests[0].url.path == "/v1/gifs/trending"
    assert "q" not in server.requests[0].url.params
    assert provider.trending("480").next_cursor is None  # GIPHY s'arrête à la position 499


def test_klipy_search_and_pages():
    body = {
        "result": True,
        "data": {"data": [klipy_item(i) for i in range(24)], "current_page": 2, "per_page": 24, "has_next": True},
    }
    provider, server = klipy(httpx.Response(200, json=body))
    page = provider.search("chat", "2")
    url = server.requests[0].url
    assert (url.host, url.path) == ("api.klipy.com", f"/api/v1/{KEY}/gifs/search")
    assert dict(url.params) == {
        "page": "2",
        "per_page": "24",
        "content_filter": "high",
        "format_filter": "gif",
        "q": "chat",
    }
    assert page.next_cursor == "3"
    assert page.items[0] == GifResult(
        "s-0", "GIF 0", "https://static.klipy.com/0/sm.gif", "https://static.klipy.com/0/hd.gif", None, 498, 498
    )


def test_klipy_last_page_and_unusable_items():
    body = {
        "result": True,
        "data": {"data": [{"type": "ad", "content": "<b>pub</b>"}, klipy_item(1)], "has_next": False},
    }
    provider, _ = klipy(httpx.Response(200, json=body))
    page = provider.trending(None)
    assert [item.id for item in page.items] == ["s-1"]
    assert page.next_cursor is None


@pytest.mark.parametrize(
    "level, giphy_value, klipy_value",
    [(ContentFilter.FAMILY, "g", "high"), (ContentFilter.TEEN, "pg-13", "medium"), (ContentFilter.OFF, "r", "off")],
)
def test_content_filter(level, giphy_value, klipy_value):
    provider, server = giphy(giphy_page(0, 0), content=level)
    provider.search("x", None)
    assert server.requests[0].url.params["rating"] == giphy_value
    provider, server = klipy(httpx.Response(200, json={"data": {"data": []}}), content=level)
    provider.search("x", None)
    assert server.requests[0].url.params["content_filter"] == klipy_value


def offline(request):
    raise httpx.ConnectError(f"échec vers {request.url}")


@pytest.mark.parametrize("make", [giphy, klipy])
@pytest.mark.parametrize(
    "reply, kind",
    [
        (httpx.Response(401), "bad_key"),
        (httpx.Response(403), "bad_key"),
        (httpx.Response(429), "rate_limited"),
        (httpx.Response(500), "invalid_response"),
        (httpx.Response(302, headers={"location": "https://ailleurs.example/"}), "invalid_response"),
        (offline, "offline"),
        (httpx.Response(200, html="<html>connexion wifi</html>"), "invalid_response"),
        (httpx.Response(200, json=[]), "invalid_response"),
        (httpx.Response(200, json={"data": 3}), "invalid_response"),
        (httpx.Response(200, json={"data": {"data": [3]}, "pagination": 1}), "invalid_response"),
    ],
)
def test_errors_never_reveal_the_key(make, reply, kind, caplog):
    caplog.set_level(logging.DEBUG)
    provider, _ = make(reply)
    with pytest.raises(ProviderError) as caught:
        provider.search("chat", None)
    error = caught.value
    assert error.kind == kind
    assert str(error)
    chain = []
    while error:
        chain.append(repr(error) + str(error))
        error = error.__cause__ or error.__context__
    assert KEY not in "".join(chain) + caplog.text + repr(provider)


def test_success_does_not_log_the_key(caplog):
    caplog.set_level(logging.DEBUG)
    provider, _ = giphy(giphy_page(1, 1))
    provider.search("chat", None)
    assert KEY not in caplog.text


def test_klipy_answers_404_for_a_bad_key():
    provider, _ = klipy(httpx.Response(404, json={"result": False}))
    with pytest.raises(ProviderError) as caught:
        provider.search("chat", None)
    assert caught.value.kind == "bad_key"


@pytest.mark.parametrize("url", ["http://media.giphy.com/a.gif", "file:///c:/a.gif", "", None])
def test_results_without_a_secure_address_are_skipped(url):
    item = giphy_item(1, fixed_width_small={"url": url}, downsized_medium={"url": url})
    provider, _ = giphy(
        httpx.Response(
            200, text=json.dumps({"data": [item], "pagination": {"offset": 0, "count": 1, "total_count": 1}})
        )
    )
    assert provider.search("x", None).items == ()


def test_giphy_by_id():
    provider, server = giphy(httpx.Response(200, json={"data": giphy_item(7)}))
    assert provider.by_id("7").title == "GIF 7"
    assert (server.requests[0].url.path, dict(server.requests[0].url.params)) == ("/v1/gifs/7", {"api_key": KEY})


def test_klipy_by_id():
    provider, server = klipy(httpx.Response(200, json={"result": True, "data": {"data": [klipy_item(7)]}}))
    assert provider.by_id("s-7").id == "s-7"
    assert server.requests[0].url.path.endswith("/gifs/items")
    assert dict(server.requests[0].url.params) == {"slugs": "s-7"}


@pytest.mark.parametrize(
    "make, reply", [(giphy, httpx.Response(404)), (klipy, httpx.Response(200, json={"data": {"data": []}}))]
)
def test_removed_gif(make, reply):
    provider, _ = make(reply)
    with pytest.raises(ProviderError) as caught:
        provider.by_id("7")
    assert caught.value.kind == "not_found"
