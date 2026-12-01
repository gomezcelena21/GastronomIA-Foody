"""
Un solo código por rubro (backend/rubros.py).
    python -m unittest tests.test_rubros -v
La clase MigracionEnLaBase solo corre con PRUEBAS_CON_BD=1 (en el CI): aplica el SQL de
scripts/sql_normalizar_rubros.py dentro de una transacción y la deshace al final.
"""
import os
import sys
import unittest

RAIZ = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(RAIZ, "backend"))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))

import rubros  # noqa: E402


class Canonizar(unittest.TestCase):
    def test_sinonimos_en_ingles_y_castellano(self):
        for valor, codigo in (("pizza", "pizzeria"), ("Pizzería", "pizzeria"), ("italian_pizza", "pizzeria"),
                              ("coffee_shop", "cafe"), ("Café", "cafe"), ("ice_cream", "heladeria"),
                              ("burger", "hamburguesa"), ("hamburguesas", "hamburguesa"), ("sushi", "japonesa"),
                              ("steak_house", "parrilla"), ("fast_food", "comida_rapida"), ("bakery", "panaderia"),
                              ("chinese", "china"), ("korean", "asiatica"), ("argentinian", "argentina"),
                              ("canteen", "comida_casera"), ("soup", "comida_casera"), ("hemmos", "arabe"),
                              ("acai", "saludable"), ("duck", "asiatica"), ("al_plato_y_para_llevar", "comida_casera")):
            with self.subTest(valor=valor):
                self.assertEqual(rubros.canonizar(valor), codigo)

    def test_errores_de_tipeo(self):
        for valor, codigo in (("bueger", "hamburguesa"), ("emapanada", "empanadas"), ("enpanada", "empanadas"),
                              ("sandiwch", "sandwicheria"), ("parrilada", "parrilla"), ("coffe_shop", "cafe")):
            with self.subTest(valor=valor):
                self.assertEqual(rubros.canonizar(valor), codigo)

    def test_basura_se_descarta(self):
        for valor in ("-", "de", "av", "pos", "biblioteca", "", None, "   ", "123", "bar"):
            with self.subTest(valor=valor):
                self.assertIsNone(rubros.canonizar(valor))

    def test_desconocido_queda_limpio(self):
        self.assertEqual(rubros.canonizar("Comida Fueguina"), "comida_fueguina")

    def test_lista_sin_repetir_y_en_orden(self):
        self.assertEqual(rubros.canonizar_lista(["pizzeria", "pizza", "-", "Italian", "pizza"]),
                         ["pizzeria", "italiana"])
        self.assertEqual(rubros.canonizar_lista(None), [])

    def test_variantes_para_buscar(self):
        v = rubros.variantes("Pizza")
        for esperado in ("pizzeria", "pizza", "italian_pizza", "pizzería"):
            self.assertIn(esperado, v)
        self.assertIn("china", rubros.variantes("asiatica"))       # el chip Asiática incluye la china
        self.assertEqual(rubros.variantes("-"), [])

    def test_codigos_de_los_chips_y_del_formulario_son_canonicos(self):
        """Los códigos que usan Explorar y el formulario de comercios no se transforman en otra cosa."""
        import diseno
        chips = ("italiana", "pizzeria", "hamburguesa", "japonesa", "asiatica", "parrilla", "cafe", "comida_rapida")
        for codigo in chips + tuple(c for c in diseno.RUBROS if c != "otra"):
            with self.subTest(codigo=codigo):
                self.assertEqual(rubros.canonizar(codigo), codigo)

    def test_ningun_sinonimo_apunta_a_dos_rubros(self):
        vistos = {}
        for codigo, otros in rubros._GRUPOS.items():
            for v in otros:
                k = rubros._clave(v)
                self.assertNotIn(k, rubros.CODIGOS - {codigo}, "%s es sinónimo y código a la vez" % v)
                if k in vistos:
                    self.assertEqual(vistos[k], codigo, "%s está en dos grupos" % v)
                vistos[k] = codigo

    def test_mostrar_sigue_igual_que_antes(self):
        import diseno
        self.assertEqual(diseno.cocinas_para_mostrar(["pizzeria", "pizza"]), ["pizzería"])
        self.assertEqual(diseno.cocinas_para_mostrar(["-", "coffee_shop", "de"]), ["café"])


class SqlDeMigracion(unittest.TestCase):
    def test_sql_tiene_respaldo_y_es_una_transaccion(self):
        import sql_normalizar_rubros as g
        sql = g.generar()
        self.assertIn("CREATE TABLE IF NOT EXISTS respaldo_rubros_20261201", sql)
        self.assertTrue(sql.lstrip().split("\n", 1)[1].startswith("BEGIN;"))
        self.assertIn("COMMIT;", sql)
        self.assertIn("('pizza', 'pizzeria')", sql)
        self.assertIn("('-', '')", sql)


@unittest.skipUnless(os.getenv("PRUEBAS_CON_BD") == "1", "Necesita PostgreSQL (PRUEBAS_CON_BD=1)")
class MigracionEnLaBase(unittest.TestCase):
    def test_aplica_y_deja_solo_codigos_sin_repetir(self):
        import psycopg2
        import sql_normalizar_rubros as g
        sql = g.generar().replace("BEGIN;", "").replace("COMMIT;", "")
        conn = psycopg2.connect(os.environ["DATABASE_URL"])
        try:
            cur = conn.cursor()
            cur.execute("SELECT restaurant_id FROM restaurants WHERE cuisine_type IS NOT NULL LIMIT 1")
            fila = cur.fetchone()
            if fila is None:
                self.skipTest("La base de prueba no tiene rubros")
            cur.execute("UPDATE restaurants SET cuisine_type = ARRAY['pizzeria','pizza','-','Italian'] "
                        "WHERE restaurant_id = %s", (fila[0],))
            cur.execute(sql)
            cur.execute("SELECT cuisine_type FROM restaurants WHERE restaurant_id = %s", (fila[0],))
            self.assertEqual(cur.fetchone()[0], ["pizzeria", "italiana"])
            cur.execute("SELECT count(*) FROM restaurants, unnest(cuisine_type) c WHERE c IN ('pizza','-','burger')")
            self.assertEqual(cur.fetchone()[0], 0)
            cur.execute(sql)                                   # una segunda vez no cambia nada
            cur.execute("SELECT cuisine_type FROM restaurants WHERE restaurant_id = %s", (fila[0],))
            self.assertEqual(cur.fetchone()[0], ["pizzeria", "italiana"])
        finally:
            conn.rollback()
            conn.close()


if __name__ == "__main__":
    unittest.main()
