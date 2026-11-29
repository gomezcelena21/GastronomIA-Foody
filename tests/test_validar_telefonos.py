"""
Validación de teléfonos en la respuesta de la IA (diseno.validar_respuesta_ia).

Caso real (28/11, Render): la IA escribió «+54 351 535 3910» y en la base figuraba
«+54 351 535 3910 x1» (Comedor Universitario). El interno corría los últimos 8 dígitos y la
respuesta se bloqueó por un teléfono «que no figura en la base».
    python -m unittest tests.test_validar_telefonos -v
No usan Gemini ni PostgreSQL.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import diseno as d  # noqa: E402


def local(telefono, nombre="Comedor Universitario"):
    return {"name": nombre, "city": "Córdoba", "phone": telefono}


def problemas_de_telefono(texto, resultados):
    _, problemas = d.validar_respuesta_ia(texto, resultados)
    return [p for p in problemas if p.startswith("teléfono")]


class Internos(unittest.TestCase):
    def test_caso_real_del_comedor_universitario(self):
        texto = "Te recomiendo «Comedor Universitario». Tel: +54 351 535 3910."
        self.assertEqual(problemas_de_telefono(texto, [local("+54 351 535 3910 x1")]), [])

    def test_formas_de_escribir_el_interno(self):
        for campo in ("+54 351 535 3910 x1", "+54 351 535 3910 x 12", "+54 351 535 3910 int. 4",
                      "+54 351 535 3910 int 4", "+54 351 535 3910 interno 204", "+54 351 535 3910 ext. 3",
                      "+54 351 535 3910 (int. 4)", "0351 535-3910 opción 2", "+54 351 535 3910 X1"):
            texto = "Llamalos al 0351 535-3910."
            self.assertEqual(problemas_de_telefono(texto, [local(campo)]), [], campo)

    def test_la_ia_tambien_puede_escribir_el_interno(self):
        texto = "Tel: +54 351 535 3910 int. 1"
        self.assertEqual(problemas_de_telefono(texto, [local("+54 351 535 3910 x1")]), [])


class VariosNumeros(unittest.TestCase):
    def test_cualquiera_de_los_numeros_del_campo(self):
        campos = {
            "+54 11 4567-8901; +54 11 4567-8902": ("+54 11 4567-8901", "+54 11 4567-8902"),
            "+54 11 4567-8901;+54 11 4567-8902;+54 11 4567-8903": ("4567-8901", "4567-8902", "4567-8903"),
            "4567-8901 / 4567-8902": ("4567-8901", "4567-8902"),
            "4567-8901, 4567-8902": ("4567-8901", "4567-8902"),
            "4567-8901 o 4567-8902": ("4567-8901", "4567-8902"),
            "4567 8901;+54 9 11 2345 6789": ("4567 8901", "+54 9 11 2345 6789"),
            "4567-8901 / 8902": ("4567-8901", "4567-8902"),   # la segunda línea solo cambia el final
        }
        for campo, escritos in campos.items():
            for escrito in escritos:
                texto = "Tel: %s" % escrito
                self.assertEqual(problemas_de_telefono(texto, [local(campo)]), [], (campo, escrito))

    def test_numeros_de_telefono(self):
        self.assertEqual(d.numeros_de_telefono("+54 351 535 3910 x1"), ["543515353910"])
        self.assertEqual(d.numeros_de_telefono("4567-8901 / 8902"), ["45678901", "45678902"])
        self.assertEqual(d.numeros_de_telefono("+54 11 4567-8901; +54 11 4567-8902"),
                         ["541145678901", "541145678902"])
        self.assertEqual(d.numeros_de_telefono("0810-22-PLANB (75262) OPCION 1"), [])
        self.assertEqual(d.numeros_de_telefono("123456;654321"), [])
        self.assertEqual(d.numeros_de_telefono(None), [])


class SinDejarPasarInventados(unittest.TestCase):
    def test_numero_inventado_sigue_bloqueado(self):
        for campo in ("+54 351 535 3910 x1", "+54 11 4567-8901; +54 11 4567-8902", "4567-8901 / 8902"):
            problemas = problemas_de_telefono("Tel: +54 351 999 1234", [local(campo)])
            self.assertEqual(len(problemas), 1, campo)

    def test_el_interno_no_habilita_otro_numero(self):
        # Antes, los dígitos del interno formaban parte del número: «…3910» + «1» -> sufijo «53539101».
        # Ese sufijo no debe quedar habilitado.
        problemas = problemas_de_telefono("Tel: 5353-9101", [local("+54 351 535 3910 x1")])
        self.assertEqual(len(problemas), 1)

    def test_un_numero_de_otro_local_no_vale_para_este_texto_si_no_vino_en_los_resultados(self):
        problemas = problemas_de_telefono("Tel: 4567-8903", [local("4567-8901 / 4567-8902")])
        self.assertEqual(len(problemas), 1)

    def test_sin_telefonos_en_la_base(self):
        self.assertEqual(len(problemas_de_telefono("Tel: 4567-8901", [local(None)])), 1)


if __name__ == "__main__":
    unittest.main()
