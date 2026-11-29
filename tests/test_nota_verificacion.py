"""
Nota de datos no verificados en las respuestas con IA: una sola vez, al final, como párrafo aparte
y puesta por el código. Con sin TACC dice siempre que no se garantiza la ausencia de contaminación
cruzada y que hay que confirmar con el local.
    python -m unittest tests.test_nota_verificacion -v
No usan Gemini ni PostgreSQL.
"""
import json
import os
import sys
import unittest
from unittest import mock

# chat_service importa database.py, que exige la variable (no se conecta en esta prueba).
os.environ.setdefault("DATABASE_URL", "postgresql://postgres:x@localhost:5432/gastro_ia")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import chat_service as ch  # noqa: E402
import diseno as d  # noqa: E402
import gemini_service  # noqa: E402
import respaldo_ia  # noqa: E402
from orquestador import OrquestadorBackend  # noqa: E402

CONTAMINACION = "La información disponible no garantiza la ausencia de contaminación cruzada."
CONFIRMAR = "Confirmá con el local antes de ir."

LOCALES = [
    {"restaurant_id": 1, "name": "La Esquina", "city": "Córdoba", "phone": "+54 351 535 3910 x1",
     "features": {"has_gluten_free_options": True}},
    {"restaurant_id": 2, "name": "El Patio", "city": "Córdoba", "features": {"has_gluten_free_options": True}},
]

# Lo que escribía la IA: la nota repetida en cada local.
RESPUESTA_REPETIDA = (
    "Encontré algunos lugares con opciones sin TACC en Córdoba:\n"
    "1. «La Esquina», en Córdoba. Tel: +54 351 535 3910 (dato no verificado). "
    "Los datos no están verificados, confirmá con el local antes de ir.\n"
    "2. «El Patio», en Córdoba. Puede haber contaminación cruzada; confirmalo con el local.\n"
    "Información no verificada: confirmá con el establecimiento."
)


def veces(texto, frase):
    return texto.count(frase)


class NotaUnica(unittest.TestCase):
    def test_una_sola_vez_al_final_como_parrafo_aparte(self):
        texto = d.agregar_nota_verificacion(RESPUESTA_REPETIDA, sin_tacc=False)
        self.assertTrue(texto.endswith("\n\n" + d.NOTA_VERIFICACION))
        self.assertEqual(veces(texto, d.NOTA_NO_VERIFICADO), 1)
        normal = d.normalizar(texto)
        self.assertEqual(normal.count("verificad"), 1)
        self.assertEqual(normal.count("contaminacion cruzada"), 0)

    def test_con_sin_tacc_dice_contaminacion_cruzada_y_confirmar(self):
        texto = d.agregar_nota_verificacion(RESPUESTA_REPETIDA, sin_tacc=True)
        self.assertTrue(texto.endswith("\n\n" + d.NOTA_VERIFICACION_SIN_TACC))
        self.assertIn(CONTAMINACION, d.NOTA_VERIFICACION_SIN_TACC)
        self.assertIn(CONFIRMAR, d.NOTA_VERIFICACION_SIN_TACC)
        self.assertEqual(veces(texto, CONTAMINACION), 1)
        self.assertEqual(veces(texto, CONFIRMAR), 1)
        self.assertEqual(d.normalizar(texto).count("contaminacion cruzada"), 1)

    def test_lo_propio_de_cada_local_se_conserva(self):
        texto = d.agregar_nota_verificacion(RESPUESTA_REPETIDA, sin_tacc=True)
        for dato in ("Encontré algunos lugares con opciones sin TACC en Córdoba:", "1. «La Esquina», en Córdoba.",
                     "Tel: +54 351 535 3910", "2. «El Patio», en Córdoba."):
            self.assertIn(dato, texto)
        self.assertNotIn("(dato no verificado)", texto)

    def test_no_toca_el_dato_sin_confirmar_de_un_local(self):
        respuesta = ("«La Esquina», en Córdoba.\n"
                     "«El Patio», en Córdoba: sin dato confirmado de sin TACC en la fuente, confirmá con el local.")
        texto = d.quitar_notas_repetidas(respuesta)
        self.assertIn("sin dato confirmado de sin TACC", texto)

    def test_respuesta_sin_notas_queda_igual(self):
        respuesta = "Te recomiendo «La Esquina», en Córdoba.\n\nTambién «El Patio»."
        self.assertEqual(d.quitar_notas_repetidas(respuesta), respuesta)

    def test_conserva_los_saltos_de_linea_de_markdown(self):
        # Dos espacios al final de una línea = salto de línea en Markdown. Si se borran, las líneas se pegan.
        respuesta = ("«Bodegón de Prueba»  \nDirección: Av. de Ejemplo 123  \n"
                     "Teléfono: +54 351 555 0101 (dato no verificado)  \nFuente: Datos de ejemplo")
        self.assertEqual(d.quitar_notas_repetidas(respuesta),
                         "«Bodegón de Prueba»  \nDirección: Av. de Ejemplo 123  \n"
                         "Teléfono: +54 351 555 0101  \nFuente: Datos de ejemplo")

    def test_la_nota_es_un_parrafo_aparte_en_markdown(self):
        # Después de una lista, una línea pegada quedaría dentro del último ítem.
        texto = d.agregar_nota_verificacion("1. «La Esquina»\n2. «El Patio»", sin_tacc=True)
        self.assertIn("«El Patio»\n\n" + d.NOTA_NO_VERIFICADO, texto)


class ServicioFalso:
    def __init__(self, texto, resultados, de_ia=True, sin_tacc=False):
        self.texto, self.last_restaurants = texto, list(resultados)
        self.respuesta_de_ia, self.pidio_sin_tacc = de_ia, sin_tacc

    def send_message(self, solicitud, session_id):
        return self.texto


def orquestar(servicio, consulta="Opciones sin TACC en Córdoba"):
    orq = OrquestadorBackend(db=mock.Mock(), servicio_chat=servicio)
    orq._registrar = mock.Mock(return_value=1)
    return orq.procesar_consulta(consulta, "s1")["response"]


class EnElOrquestador(unittest.TestCase):
    def test_respuesta_con_ia_y_sin_tacc(self):
        texto = orquestar(ServicioFalso(RESPUESTA_REPETIDA, LOCALES, sin_tacc=True))
        self.assertTrue(texto.endswith("\n\n" + d.NOTA_VERIFICACION_SIN_TACC))
        self.assertEqual(veces(texto, CONTAMINACION), 1)

    def test_sin_tacc_en_el_mensaje_aunque_la_ia_no_lo_haya_pasado_a_la_busqueda(self):
        texto = orquestar(ServicioFalso("Te recomiendo «La Esquina».", LOCALES, sin_tacc=False),
                          consulta="algo sin tacc en Córdoba")
        self.assertTrue(texto.endswith(d.NOTA_VERIFICACION_SIN_TACC))

    def test_sin_restriccion_va_la_nota_general(self):
        texto = orquestar(ServicioFalso("Te recomiendo «La Esquina».", LOCALES), consulta="pizzerías en Córdoba")
        self.assertTrue(texto.endswith("\n\n" + d.NOTA_VERIFICACION))
        self.assertNotIn("contaminación cruzada", texto)

    def test_sin_locales_no_hay_nota(self):
        texto = orquestar(ServicioFalso("¡De nada! Cuando quieras seguimos.", []), consulta="gracias")
        self.assertEqual(texto, "¡De nada! Cuando quieras seguimos.")

    def test_la_respuesta_sin_ia_no_se_toca(self):
        # El modo sin IA ya trae su propia advertencia (construir_respuesta_segura): no se duplica.
        # Lo único que cambia es el formato de los teléfonos (los dígitos no).
        sin_ia = d.construir_respuesta_segura(LOCALES, params={"requiere_sin_tacc": True})
        texto = orquestar(ServicioFalso(sin_ia, LOCALES, de_ia=False, sin_tacc=True))
        self.assertEqual(texto, d.formatear_telefonos(sin_ia, LOCALES))
        self.assertNotIn(d.NOTA_NO_VERIFICADO, texto)
        self.assertEqual(veces(texto, CONTAMINACION), 1)

    def test_respuesta_bloqueada_usa_la_segura_con_una_sola_advertencia(self):
        texto = orquestar(ServicioFalso("Llamá al 11 9999-0000 de «La Esquina».", LOCALES, sin_tacc=True))
        self.assertEqual(veces(texto, CONTAMINACION), 1)
        self.assertNotIn("9999-0000", texto)


class Fuente(unittest.TestCase):
    def test_las_instrucciones_no_piden_la_nota_en_cada_local(self):
        prompt = gemini_service.SYSTEM_PROMPT
        self.assertNotIn("indica que no fue verificado", prompt)
        self.assertNotIn("recomendá siempre confirmar con el local", prompt)
        self.assertIn("el sistema agrega automáticamente UNA nota al final", prompt)

    def test_la_ia_no_recibe_confidence_level(self):
        chico = d.compactar_para_ia({"restaurants": [{"name": "X", "confidence_level": "no_verified"}]})
        self.assertNotIn("confidence_level", chico["restaurants"][0])


def _llamada(nombre, args):
    m = mock.Mock(args=args)
    m.name = nombre                      # «name» no se puede pasar al constructor de Mock
    return m


def _respuesta_gemini(llamadas=(), texto=""):
    return mock.Mock(function_calls=[_llamada(n, a) for n, a in llamadas] or None, text=texto)


class MarcasDelServicio(unittest.TestCase):
    """ChatService avisa si el texto lo escribió una IA y si se buscó sin TACC."""

    def setUp(self):
        respaldo_ia.reiniciar()
        db = mock.Mock()
        db.execute.return_value.fetchall.return_value = []
        self.servicio = ch.ChatService(db=db, gemini_api_key="")
        self.servicio.gemini.api_key = ""
        self.servicio._guardar_turno = mock.Mock()
        self.servicio._sin_ia = mock.Mock(return_value="MODO SIN IA")

    def test_gemini_con_busqueda_sin_tacc(self):
        self.servicio.gemini.api_key = "clave-gemini"
        self.servicio._obtener_chat = mock.Mock(return_value=object())
        self.servicio._enviar = mock.Mock(side_effect=[
            _respuesta_gemini([("buscar_restaurantes", {"ciudad": "Córdoba", "requiere_sin_tacc": True})]),
            _respuesta_gemini(texto="Te recomiendo «La Esquina»."),
        ])
        self.servicio.send_message("Opciones sin TACC en Córdoba", "s-marcas")
        self.assertTrue(self.servicio.respuesta_de_ia)
        self.assertTrue(self.servicio.pidio_sin_tacc)

    def test_respaldo_marca_respuesta_de_ia(self):
        def post(*a, **k):
            m = mock.Mock(status_code=200, headers={})
            m.json.return_value = {"choices": [{"message": {"role": "assistant", "content": "Probá «X»."}}]}
            return m
        with mock.patch.dict(os.environ, {"RESPALDO_API_KEY": "gsk_prueba123", "RESPALDO_URL": "", "RESPALDO_MODELO": ""}), \
                mock.patch.object(respaldo_ia.requests, "post", side_effect=post), \
                mock.patch.object(ch._SESIONES_BD, "cargar", return_value=[]):
            self.servicio.send_message("pizza en Córdoba", "s-marcas")
        self.assertTrue(self.servicio.respuesta_de_ia)
        self.assertFalse(self.servicio.pidio_sin_tacc)

    def test_modo_sin_ia_no_marca_respuesta_de_ia(self):
        with mock.patch.dict(os.environ, {"RESPALDO_API_KEY": ""}):
            self.assertEqual(self.servicio.send_message("pizza en Córdoba", "s-marcas"), "MODO SIN IA")
        self.assertFalse(self.servicio.respuesta_de_ia)

    def test_las_marcas_se_reinician_en_cada_mensaje(self):
        self.servicio.respuesta_de_ia = self.servicio.pidio_sin_tacc = True
        with mock.patch.dict(os.environ, {"RESPALDO_API_KEY": ""}):
            self.servicio.send_message("pizza en Córdoba", "s-marcas")
        self.assertFalse(self.servicio.respuesta_de_ia)
        self.assertFalse(self.servicio.pidio_sin_tacc)


if __name__ == "__main__":
    unittest.main()
