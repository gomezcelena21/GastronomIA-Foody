"""
«Encontré algunas opciones con opciones sin TACC» -> «Encontré algunos lugares con opciones sin TACC».
Lo corrige el código en las respuestas de Gemini y del respaldo; los nombres de locales no se tocan.
    python -m unittest tests.test_redaccion_ia -v
No usan Gemini ni PostgreSQL.
"""
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://postgres:x@localhost:5432/gastro_ia")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import diseno as d  # noqa: E402
from orquestador import OrquestadorBackend  # noqa: E402

PRODUCCION = "Encontré algunas opciones con opciones sin TACC en Córdoba:"


class Correccion(unittest.TestCase):
    def test_caso_de_produccion(self):
        self.assertEqual(d.corregir_redaccion_ia(PRODUCCION),
                         "Encontré algunos lugares con opciones sin TACC en Córdoba:")

    def test_variantes(self):
        casos = {
            "Encontré varias opciones con opciones veganas.": "Encontré varios lugares con opciones veganas.",
            "Estas opciones con opciones sin TACC están en Palermo.": "Estos lugares con opciones sin TACC están en Palermo.",
            "Algunas opciones con opciones sin TACC:": "Algunos lugares con opciones sin TACC:",
            "Te paso 8 opciones con opciones sin TACC.": "Te paso 8 lugares con opciones sin TACC.",
            "Hay opciones con opciones vegetarianas.": "Hay lugares con opciones vegetarianas.",
            "Opciones con opciones sin TACC en Rosario:": "Lugares con opciones sin TACC en Rosario:",
            "Encontré una opción con opciones sin TACC.": "Encontré un lugar con opciones sin TACC.",
            "Te recomiendo la opción con opción vegana.": "Te recomiendo el lugar con opción vegana.",
            "Encontré otras opciones con opciones sin TACC.": "Encontré otros lugares con opciones sin TACC.",
            "ALGUNAS OPCIONES CON OPCIONES sin TACC": "ALGUNOS LUGARES CON OPCIONES sin TACC",
            "Encontré algunas Opciones con opciones sin TACC.": "Encontré algunos Lugares con opciones sin TACC.",
            "Encontré algunas opciones con  opciones sin TACC.": "Encontré algunos lugares con  opciones sin TACC.",
        }
        for antes, despues in casos.items():
            self.assertEqual(d.corregir_redaccion_ia(antes), despues, antes)

    def test_frases_correctas_no_cambian(self):
        for texto in ("Encontré algunos lugares con opciones sin TACC en Córdoba:",
                      "Encontré algunas alternativas con opciones sin TACC.",
                      "Estas son las opciones que encontré en la base de datos:",
                      "Tiene opciones sin TACC y opciones veganas.",
                      "Hay varias opciones. Con opciones sin TACC, te recomiendo «La Esquina».",
                      "No encontré opciones que coincidan.",
                      "", None):
            self.assertEqual(d.corregir_redaccion_ia(texto), texto, texto)

    def test_no_toca_nombres_de_locales(self):
        for nombre in ("«Opciones con opciones sin TACC»", "**Algunas opciones con opciones**",
                       "«Las opciones con opciones de Ana»"):
            texto = "Encontré algunas opciones con opciones sin TACC: %s, en Córdoba." % nombre
            corregido = d.corregir_redaccion_ia(texto)
            self.assertIn(nombre, corregido)
            self.assertTrue(corregido.startswith("Encontré algunos lugares con opciones sin TACC: "), corregido)

    def test_varias_apariciones_y_lineas(self):
        texto = "Algunas opciones con opciones sin TACC:\n1. «X»\n\nY otras opciones con opciones veganas."
        self.assertEqual(d.corregir_redaccion_ia(texto),
                         "Algunos lugares con opciones sin TACC:\n1. «X»\n\nY otros lugares con opciones veganas.")


class ServicioFalso:
    def __init__(self, texto, de_ia, resultados=()):
        self.texto, self.respuesta_de_ia = texto, de_ia
        self.last_restaurants = list(resultados)
        self.pidio_sin_tacc, self.origen, self.tiempos = True, "gemini" if de_ia else "sin_ia", None

    def send_message(self, solicitud, session_id):
        return self.texto


def orquestar(servicio, consulta="Opciones sin TACC en Córdoba"):
    orq = OrquestadorBackend(db=mock.Mock(), servicio_chat=servicio)
    orq._registrar = mock.Mock(return_value=1)
    return orq.procesar_consulta(consulta, "s1")


class EnElOrquestador(unittest.TestCase):
    LOCALES = [{"name": "La Esquina", "city": "Córdoba", "features": {"has_gluten_free_options": True}}]

    def test_respuesta_de_gemini_o_respaldo_se_corrige(self):
        r = orquestar(ServicioFalso(PRODUCCION + "\n1. «La Esquina», en Córdoba.", True, self.LOCALES))
        self.assertTrue(r["validada"])
        self.assertTrue(r["response"].startswith("Encontré algunos lugares con opciones sin TACC en Córdoba:"))
        self.assertNotIn("opciones con opciones", r["response"])
        self.assertIn("«La Esquina»", r["response"])
        self.assertTrue(r["response"].endswith(d.NOTA_VERIFICACION_SIN_TACC))   # la nota sigue

    def test_tambien_sin_locales(self):
        r = orquestar(ServicioFalso("No encontré opciones con opciones sin TACC en esa zona.", True))
        self.assertEqual(r["response"], "No encontré lugares con opciones sin TACC en esa zona.")

    def test_el_modo_sin_ia_no_se_toca(self):
        texto = "Texto armado por el código: opciones con opciones (no debería pasar, pero no es de la IA)."
        self.assertEqual(orquestar(ServicioFalso(texto, False))["response"], texto)


if __name__ == "__main__":
    unittest.main()
