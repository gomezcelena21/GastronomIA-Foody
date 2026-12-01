"""
Genera el SQL que deja un solo código por rubro en restaurants.cuisine_type (ver backend/rubros.py).

    python scripts/sql_normalizar_rubros.py > database/migraciones/2026-12-01_normalizar_rubros.sql

El SQL:
1. Guarda una copia de cuisine_type en respaldo_rubros_20261201 (para poder volver atrás).
2. Cambia cada valor por su código («pizza» -> «pizzeria»), saca los repetidos y la basura,
   y respeta el orden (el primero sigue siendo el rubro principal).
Se puede correr más de una vez: la segunda no cambia nada.

Para volver atrás:
    UPDATE restaurants r SET cuisine_type = b.cuisine_type
    FROM respaldo_rubros_20261201 b WHERE b.restaurant_id = r.restaurant_id;
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from rubros import pares_para_sql  # noqa: E402


def _literal(texto: str) -> str:
    return "'" + texto.replace("'", "''") + "'"


def generar() -> str:
    valores = ",\n  ".join("(%s, %s)" % (_literal(v), _literal(c)) for v, c in pares_para_sql())
    return """-- Un solo código por rubro en restaurants.cuisine_type (generado por scripts/sql_normalizar_rubros.py).
BEGIN;

CREATE TABLE IF NOT EXISTS respaldo_rubros_20261201 AS
  SELECT restaurant_id, cuisine_type FROM restaurants;

DROP TABLE IF EXISTS pg_temp.mapa_rubros;
CREATE TEMP TABLE mapa_rubros (valor TEXT PRIMARY KEY, codigo TEXT NOT NULL) ON COMMIT DROP;
INSERT INTO mapa_rubros (valor, codigo) VALUES
  %s;

WITH limpio AS (
  SELECT r.restaurant_id,
         array_agg(t.codigo ORDER BY t.orden) FILTER (WHERE t.codigo <> '') AS nuevo
  FROM restaurants r
  CROSS JOIN LATERAL (
    SELECT COALESCE(m.codigo, lower(trim(x.valor))) AS codigo, min(x.orden) AS orden
    FROM unnest(r.cuisine_type) WITH ORDINALITY AS x(valor, orden)
    LEFT JOIN mapa_rubros m ON m.valor = lower(trim(x.valor))
    GROUP BY 1
  ) t
  WHERE r.cuisine_type IS NOT NULL
  GROUP BY r.restaurant_id
)
UPDATE restaurants r
SET cuisine_type = l.nuevo
FROM limpio l
WHERE l.restaurant_id = r.restaurant_id
  AND r.cuisine_type IS DISTINCT FROM l.nuevo;

COMMIT;
""" % valores


if __name__ == "__main__":
    sys.stdout.write(generar())
