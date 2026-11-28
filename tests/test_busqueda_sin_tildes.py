"""
Búsqueda de texto sin tildes (diseno.patron_busqueda / TILDES_DE / TILDES_A).
    python -m unittest tests.test_busqueda_sin_tildes -v
No necesitan PostgreSQL: la prueba contra la base real está en test_api_diseno (test_00_busqueda_sin_tildes).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import diseno  # noqa: E402


def translate_como_postgres(texto):
    """Lo mismo que hace translate(columna, TILDES_DE, TILDES_A) en PostgreSQL."""
    return texto.translate(str.maketrans(diseno.TILDES_DE, diseno.TILDES_A))


class PatronBusqueda(unittest.TestCase):
    def test_saca_tildes_y_mayusculas(self):
        self.assertEqual(diseno.patron_busqueda("Córdoba"), "%cordoba%")
        self.assertEqual(diseno.patron_busqueda("  LANÚS   Oeste "), "%lanus oeste%")
        self.assertEqual(diseno.patron_busqueda("Ñandú"), "%nandu%")

    def test_los_comodines_del_usuario_se_escapan(self):
        self.assertEqual(diseno.patron_busqueda("50%"), "%50\\%%")
        self.assertEqual(diseno.patron_busqueda("a_b"), "%a\\_b%")
        self.assertEqual(diseno.patron_busqueda("c:\\x"), "%c:\\\\x%")

    def test_vacio_no_rompe(self):
        self.assertEqual(diseno.patron_busqueda(None), "%%")

    def test_la_tabla_de_sql_coincide_con_la_normalizacion_de_python(self):
        # Si la tabla de translate() y normalizar() no coinciden, «Córdoba» y «Cordoba» dejarían de encontrarse.
        self.assertEqual(len(diseno.TILDES_DE), len(diseno.TILDES_A))
        for letra in diseno.TILDES_DE:
            self.assertEqual(translate_como_postgres(letra).lower(), diseno.normalizar(letra), letra)

    def test_columna_y_busqueda_terminan_iguales(self):
        for columna, escrito in (("Córdoba", "cordoba"), ("Lanús (Lanús)", "LANUS"), ("Neuquén", "neuquen"),
                                 ("Panadería Ñandú", "panaderia nandu"), ("Café Martínez", "café martinez")):
            patron = diseno.patron_busqueda(escrito).strip("%")
            self.assertIn(patron, translate_como_postgres(columna).lower(), (columna, escrito))

    def test_sql_usa_marcadores_y_no_texto_del_usuario(self):
        self.assertEqual(diseno.sql_sin_tildes("r.city"), "translate(r.city, :_de, :_a)")


if __name__ == "__main__":
    unittest.main()
