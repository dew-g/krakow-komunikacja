-- Odcinki, na których komunikacja łapie opóźnienie (do mapy).
-- Przyrost = opóźnienie przy kolejnym pomiarze tego samego kursu minus opóźnienie przy poprzednim (co ~10 min).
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
)
SELECT
    CASE p.zrodlo WHEN 'T' THEN 'tramwaj' ELSE 'autobus' END AS typ,
    s1.nazwa AS od_przystanku,
    s2.nazwa AS do_przystanku,
    COUNT(*) AS przejazdy,
    ROUND(AVG(p.opoznienie_sek - p.poprz_opozn) / 60.0, 2) AS sredni_przyrost_min,
    ROUND(AVG(s1.lat)::numeric, 5) AS lat_od,
    ROUND(AVG(s1.lon)::numeric, 5) AS lon_od,
    ROUND(AVG(s2.lat)::numeric, 5) AS lat_do,
    ROUND(AVG(s2.lon)::numeric, 5) AS lon_do
FROM p
JOIN przystanki s1 ON s1.zrodlo = p.zrodlo AND s1.stop_id = p.poprz_stop
JOIN przystanki s2 ON s2.zrodlo = p.zrodlo AND s2.stop_id = p.stop_id
LEFT JOIN kursy k  ON k.zrodlo = p.zrodlo AND k.trip_id = p.trip_id
WHERE p.poprz_stop IS NOT NULL
  AND p.poprz_stop <> p.stop_id
  AND p.pobrano - p.poprz_czas <= interval '15 minutes'
  AND ABS(p.opoznienie_sek - p.poprz_opozn) <= 900
  -- pomijamy dojazd do pętli i odjazd z pętli (postój kierowcy wygląda jak opóźnienie)
  AND p.stop_id    IS DISTINCT FROM k.ostatni_stop
  AND p.poprz_stop IS DISTINCT FROM k.pierwszy_stop
  AND NOT (k.kierunek IS NOT NULL AND (k.kierunek = s2.nazwa OR k.kierunek LIKE s2.nazwa || '%'))
GROUP BY typ, s1.nazwa, s2.nazwa
HAVING COUNT(*) >= 30
ORDER BY sredni_przyrost_min DESC
LIMIT 500;
