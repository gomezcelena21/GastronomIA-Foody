"""
Rutas trampa contra bots (diciembre 2026). No necesitan PostgreSQL.
    python -m unittest tests.test_trampas -v

- Los pedidos que solo hacen los bots (/.env, /wp-login.php, ../../etc/passwd) devuelven 404
  idéntico al de una ruta inexistente, se anotan en el log y bloquean la IP un rato.
- Las rutas reales de la app y los monitores (/ping, /health) nunca disparan la trampa.
- La memoria de bloqueos está acotada y se apaga con TRAMPAS_ACTIVAS=0.
"""
import os
import sys
import unittest

RAIZ = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(RAIZ, "backend"))
os.environ.setdefault("DATABASE_URL", "postgresql://postgres:x@localhost:5432/gastro_ia")

import trampas  # no depende de la base ni de FastAPI

try:
    from fastapi.testclient import TestClient
    import main
    import diseno
    DISPONIBLE, MOTIVO = True, ""
except Exception as e:  # dependencias sin instalar
    DISPONIBLE, MOTIVO = False, "Faltan dependencias: %s" % e


class Deteccion(unittest.TestCase):
    def test_rutas_de_bots_son_trampa(self):
        for ruta in ("/.env", "/api/backend/.env", "/.git/config", "/wp-login.php", "/wp-admin/",
                     "/phpmyadmin/", "/admin", "/api/downloads/../../etc/passwd",
                     "/api/downloads/../../backend/.env", "/api/backend/main.py",
                     "/api/downloads/%2e%2e/%2e%2e/etc/passwd", "/api/downloads/%252e%252e/x",
                     "/WP-LOGIN.PHP", "/cgi-bin/test"):
            self.assertTrue(trampas.es_trampa(ruta), ruta)

    def test_rutas_reales_no_son_trampa(self):
        for ruta in ("/", "/ping", "/health", "/api/restaurants", "/api/chat",
                     "/api/chat/conversaciones", "/api/admin/comercios", "/api/downloads",
                     "/api/downloads/csv/restaurants.csv", "/api/stats", "/api/usuarios/2/chats",
                     "/docs", "/openapi.json", "/robots.txt", "/favicon.ico", ""):
            self.assertFalse(trampas.es_trampa(ruta), ruta)


class BloqueosAcotados(unittest.TestCase):
    def test_bloquea_y_vence(self):
        b = trampas.Bloqueos(duracion_seg=100)
        self.assertEqual(b.segundos_restantes("1.1.1.1", ahora=0), 0)
        b.bloquear("1.1.1.1", ahora=0)
        self.assertGreater(b.segundos_restantes("1.1.1.1", ahora=50), 0)
        self.assertEqual(b.segundos_restantes("1.1.1.1", ahora=101), 0)
        self.assertEqual(b.segundos_restantes("2.2.2.2", ahora=50), 0)

    def test_memoria_no_crece_sin_limite(self):
        b = trampas.Bloqueos(duracion_seg=1000, max_ips=100)
        for i in range(5000):
            b.bloquear("10.0.%d.%d" % (i // 250, i % 250), ahora=float(i) / 100)
        self.assertLessEqual(b.cantidad(), 100)
        # la IP más reciente sigue bloqueada
        self.assertGreater(b.segundos_restantes("10.0.19.249", ahora=50.0), 0)


@unittest.skipUnless(DISPONIBLE, MOTIVO)
class Integracion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = TestClient(main.app)

    def setUp(self):
        os.environ.pop("TRAMPAS_ACTIVAS", None)
        main._bloqueos_trampas = trampas.Bloqueos(duracion_seg=900)
        main._limitador_general = diseno.LimitadorTasa(100000, 60)

    def tearDown(self):
        os.environ.pop("TRAMPAS_ACTIVAS", None)

    def test_trampa_responde_404_igual_a_una_ruta_inexistente(self):
        normal = self.c.get("/api/no-existe-esta-ruta")
        with self.assertLogs("gastronomia", level="WARNING") as cap:
            trampa = self.c.get("/api/backend/.env")
        self.assertEqual(trampa.status_code, 404)
        self.assertEqual(trampa.json(), normal.json())
        self.assertTrue(any("TRAMPA" in linea and "testclient" in linea for linea in cap.output), cap.output)

    def test_ip_queda_bloqueada_en_la_api_pero_no_en_ping_ni_health(self):
        self.c.get("/wp-login.php")
        r = self.c.get("/api/stats")
        self.assertEqual(r.status_code, 429)
        self.assertIn("retry-after", r.headers)
        self.assertEqual(self.c.get("/ping").status_code, 200)

    def test_sin_trampa_no_hay_bloqueo(self):
        # limit=0 falla por validación (422) antes de tocar la base: sirve para probar sin PostgreSQL
        self.assertEqual(self.c.get("/api/restaurants?limit=0").status_code, 422)

    def test_ruta_de_admin_real_sigue_pidiendo_sesion(self):
        r = self.c.get("/api/admin/comercios")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(main._bloqueos_trampas.cantidad(), 0)  # no fue trampa

    def test_se_apaga_con_la_variable(self):
        os.environ["TRAMPAS_ACTIVAS"] = "0"
        self.assertEqual(self.c.get("/api/backend/.env").status_code, 404)
        self.assertEqual(main._bloqueos_trampas.cantidad(), 0)


if __name__ == "__main__":
    unittest.main()
