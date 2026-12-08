# Transkrypter

[![CI](https://github.com/Maxoo005/Transkrypter/actions/workflows/ci.yml/badge.svg)](https://github.com/Maxoo005/Transkrypter/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Platforma: Windows](https://img.shields.io/badge/platforma-Windows-0078D6)
[![Licencja: MIT](https://img.shields.io/badge/licencja-MIT-green)](LICENSE)

Aplikacja na Windows, która zamienia głosówkę lub nagranie (także wielogodzinne) w tekst i zapisuje go jako PDF.
Transkrypcja działa lokalnie (faster-whisper na GPU NVIDIA, a bez karty na CPU), więc nagrania nie opuszczają komputera.

## Funkcje
- **Całkowicie offline.** Po pobraniu modelu nic nie jest wysyłane do internetu.
- **Rozpoznawanie mówców** (kto mówi kiedy): automatycznie albo dla podanej liczby osób.
- **Tryb wykładu:** osoba mówiąca najdłużej to „Prowadzący”, pozostali to „Student A/B/…”.
- **Edycja nazw osób.** Nadanie dwóm pozycjom tej samej nazwy łączy je w jedną osobę.
- **PDF z polskimi znakami:** kolory mówców, podsumowanie udziału w rozmowie, znaczniki czasu, numeracja stron. Do tego eksport TXT.
- **Długie nagrania:** filtr ciszy (VAD), podgląd tekstu na żywo, postęp z szacowanym czasem do końca, anulowanie.
- **Dopasowanie do sprzętu:** precyzja modelu dobierana do wolnej pamięci karty (float16 → int8 → CPU), np. gdy w tle działa gra.
- **Przeciągnij i upuść** dowolny plik audio/wideo (mp3, m4a, ogg/opus z WhatsAppa i Messengera, wav, mp4…).

## Użycie
1. Uruchom `Transkrypter.exe`.
2. **Przeciągnij nagranie do okna** albo kliknij **Wybierz z dysku** (obsługiwane m.in. mp3, m4a, ogg/opus z WhatsAppa i Messengera, wav, mp4).
3. Wybierz język, model i **Mówców** (automatycznie albo podana liczba osób). Zaznacz **Wykład**, żeby osoba mówiąca najdłużej była oznaczona jako „Prowadzący”, a pozostali jako „Student A/B…”.
4. Kliknij **Transkrybuj**.
5. W razie potrzeby popraw nazwy osób. Jeśli dwie pozycje dostaną tę samą nazwę, zostaną połączone w jedną osobę.
6. Kliknij **Zapisz PDF** (albo TXT).

Rozpoznawanie mówców (sherpa-onnx, modele w `assets/diarization`) działa na procesorze równolegle z transkrypcją.
Jeśli karta graficzna ma mało wolnej pamięci (np. przy włączonej grze), aplikacja sama wybierze oszczędniejszy tryb albo procesor.

Przy pierwszym uruchomieniu model jest pobierany do `%LOCALAPPDATA%\Transkrypter\models`
(turbo ok. 1,6 GB, large-v3 ok. 3 GB). Potem aplikacja działa offline.

## Jak to działa

```mermaid
flowchart LR
    A[Plik audio/wideo] --> B[Dekodowanie 16 kHz]
    B --> C["faster-whisper<br/>(GPU / CPU)"]
    B --> D["sherpa-onnx diaryzacja<br/>(osobny wątek, CPU)"]
    C -->|słowa ze znacznikami czasu| E[Podział na zdania]
    D -->|fragmenty mówców| F[SpeakerLookup]
    E --> G["Głosowanie ważone<br/>długością słów"]
    F --> G
    G --> H[Wygładzanie granic<br/>i łączenie w wypowiedzi]
    H --> I[PDF / TXT]
```

- **Transkrypcja i diaryzacja równolegle.** Nagranie jest dekodowane raz. Rozpoznawanie mówców rusza w tle na CPU, a w tym czasie Whisper liczy tekst na GPU.
- **Przypisanie mówców.** Każde zdanie trafia do osoby, która mówi przez większość jego słów, z wagą równą długości słowa. Dzięki temu nieostre granice fragmentów nie psują wyniku.
- **Wygładzanie.** Wtrącenie 1–2 słów przypisane innej osobie w środku cudzej wypowiedzi to zwykle błąd na granicy, więc zostaje doklejone do sąsiada.
- **GUI nie blokuje się.** Praca odbywa się w wątku roboczym, który przekazuje zdarzenia do pętli Tk przez kolejkę.

## Technologie
| Obszar | Narzędzie |
| --- | --- |
| Rozpoznawanie mowy | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (CTranslate2, CUDA 12) |
| Rozpoznawanie mówców | [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (segmentacja pyannote + embeddingi mówców) |
| Interfejs | customtkinter, tkinterdnd2 |
| PDF | fpdf2 |
| Paczka .exe | PyInstaller |
| Jakość | pytest, ruff, GitHub Actions |

## Struktura projektu
```
main.py                   punkt wejścia (+ tryb --selftest)
transkrypter/
  engine.py               ładowanie modelu, transkrypcja, przypisanie mówców
  diarize.py              diaryzacja sherpa-onnx, SpeakerLookup
  pdf_export.py           eksport PDF / TXT
  gui.py                  okno aplikacji
assets/diarization/       modele ONNX do rozpoznawania mówców
tests/                    testy jednostkowe
transkrypter.spec         konfiguracja PyInstaller
```

## Rozwój
```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py          # uruchomienie ze źródeł
build.bat                              # zbudowanie dist\Transkrypter\
```

Testy i lint (nie wymagają GPU):
```
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\pytest
.venv\Scripts\ruff check .
```

Diagnostyka spakowanej wersji: `Transkrypter.exe --selftest nagranie.wav wynik.pdf` (zapisuje też `wynik.log`).

## Licencja
Kod: [MIT](LICENSE). Model segmentacji mówców: MIT, © CNRS (`assets/diarization/LICENSE-segmentation`).
