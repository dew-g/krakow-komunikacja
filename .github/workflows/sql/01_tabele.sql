-- Tabela 1: linie (z rozkładu jazdy GTFS, plik routes.txt)
CREATE TABLE IF NOT EXISTS linie (
    zrodlo      TEXT NOT NULL,          -- 'A' = autobusy, 'T' = tramwaje
    route_id    TEXT NOT NULL,          -- identyfikator linii w danych
    numer_linii TEXT,                   -- to, co widzi pasażer, np. '52'
    PRIMARY KEY (zrodlo, route_id)
);

-- Tabela 2: kursy (plik trips.txt) - łączy kurs z linią
CREATE TABLE IF NOT EXISTS kursy (
    zrodlo    TEXT NOT NULL,
    trip_id   TEXT NOT NULL,
    route_id  TEXT NOT NULL,
    kierunek  TEXT,                     -- np. 'Kurdwanów P+R'
    PRIMARY KEY (zrodlo, trip_id)
);

-- Tabela 3: przystanki (plik stops.txt)
CREATE TABLE IF NOT EXISTS przystanki (
    zrodlo   TEXT NOT NULL,
    stop_id  TEXT NOT NULL,
    nazwa    TEXT,
    lat      DOUBLE PRECISION,
    lon      DOUBLE PRECISION,
    PRIMARY KEY (zrodlo, stop_id)
);

-- Tabela 4: pomiary opóźnień - tu co 10 minut wpadają nowe wiersze
CREATE TABLE IF NOT EXISTS opoznienia (
    id               BIGSERIAL PRIMARY KEY,
    pobrano          TIMESTAMPTZ NOT NULL DEFAULT now(),  -- kiedy zapisaliśmy pomiar
    zrodlo           TEXT NOT NULL,
    trip_id          TEXT NOT NULL,
    route_id         TEXT,
    stop_id          TEXT,               -- najbliższy przystanek, którego dotyczy pomiar
    opoznienie_sek   INTEGER             -- dodatnie = spóźniony, ujemne = przed czasem
);

-- Indeksy przyspieszają najczęstsze zapytania (po czasie i po kursie)
CREATE INDEX IF NOT EXISTS idx_opoznienia_pobrano ON opoznienia (pobrano);
CREATE INDEX IF NOT EXISTS idx_opoznienia_kurs ON opoznienia (zrodlo, trip_id);
