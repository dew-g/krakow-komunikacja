"""Raz na dobę pobiera rozkład jazdy GTFS (linie, kursy, przystanki) i zapisuje go do bazy.

Dla każdego kursu zapisuje też pierwszy i ostatni przystanek: postój na pętli wygląda w danych
jak rosnące opóźnienie, więc te przystanki wykluczamy z analizy."""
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


def krance_kursow(zip_plik):
    """Dla każdego kursu: (pierwszy przystanek, ostatni przystanek) według numeru przystanku w kursie."""
    krance = {}
    with zip_plik.open("stop_times.txt") as f:
        for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
            seq = int(r["stop_sequence"])
            k = krance.get(r["trip_id"])
            if k is None:
                krance[r["trip_id"]] = [seq, r["stop_id"], seq, r["stop_id"]]
                continue
            if seq < k[0]:
                k[0], k[1] = seq, r["stop_id"]
            if seq > k[2]:
                k[2], k[3] = seq, r["stop_id"]
    return {trip: (k[1], k[3]) for trip, k in krance.items()}


def main():
    with psycopg2.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur:
        for zrodlo, url in ROZKLADY.items():
            odp = requests.get(url, timeout=120)
            odp.raise_for_status()
            z = zipfile.ZipFile(io.BytesIO(odp.content))

            linie = [(zrodlo, r["route_id"], r.get("route_short_name")) for r in czytaj(z, "routes.txt")]
            krance = krance_kursow(z)
            kursy = [
                (zrodlo, r["trip_id"], r["route_id"], r.get("trip_headsign"), *krance.get(r["trip_id"], (None, None)))
                for r in czytaj(z, "trips.txt")
            ]
            przystanki = [
                (zrodlo, r["stop_id"], r.get("stop_name"), float(r["stop_lat"] or 0), float(r["stop_lon"] or 0))
                for r in czytaj(z, "stops.txt")
            ]

            execute_values(cur, """INSERT INTO linie VALUES %s ON CONFLICT (zrodlo, route_id)
                DO UPDATE SET numer_linii = EXCLUDED.numer_linii""", linie)
            execute_values(cur, """INSERT INTO kursy (zrodlo, trip_id, route_id, kierunek, pierwszy_stop, ostatni_stop)
                VALUES %s ON CONFLICT (zrodlo, trip_id)
                DO UPDATE SET route_id = EXCLUDED.route_id, kierunek = EXCLUDED.kierunek,
                              pierwszy_stop = EXCLUDED.pierwszy_stop, ostatni_stop = EXCLUDED.ostatni_stop""", kursy)
            execute_values(cur, """INSERT INTO przystanki VALUES %s ON CONFLICT (zrodlo, stop_id)
                DO UPDATE SET nazwa = EXCLUDED.nazwa, lat = EXCLUDED.lat, lon = EXCLUDED.lon""", przystanki)
            print(f"{zrodlo}: {len(linie)} linii, {len(kursy)} kursów, {len(przystanki)} przystanków")


if __name__ == "__main__":
    main()
