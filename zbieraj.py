"""Pobiera aktualne opóźnienia z GTFS-Realtime ZTP Kraków i zapisuje je do bazy."""
import csv
import io
import os
import time
import zipfile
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
# Rozkłady jazdy: potrzebne tam, gdzie feed podaje tylko godzinę, a nie gotowe opóźnienie
# (tramwaje zawsze, autobusy MPK w trasie prawie zawsze).
ROZKLADY = {
    "A": "https://gtfs.ztp.krakow.pl/GTFS_KRK_A.zip",
    "T": "https://gtfs.ztp.krakow.pl/GTFS_KRK_T.zip",
}
KRAKOW = ZoneInfo("Europe/Warsaw")


def na_sekundy(hhmmss):
    """'25:10:00' -> liczba sekund od północy dnia rozkładowego (GTFS pozwala na godziny > 24)."""
    if not hhmmss:
        return None
    h, m, sek = (int(x) for x in hhmmss.strip().split(":"))
    return h * 3600 + m * 60 + sek


def wczytaj_rozklad(url):
    """Pobiera plik GTFS i buduje słownik (kurs, przystanek) -> [(nr przystanku, przyjazd, odjazd)].

    Rozkład trzymamy w pamięci przez całe uruchomienie (kilka godzin), zamiast zapisywać go w bazie,
    bo rozkład autobusów ma ok. 2 mln wierszy i nie zmieściłby się w darmowym planie Supabase."""
    odp = requests.get(url, timeout=120)
    odp.raise_for_status()
    rozklad = {}
    with zipfile.ZipFile(io.BytesIO(odp.content)) as z, z.open("stop_times.txt") as f:
        for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
            rozklad.setdefault((r["trip_id"], r["stop_id"]), []).append(
                (int(r["stop_sequence"]), na_sekundy(r.get("arrival_time")), na_sekundy(r.get("departure_time")))
            )
    return rozklad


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
    """Gdy feed nie podaje opóźnienia: opóźnienie = prognozowana godzina - godzina z rozkładu.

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


def opoznienie_z_feedu(stu):
    """Gotowe opóźnienie podane przez przewoźnika (w sekundach) albo None."""
    if stu.HasField("arrival") and stu.arrival.HasField("delay"):
        return stu.arrival.delay
    if stu.HasField("departure") and stu.departure.HasField("delay"):
        return stu.departure.delay
    return None


def przetworz(zrodlo, feed, rozklad):
    teraz = int(time.time())  # zegar serwera GitHuba (nagłówek feedu bywa niewiarygodny)
    pominiete = {"zakończone": 0, "jeszcze nie wyruszyły": 0}
    licznik = {"z feedu": 0, "z rozkładu": 0, "brak": 0}

    wiersze = []
    for e in feed.entity:
        if not e.HasField("trip_update"):
            continue
        tu = e.trip_update
        stu, prognoza = najblizszy_przystanek(tu, teraz)
        if stu is None:
            pominiete["zakończone"] += 1  # kurs już się zakończył
            continue

        seq = stu.stop_sequence or None
        opoznienie = opoznienie_z_feedu(stu)
        if opoznienie is not None:
            licznik["z feedu"] += 1
        elif rozklad:
            opoznienie, seq_z_rozkladu = opoznienie_z_rozkladu(rozklad, tu.trip.trip_id, stu.stop_id, prognoza)
            seq = seq or seq_z_rozkladu
            licznik["z rozkładu" if opoznienie is not None else "brak"] += 1
        else:
            licznik["brak"] += 1

        if seq == 1:
            pominiete["jeszcze nie wyruszyły"] += 1  # to tylko rozkład, nie pomiar
            continue

        wiersze.append((zrodlo, tu.trip.trip_id, tu.trip.route_id or None, stu.stop_id or None, seq, opoznienie))
    print(f"{zrodlo}: pominięte {pominiete}, źródło opóźnienia {licznik}")
    return wiersze


def zbierz_raz(rozklady):
    """Jeden pomiar: pobiera wszystkie feedy i zapisuje wynik do bazy."""
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with conn, conn.cursor() as cur:
            wszystkie = []
            for zrodlo, url in FEEDY.items():
                try:
                    w = przetworz(zrodlo, pobierz_feed(url), rozklady.get(zrodlo))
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
    rozklady = {}
    for zrodlo, url in ROZKLADY.items():
        try:
            rozklady[zrodlo] = wczytaj_rozklad(url)
            print(f"Rozkład {zrodlo}: {len(rozklady[zrodlo])} par kurs-przystanek")
        except Exception as e:  # bez rozkładu zapiszemy tylko opóźnienia podane w feedzie
            print(f"Rozkład {zrodlo}: błąd - {e}")

    udane = 0
    for i in range(powtorzenia):
        if i > 0:
            time.sleep(przerwa)
        print(f"=== Pomiar {i + 1} z {powtorzenia} ===")
        try:
            zbierz_raz(rozklady)
            udane += 1
        except Exception as e:  # jeden nieudany pomiar nie przerywa kolejnych
            print(f"Pomiar nieudany: {e}")
    if udane == 0:
        raise SystemExit("Żaden pomiar się nie udał.")


if __name__ == "__main__":
    main()
