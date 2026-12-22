-- Pierwszy i ostatni przystanek każdego kursu (wypełnia je laduj_rozklad.py).
-- Postój na pętli wygląda jak opóźnienie, więc dojazdy do pętli i odjazdy z niej wykluczamy z analizy.
ALTER TABLE kursy ADD COLUMN IF NOT EXISTS pierwszy_stop TEXT;
ALTER TABLE kursy ADD COLUMN IF NOT EXISTS ostatni_stop TEXT;
