"""
GastronomIA - Rutas trampa (honeypot liviano).

Ninguna persona real visita /.env, /wp-login.php o /api/downloads/../../etc/passwd: esos
pedidos son de bots que rastrean servidores buscando claves y paneles. Cuando uno toca una
trampa:
  1. se anota un aviso en el log con la IP real (palabra clave para buscar en Render: TRAMPA),
  2. la IP queda bloqueada unos minutos (429) para todo lo que sea /api/,
  3. la respuesta es un 404 idéntico al de cualquier ruta que no existe: el bot no se entera
     de que cayó en una trampa.

Importante:
- Nunca se devuelve contenido falso ni se ejecuta nada: es solo detectar y frenar.
- Las rutas reales de la app no están en la lista (por ejemplo /api/admin/comercios es real y
  se protege con sesión).
- /ping y /health nunca se bloquean, para no romper los monitores.
- La memoria está acotada: aunque lleguen miles de IPs distintas no crece sin límite.
- Se apaga con TRAMPAS_ACTIVAS=0 y el bloqueo dura TRAMPAS_BLOQUEO_SEG (900 s por defecto).
"""
import os
import threading
import time
from typing import Dict, Optional
from urllib.parse import unquote

# Fragmentos que, si aparecen en la ruta (en minúsculas y ya decodificada), delatan a un bot.
_FRAGMENTOS = (
    "/.env",
    "/.git",
    "/.aws",
    "/.ssh",
    "/.ds_store",
    "/wp-admin",
    "/wp-login",
    "/wp-content",
    "/wp-includes",
    "/xmlrpc.php",
    "/phpmyadmin",
    "/pma/",
    "/cgi-bin",
    "/etc/passwd",
    "/boot.ini",
    "/vendor/phpunit",
    "/actuator",
    "/backend/main.py",
    "/backend/.env",
    "../",
    "..\\",
)

# Rutas exactas (sin fragmentos) que ningún usuario de la app visita.
_EXACTAS = frozenset({
    "/admin", "/admin/", "/administrator", "/login.php", "/config.php", "/shell.php",
    "/backup.sql", "/dump.sql", "/database.sql", "/id_rsa", "/server-status",
})

# Estas rutas son de la app o de los monitores: nunca se bloquea una IP por pedirlas.
_PERMITIDAS = ("/ping", "/health")


def _normalizar(ruta: str) -> str:
    """Decodifica %2e%2e%2f y similares (dos veces: hay bots que codifican doble)."""
    r = ruta
    for _ in range(2):
        r = unquote(r)
    return r.lower()


def es_trampa(ruta: str) -> bool:
    """True si la ruta pedida es una de las que solo piden los bots."""
    if not ruta:
        return False
    r = _normalizar(ruta)
    if r in _PERMITIDAS:
        return False
    if r in _EXACTAS:
        return True
    return any(f in r for f in _FRAGMENTOS)


class Bloqueos:
    """IPs bloqueadas por un rato. Acotado en memoria y seguro entre hilos."""

    def __init__(self, duracion_seg: float = 900.0, max_ips: int = 5000):
        self.duracion = duracion_seg
        self.max_ips = max_ips
        self._hasta: Dict[str, float] = {}
        self._lock = threading.Lock()

    def bloquear(self, ip: str, ahora: Optional[float] = None) -> None:
        ahora = time.monotonic() if ahora is None else ahora
        with self._lock:
            if len(self._hasta) >= self.max_ips:
                self._hasta = {k: v for k, v in self._hasta.items() if v > ahora}
                if len(self._hasta) >= self.max_ips:
                    # Todas siguen vigentes: se olvidan las que vencen antes.
                    sobran = len(self._hasta) - int(self.max_ips * 0.9)
                    for k in sorted(self._hasta, key=self._hasta.get)[:sobran]:
                        del self._hasta[k]
            self._hasta[ip] = ahora + self.duracion

    def segundos_restantes(self, ip: str, ahora: Optional[float] = None) -> int:
        ahora = time.monotonic() if ahora is None else ahora
        with self._lock:
            hasta = self._hasta.get(ip)
            if hasta is None:
                return 0
            if hasta <= ahora:
                del self._hasta[ip]
                return 0
            return int(hasta - ahora) + 1

    def cantidad(self) -> int:
        with self._lock:
            return len(self._hasta)


def activas() -> bool:
    return os.getenv("TRAMPAS_ACTIVAS", "1").strip().lower() not in ("0", "false", "no", "")


def duracion_bloqueo() -> float:
    try:
        return max(60.0, float(os.getenv("TRAMPAS_BLOQUEO_SEG", "900")))
    except ValueError:
        return 900.0
