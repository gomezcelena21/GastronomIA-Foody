"""
Cómo se muestran los datos en el chat: rubros con tilde, teléfonos con formato parejo (sin cambiar
dígitos ni romper la validación) y ubicaciones sin «Sin confirmar».
    python -m unittest tests.test_presentacion_chat -v
No usan Gemini ni PostgreSQL.
"""
import csv
import os
import re
import sys
import unittest
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://postgres:x@localhost:5432/gastro_ia")
RAIZ = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(RAIZ, "backend"))
import diseno as d  # noqa: E402
from orquestador import OrquestadorBackend  # noqa: E402

digitos = lambda s: re.sub(r"\D", "", s)  # noqa: E731


class TildesDeRubros(unittest.TestCase):
    def test_en_el_texto_de_la_ia(self):
        casos = {
            "Es una panaderia de barrio.": "Es una panadería de barrio.",
            "Dos Pizzerias y una heladeria.": "Dos Pizzerías y una heladería.",
            "Rubro: comida_rapida": "Rubro: comida rápida",
            "PANADERIA": "PANADERÍA",
            "Cervecerias, rotiserias y vinerias.": "Cervecerías, rotiserías y vinerías.",
        }
        for antes, despues in casos.items():
            self.assertEqual(d.corregir_tildes_rubros(antes), despues, antes)

    def test_no_toca_nombres_links_ni_mails(self):
        for texto in ("«Panaderia Don Juan»", "**La Pizzeria**", "www.panaderia.com.ar", "https://x.com/pizzeria",
                      "panaderia@ejemplo.com", "#panaderia", "Ya dice panadería.", "", None):
            self.assertEqual(d.corregir_tildes_rubros(texto), texto, texto)

    def test_rubros_de_la_base_sin_repetir(self):
        self.assertEqual(d.cocinas_para_mostrar(["pizzeria", "pizza"]), ["pizzería"])
        self.assertEqual(d.cocinas_para_mostrar(["cafe", "coffee_shop"]), ["café"])
        self.assertEqual(d.cocinas_para_mostrar(["comida_rapida", "hamburguesa", "burger"]), ["comida rápida", "hamburguesa"])
        self.assertEqual(d.cocinas_para_mostrar(["panaderia"]), ["panadería"])
        self.assertEqual(d.cocinas_para_mostrar(None), [])

    def test_la_ia_recibe_los_rubros_con_tilde(self):
        chico = d.compactar_para_ia({"restaurants": [{"name": "X", "cuisine_type": ["panaderia", "bakery"]}]})
        self.assertEqual(chico["restaurants"][0]["cuisine_type"], ["panadería"])

    def test_la_respuesta_sin_ia_usa_tildes(self):
        texto = d.construir_respuesta_segura([{"name": "X", "city": "Córdoba", "cuisine_type": ["panaderia", "bakery"]}])
        self.assertIn("panadería", texto)
        self.assertNotIn("bakery", texto)


RESULTADOS = [{"name": "A", "phone": "+54 351 535 3910 x1"}, {"name": "B", "phone": "0351 555-0202; 0351 555-0203"},
              {"name": "C", "phone": "+543514221234"}, {"name": "D", "phone": "(011) 4567.8901"}]


class TelefonosParejos(unittest.TestCase):
    def test_formato(self):
        casos = {
            "Tel: +54 351 535 3910 x1": "Tel: +54 351 535-3910 x1",
            "Tel: 0351 555‑0202 / 0351  555-0203": "Tel: 0351 555-0202 / 0351 555-0203",
            "Tel: (011) 4567 8901": "Tel: 011 4567-8901",
            "Tel: 011 4567 8901": "Tel: 011 4567-8901",
            "Tel: +54 351 535-3910": "Tel: +54 351 535-3910",        # ya parejo: queda igual
            "Tel: +543514221234": "Tel: +543514221234",              # un solo bloque: no se adivina dónde cortar
        }
        for antes, despues in casos.items():
            self.assertEqual(d.formatear_telefonos(antes, RESULTADOS), despues, antes)

    def test_no_toca_lo_que_no_es_un_telefono_de_los_resultados(self):
        for texto in ("Inventado: 11 9999-0000", "Precio: 1500 - 2500 pesos", "Abre 12:30, cierra 23:00",
                      "Coordenadas -31.4201, -64.1888", "Fecha 2026-11-29", "«Bar 4567 8901»", "Tel: 0351 555 0202 (sin resultados)"):
            esperado = texto
            resultados = [] if "sin resultados" in texto else RESULTADOS
            self.assertEqual(d.formatear_telefonos(texto, resultados), esperado, texto)

    def test_los_digitos_no_cambian_y_la_validacion_sigue_pasando(self):
        texto = "Tel: +54 351 535 3910 x1 / 0351 555‑0202 / (011) 4567 8901"
        nuevo = d.formatear_telefonos(texto, RESULTADOS)
        self.assertEqual(digitos(nuevo.translate(d._GUIONES_Y_ESPACIOS)), digitos(texto.translate(d._GUIONES_Y_ESPACIOS)))
        self.assertEqual(d.validar_respuesta_ia(nuevo, RESULTADOS), (True, []))

    def test_todos_los_formatos_del_dataset(self):
        """Cada forma distinta de escribir teléfonos en el CSV: mismos dígitos y la validación da lo mismo que antes
        (hay campos mal cargados, como un link en lugar de un teléfono, que ya no pasaban)."""
        ruta = os.path.join(RAIZ, "data", "dataset_unificado_ARGENTINA.csv")
        if not os.path.exists(ruta):
            self.skipTest("sin el CSV del dataset")
        csv.field_size_limit(10 ** 9)
        vistos = {}
        with open(ruta, encoding="utf-8") as f:
            for fila in csv.DictReader(f):
                tel = (fila.get("telefono") or "").strip()
                if tel:
                    vistos.setdefault(re.sub(r"\d", "9", tel), tel)
        self.assertGreater(len(vistos), 50)
        for tel in vistos.values():
            res = [{"name": "X", "phone": tel}]
            texto = "Tel: %s" % tel
            nuevo = d.formatear_telefonos(texto, res)
            self.assertEqual(digitos(nuevo), digitos(texto), tel)
            self.assertEqual(d.validar_respuesta_ia(nuevo, res)[0], d.validar_respuesta_ia(texto, res)[0], (tel, nuevo))
            if digitos(tel) and not re.search(r"https?://|www\.", tel):
                self.assertTrue(d.validar_respuesta_ia(nuevo, res)[0], (tel, nuevo))


class Ubicacion(unittest.TestCase):
    def test_sin_confirmar(self):
        self.assertEqual(d.zona_para_mostrar({"city": "Sin confirmar", "province": "Córdoba"}), "Córdoba")
        self.assertEqual(d.zona_para_mostrar({"city": "Sin confirmar"}), "Zona no informada")
        self.assertEqual(d.zona_para_mostrar({"neighborhood": "Güemes", "city": "Córdoba"}), "Güemes, Córdoba")
        self.assertEqual(d.zona_para_mostrar({"neighborhood": "Córdoba", "city": "Córdoba"}), "Córdoba")

    def test_la_ia_y_la_respuesta_segura_no_dicen_sin_confirmar(self):
        local = {"name": "Grido", "city": "Sin confirmar", "province": "Córdoba", "neighborhood": "sin confirmar"}
        chico = d.compactar_para_ia({"restaurants": [local]})["restaurants"][0]
        self.assertEqual(chico.get("city"), "Córdoba")
        self.assertNotIn("neighborhood", chico)
        texto = d.construir_respuesta_segura([local])
        self.assertIn("Grido · Córdoba", texto)
        self.assertNotIn("onfirmar", texto)


class ServicioFalso:
    def __init__(self, texto, de_ia, resultados):
        self.texto, self.respuesta_de_ia, self.last_restaurants = texto, de_ia, list(resultados)
        self.pidio_sin_tacc, self.origen, self.tiempos = False, "gemini" if de_ia else "sin_ia", None

    def send_message(self, solicitud, session_id):
        return self.texto


class EnElOrquestador(unittest.TestCase):
    def test_respuesta_de_la_ia(self):
        servicio = ServicioFalso("«Panificadora del Centro» es una panaderia. Tel: 0351 555‑0202.", True, RESULTADOS)
        orq = OrquestadorBackend(db=mock.Mock(), servicio_chat=servicio)
        orq._registrar = mock.Mock(return_value=1)
        r = orq.procesar_consulta("panaderías en Córdoba", "s1")
        self.assertTrue(r["validada"])
        self.assertIn("«Panificadora del Centro» es una panadería. Tel: 0351 555-0202.", r["response"])


if __name__ == "__main__":
    unittest.main()
