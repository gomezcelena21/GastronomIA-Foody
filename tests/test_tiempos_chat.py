"""
Tiempos del chat en los logs (una línea por mensaje, sin datos del usuario) y precalentado al iniciar.
    python -m unittest tests.test_tiempos_chat -v
No usan Gemini, Groq ni PostgreSQL.
"""
import logging
import os
import sys
import time
import unittest
from unittest import mock

# chat_service y main importan database.py, que exige la variable (no se conecta en esta prueba).
os.environ.setdefault("DATABASE_URL", "postgresql://postgres:x@localhost:5432/gastro_ia")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import chat_service as ch  # noqa: E402
import cuota  # noqa: E402
import respaldo_ia  # noqa: E402
from orquestador import OrquestadorBackend, linea_de_tiempos  # noqa: E402

MENSAJE = "pizzería sin TACC en Nueva Córdoba, soy Ana"


class LineaDeTiempos(unittest.TestCase):
    def test_formato(self):
        t = {"gemini": 3.21, "pedidos_gemini": 2, "cuota": 0.0, "base": 2.94, "respaldo": 0.0, "sin_ia": 0.0}
        self.assertEqual(linea_de_tiempos(6.2, t, "gemini", True, 8),
                         "Chat 6.2 s: Gemini 3.2 s (2 pedidos), cuota 0.0 s, base 2.9 s, resto 0.0 s -> gemini, 8 locales")

    def test_respaldo_sin_ia_y_bloqueada(self):
        t = ch.tiempos_vacios()
        t.update(cuota=20.0, respaldo=4.0, sin_ia=1.5)
        linea = linea_de_tiempos(30.0, t, "sin_ia", False, 3)
        self.assertIn("cuota 20.0 s", linea)
        self.assertIn("respaldo 4.0 s", linea)
        self.assertIn("sin IA 1.5 s", linea)
        self.assertIn("resto 4.5 s", linea)
        self.assertIn("-> sin_ia (bloqueada: respuesta segura), 3 locales", linea)

    def test_sin_tiempos(self):
        self.assertIn("-> ?, 0 locales", linea_de_tiempos(0.5, None, "", True, 0))


class ServicioFalso:
    def __init__(self):
        self.last_restaurants = [{"name": "La Esquina", "city": "Córdoba"}]
        self.respuesta_de_ia, self.pidio_sin_tacc, self.origen = True, True, "gemini"
        self.tiempos = dict(ch.tiempos_vacios(), gemini=2.0, pedidos_gemini=2, base=0.5)

    def send_message(self, solicitud, session_id):
        return "Te recomiendo «La Esquina»."


class LogDelOrquestador(unittest.TestCase):
    def test_una_linea_por_mensaje_sin_datos_del_usuario(self):
        orq = OrquestadorBackend(db=mock.Mock(), servicio_chat=ServicioFalso())
        orq._registrar = mock.Mock(return_value=1)
        with self.assertLogs("gastronomia", level="WARNING") as logs:
            orq.procesar_consulta(MENSAJE, "sesion-secreta-123")
        lineas = [r.getMessage() for r in logs.records if r.getMessage().startswith("Chat ")]
        self.assertEqual(len(lineas), 1, logs.output)
        self.assertIn("Gemini 2.0 s (2 pedidos)", lineas[0])
        self.assertIn("-> gemini, 1 locales", lineas[0])
        for dato in (MENSAJE, "Ana", "Nueva Córdoba", "sesion-secreta-123", "La Esquina"):
            self.assertNotIn(dato, lineas[0])


class TiemposDelServicio(unittest.TestCase):
    def setUp(self):
        respaldo_ia.reiniciar()
        self.servicio = ch.ChatService(db=mock.Mock(), gemini_api_key="")
        self.servicio.gemini.api_key = ""
        self.servicio.cuota = cuota.ControlCuota(rpm=100, max_espera=1)
        self.servicio._guardar_turno = mock.Mock()

    def test_gemini_cuenta_pedidos_y_separa_la_base(self):
        llamada = mock.Mock(args={"ciudad": "Córdoba"})
        llamada.name = "buscar_restaurantes"
        respuestas = [mock.Mock(function_calls=[llamada], text=""), mock.Mock(function_calls=None, text="Listo.")]

        class Chat:
            def send_message(self, contenido):
                time.sleep(0.05)
                return respuestas.pop(0)

        def herramienta(nombre, args):
            time.sleep(0.1)
            return {"restaurants": []}

        self.servicio.gemini.api_key = "clave-gemini"
        self.servicio._obtener_chat = mock.Mock(return_value=Chat())
        self.servicio._ejecutar_herramienta = herramienta
        self.servicio.send_message("pizza en Córdoba", "s-tiempos")
        t = self.servicio.tiempos
        self.assertEqual(self.servicio.origen, "gemini")
        self.assertEqual(t["pedidos_gemini"], 2)
        self.assertGreaterEqual(t["gemini"], 0.09)
        self.assertGreaterEqual(t["base"], 0.09)
        self.assertLess(t["gemini"], 0.5)

    def test_la_espera_por_cuota_se_informa(self):
        control = mock.Mock()
        control.reservar.return_value = 2.5
        esperas = []
        self.assertEqual(cuota.enviar_con_cuota(control, lambda: "ok", al_esperar=esperas.append), "ok")
        self.assertEqual(esperas, [2.5])
        control.reservar.return_value = 0.0
        cuota.enviar_con_cuota(control, lambda: "ok", al_esperar=esperas.append)
        self.assertEqual(esperas, [2.5])            # sin espera no se informa nada

    def test_respaldo_sin_contar_sus_busquedas(self):
        def conversar(mensaje, turnos, ejecutar):
            ejecutar("buscar_restaurantes", {})
            time.sleep(0.05)
            return "Probá «X»."

        def herramienta(nombre, args):
            time.sleep(0.1)
            return {"restaurants": []}

        self.servicio._ejecutar_herramienta = herramienta
        with mock.patch.object(respaldo_ia, "disponible", return_value=True), \
                mock.patch.object(respaldo_ia, "conversar", side_effect=conversar), \
                mock.patch.object(ch._SESIONES_BD, "cargar", return_value=[]):
            self.assertEqual(self.servicio.send_message("pizza en Córdoba", "s-tiempos"), "Probá «X».")
        t = self.servicio.tiempos
        self.assertEqual(self.servicio.origen, "respaldo")
        self.assertGreaterEqual(t["base"], 0.09)
        self.assertGreaterEqual(t["respaldo"], 0.04)
        self.assertLess(t["respaldo"], 0.09)

    def test_modo_sin_ia(self):
        with mock.patch.object(respaldo_ia, "disponible", return_value=False), \
                mock.patch.object(ch.diseno, "armar_respuesta_sin_ia", return_value=("Texto", [])), \
                mock.patch.object(ch._SESIONES_BD, "cargar", return_value=[]):
            self.servicio.send_message("pizza en Córdoba", "s-tiempos")
        self.assertEqual(self.servicio.origen, "sin_ia")

    def test_se_reinician_en_cada_mensaje(self):
        self.servicio.tiempos["gemini"] = 99.0
        self.servicio.origen = "gemini"
        self.servicio.send_message("¿Es 100 % seguro para celíacos?", "s-tiempos")
        self.assertEqual(self.servicio.origen, "fija")
        self.assertEqual(self.servicio.tiempos, ch.tiempos_vacios())


class Precalentar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import main
        cls.main = main

    def test_conecta_prepara_gemini_y_la_red_y_lo_dice_en_el_log(self):
        conexion = mock.MagicMock()
        with mock.patch.object(self.main, "engine") as engine, \
                mock.patch("gemini_service.GEMINI_API_KEY", "clave-de-prueba"), \
                mock.patch("gemini_service._cliente_compartido") as cliente, \
                mock.patch("gemini_service._config_compartida") as config, \
                mock.patch("modelo_foody.disponible", return_value=True), \
                self.assertLogs("gastronomia", level="WARNING") as logs:
            engine.connect.return_value.__enter__.return_value = conexion
            self.main._precalentar()
        conexion.exec_driver_sql.assert_called_once_with("SELECT 1")
        cliente.assert_called_once_with("clave-de-prueba")
        config.assert_called_once()
        linea = logs.output[-1]
        self.assertIn("Precalentado al iniciar: base", linea)
        self.assertIn("Gemini", linea)
        self.assertIn("red de Foody", linea)
        self.assertNotIn("clave-de-prueba", linea)

    def test_si_la_base_no_responde_igual_arranca(self):
        with mock.patch.object(self.main, "engine") as engine, \
                mock.patch("gemini_service.GEMINI_API_KEY", ""), \
                mock.patch("modelo_foody.disponible", return_value=False), \
                self.assertLogs("gastronomia", level="WARNING") as logs:
            engine.connect.side_effect = OSError("sin red")
            self.main._precalentar()                   # no lanza
        self.assertTrue(any("no pude conectar con la base" in l for l in logs.output))
        self.assertIn("Precalentado al iniciar: nada", logs.output[-1])

    def test_no_gasta_cuota_de_gemini(self):
        with mock.patch.object(self.main, "engine"), \
                mock.patch("gemini_service.GEMINI_API_KEY", "clave-de-prueba"), \
                mock.patch("gemini_service._cliente_compartido") as cliente, \
                mock.patch("gemini_service._config_compartida"), \
                mock.patch("modelo_foody.disponible", return_value=True), \
                self.assertLogs("gastronomia", level="WARNING"):
            self.main._precalentar()
        self.assertEqual(cliente.return_value.mock_calls, [])   # crea el cliente, pero no le pide nada


if __name__ == "__main__":
    unittest.main()
