import httpx
import pytest

from rk_gifboard.providers import ProviderError, download_gif

GIF = b"GIF89a" + bytes(5000)


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def fetch(tmp_path, handler, url="https://media.example/a.gif", **options):
    return download_gif(url, tmp_path / "a.gif", client=client(handler), **options)


def refused(tmp_path, handler, kind, **options):
    with pytest.raises(ProviderError) as caught:
        fetch(tmp_path, handler, **options)
    assert caught.value.kind == kind
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("signature", [b"GIF87a", b"GIF89a"])
def test_download(tmp_path, signature):
    path = fetch(tmp_path, lambda r: httpx.Response(200, content=signature + b"abc"))
    assert path == tmp_path / "a.gif" and path.read_bytes() == signature + b"abc"
    assert list(tmp_path.iterdir()) == [path]


def test_secure_redirect_is_followed(tmp_path):
    def handler(request):
        if request.url.path == "/a.gif":
            return httpx.Response(302, headers={"location": "/b.gif"})
        return httpx.Response(200, content=GIF)

    assert fetch(tmp_path, handler).read_bytes() == GIF


def test_plain_http_is_refused_without_a_request(tmp_path):
    calls = []
    refused(
        tmp_path,
        lambda r: calls.append(r) or httpx.Response(200, content=GIF),
        "invalid_response",
        url="http://a.example/a.gif",
    )
    assert calls == []


def test_redirect_to_plain_http_is_refused(tmp_path):
    calls = []

    def handler(request):
        calls.append(request.url.scheme)
        return httpx.Response(302, headers={"location": "http://media.example/b.gif"})

    refused(tmp_path, handler, "invalid_response")
    assert calls == ["https"]


def test_endless_redirects_are_refused(tmp_path):
    refused(
        tmp_path, lambda r: httpx.Response(302, headers={"location": "https://media.example/a.gif"}), "invalid_response"
    )


def test_big_file_is_stopped_while_streaming(tmp_path):
    served = []

    def body():
        yield b"GIF89a"
        for _ in range(1000):
            served.append(1)
            yield bytes(1000)

    refused(tmp_path, lambda r: httpx.Response(200, content=body()), "too_big", max_bytes=10_000)
    assert len(served) < 100


@pytest.mark.parametrize("content", [b"<html>", b"", b"GIF", b"GIF90a123"])
def test_other_content_is_refused(tmp_path, content):
    refused(tmp_path, lambda r: httpx.Response(200, content=content), "invalid_response")


def test_connection_lost_midway_leaves_nothing(tmp_path):
    def body():
        yield GIF
        raise httpx.ReadError("coupé")

    refused(tmp_path, lambda r: httpx.Response(200, content=body()), "offline")


def test_http_error(tmp_path):
    refused(tmp_path, lambda r: httpx.Response(404), "invalid_response")
