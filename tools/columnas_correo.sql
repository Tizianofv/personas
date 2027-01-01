-- Columnas de la ficha para el flujo de correos (diseño disenos/correos-de-clientes-flujo, E1). La corre la sala, una vez, antes de
-- publicar. Solo agrega: no toca ninguna fila. Dos veces no hace daño (IF NOT EXISTS).
-- es_cliente: «si», «no» o vacío. Vacío = «como hoy»: las fichas que ya existen quedan vacías.
ALTER TABLE pzp7kuwj8pmpxn5.personas ADD COLUMN IF NOT EXISTS empresa text;
ALTER TABLE pzp7kuwj8pmpxn5.personas ADD COLUMN IF NOT EXISTS cargo text;
ALTER TABLE pzp7kuwj8pmpxn5.personas ADD COLUMN IF NOT EXISTS rnc text;
ALTER TABLE pzp7kuwj8pmpxn5.personas ADD COLUMN IF NOT EXISTS direccion text;
ALTER TABLE pzp7kuwj8pmpxn5.personas ADD COLUMN IF NOT EXISTS web text;
ALTER TABLE pzp7kuwj8pmpxn5.personas ADD COLUMN IF NOT EXISTS idioma text;
ALTER TABLE pzp7kuwj8pmpxn5.personas ADD COLUMN IF NOT EXISTS recomendado_por text;
ALTER TABLE pzp7kuwj8pmpxn5.personas ADD COLUMN IF NOT EXISTS es_cliente text;
CREATE TABLE IF NOT EXISTS pzp7kuwj8pmpxn5.datos_de_correo (
  mensaje_id text PRIMARY KEY,
  ficha_id bigint,
  fecha timestamptz,
  correo text,
  datos jsonb,
  creado_en timestamptz NOT NULL DEFAULT now()
);
