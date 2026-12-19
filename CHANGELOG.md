# Changelog

Format oparty na [Keep a Changelog](https://keepachangelog.com/pl/1.1.0/), wersjonowanie zgodne z [SemVer](https://semver.org/lang/pl/).

## [Unreleased]

## [2.0.0]
Nowa nazwa: **Transkrypt**.

### Dodane
- Biblioteka nagrań z tagami i wyszukiwarką (bez rozróżniania wielkości liter i polskich znaków).
- Nowy interfejs: pasek boczny z biblioteką, widok nagrania, edycja tekstu, wyszukiwanie z podświetleniem.
- Odtwarzanie od klikniętego zdania z regulacją tempa i kształtem fali.
- Notatki AI przez lokalną Ollamę: streszczenie, plan z czasami, pojęcia, „może być na egzaminie”, role mówców.
  Cytaty i czasy od modelu są sprawdzane z transkrypcją.
- Eksport do DOCX, Markdown, HTML i napisów SRT/VTT; notatki AI w PDF i TXT.
- Udostępnianie transkrypcji na telefon przez kod QR w sieci Wi-Fi.
- Drugie przejście diaryzacji: łączenie osób o podobnym głosie i usuwanie „okruchów”.
- Instalator Windows (Inno Setup), własne czcionki i ikona.
- Testy jednostkowe (pytest), lint (ruff) i CI na GitHub Actions; `pyproject.toml`, licencja MIT.

### Zmienione
- Diaryzacja działa w osobnym procesie, więc okno nie zamarza na długich nagraniach.
- Próg grupowania mówców podniesiony do 0.8 (0.5 dzieliło jedną osobę na wiele).
- Model Whisper jest zwalniany z pamięci karty przed uruchomieniem modelu AI.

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

[Unreleased]: https://github.com/Maxoo005/Transkrypter/compare/v2.0.0...HEAD
[2.0.0]: https://github.com/Maxoo005/Transkrypter/compare/v1.0.0...v2.0.0
[1.0.0]: https://github.com/Maxoo005/Transkrypter/compare/v0.2.0...v1.0.0
[0.2.0]: https://github.com/Maxoo005/Transkrypter/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Maxoo005/Transkrypter/releases/tag/v0.1.0
