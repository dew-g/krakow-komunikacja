-- 0. Widoki: v_opoznienia = wiarygodne pomiary z numerem linii i przystankiem (do analiz i Power BI),
--    v_anomalie = pomiary odrzucone, z powodem. Reguły: opóźnienie od -10 do +60 min
--    oraz pojazd nie stoi przy jednym przystanku przez 3+ pomiary (20+ min)
--    i nie jest to dojazd do przystanku końcowego (postój na pętli wygląda jak opóźnienie).
CREATE OR REPLACE VIEW v_opoznienia
WITH (security_invoker = on) AS
WITH oznaczone AS (
    SELECT o.*,
           COUNT(*) OVER (
               PARTITION BY o.zrodlo, o.trip_id, o.stop_id,
                            (o.pobrano AT TIME ZONE 'Europe/Warsaw')::date
           ) AS pomiary_przy_przystanku
    FROM opoznienia o
)
SELECT
    o.pobrano AT TIME ZONE 'Europe/Warsaw' AS czas,
    CASE o.zrodlo WHEN 'T' THEN 'tramwaj' ELSE 'autobus' END AS typ,
    l.numer_linii,
    k.kierunek,
    p.nazwa AS przystanek,
    o.opoznienie_sek / 60.0 AS opoznienie_min
FROM oznaczone o
LEFT JOIN kursy k      ON k.zrodlo = o.zrodlo AND k.trip_id = o.trip_id
LEFT JOIN linie l      ON l.zrodlo = o.zrodlo AND l.route_id = COALESCE(o.route_id, k.route_id)
LEFT JOIN przystanki p ON p.zrodlo = o.zrodlo AND p.stop_id = o.stop_id
WHERE o.opoznienie_sek BETWEEN -600 AND 3600
  AND o.pomiary_przy_przystanku < 3
  AND o.stop_id IS DISTINCT FROM k.ostatni_stop
  AND NOT (k.kierunek IS NOT NULL AND (k.kierunek = p.nazwa OR k.kierunek LIKE p.nazwa || '%'));

CREATE OR REPLACE VIEW v_anomalie
WITH (security_invoker = on) AS
WITH oznaczone AS (
    SELECT o.*,
           COUNT(*) OVER (
               PARTITION BY o.zrodlo, o.trip_id, o.stop_id,
                            (o.pobrano AT TIME ZONE 'Europe/Warsaw')::date
           ) AS pomiary_przy_przystanku
    FROM opoznienia o
)
SELECT
    o.pobrano AT TIME ZONE 'Europe/Warsaw' AS czas,
    o.zrodlo,
    l.numer_linii,
    o.trip_id,
    p.nazwa AS przystanek,
    o.opoznienie_sek / 60.0 AS opoznienie_min,
    CASE WHEN o.opoznienie_sek NOT BETWEEN -600 AND 3600 THEN 'wartość poza zakresem'
         WHEN o.pomiary_przy_przystanku >= 3 THEN 'pojazd stoi'
         ELSE 'dojazd do pętli' END AS powod
FROM oznaczone o
LEFT JOIN kursy k      ON k.zrodlo = o.zrodlo AND k.trip_id = o.trip_id
LEFT JOIN linie l      ON l.zrodlo = o.zrodlo AND l.route_id = COALESCE(o.route_id, k.route_id)
LEFT JOIN przystanki p ON p.zrodlo = o.zrodlo AND p.stop_id = o.stop_id
WHERE o.opoznienie_sek IS NOT NULL
  AND (o.opoznienie_sek NOT BETWEEN -600 AND 3600
       OR o.pomiary_przy_przystanku >= 3
       OR o.stop_id = k.ostatni_stop
       OR (k.kierunek IS NOT NULL AND (k.kierunek = p.nazwa OR k.kierunek LIKE p.nazwa || '%')));

-- 1. Ranking linii: mediana (typowe opóźnienie), 90. percentyl ("jak źle bywa") i odsetek punktualnych (do 3 min)
SELECT
    typ,
    numer_linii,
    COUNT(*) AS pomiary,
    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY opoznienie_min)::numeric, 1) AS mediana_min,
    ROUND(PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY opoznienie_min)::numeric, 1) AS p90_min,
    ROUND(100.0 * AVG(CASE WHEN opoznienie_min <= 3 THEN 1 ELSE 0 END), 1) AS proc_punktualnych
FROM v_opoznienia
GROUP BY typ, numer_linii
HAVING COUNT(*) >= 500              -- pomijamy linie z małą liczbą pomiarów
ORDER BY mediana_min DESC
LIMIT 10;

-- 2. Opóźnienia wg godziny dnia: kiedy jest najgorzej?
SELECT
    EXTRACT(HOUR FROM czas) AS godzina,
    typ,
    ROUND(AVG(opoznienie_min), 1) AS srednie_opoznienie_min
FROM v_opoznienia
GROUP BY godzina, typ
ORDER BY godzina, typ;

-- 3. Przystanki, przy których pojazdy mają największe opóźnienie
SELECT
    przystanek,
    COUNT(*)                      AS pomiary,
    ROUND(AVG(opoznienie_min), 1) AS srednie_opoznienie_min
FROM v_opoznienia
WHERE przystanek IS NOT NULL
GROUP BY przystanek
HAVING COUNT(*) >= 200
ORDER BY srednie_opoznienie_min DESC
LIMIT 15;

-- 4. Dni robocze vs weekend
SELECT
    CASE WHEN EXTRACT(ISODOW FROM czas) >= 6 THEN 'weekend' ELSE 'dzień roboczy' END AS rodzaj_dnia,
    ROUND(AVG(opoznienie_min), 1) AS srednie_opoznienie_min
FROM v_opoznienia
GROUP BY rodzaj_dnia;

-- 5. (trudniejsze) Dla każdej linii: najgorsza godzina, czyli funkcja okna RANK()
WITH linia_godzina AS (
    SELECT numer_linii, typ, EXTRACT(HOUR FROM czas) AS godzina, AVG(opoznienie_min) AS srednia
    FROM v_opoznienia
    GROUP BY numer_linii, typ, godzina
    HAVING COUNT(*) >= 50
)
SELECT typ, numer_linii, godzina, ROUND(srednia, 1) AS srednie_opoznienie_min
FROM (
    SELECT *, RANK() OVER (PARTITION BY numer_linii, typ ORDER BY srednia DESC) AS miejsce
    FROM linia_godzina
) x
WHERE miejsce = 1
ORDER BY srednia DESC
LIMIT 10;
