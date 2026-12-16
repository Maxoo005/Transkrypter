"""Udostępnianie transkrypcji w sieci lokalnej (Wi-Fi): telefon w tej samej sieci skanuje kod QR
i otwiera stronę HTML. Tylko do odczytu, adres z losowym kodem, samo wyłącza się po czasie."""
from __future__ import annotations

import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SHARE_MINUTES = 30


def lan_ip() -> str:
    """Adres komputera w sieci lokalnej. Połączenie UDP niczego nie wysyła – służy tylko do
    ustalenia, przez który interfejs system wyszedłby do sieci."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class ShareServer:
    def __init__(self) -> None:
        self._server: ThreadingHTTPServer | None = None
        self._timer: threading.Timer | None = None
        self.url = ""
        self.expires_at = 0.0

    @property
    def running(self) -> bool:
        return self._server is not None

    def start(self, html: str, minutes: float = SHARE_MINUTES, host: str | None = None,
              bind: str = "0.0.0.0") -> str:
        self.stop()
        token = secrets.token_urlsafe(16)  # bez tego kodu nikt w sieci nic nie zobaczy
        body = html.encode("utf-8")

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 (nazwa wymagana przez http.server)
                if self.path.split("?")[0] != f"/{token}":
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Robots-Tag", "noindex")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args) -> None:  # bez wypisywania do konsoli
                pass

        self._server = ThreadingHTTPServer((bind, 0), Handler)
        port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        self.url = f"http://{host or lan_ip()}:{port}/{token}"
        self.expires_at = time.time() + minutes * 60
        self._timer = threading.Timer(minutes * 60, self.stop)
        self._timer.daemon = True
        self._timer.start()
        return self.url

    def stop(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        self.url = ""
        self.expires_at = 0.0

    def minutes_left(self) -> int:
        return max(0, int((self.expires_at - time.time() + 59) // 60)) if self.running else 0


def qr_image(url: str, box: int = 8):
    """Kod QR z adresem jako obraz PIL."""
    import qrcode

    qr = qrcode.QRCode(border=2, box_size=box)
    qr.add_data(url)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").get_image()
