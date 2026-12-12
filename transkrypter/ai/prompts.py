"""Instrukcje dla modelu językowego. Trzymane osobno, żeby łatwo je poprawiać i testować."""

SYSTEM = (
    "Jesteś asystentem, który robi rzetelne notatki z transkrypcji nagrań (wykładów, rozmów, "
    "spotkań) w języku polskim. Opierasz się WYŁĄCZNIE na podanym tekście: niczego nie "
    "dopowiadasz, nie dodajesz wiedzy spoza nagrania i nie zmyślasz. Transkrypcja pochodzi z "
    "automatycznego rozpoznawania mowy, więc może zawierać drobne błędy – poprawiaj oczywiste "
    "literówki w nazwach, ale nie zmieniaj sensu. Odpowiadasz po polsku, w formacie JSON."
)

CHUNK = """Poniżej fragment transkrypcji ({start}–{end}). Każda linia ma postać [czas] Osoba: tekst.

<transkrypcja>
{text}
</transkrypcja>

Zrób notatki z TEGO fragmentu:
- "streszczenie": 2–5 zdań, o czym jest mowa we fragmencie.
- "plan": 1–4 punkty planu; każdy ma "czas" (skopiowany z linii, w której zaczyna się dany temat) i "temat" (krótki tytuł, do 8 słów).
- "pojecia": ważne pojęcia, nazwy lub definicje, które PADAJĄ we fragmencie; każde ma "pojecie", "wyjasnienie" (1 zdanie na podstawie tego, co powiedziano) i "czas". Jeśli nie ma żadnych – pusta lista.
- "egzamin": zdania, w których mówca wprost zaznacza, że coś jest ważne, będzie na egzaminie/kolokwium, trzeba zapamiętać, albo zadaje zadanie lub termin. "cytat" musi być DOSŁOWNYM fragmentem transkrypcji, plus "czas". Jeśli nic takiego nie pada – pusta lista (to częsty i poprawny wynik).
Czasy podawaj dokładnie w formacie z nawiasów kwadratowych, np. "12:34" albo "01:02:03"."""

REDUCE = """Poniżej streszczenia kolejnych fragmentów jednego nagrania (w kolejności).

<streszczenia>
{text}
</streszczenia>

Napisz "streszczenie" całego nagrania: 4–8 zdań, spójny tekst, najważniejsze wątki i wnioski.
Dodaj "tytul": krótki tytuł nagrania (do 10 słów)."""

ROLES = """W nagraniu rozpoznano kilka głosów. Poniżej przykładowe wypowiedzi każdego z nich
i to, jak długo mówi.

<mowcy>
{text}
</mowcy>
{participants}
Na podstawie treści określ rolę każdej osoby w tej sytuacji, np. "Prowadzący", "Wykładowca",
"Student", "Słuchacz", "Gość", "Ekspert", "Moderator", "Rozmówca", "Lektor".
Pole "imie" wypełnij TYLKO wtedy, gdy ta osoba sama się przedstawia ("jestem…", "nazywam się…")
albo ktoś ją wprost zapowiada lub wywołuje. NIE wpisuj imion osób, o których się tylko mówi
(np. postaci historycznych, autorów, cytowanych ludzi). W razie wątpliwości zostaw pusty tekst.
Zwróć listę "osoby" z polami "glos" (dokładnie jak w nagłówku, np. "Głos 1"), "rola", "imie"
i "uzasadnienie" (jedno krótkie zdanie)."""

ROLES_PARTICIPANTS = """
Użytkownik podał listę osób, które mówią w tym nagraniu:
<uczestnicy>
{participants}
</uczestnicy>
Jeśli treść wskazuje, że dany głos to jedna z tych osób, wpisz jej imię dokładnie tak jak na liście,
a jako rolę użyj roli z listy (jeśli jest podana). Kilka głosów może należeć do tej samej osoby.
"""
