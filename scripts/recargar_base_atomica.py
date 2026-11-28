#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Recarga la base unificada en una base que YA tiene datos (p. ej. Neon en producción), de forma segura.

    python scripts\\recargar_base_atomica.py --env neon.env --simular     # hace todo y al final DESHACE (prueba real)
    python scripts\\recargar_base_atomica.py --env neon.env               # recarga de verdad
    (opcional: --csv RUTA; por defecto data/dataset_unificado_ARGENTINA.csv)

Diferencias con cargar_base_unificada.py --forzar:
  - TODO en una sola transacción: si algo falla no cambia nada, y mientras carga la app sigue viendo los datos viejos.
  - Conserva el historial: las filas de `recomendaciones` que apuntan a un local viejo se reapuntan al mismo local
    en la carga nueva (mismo nombre y misma ubicación, o mismo nombre y ciudad si no tiene coordenadas). Si el local ya
    no existe en la carga nueva, se conserva la fila vieja del local en vez de borrarla.
  - Los comercios registrados (source_type = registro_comercio) no se tocan, igual que antes.
  - Antes de modificar, guarda un respaldo CSV de restaurants y restaurant_features en data/respaldos/.
"""
import csv
import os
import sys
from datetime import date, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "backend"))
sys.path.insert(0, str(RAIZ / "scripts"))
import cargar_base_unificada as cbu  # noqa: E402


def leer_env(ruta: Path) -> str:
    for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
        linea = linea.strip()
        if linea.startswith("DATABASE_URL="):
            return linea.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("No encontré DATABASE_URL en %s" % ruta.name)


def respaldar(cur, carpeta: Path):
    carpeta.mkdir(parents=True, exist_ok=True)
    sello = datetime.now().strftime("%Y%m%d_%H%M%S")
    for tabla in ("restaurants", "restaurant_features"):
        destino = carpeta / ("%s_%s.csv" % (tabla, sello))
        with open(destino, "w", encoding="utf-8", newline="") as fh:
            cur.copy_expert("COPY (SELECT * FROM %s) TO STDOUT WITH CSV HEADER" % tabla, fh)
        print("respaldo:", destino.relative_to(RAIZ))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    simular = "--simular" in argv
    ruta = Path(argv[argv.index("--csv") + 1]) if "--csv" in argv else cbu.CSV_POR_DEFECTO
    if "--env" in argv:
        os.environ["DATABASE_URL"] = leer_env(RAIZ / argv[argv.index("--env") + 1])
    from psycopg2.extras import execute_values

    with open(ruta, encoding="utf-8", newline="") as f:
        filas = [dict(r, provincia=cbu.normalizar_provincia(r["provincia"])) for r in csv.DictReader(f) if cbu.fila_argentina(r)]
    print("CSV: %d filas válidas (%s)%s" % (len(filas), ruta.name, "  [SIMULACIÓN: al final se deshace todo]" if simular else ""))

    conn = cbu.conectar()
    cur = conn.cursor()
    if not simular:
        respaldar(cur, RAIZ / "data" / "respaldos")

    cur.execute("SELECT coalesce(max(restaurant_id), 0) FROM restaurants")
    tope_viejo = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM restaurants WHERE source_type IS DISTINCT FROM 'registro_comercio'")
    viejos = cur.fetchone()[0]
    print("locales actuales de fuentes abiertas: %d (se reemplazan)" % viejos)

    # 1) insertar la carga nueva (los ids nuevos quedan por encima de tope_viejo)
    ids = cbu.asegurar_fuentes(cur, sorted({r["fuente"] for r in filas}))
    hoy = date.today()
    total = 0
    for i in range(0, len(filas), cbu.LOTE):
        lote = filas[i:i + cbu.LOTE]
        nuevos = execute_values(
            cur,
            "INSERT INTO restaurants (name, province, city, neighborhood, address, latitude, longitude, cuisine_type, category, "
            "phone, website, source_id, source_type, confidence_level, data_date, fetched_date, region, district, zone_macro) "
            "VALUES %s RETURNING restaurant_id",
            [cbu.valores_restaurante(r, ids[r["fuente"]], hoy) for r in lote],
            template="(%s,%s,%s,%s,%s,%s,%s,%s::text[],%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", fetch=True)
        execute_values(
            cur,
            "INSERT INTO restaurant_features (restaurant_id, has_gluten_free_options, has_vegetarian_options, has_vegan_options, "
            "has_lactose_free_options, celiac_certified, source_id, confidence_level) VALUES %s",
            [cbu.valores_features(nid[0], r, ids[r["fuente"]]) for nid, r in zip(nuevos, lote)])
        total += len(lote)
        print("  insertados %d / %d" % (total, len(filas)), end="\r")
    print()

    # 2) reapuntar el historial de recomendaciones al mismo local en la carga nueva
    cur.execute("""
        WITH viejo AS (
            SELECT x.id_recomendacion, r.name, r.latitude, r.longitude, r.city
            FROM recomendaciones x JOIN restaurants r ON r.restaurant_id = x.id_establecimiento
            WHERE r.restaurant_id <= %(tope)s AND r.source_type IS DISTINCT FROM 'registro_comercio'),
        par AS (
            SELECT DISTINCT ON (v.id_recomendacion) v.id_recomendacion, n.restaurant_id AS nuevo
            FROM viejo v JOIN restaurants n ON n.restaurant_id > %(tope)s AND lower(n.name) = lower(v.name)
             AND ((v.latitude IS NOT NULL AND n.latitude IS NOT NULL
                   AND abs(n.latitude - v.latitude) < 0.0005 AND abs(n.longitude - v.longitude) < 0.0005)
                  OR (v.latitude IS NULL AND n.latitude IS NULL AND lower(n.city) = lower(v.city)))
            ORDER BY v.id_recomendacion, abs(coalesce(n.latitude - v.latitude, 0)) + abs(coalesce(n.longitude - v.longitude, 0)))
        UPDATE recomendaciones x SET id_establecimiento = par.nuevo FROM par WHERE x.id_recomendacion = par.id_recomendacion""",
                {"tope": tope_viejo})
    reapuntadas = cur.rowcount

    # 3) borrar los locales viejos, salvo los que el historial todavía necesita
    cur.execute("""
        DELETE FROM restaurants r
        WHERE r.restaurant_id <= %s AND r.source_type IS DISTINCT FROM 'registro_comercio'
          AND NOT EXISTS (SELECT 1 FROM recomendaciones x WHERE x.id_establecimiento = r.restaurant_id)""", (tope_viejo,))
    borrados = cur.rowcount
    conservados = viejos - borrados
    cur.execute("UPDATE restaurants SET geom = ST_SetSRID(ST_MakePoint(longitude::float8, latitude::float8), 4326) "
                "WHERE geom IS NULL AND latitude IS NOT NULL AND longitude IS NOT NULL")

    cur.execute("SELECT source_type, count(*) FROM restaurants GROUP BY 1 ORDER BY 2 DESC")
    por_fuente = dict(cur.fetchall())
    cur.execute("SELECT province, count(*) FROM restaurants GROUP BY 1")
    provincias = len(cur.fetchall())
    cur.execute("SELECT count(*) FROM restaurant_features WHERE has_gluten_free_options IS TRUE")
    sin_tacc = cur.fetchone()[0]
    print("recomendaciones reapuntadas: %d | locales viejos borrados: %d | conservados por el historial: %d"
          % (reapuntadas, borrados, conservados))
    print("resultado: %d locales en %d provincias | por fuente: %s | con sin TACC: %d"
          % (sum(por_fuente.values()), provincias, por_fuente, sin_tacc))

    if simular:
        conn.rollback()
        print("SIMULACIÓN: se deshizo todo, la base quedó igual que antes.")
    else:
        conn.commit()
        conn.autocommit = True
        cur.execute("ANALYZE restaurants")
        cur.execute("ANALYZE restaurant_features")
        print("LISTO: cambios confirmados.")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
