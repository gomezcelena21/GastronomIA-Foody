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

    def test_tambien_corrige_datos_inventados(self):
        texto = ("«La Esquina»\nTiene opciones sin TACC (según el comercio).\n\n"
                 "Fuente: Google Places (actualizado al momento de la consulta).")
        r = orquestar(ServicioFalso(texto, True, self.LOCALES))["response"]
        self.assertIn("Tiene opciones sin TACC (según la fuente).", r)
        self.assertIn("Fuente: Google Places.", r)
        self.assertNotIn("actualizado", r)


OSM = [{"name": "La Esquina", "source_name": "OpenStreetMap contributors", "source_type": "public_source"}]
COMERCIO = [{"name": "Lo de Ana", "source_name": "Registro de comercios GastronomIA", "source_type": "registro_comercio"}]
# Caso real: respuesta del respaldo (Groq) el 29/11 con datos de ejemplo
RESPALDO_REAL = ("«Bodegón de Prueba»  \nCórdoba, Nueva Córdoba – Av. de Ejemplo 123  \n"
                 "Tiene opciones sin TACC (según el comercio).  \n\n"
                 "«Pizzería Demo»  \nOfrece platos sin TACC (según el comercio).  \n\n"
                 "Fuente: Datos de ejemplo (actualizado al momento de la consulta).  \n\n"
                 "Si necesitás más alternativas, podés ampliar la zona o incluir otro tipo de cocina.")


class DatosInventados(unittest.TestCase):
    def test_caso_real_del_respaldo(self):
        r = d.corregir_datos_inventados(RESPALDO_REAL, OSM)
        self.assertEqual(r.count("(según la fuente)"), 2)
        self.assertNotIn("según el comercio", r)
        self.assertIn("Fuente: Datos de ejemplo.  \n", r)
        self.assertNotIn("actualizado", r)
        for igual in ("«Bodegón de Prueba»", "«Pizzería Demo»", "Av. de Ejemplo 123",
                      "Si necesitás más alternativas, podés ampliar la zona o incluir otro tipo de cocina."):
            self.assertIn(igual, r)

    def test_formas_de_atribuir_al_comercio(self):
        for antes, despues in {
            "Tiene opciones sin TACC según el comercio.": "Tiene opciones sin TACC según la fuente.",
            "Según el comercio, tiene opciones veganas.": "Según la fuente, tiene opciones veganas.",
            "Hacen delivery (lo cargó el propio comercio).": "Hacen delivery (según la fuente).",
            "Sin TACC, según lo que informó el comercio.": "Sin TACC, según la fuente.",
        }.items():
            self.assertEqual(d.corregir_datos_inventados(antes, OSM), despues, antes)

    def test_si_hay_datos_de_un_comercio_se_respeta(self):
        texto = "«Lo de Ana» tiene opciones sin TACC (lo cargó el propio comercio)."
        self.assertEqual(d.corregir_datos_inventados(texto, COMERCIO), texto)
        self.assertEqual(d.corregir_datos_inventados(texto, OSM + COMERCIO), texto)

    def test_fechas_inventadas(self):
        for antes, despues in {
            "Fuente: OSM (actualizado al momento de la consulta).": "Fuente: OSM.",
            "Fuente: OSM (datos actualizados en tiempo real)": "Fuente: OSM",
            "Fuente: OSM, actualizado hoy.": "Fuente: OSM.",
            "Te paso tres lugares. Los datos están actualizados al momento de la consulta. ¡Que lo disfrutes!":
                "Te paso tres lugares. ¡Que lo disfrutes!",
            "Los datos están actualizados en tiempo real.\n«La Esquina»": "«La Esquina»",
        }.items():
            self.assertEqual(d.corregir_datos_inventados(antes, OSM), despues, antes)

    def test_no_toca_nombres_ni_frases_normales(self):
        for texto in ("«Actualizado hoy» es un bar en Palermo.", "**Según el comercio** es un local de Rosario.",
                      "Confirmá con el comercio antes de ir.", "El menú se actualiza cada semana.",
                      "Abre hoy de 12 a 23.", "", None):
            self.assertEqual(d.corregir_datos_inventados(texto, OSM), texto, texto)


if __name__ == "__main__":
    unittest.main()
