-- Przebiegi tras (shapes.txt z GTFS) jako linie PostGIS: pozwalają rysować odcinki po ulicach, a nie na skróty.
CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA extensions;

ALTER TABLE kursy ADD COLUMN IF NOT EXISTS shape_id TEXT;

CREATE TABLE IF NOT EXISTS ksztalty (
    zrodlo    TEXT NOT NULL,
    shape_id  TEXT NOT NULL,
    geom      geometry(LineString, 4326),
    PRIMARY KEY (zrodlo, shape_id)
);
ALTER TABLE ksztalty ENABLE ROW LEVEL SECURITY;
