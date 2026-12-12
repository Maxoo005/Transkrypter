"""Dostawcy modeli językowych. Na razie lokalna Ollama; interfejs pozwala dodać kolejnych
(np. Gemini, Claude) bez zmian w reszcie aplikacji."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Protocol


class AIError(RuntimeError):
    pass


class Provider(Protocol):
    name: str

    def generate_json(self, system: str, prompt: str, schema: dict) -> dict:
        """Zwraca odpowiedź modelu jako słownik zgodny ze schematem JSON."""
        ...

    def release(self) -> None:
        """Zwalnia pamięć (np. VRAM) po zakończeniu pracy."""
        ...


OLLAMA_HOST = "http://localhost:11434"

# przyjazne nazwy znanych modeli (pozostałe pokazujemy pod nazwą z Ollamy)
FRIENDLY_NAMES = {
    "SpeakLeash/bielik-minitron-7B-v3.0-instruct:Q4_K_M": "Bielik 7B (szybszy)",
    "SpeakLeash/bielik-11b-v3.2-instruct:Q4_K_M": "Bielik 11B (dokładniejszy)",
}


def list_ollama_models(host: str = OLLAMA_HOST) -> list[str] | None:
    """Modele pobrane w Ollamie; None, jeśli Ollama nie działa. Znane modele są na początku."""
    try:
        with urllib.request.urlopen(host + "/api/tags", timeout=3) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return None
    names = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
    names = [n for n in names if "embed" not in n.lower()]  # modele do embeddingów nie piszą tekstu
    known = [n for n in FRIENDLY_NAMES if n in names]
    return known + sorted(n for n in names if n not in FRIENDLY_NAMES)


def friendly_name(model: str) -> str:
    return FRIENDLY_NAMES.get(model, model)


class OllamaProvider:
    """Model uruchamiany lokalnie przez Ollamę (http://localhost:11434). Darmowy i offline."""

    def __init__(self, model: str, host: str = OLLAMA_HOST,
                 num_ctx: int = 8192, timeout: float = 900.0) -> None:
        self.model = model
        self.name = friendly_name(model)
        self.host = host.rstrip("/")
        self.num_ctx = num_ctx
        self.timeout = timeout

    def _post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(
            self.host + path,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if e.code == 404:
                raise AIError(f"Model „{self.model}” nie jest pobrany w Ollamie. "
                              f"Uruchom: ollama pull {self.model}") from e
            raise AIError(f"Ollama zwróciła błąd {e.code}: {detail}") from e
        except urllib.error.URLError as e:
            raise AIError("Nie można połączyć się z Ollamą. Czy jest zainstalowana i uruchomiona?") from e

    def generate_json(self, system: str, prompt: str, schema: dict) -> dict:
        res = self._post("/api/chat", {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "format": schema,  # Ollama wymusza zgodność odpowiedzi z tym schematem JSON
            "stream": False,
            "options": {"temperature": 0.2, "num_ctx": self.num_ctx},
        })
        content = res.get("message", {}).get("content", "")
        try:
            return json.loads(content)
        except json.JSONDecodeError as e:
            raise AIError(f"Model zwrócił niepoprawny JSON: {content[:200]}") from e

    def release(self) -> None:
        try:  # keep_alive=0 wyładowuje model z pamięci karty
            self._post("/api/generate", {"model": self.model, "keep_alive": 0})
        except AIError:
            pass
