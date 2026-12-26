-- Columnas del enlace ficha <-> contacto de Google (diseño registro-contactos-google). La corre la sala, una vez, antes de publicar.
-- Sin ellas la sincronización no escribe nada. Solo agrega: no toca ninguna fila.
ALTER TABLE pzp7kuwj8pmpxn5.personas ADD COLUMN IF NOT EXISTS google_id text;
ALTER TABLE pzp7kuwj8pmpxn5.personas ADD COLUMN IF NOT EXISTS google_visto text;
