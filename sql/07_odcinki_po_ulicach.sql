-- Odcinki do mapy, narysowane po rzeczywistym przebiegu trasy (PostGIS), a nie na skróty.
-- Wynik: kolumna "geometria" w formacie WKT - kepler.gl sam ją rozpozna jako linie.
WITH p AS (
    SELECT o.zrodlo, o.trip_id, o.stop_id, o.pobrano, o.opoznienie_sek,
           LAG(o.stop_id)        OVER w AS poprz_stop,
           LAG(o.opoznienie_sek) OVER w AS poprz_opozn,
           LAG(o.pobrano)        OVER w AS poprz_czas
    FROM opoznienia o
    WHERE o.pobrano >= '2026-12-03'
      AND o.opoznienie_sek BETWEEN -600 AND 3600
    WINDOW w AS (PARTITION BY o.zrodlo, o.trip_id, (o.pobrano AT TIME ZONE 'Europe/Warsaw')::date
                 ORDER BY o.pobrano)
),
-- pętle danej linii: pierwsze i ostatnie przystanki wszystkich jej kursów z rozkładu
petle AS (
    SELECT DISTINCT k.zrodlo, k.route_id, s.nazwa
    FROM kursy k
    JOIN przystanki s ON s.zrodlo = k.zrodlo AND s.stop_id IN (k.pierwszy_stop, k.ostatni_stop)
),
odcinki AS (
    SELECT
        p.zrodlo,
        s1.nazwa AS od_przystanku,
        s2.nazwa AS do_przystanku,
        COUNT(*) AS przejazdy,
        AVG(p.opoznienie_sek - p.poprz_opozn) / 60.0 AS przyrost_min,
        ST_SetSRID(ST_MakePoint(AVG(s1.lon), AVG(s1.lat)), 4326) AS pkt_od,
        ST_SetSRID(ST_MakePoint(AVG(s2.lon), AVG(s2.lat)), 4326) AS pkt_do,
        MODE() WITHIN GROUP (ORDER BY k.shape_id) AS shape_id   -- najczęstszy przebieg trasy na tym odcinku
    FROM p
    JOIN przystanki s1 ON s1.zrodlo = p.zrodlo AND s1.stop_id = p.poprz_stop
    JOIN przystanki s2 ON s2.zrodlo = p.zrodlo AND s2.stop_id = p.stop_id
    LEFT JOIN kursy k  ON k.zrodlo = p.zrodlo AND k.trip_id = p.trip_id
    LEFT JOIN petle pe_do ON pe_do.zrodlo = p.zrodlo AND pe_do.route_id = k.route_id AND pe_do.nazwa = s2.nazwa
    LEFT JOIN petle pe_od ON pe_od.zrodlo = p.zrodlo AND pe_od.route_id = k.route_id AND pe_od.nazwa = s1.nazwa
    WHERE p.poprz_stop IS NOT NULL
      AND p.poprz_stop <> p.stop_id
      AND p.pobrano - p.poprz_czas <= interval '15 minutes'
      AND ABS(p.opoznienie_sek - p.poprz_opozn) <= 900
      AND pe_do.nazwa IS NULL                 -- bez dojazdów do pętli
      AND pe_od.nazwa IS NULL                 -- bez odjazdów z pętli
      AND NOT (k.kierunek IS NOT NULL AND (k.kierunek = s2.nazwa OR k.kierunek LIKE s2.nazwa || '%'))
      AND NOT (p.zrodlo = 'T' AND s1.nazwa = 'Papierni Prądnickich')   -- podejrzany postój, opisany w README
    GROUP BY p.zrodlo, s1.nazwa, s2.nazwa
    HAVING COUNT(*) >= 30
)
SELECT
    CASE o.zrodlo WHEN 'T' THEN 'tramwaj' ELSE 'autobus' END AS typ,
    o.od_przystanku,
    o.do_przystanku,
    o.przejazdy,
    ROUND(o.przyrost_min::numeric, 2) AS przyrost_min,
    ROUND((ST_Length(g.linia::geography) / 1000)::numeric, 2) AS dlugosc_km,
    g.po_trasie,
    ST_AsText(g.linia, 5) AS geometria
FROM odcinki o
LEFT JOIN ksztalty ks ON ks.zrodlo = o.zrodlo AND ks.shape_id = o.shape_id
CROSS JOIN LATERAL (
    SELECT ST_LineLocatePoint(ks.geom, o.pkt_od) AS f_od,
           ST_LineLocatePoint(ks.geom, o.pkt_do) AS f_do
) f
CROSS JOIN LATERAL (
    -- wycinamy fragment przebiegu trasy między przystankami; jeśli się nie da, rysujemy prostą
    SELECT CASE WHEN ks.geom IS NOT NULL AND f.f_od < f.f_do
                 AND ST_DWithin(ks.geom::geography, o.pkt_od::geography, 150)
                 AND ST_DWithin(ks.geom::geography, o.pkt_do::geography, 150)
                THEN ST_LineSubstring(ks.geom, f.f_od, f.f_do)
                ELSE ST_MakeLine(o.pkt_od, o.pkt_do) END AS linia,
           (ks.geom IS NOT NULL AND f.f_od < f.f_do
            AND ST_DWithin(ks.geom::geography, o.pkt_od::geography, 150)
            AND ST_DWithin(ks.geom::geography, o.pkt_do::geography, 150)) AS po_trasie
) g
ORDER BY o.przyrost_min DESC
LIMIT 500;
