-- Dodatkowa kolumna: numer przystanku w kursie (1 = pierwszy).
-- Potrzebna, żeby odrzucać kursy, które jeszcze nie wyruszyły z pierwszego przystanku.
ALTER TABLE opoznienia ADD COLUMN IF NOT EXISTS stop_sequence INTEGER;
