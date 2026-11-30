"""Raz na dobę pobiera rozkład jazdy GTFS (linie, kursy, przystanki) i zapisuje go do bazy."""
import csv
import io
import os
import zipfile

import psycopg2
import requests
from psycopg2.extras import execute_values

ROZKLADY = {
    "A": "https://gtfs.ztp.krakow.pl/GTFS_KRK_A.zip",
    "T": "https://gtfs.ztp.krakow.pl/GTFS_KRK_T.zip",
    "M": "https://gtfs.ztp.krakow.pl/GTFS_KRK_M.zip",
}


def czytaj(zip_plik, nazwa):
    with zip_plik.open(nazwa) as f:
        return list(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")))


def na_sekundy(hhmmss):
    """'25:10:00' -> liczba sekund od północy dnia rozkładowego (GTFS pozwala na godziny > 24)."""
    if not hhmmss:
        return None
    h, m, sek = (int(x) for x in hhmmss.strip().split(":"))
    return h * 3600 + m * 60 + sek


def main():
    with psycopg2.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur:
        for zrodlo, url in ROZKLADY.items():
            odp = requests.get(url, timeout=120)
            odp.raise_for_status()
            z = zipfile.ZipFile(io.BytesIO(odp.content))

            linie = [(zrodlo, r["route_id"], r.get("route_short_name")) for r in czytaj(z, "routes.txt")]
            kursy = [(zrodlo, r["trip_id"], r["route_id"], r.get("trip_headsign")) for r in czytaj(z, "trips.txt")]
            przystanki = [
                (zrodlo, r["stop_id"], r.get("stop_name"), float(r["stop_lat"] or 0), float(r["stop_lon"] or 0))
                for r in czytaj(z, "stops.txt")
            ]

            execute_values(cur, """INSERT INTO linie VALUES %s ON CONFLICT (zrodlo, route_id)
                DO UPDATE SET numer_linii = EXCLUDED.numer_linii""", linie)
            execute_values(cur, """INSERT INTO kursy VALUES %s ON CONFLICT (zrodlo, trip_id)
                DO UPDATE SET route_id = EXCLUDED.route_id, kierunek = EXCLUDED.kierunek""", kursy)
            execute_values(cur, """INSERT INTO przystanki VALUES %s ON CONFLICT (zrodlo, stop_id)
                DO UPDATE SET nazwa = EXCLUDED.nazwa, lat = EXCLUDED.lat, lon = EXCLUDED.lon""", przystanki)
            print(f"{zrodlo}: {len(linie)} linii, {len(kursy)} kursów, {len(przystanki)} przystanków")

            # Tramwaje nie podają gotowego opóźnienia, więc potrzebujemy ich rozkładu godzinowego
            if zrodlo == "T":
                godziny = [
                    (r["trip_id"], r["stop_id"], int(r["stop_sequence"]),
                     na_sekundy(r.get("arrival_time")), na_sekundy(r.get("departure_time")))
                    for r in czytaj(z, "stop_times.txt")
                ]
                cur.execute("TRUNCATE rozklad_t")
                execute_values(cur, "INSERT INTO rozklad_t VALUES %s ON CONFLICT DO NOTHING", godziny, page_size=5000)
                print(f"T: {len(godziny)} godzin odjazdów w rozkładzie")


if __name__ == "__main__":
    main()
