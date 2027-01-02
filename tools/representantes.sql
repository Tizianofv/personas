-- Quién representa a quién (E27p, diseño disenos/correos-de-clientes-flujo, pregunta 2). La corre la sala, una vez, antes de
-- publicar; dos veces no hace daño (IF NOT EXISTS). Solo agrega: no toca ninguna fila de personas.
-- Una fila = una persona (representante, la que escribió) y un cliente que dijo que pide por ella. estado:
--   por_confirmar (el nombre dicho se encontró en una sola ficha viva), preguntado (Natalia ya le preguntó al cliente),
--   si, no. El par es único: repetir el mismo par no duplica.
CREATE TABLE IF NOT EXISTS pzp7kuwj8pmpxn5.representantes (
  representante_id bigint NOT NULL,
  cliente_id       bigint NOT NULL,
  nombre_dicho     text,
  estado           text NOT NULL DEFAULT 'por_confirmar'
                   CHECK (estado IN ('por_confirmar', 'preguntado', 'si', 'no')),
  preguntado_en    timestamptz,
  contestado_en    timestamptz,
  creado_en        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (representante_id, cliente_id)
);
