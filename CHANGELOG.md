# Changelog

Format oparty na [Keep a Changelog](https://keepachangelog.com/pl/1.1.0/), wersjonowanie zgodne z [SemVer](https://semver.org/lang/pl/).

## [Unreleased]
### Dodane
- Testy jednostkowe (pytest) logiki przypisywania mówców i eksportu.
- Lint (ruff) i CI na GitHub Actions.
- `pyproject.toml`, `requirements-dev.txt`, licencja MIT.

## [1.0.0]
### Dodane
- Dobór precyzji modelu na GPU na podstawie wolnej pamięci VRAM (float16 → int8_float16 → CPU).
- Tryb diagnostyczny `--selftest` dla spakowanej wersji.

## [0.2.0]
### Dodane
- Rozpoznawanie mówców (sherpa-onnx, lokalnie na CPU), liczone równolegle z transkrypcją.
- Przypisywanie zdań do mówców głosowaniem ważonym długością słów i wygładzanie granic wypowiedzi.
- PDF z kolorami mówców i podsumowaniem uczestników; TXT w tym samym układzie.
- Edycja nazw mówców i łączenie osób przez nadanie tej samej nazwy.
- Tryb wykładu (Prowadzący + Student A/B/…).

## [0.1.0]
### Dodane
- Lokalna transkrypcja faster-whisper (GPU NVIDIA z fallbackiem na CPU).
- Eksport do PDF (polskie znaki) i TXT.
- Okno customtkinter: przeciąganie plików, podgląd na żywo, postęp z ETA, anulowanie.
- Paczka PyInstaller z bibliotekami CUDA.

[Unreleased]: https://github.com/Maxoo005/Transkrypter/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/Maxoo005/Transkrypter/compare/v0.2.0...v1.0.0
[0.2.0]: https://github.com/Maxoo005/Transkrypter/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Maxoo005/Transkrypter/releases/tag/v0.1.0
