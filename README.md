# Transkrypt

[![CI](https://github.com/Maxoo005/Transkrypter/actions/workflows/ci.yml/badge.svg)](https://github.com/Maxoo005/Transkrypter/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Windows](https://img.shields.io/badge/platforma-Windows-0078D6)
[![MIT](https://img.shields.io/badge/licencja-MIT-green)](LICENSE)

Program na Windows, który zamienia nagranie (wykład, spotkanie, głosówkę z WhatsAppa) w tekst z podziałem na osoby.
Wszystko liczy się na Twoim komputerze, nic nie idzie do chmury.

![Transkrypt](docs/screenshot.png)

Co umie:
- rozpoznaje mowę (faster-whisper na GPU, bez karty na procesorze) i rozróżnia, kto mówi; w trybie wykładu wskazuje prowadzącego i studentów,
- robi notatki AI: streszczenie, plan z czasami, pojęcia. Używa lokalnego modelu Bielik przez Ollamę, więc za nic nie płacisz,
- trzyma wszystko w bibliotece z wyszukiwarką i tagami. Klik w zdanie odtwarza nagranie od tego miejsca, klik w tekst pozwala go poprawić,
- zapisuje do PDF, DOCX, TXT, Markdown, HTML i napisów SRT/VTT,
- pokazuje transkrypcję na telefonie przez kod QR w tej samej sieci Wi-Fi.

## Instalacja

Pobierz `Transkrypt-Setup.exe` z [Releases](https://github.com/Maxoo005/Transkrypter/releases) i uruchom.
Instalator nie jest podpisany, więc Windows może pokazać ostrzeżenie: wybierz *Więcej informacji → Uruchom mimo to*.

Przy pierwszej transkrypcji program pobiera model mowy (ok. 1,6 GB). Notatki AI wymagają
[Ollamy](https://ollama.com) i modelu Bielik, a aplikacja podpowie, jak je dodać.

## Ze źródeł

```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

Testy: `pip install -r requirements-dev.txt`, potem `pytest` i `ruff check .` (nie potrzebują GPU).
Budowanie: `build.bat` robi samo exe w `dist\Transkrypt\`, a `build_installer.bat` cały instalator (wymaga Inno Setup 6).

## Jak to jest zrobione

Nagranie jest dekodowane raz. Whisper liczy tekst na GPU, a w tym samym czasie sherpa-onnx na procesorze
ustala, kto kiedy mówi. Każde zdanie dostaje osobę, która mówi przez większość jego słów, a krótkie wtrącenia
na granicach są wygładzane. Jeśli karta ma mało wolnej pamięci (np. gdy w tle działa gra), model sam schodzi do int8 albo na procesor.

Notatki AI robione są fragmentami, a potem łączone. Każdy cytat i czas od modelu jest sprawdzany z transkrypcją,
więc wymyślone fragmenty odpadają.

```
transkrypter/
  engine.py, diarize.py     transkrypcja i rozpoznawanie osób
  ai/                       notatki AI (Ollama)
  library.py                biblioteka nagrań
  exporters.py, pdf_export.py
  share.py, player.py, waveform.py
  gui*.py, theme.py         interfejs (customtkinter)
installer/                  skrypt Inno Setup
tools/                      generowanie ikony i czcionek
```

## Licencje

Kod na licencji [MIT](LICENSE). Model segmentacji mówców: MIT, © CNRS. Czcionki Newsreader, Hanken Grotesk i DM Mono: SIL OFL (`assets/fonts`).
