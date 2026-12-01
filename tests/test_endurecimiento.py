"""
Endurecimiento contra bots y abuso (diciembre 2026). No necesitan PostgreSQL.
    python -m unittest tests.test_endurecimiento -v

- Límite general de pedidos por IP en toda la API.
- Tope de tamaño del cuerpo (413), aunque Content-Length mienta o venga en pedazos.
- Parámetros de búsqueda con largo y rangos acotados.
- Caché de las respuestas agregadas (estadísticas, rubros, provincias).
- Limitador con memoria acotada aunque lleguen miles de IPs a la vez.
- Sentry 3 arranca con la recolección de datos personales apagada.
"""
import os
import sys
import unittest

RAIZ = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(RAIZ, "backend"))
os.environ.setdefault("DATABASE_URL", "postgresql://postgres:x@localhost:5432/gastro_ia")

try:
    from fastapi.testclient import TestClient
    import main
    import diseno
    DISPONIBLE, MOTIVO = True, ""
except Exception as e:  # dependencias sin instalar
    DISPONIBLE, MOTIVO = False, "Faltan dependencias: %s" % e


@unittest.skipUnless(DISPONIBLE, MOTIVO)
class Endurecimiento(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = TestClient(main.app)

    def setUp(self):
        main._limitador_general = diseno.LimitadorTasa(100000, 60)
        main._limitador_chat = diseno.LimitadorTasa(20, 60)

    def tearDown(self):
        main._limitador_general = diseno.LimitadorTasa(100000, 60)

    # --- límite general por IP
    def test_limite_general_por_ip_devuelve_429_con_retry_after(self):
        main._limitador_general = diseno.LimitadorTasa(3, 60)
        estados = [self.c.get("/api/restaurants?limit=0").status_code for _ in range(4)]
        self.assertEqual(estados[:3], [422, 422, 422])      # pasan el límite (y fallan por el parámetro)
        r = self.c.get("/api/restaurants?limit=0")
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.headers.get("retry-after"), "60")

    def test_ping_no_cuenta_para_el_limite(self):
        main._limitador_general = diseno.LimitadorTasa(1, 60)
        for _ in range(5):
            self.assertEqual(self.c.get("/ping").status_code, 200)

    def test_preflight_cors_no_cuenta_para_el_limite(self):
        main._limitador_general = diseno.LimitadorTasa(1, 60)
        for _ in range(3):
            r = self.c.options("/api/chat", headers={"Origin": "http://localhost:5173",
                                                     "Access-Control-Request-Method": "POST"})
            self.assertNotEqual(r.status_code, 429)

    # --- tamaño del cuerpo
    def test_cuerpo_gigante_es_413(self):
        r = self.c.post("/api/chat", content=b"x" * (main.MAX_CUERPO_BYTES + 1),
                        headers={"Content-Type": "application/json"})
        self.assertEqual(r.status_code, 413)

    def test_cuerpo_gigante_en_pedazos_sin_content_length_es_413(self):
        def pedazos():
            for _ in range(10):
                yield b"x" * (main.MAX_CUERPO_BYTES // 4)
        r = self.c.post("/api/chat", content=pedazos(), headers={"Content-Type": "application/json"})
        self.assertEqual(r.status_code, 413)

    def test_cuerpo_normal_pasa(self):
        r = self.c.post("/api/chat", json={"message": "", "session_id": "ok"})
        self.assertEqual(r.status_code, 422)                 # llega a la validación normal

    # --- parámetros acotados
    def test_parametros_de_busqueda_largos_o_fuera_de_rango_son_422(self):
        for q in ("search=" + "a" * 101, "city=" + "b" * 101, "lat=91&lon=0", "lat=0&lon=181",
                  "lat=0&lon=0&radius_km=nan", "lat=0&lon=0&radius_km=inf", "lat=0&lon=0&radius_km=-1"):
            with self.subTest(q=q[:30]):
                self.assertEqual(self.c.get("/api/restaurants?" + q).status_code, 422)
        self.assertEqual(self.c.get("/api/restaurants/nearby?lat=100&lon=0").status_code, 422)

    # --- caché de agregados
    def test_cache_de_agregados_no_recalcula(self):
        llamadas = []
        anterior = main._CACHE_AGREGADOS_SEG
        main._CACHE_AGREGADOS_SEG = 600
        main._cache_agregados.pop("prueba", None)
        try:
            for _ in range(3):
                self.assertEqual(main._cacheado("prueba", lambda: llamadas.append(1) or {"ok": 1}), {"ok": 1})
            self.assertEqual(len(llamadas), 1)
        finally:
            main._CACHE_AGREGADOS_SEG = anterior
            main._cache_agregados.pop("prueba", None)

    def test_cache_se_puede_apagar(self):
        llamadas = []
        anterior = main._CACHE_AGREGADOS_SEG
        main._CACHE_AGREGADOS_SEG = 0
        try:
            for _ in range(3):
                main._cacheado("prueba", lambda: llamadas.append(1))
            self.assertEqual(len(llamadas), 3)
        finally:
            main._CACHE_AGREGADOS_SEG = anterior

    # --- Sentry 3
    def test_sentry_arranca_con_la_recoleccion_de_datos_apagada(self):
        try:
            import sentry_sdk
        except ImportError:
            self.skipTest("sentry-sdk no instalado")
        dc = main.SENTRY_DATA_COLLECTION
        self.assertIs(dc["user_info"], False)
        self.assertEqual(dc["http_bodies"], [])
        self.assertEqual(dc["gen_ai"], {"inputs": False, "outputs": False})
        anterior = os.environ.get("SENTRY_DSN")
        os.environ["SENTRY_DSN"] = "https://abc@o1.ingest.sentry.io/1"
        try:
            with self.assertLogs("gastronomia", level="INFO") as logs:
                main._iniciar_sentry()
            self.assertTrue(any("Sentry configurado" in l for l in logs.output), logs.output)
            opciones = sentry_sdk.get_client().options
            self.assertIs(opciones["data_collection"]["user_info"], False)
            self.assertEqual(opciones["data_collection"]["http_bodies"], [])
        finally:
            sentry_sdk.init(dsn=None)
            if anterior is None:
                os.environ.pop("SENTRY_DSN", None)
            else:
                os.environ["SENTRY_DSN"] = anterior


@unittest.skipUnless(DISPONIBLE, MOTIVO)
class LimitadorConMemoriaAcotada(unittest.TestCase):
    def test_miles_de_ips_en_la_misma_ventana_no_crecen_sin_limite(self):
        lim = diseno.LimitadorTasa(5, 60, max_claves=1000)
        for i in range(20000):
            lim.permitir("ip-%d" % i, ahora=1.0)          # todas dentro de la ventana: ninguna vence
        self.assertLessEqual(len(lim._eventos), 1001)

    def test_la_ip_activa_sigue_limitada(self):
        lim = diseno.LimitadorTasa(2, 60, max_claves=10)
        self.assertTrue(lim.permitir("atacante", ahora=0.0))
        self.assertTrue(lim.permitir("atacante", ahora=0.0))
        self.assertFalse(lim.permitir("atacante", ahora=0.1))


if __name__ == "__main__":
    unittest.main()
