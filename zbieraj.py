"""Pobiera aktualne opóźnienia z GTFS-Realtime ZTP Kraków i zapisuje je do bazy."""
import os

import psycopg2
import requests
from google.transit import gtfs_realtime_pb2
from psycopg2.extras import execute_values

# Adresy plików z opóźnieniami (A = autobusy MPK, T = tramwaje, M = trzecia grupa linii z serwera ZTP).
# Sprawdź aktualne nazwy plików na https://gtfs.ztp.krakow.pl i popraw, jeśli się różnią.
FEEDY = {
    "A": "https://gtfs.ztp.krakow.pl/TripUpdates_A.pb",
    "T": "https://gtfs.ztp.krakow.pl/TripUpdates_T.pb",
    "M": "https://gtfs.ztp.krakow.pl/TripUpdates_M.pb",
}


def opoznienie_z(update):
    """Zwraca (stop_id, opóźnienie w sekundach) dla pierwszego przystanku, który ma opóźnienie."""
    for stu in update.stop_time_update:
        if stu.HasField("arrival") and stu.arrival.HasField("delay"):
            return stu.stop_id or None, stu.arrival.delay
        if stu.HasField("departure") and stu.departure.HasField("delay"):
            return stu.stop_id or None, stu.departure.delay
    if update.HasField("delay"):  # niektóre feedy podają opóźnienie dla całego kursu
        return None, update.delay
    return None, None


def pobierz(zrodlo, url):
    odp = requests.get(url, timeout=30)
    odp.raise_for_status()
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(odp.content)

    # PODGLĄD (tymczasowo): pokaż w logu, jak wyglądają 2 pierwsze kursy z tego feedu
    print(f"--- PODGLĄD {zrodlo} ---")
    for encja in [e for e in feed.entity if e.HasField("trip_update")][:2]:
        print(encja)

    wiersze = []
    for encja in feed.entity:
        if not encja.HasField("trip_update"):
            continue
        tu = encja.trip_update
        stop_id, opoznienie = opoznienie_z(tu)
        wiersze.append((zrodlo, tu.trip.trip_id, tu.trip.route_id or None, stop_id, opoznienie))
    return wiersze


def main():
    wszystkie = []
    for zrodlo, url in FEEDY.items():
        try:
            w = pobierz(zrodlo, url)
            print(f"{zrodlo}: {len(w)} kursów")
            wszystkie.extend(w)
        except Exception as e:  # jeden feed nie działa? zapisz drugi
            print(f"{zrodlo}: błąd - {e}")

    if not wszystkie:
        raise SystemExit("Nic nie pobrano - sprawdź adresy FEEDY.")

    with psycopg2.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur:
        execute_values(
            cur,
            "INSERT INTO opoznienia (zrodlo, trip_id, route_id, stop_id, opoznienie_sek) VALUES %s",
            wszystkie,
        )
    print(f"Zapisano {len(wszystkie)} wierszy.")


if __name__ == "__main__":
    main()
