"""Pobiera aktualne opóźnienia z GTFS-Realtime ZTP Kraków i zapisuje je do bazy."""
import os
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg2
import requests
from google.transit import gtfs_realtime_pb2
from psycopg2.extras import execute_values

# Adresy plików z opóźnieniami (A = autobusy MPK, T = tramwaje, M = trzecia grupa linii z serwera ZTP).
FEEDY = {
    "A": "https://gtfs.ztp.krakow.pl/TripUpdates_A.pb",
    "T": "https://gtfs.ztp.krakow.pl/TripUpdates_T.pb",
    "M": "https://gtfs.ztp.krakow.pl/TripUpdates_M.pb",
}
KRAKOW = ZoneInfo("Europe/Warsaw")


def czas_zdarzenia(stu):
    """Prognozowana godzina przyjazdu (albo odjazdu) na przystanek, jako znacznik czasu Unix."""
    if stu.HasField("arrival") and stu.arrival.time > 0:
        return stu.arrival.time
    if stu.HasField("departure") and stu.departure.time > 0:
        return stu.departure.time
    return None


def najblizszy_przystanek(tu, teraz):
    """Pierwszy przystanek, którego pojazd jeszcze nie minął (czas zdarzenia >= teraz)."""
    for stu in tu.stop_time_update:
        t = czas_zdarzenia(stu)
        if t is not None and t >= teraz:
            return stu, t
    return None, None


def opoznienie_z_rozkladu(rozklad, trip_id, stop_id, prognoza):
    """Dla tramwajów: opóźnienie = prognozowana godzina - godzina z rozkładu.

    Zwraca (opóźnienie w sekundach, numer przystanku w kursie) albo (None, None)."""
    najlepsze = (None, None)
    for seq, przyjazd, odjazd in rozklad.get((trip_id, stop_id), []):
        plan = przyjazd if przyjazd is not None else odjazd
        if plan is None:
            continue
        # Godziny w rozkładzie liczą się od północy "dnia rozkładowego": sprawdzamy dziś i wczoraj
        dzien = datetime.fromtimestamp(prognoza, KRAKOW).date()
        for d in (dzien, dzien - timedelta(days=1)):
            polnoc = datetime(d.year, d.month, d.day, tzinfo=KRAKOW)
            roznica = prognoza - int((polnoc + timedelta(seconds=plan)).timestamp())
            if abs(roznica) < 3 * 3600 and (najlepsze[0] is None or abs(roznica) < abs(najlepsze[0])):
                najlepsze = (roznica, seq)
    return najlepsze


def pobierz_feed(url):
    odp = requests.get(url, timeout=30)
    odp.raise_for_status()
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(odp.content)
    return feed


def wczytaj_rozklad_t(cur, trip_ids):
    """Pobiera z bazy godziny z rozkładu tylko dla kursów, które są teraz w feedzie tramwajów."""
    cur.execute(
        "SELECT trip_id, stop_id, stop_sequence, przyjazd_sek, odjazd_sek FROM rozklad_t WHERE trip_id = ANY(%s)",
        (list(trip_ids),),
    )
    rozklad = {}
    for trip_id, stop_id, seq, przyjazd, odjazd in cur.fetchall():
        rozklad.setdefault((trip_id, stop_id), []).append((seq, przyjazd, odjazd))
    return rozklad


def przetworz(zrodlo, feed, cur):
    teraz = int(time.time())  # zegar serwera GitHuba (nagłówek feedu bywa niewiarygodny)
    print(f"{zrodlo}: czas w nagłówku feedu {feed.header.timestamp}, teraz {teraz}")
    pominiete = {"zakończone": 0, "jeszcze nie wyruszyły": 0}
    kursy = [e.trip_update for e in feed.entity if e.HasField("trip_update")]
    rozklad = wczytaj_rozklad_t(cur, {tu.trip.trip_id for tu in kursy}) if zrodlo == "T" else {}

    wiersze = []
    for tu in kursy:
        stu, prognoza = najblizszy_przystanek(tu, teraz)
        if stu is None:
            pominiete["zakończone"] += 1  # kurs już się zakończył
            continue

        if zrodlo == "T":
            opoznienie, seq = opoznienie_z_rozkladu(rozklad, tu.trip.trip_id, stu.stop_id, prognoza)
        else:
            seq = stu.stop_sequence or None
            if stu.HasField("arrival") and stu.arrival.HasField("delay"):
                opoznienie = stu.arrival.delay
            elif stu.HasField("departure") and stu.departure.HasField("delay"):
                opoznienie = stu.departure.delay
            else:
                opoznienie = None

        if seq == 1:
            pominiete["jeszcze nie wyruszyły"] += 1  # to tylko rozkład, nie pomiar
            continue

        # PODGLĄD (tymczasowo): pokaż 1 kurs w trasie, dla którego nie udało się ustalić opóźnienia
        if opoznienie is None and not pominiete.get("pokazano"):
            pominiete["pokazano"] = 1
            print(f"--- PODGLĄD {zrodlo}: kurs w trasie bez opóźnienia (teraz = {teraz}) ---")
            print(tu)

        wiersze.append((zrodlo, tu.trip.trip_id, tu.trip.route_id or None, stu.stop_id or None, seq, opoznienie))
    print(f"{zrodlo}: pominięte kursy {pominiete}")
    return wiersze


def zbierz_raz():
    """Jeden pomiar: pobiera wszystkie feedy i zapisuje wynik do bazy."""
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with conn, conn.cursor() as cur:
            wszystkie = []
            for zrodlo, url in FEEDY.items():
                try:
                    w = przetworz(zrodlo, pobierz_feed(url), cur)
                    z_opoznieniem = sum(1 for x in w if x[-1] is not None)
                    print(f"{zrodlo}: {len(w)} kursów w trasie, {z_opoznieniem} z opóźnieniem")
                    wszystkie.extend(w)
                except Exception as e:  # jeden feed nie działa? zapisz pozostałe
                    conn.rollback()
                    print(f"{zrodlo}: błąd - {e}")

            if not wszystkie:
                raise RuntimeError("Nic nie pobrano - sprawdź adresy FEEDY.")

            execute_values(
                cur,
                "INSERT INTO opoznienia (zrodlo, trip_id, route_id, stop_id, stop_sequence, opoznienie_sek) VALUES %s",
                wszystkie,
            )
        print(f"Zapisano {len(wszystkie)} wierszy.")
    finally:
        conn.close()


def main():
    # Jedno uruchomienie na GitHubie robi kilka pomiarów co 10 minut,
    # bo GitHub uruchamia zaplanowane zadania nieregularnie (nawet co 2 godziny).
    powtorzenia = int(os.environ.get("POWTORZENIA", "1"))
    przerwa = int(os.environ.get("PRZERWA_SEK", "600"))
    udane = 0
    for i in range(powtorzenia):
        if i > 0:
            time.sleep(przerwa)
        print(f"=== Pomiar {i + 1} z {powtorzenia} ===")
        try:
            zbierz_raz()
            udane += 1
        except Exception as e:  # jeden nieudany pomiar nie przerywa kolejnych
            print(f"Pomiar nieudany: {e}")
    if udane == 0:
        raise SystemExit("Żaden pomiar się nie udał.")


if __name__ == "__main__":
    main()
