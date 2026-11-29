"""
Los números de la portada (frontend/src/Landing.tsx) coinciden con el dataset que se carga en la base
(data/dataset_unificado_ARGENTINA.csv). Si el dataset cambia y la portada no, esta prueba falla.
    python -m unittest tests.test_portada_numeros -v
No usan PostgreSQL.
"""
import collections
import csv
import os
import re
import unittest

RAIZ = os.path.join(os.path.dirname(__file__), "..")
CSV = os.path.join(RAIZ, "data", "dataset_unificado_ARGENTINA.csv")
PORTADA = os.path.join(RAIZ, "frontend", "src", "Landing.tsx")


def miles(n: int) -> str:
    """88890 -> «88.890», como se escriben los números en la portada."""
    return "{:,}".format(n).replace(",", ".")


@unittest.skipUnless(os.path.exists(CSV), "sin el CSV del dataset")
class NumerosDeLaPortada(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        csv.field_size_limit(10 ** 9)
        with open(CSV, encoding="utf-8") as f:
            cls.por_fuente = collections.Counter(fila["fuente"] for fila in csv.DictReader(f))
        cls.total = sum(cls.por_fuente.values())
        with open(PORTADA, encoding="utf-8") as f:
            cls.portada = f.read()

    def test_total_de_lugares(self):
        self.assertIn("<h3>%s</h3><p>Lugares en la base</p>" % miles(self.total), self.portada)

    def test_cada_fuente(self):
        esperado = {
            "osm": "%s registros de establecimientos. © OpenStreetMap" % miles(self.por_fuente["osm"]),
            "overture": "%s lugares de comida y bebida. Datos de Overture Maps" % miles(self.por_fuente["overture"]),
            "ba_data": "%s registros del Portal de Datos Abiertos" % miles(self.por_fuente["ba_data"]),
            "google_places": "%s lugares identificados con Google Places" % miles(self.por_fuente["google_places"]),
            "guia_kosher": "%s de una guía kosher" % miles(self.por_fuente["guia_kosher"]),
        }
        for fuente, texto in esperado.items():
            self.assertIn(texto, self.portada, fuente)

    def test_cantidad_de_fuentes(self):
        fuentes = [f for f, n in self.por_fuente.items() if n]
        self.assertIn("<h3>%d</h3><p>Fuentes:" % len(fuentes), self.portada)

    def test_no_quedan_numeros_viejos(self):
        for viejo in ("71.343", "5.431 registros", "62.880 lugares"):
            self.assertNotIn(viejo, self.portada)
        # Cualquier cifra con punto de miles del TEXTO de la portada tiene que salir del dataset
        # (se sacan las etiquetas: los dibujos SVG tienen coordenadas como «34.200»).
        texto = re.sub(r"<[^>]*>", " ", self.portada)
        cifras = set(re.findall(r"\b\d{1,3}(?:\.\d{3})+\b", texto))
        validas = {miles(self.total)} | {miles(n) for n in self.por_fuente.values()}
        self.assertEqual(cifras - validas, set())


if __name__ == "__main__":
    unittest.main()
