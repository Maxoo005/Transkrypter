# Transkrypter

Aplikacja na Windows, która zamienia głosówkę lub nagranie (także wielogodzinne) w tekst i zapisuje go jako PDF.
Transkrypcja działa lokalnie (faster-whisper na GPU NVIDIA, a bez karty na CPU), więc nagrania nie opuszczają komputera.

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

## Rozwój
```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py          # uruchomienie ze źródeł
build.bat                              # zbudowanie dist\Transkrypter\
```
Diagnostyka spakowanej wersji: `Transkrypter.exe --selftest nagranie.wav wynik.pdf` (zapisuje też `wynik.log`).
