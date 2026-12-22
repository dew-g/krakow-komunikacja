# Krakowska komunikacja pod lupą

Projekt zbiera co około 10 minut opóźnienia autobusów i tramwajów w Krakowie i pokazuje, gdzie komunikacja stoi w korkach. Korzysta z otwartych danych ZTP Kraków.

**[Opis projektu z mapami i wynikami](https://dew-g.github.io/krakow-komunikacja/)**

## Jak to działa

1. GitHub Actions uruchamia `zbieraj.py`. Skrypt pobiera dane na żywo (GTFS-Realtime) i robi 17 pomiarów co 10 minut.
2. Jeśli przewoźnik podaje tylko godzinę przyjazdu, skrypt sam liczy opóźnienie z rozkładu jazdy GTFS.
3. Pomiary trafiają do bazy PostgreSQL w Supabase.
4. `laduj_rozklad.py` raz na dobę odświeża linie, kursy, przystanki i przebiegi tras.
5. Zapytania SQL odrzucają błędne pomiary i liczą medianę, 90. percentyl oraz stratę czasu na odcinkach. Mapa powstała w kepler.gl.

## Wstępne wyniki (3-12 grudnia 2026)

- 4 z 10 najbardziej spóźnionych linii to linie 3xx, z medianą opóźnienia 4-4,7 min.
- Dla prawie wszystkich najbardziej spóźnionych linii najgorsza jest godzina 17:00.
- Mediana opóźnienia: tramwaje ok. 1,9 min, autobusy ok. 3,8 min (pomiar z 12 godzin).

## Co było trudne

- Autobusy MPK podawały opóźnienie tylko w 3% pomiarów. Po liczeniu z rozkładu opóźnienie jest znane dla 95-96% wszystkich kursów.
- Postój na pętli wyglądał jak korek: 2,81 min przyrostu opóźnienia wobec 0,94 min na trasie. Pętle są pomijane w analizie.
- Harmonogram GitHuba dawał ok. 12 pomiarów na dobę. Po zmianie jest ich 140-148.

## Pliki

| Plik | Do czego służy |
|---|---|
| `zbieraj.py` | pobiera i zapisuje opóźnienia |
| `laduj_rozklad.py` | ładuje rozkład jazdy do bazy |
| `sql/` | tabele, widoki czyszczące dane, analizy i odcinki do mapy |
| `docs/` | strona z opisem projektu |
| `.github/workflows/` | harmonogram uruchomień |

## Uruchomienie

Potrzebna jest baza PostgreSQL z PostGIS. Tabele tworzą pliki `sql/01`, `03`, `04` i `06`. Adres bazy podaj w zmiennej `DATABASE_URL`, a na GitHubie w sekrecie o tej samej nazwie.

```
pip install -r requirements.txt
python laduj_rozklad.py
python zbieraj.py
```

## Praca z AI

Kod w Pythonie i SQL pisało AI (Claude) na podstawie mojego opisu. Ja wybrałem temat, skonfigurowałem Supabase i GitHub, sprawdzałem wyniki, szukałem przyczyn błędów i decydowałem o metodzie.

## Plany

- porównanie porannego i popołudniowego szczytu
- dashboard w Power BI
- cotygodniowy raport przygotowywany przez AI

Dane: Zarząd Transportu Publicznego w Krakowie (GTFS, GTFS-Realtime).
