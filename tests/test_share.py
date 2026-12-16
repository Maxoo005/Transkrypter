import time
import urllib.error
import urllib.request

import pytest

from transkrypter.share import ShareServer, qr_image


def fetch(url: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, ""


@pytest.fixture
def server():
    s = ShareServer()
    yield s
    s.stop()


def test_serves_page_only_with_secret_token(server):
    url = server.start("<h1>Wykład</h1>", host="127.0.0.1", bind="127.0.0.1")
    assert server.running
    assert fetch(url) == (200, "<h1>Wykład</h1>")
    base = url.rsplit("/", 1)[0]
    assert fetch(base + "/")[0] == 404
    assert fetch(base + "/zly-kod")[0] == 404


def test_stop_closes_server(server):
    url = server.start("x", host="127.0.0.1", bind="127.0.0.1")
    server.stop()
    assert not server.running and server.url == ""
    with pytest.raises(urllib.error.URLError):
        urllib.request.urlopen(url, timeout=2)


def test_auto_stop_after_time(server):
    server.start("x", minutes=0.01, host="127.0.0.1", bind="127.0.0.1")  # 0,6 s
    time.sleep(1.5)
    assert not server.running


def test_new_share_gets_new_token(server):
    a = server.start("a", host="127.0.0.1", bind="127.0.0.1")
    b = server.start("b", host="127.0.0.1", bind="127.0.0.1")
    assert a != b and fetch(b)[1] == "b"


def test_qr_image_is_square():
    img = qr_image("http://192.168.1.10:5000/abc")
    assert img.size[0] == img.size[1] > 100
