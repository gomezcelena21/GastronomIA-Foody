"""
Textos que ve el público: frase de la búsqueda sin palabras repetidas y nombre corto de la fuente.
    python -m unittest tests.test_textos_publicos -v
No usan Gemini ni PostgreSQL.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import diseno as d  # noqa: E402

RAIZ = os.path.join(os.path.dirname(__file__), "..")


class FraseDeLaBusqueda(unittest.TestCase):
    def test_sin_tacc_sin_cocina_no_repite_opciones(self):
        texto, _ = d.armar_respuesta_sin_ia("Opciones sin TACC en Córdoba", lambda p: {"restaurants": [
            {"name": "La Esquina", "city": "Córdoba", "features": {"has_gluten_free_options": True}}]})
        self.assertIn("lugares con opciones sin TACC", texto)
        self.assertNotIn("opciones con opciones", texto)
        self.assertIn("confirm", texto.lower())          # la aclaración de confirmar con el local sigue

    def test_descripciones(self):
        casos = [
            ({"requiere_sin_tacc": True, "ciudad": "Córdoba"}, "lugares con opciones sin TACC en Córdoba"),
            ({"requiere_sin_tacc": True, "requiere_vegano": True}, "lugares con opciones sin TACC y veganas"),
            ({"requiere_vegetariano": True}, "lugares con opciones vegetarianas"),
            ({"tipo_cocina": ["pizzeria"], "requiere_sin_tacc": True, "ciudad": "Palermo"}, "pizzería sin TACC en Palermo"),
        ]
        for params, esperado in casos:
            self.assertEqual(d._describir_busqueda(params), esperado)

    def test_la_ia_recibe_la_pauta_de_redaccion(self):
        with open(os.path.join(RAIZ, "backend", "gemini_service.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("Encontré algunos lugares con opciones sin TACC", src)


class NombreDeLaFuente(unittest.TestCase):
    def test_nombres_publicos(self):
        f = d.nombre_fuente_publico
        self.assertEqual(f("Google Places (solo identificación y restricciones)"), "Google Places")
        self.assertEqual(f("Overture Maps Foundation (releases 2026-10-21.0 y 2026-11-18.0)"), "Overture Maps Foundation")
        self.assertEqual(f("OpenStreetMap contributors"), "OpenStreetMap contributors")
        self.assertEqual(f("BA Data (Gobierno de la Ciudad de Buenos Aires)"), "BA Data (Gobierno de la Ciudad de Buenos Aires)")
        self.assertIsNone(f(None))

    def test_la_respuesta_muestra_el_nombre_corto(self):
        texto = d.construir_respuesta_segura([{"name": "X", "city": "Córdoba",
                                               "source_name": "Google Places (solo identificación y restricciones)"}])
        self.assertIn("(Fuente: Google Places)", texto)
        self.assertNotIn("solo identificación", texto)

    def test_la_base_conserva_el_nombre_completo(self):
        with open(os.path.join(RAIZ, "scripts", "cargar_base_unificada.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("Overture Maps Foundation (releases", src)
        self.assertIn("Google Places (solo identificación y restricciones)", src)



class AdvertenciaComoParrafo(unittest.TestCase):
    """En Markdown, una línea pegada a la lista se lee como parte del último ítem."""

    def test_la_advertencia_va_separada_de_la_lista(self):
        texto = d.construir_respuesta_segura([
            {"name": "La Prueba", "city": "Córdoba", "features": {"has_gluten_free_options": True}},
            {"name": "El Otro", "city": "Córdoba", "features": {"has_gluten_free_options": True}},
        ], params={"requiere_sin_tacc": True, "ciudad": "Córdoba"})
        self.assertIn("\n\n" + d.ADVERTENCIA_ALIMENTARIA, texto)
        self.assertNotIn("\n\n\n", texto)
        self.assertTrue(texto.endswith(d.ADVERTENCIA_ALIMENTARIA))

    def test_en_la_respuesta_completa_sin_ia_tambien(self):
        texto, _ = d.armar_respuesta_sin_ia("Opciones sin TACC en Córdoba", lambda p: {"restaurants": [
            {"name": "La Esquina", "city": "Córdoba", "features": {"has_gluten_free_options": True}}]})
        self.assertIn("\n\n" + d.ADVERTENCIA_ALIMENTARIA, texto)

    def test_sin_datos_alimentarios_no_hay_advertencia(self):
        texto = d.construir_respuesta_segura([{"name": "X", "city": "Córdoba"}])
        self.assertNotIn(d.ADVERTENCIA_ALIMENTARIA, texto)


if __name__ == "__main__":
    unittest.main()
