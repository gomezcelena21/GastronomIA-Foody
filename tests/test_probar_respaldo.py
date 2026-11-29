"""
Script scripts/probar_respaldo.py y línea de log del respaldo. El proveedor se simula: no llama a Groq.
    python -m unittest tests.test_probar_respaldo -v
No usan Gemini, Groq ni PostgreSQL.
"""
import contextlib
import io
import json
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "backend"))
sys.path.insert(0, str(RAIZ / "scripts"))
import probar_respaldo as pr  # noqa: E402
import respaldo_ia  # noqa: E402

CLAVE = "gsk_CLAVE_DE_PRUEBA_que_no_debe_verse_9f8e7d"


def resp(mensaje, status=200):
    m = mock.Mock(status_code=status, headers={})
    m.json.return_value = {"choices": [{"message": mensaje}]}
    return m


def pide_busqueda():
    return resp({"role": "assistant", "content": None, "tool_calls": [{
        "id": "c1", "type": "function", "function": {
            "name": "buscar_restaurantes",
            "arguments": json.dumps({"ciudad": "Córdoba", "requiere_sin_tacc": True})}}]})


def texto(t):
    return resp({"role": "assistant", "content": t})


class Script(unittest.TestCase):
    def setUp(self):
        respaldo_ia.reiniciar()
        self.tmp = tempfile.TemporaryDirectory()
        self.env = Path(self.tmp.name) / "prueba.env"
        self.env.write_text("# comentario\nGEMINI_API_KEY=otra-cosa\nRESPALDO_API_KEY=%s\n" % CLAVE, encoding="utf-8")
        self.entorno = mock.patch.dict(os.environ, {}, clear=False)
        self.entorno.start()

    def tearDown(self):
        self.entorno.stop()
        self.tmp.cleanup()
        respaldo_ia.reiniciar()

    def correr(self, respuestas, *extra):
        salida = io.StringIO()
        with mock.patch.object(respaldo_ia.requests, "post", side_effect=respuestas) as post, \
                contextlib.redirect_stdout(salida), contextlib.redirect_stderr(salida):
            codigo = pr.main(["--env", str(self.env), *extra])
        return codigo, salida.getvalue(), post

    def test_responde_y_pasa_la_validacion(self):
        codigo, salida, post = self.correr([pide_busqueda(), texto(
            "Encontré algunos lugares con opciones sin TACC: «Bodegón de Prueba» (Tel: +54 351 555 0101) "
            "y «Pizzería Demo» (Tel: 0351 555-0203).")])
        self.assertEqual(codigo, 0, salida)
        self.assertIn("Respondió: sí", salida)
        self.assertIn("Tardó:", salida)
        self.assertIn("Validación: pasa", salida)
        self.assertIn('buscar_restaurantes {"ciudad": "Córdoba", "requiere_sin_tacc": true}', salida)
        # El proveedor recibe las reglas y después el pedido (sin historial)
        mensajes = post.call_args_list[0].kwargs["json"]["messages"]
        self.assertEqual(mensajes[0]["role"], "system")
        self.assertEqual(mensajes[1], {"role": "user", "content": "Opciones sin TACC en Córdoba"})

    def test_la_clave_nunca_se_imprime(self):
        _, salida, post = self.correr([pide_busqueda(), texto("Probá «Bodegón de Prueba».")])
        self.assertNotIn(CLAVE, salida)
        self.assertNotIn(CLAVE[4:20], salida)
        self.assertIn("Clave:     configurada", salida)
        # ...pero sí se usa para llamar al proveedor
        self.assertEqual(post.call_args_list[0].kwargs["headers"]["Authorization"], "Bearer " + CLAVE)

    def test_la_clave_se_tapa_aunque_aparezca_en_un_error(self):
        _, salida, _ = self.correr([texto("La clave es %s" % CLAVE)])
        self.assertNotIn(CLAVE, salida)
        self.assertIn("***", salida)

    def test_respuesta_que_no_pasa_la_validacion(self):
        codigo, salida, _ = self.correr([pide_busqueda(), texto("Llamá a «Bodegón de Prueba» al 11 4444-5555.")])
        self.assertEqual(codigo, 1)
        self.assertIn("Validación: NO pasa", salida)
        self.assertIn("teléfono que no figura en la base", salida)

    def test_si_el_proveedor_falla_lo_dice(self):
        codigo, salida, _ = self.correr([resp({}, status=429)])
        self.assertEqual(codigo, 1)
        self.assertIn("Respondió: NO", salida)
        self.assertIn("429", salida)

    def test_sin_clave_en_el_archivo(self):
        self.env.write_text("GEMINI_API_KEY=algo\n", encoding="utf-8")
        codigo, salida, post = self.correr([])
        self.assertEqual(codigo, 2)
        self.assertIn("falta RESPALDO_API_KEY", salida)
        post.assert_not_called()

    def test_archivo_inexistente(self):
        self.env.unlink()
        codigo, salida, _ = self.correr([])
        self.assertEqual(codigo, 2)
        self.assertIn("No encontré el archivo", salida)

    def test_solo_lee_variables_del_respaldo(self):
        self.assertEqual(pr.leer_env(self.env), {"RESPALDO_API_KEY": CLAVE})

    def test_el_env_del_backend_no_se_sube_a_git(self):
        reglas = (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertTrue({"**/.env", "*.env"} <= {r.strip() for r in reglas})


class LineaDeLog(unittest.TestCase):
    def setUp(self):
        respaldo_ia.reiniciar()

    def test_avisa_cuando_responde_sin_datos_del_usuario(self):
        mensaje = "pizzería sin TACC en Nueva Córdoba, soy Ana"
        respuesta = "Probá «Pizzería Demo»."
        with mock.patch.dict(os.environ, {"RESPALDO_API_KEY": CLAVE, "RESPALDO_URL": "", "RESPALDO_MODELO": ""}), \
                mock.patch.object(respaldo_ia.requests, "post", side_effect=[pide_busqueda(), texto(respuesta)]), \
                self.assertLogs("gastronomia", level="WARNING") as logs:
            respaldo_ia.conversar(mensaje, [{"role": "user", "text": "algo anterior"}], lambda n, a: {"restaurants": []})
        linea = "\n".join(logs.output)
        self.assertIn("Respondió el respaldo de IA (modelo openai/gpt-oss-120b, 2 pedidos,", linea)
        for dato in (mensaje, "Ana", "Nueva Córdoba", respuesta, "algo anterior", CLAVE):
            self.assertNotIn(dato, linea)

    def test_es_warning_para_que_se_vea_en_render(self):
        with mock.patch.dict(os.environ, {"RESPALDO_API_KEY": CLAVE}), \
                mock.patch.object(respaldo_ia.requests, "post", return_value=texto("Hola")), \
                self.assertLogs("gastronomia", level="WARNING") as logs:
            respaldo_ia.conversar("hola", [], lambda n, a: {})
        self.assertTrue(all(r.levelno == logging.WARNING for r in logs.records))

    def test_si_falla_no_dice_que_respondio(self):
        with mock.patch.dict(os.environ, {"RESPALDO_API_KEY": CLAVE}), \
                mock.patch.object(respaldo_ia.requests, "post", return_value=resp({}, status=500)), \
                self.assertNoLogs("gastronomia", level="WARNING"):
            with self.assertRaises(respaldo_ia.RespaldoNoDisponible):
                respaldo_ia.conversar("hola", [], lambda n, a: {})


if __name__ == "__main__":
    unittest.main()
