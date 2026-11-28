# Transkrypter

Aplikacja na Windows, która zamienia głosówkę lub nagranie (także wielogodzinne) w tekst i zapisuje go jako PDF.
Transkrypcja działa lokalnie (faster-whisper na GPU NVIDIA, a bez karty na CPU), więc nagrania nie opuszczają komputera.

## Użycie
1. Uruchom `Transkrypter.exe`.
2. **Przeciągnij nagranie do okna** albo kliknij **Wybierz z dysku** (obsługiwane m.in. mp3, m4a, ogg/opus z WhatsAppa i Messengera, wav, mp4).
3. Wybierz język i model, kliknij **Transkrybuj**.
4. Kliknij **Zapisz PDF** (albo TXT).

Przy pierwszym uruchomieniu model jest pobierany do `%LOCALAPPDATA%\Transkrypter\models`
(turbo ok. 1,6 GB, large-v3 ok. 3 GB). Potem aplikacja działa offline.

## Rozwój
```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py          # uruchomienie ze źródeł
build.bat                              # zbudowanie dist\Transkrypter\
```
