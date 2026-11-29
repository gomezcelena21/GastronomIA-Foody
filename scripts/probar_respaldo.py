"""
Prueba local del respaldo de IA (Groq por defecto), sin Render y sin la base de datos.

Llama a respaldo_ia.conversar con un mensaje y DATOS DE EJEMPLO (dos locales inventados de Córdoba que
viven solo en este script) y muestra si respondió, cuánto tardó y si la respuesta pasa
diseno.validar_respuesta_ia. No se conecta a ninguna base ni escribe nada.

La clave se lee de un archivo .env que NO se sube a git (por defecto backend/.env; *.env y **/.env
están en .gitignore). Solo se toman las variables RESPALDO_*. La clave nunca se imprime.

Uso, desde la carpeta del repo:
    python scripts/probar_respaldo.py
    python scripts/probar_respaldo.py --env ruta/a/otro.env
    python scripts/probar_respaldo.py --mensaje "pizzería vegana en Córdoba"

El archivo .env necesita al menos:
    RESPALDO_API_KEY=gsk_...
Opcionales: RESPALDO_URL, RESPALDO_MODELO, RESPALDO_TIMEOUT.

Gasta de 1 a 5 pedidos de la cuota del proveedor. Sale con código 0 si respondió y pasó la validación.
"""
import argparse
import json
import logging
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "backend"))

VARIABLES = ("RESPALDO_API_KEY", "RESPALDO_URL", "RESPALDO_MODELO", "RESPALDO_TIMEOUT")
MENSAJE_POR_DEFECTO = "Opciones sin TACC en Córdoba"

# Datos de ejemplo: no son locales reales ni salen de la base.
LOCALES_EJEMPLO = [
    {"restaurant_id": 900001, "name": "Bodegón de Prueba", "province": "Córdoba", "city": "Córdoba",
     "neighborhood": "Nueva Córdoba", "address": "Av. de Ejemplo 123", "phone": "+54 351 555 0101 x2",
     "cuisine_type": ["argentina"], "source_name": "Datos de ejemplo",
     "features": {"has_gluten_free_options": True, "has_vegetarian_options": True}},
    {"restaurant_id": 900002, "name": "Pizzería Demo", "province": "Córdoba", "city": "Córdoba",
     "neighborhood": "Güemes", "address": "Calle Falsa 456", "phone": "0351 555-0202; 0351 555-0203",
     "cuisine_type": ["pizzeria"], "source_name": "Datos de ejemplo",
     "features": {"has_gluten_free_options": True}},
]


def leer_env(ruta: Path) -> dict:
    """Solo las variables RESPALDO_* del archivo. No toca el resto del entorno."""
    valores = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        clave = clave.strip()
        if clave.startswith("export "):
            clave = clave[len("export "):].strip()
        if clave in VARIABLES:
            valores[clave] = valor.strip().strip('"').strip("'")
    return valores


def _sin_clave(texto: str, clave: str) -> str:
    """Por las dudas: si la clave apareciera en algún texto (un error, por ejemplo), se tapa."""
    return texto.replace(clave, "***") if clave else texto


def main(argv=None) -> int:
    for flujo in (sys.stdout, sys.stderr):      # Windows: sin esto, los acentos salen rotos en la terminal
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Prueba local del respaldo de IA (sin Render ni base de datos).")
    p.add_argument("--env", default=str(RAIZ / "backend" / ".env"), help="archivo .env con RESPALDO_API_KEY")
    p.add_argument("--mensaje", default=MENSAJE_POR_DEFECTO)
    args = p.parse_args(argv)

    ruta = Path(args.env)
    if not ruta.is_file():
        print("No encontré el archivo %s. Creálo con una línea RESPALDO_API_KEY=... (no se sube a git)." % ruta)
        return 2
    valores = leer_env(ruta)
    clave = valores.get("RESPALDO_API_KEY", "")
    for var in VARIABLES:                       # el archivo manda: nada de variables viejas del entorno
        os.environ.pop(var, None)
    os.environ.update(valores)

    def mostrar(texto: str = "") -> None:
        print(_sin_clave(str(texto), clave))

    logging.basicConfig(level=logging.WARNING, format="  [log] %(message)s")
    import diseno
    import respaldo_ia

    config = respaldo_ia._config()
    mostrar("Archivo:   %s" % ruta)
    mostrar("Clave:     %s" % ("configurada" if config["clave"] else "FALTA o no es válida"))
    mostrar("Proveedor: %s   modelo: %s   timeout: %.0f s" % (
        urlparse(config["url"]).netloc or config["url"], config["modelo"], config["timeout"]))
    if not respaldo_ia.configurado():
        mostrar("\nEl respaldo no está configurado: falta RESPALDO_API_KEY en %s (o RESPALDO_URL no es https)." % ruta)
        return 2

    herramientas = []

    def ejecutar(nombre: str, argumentos: dict):
        herramientas.append((nombre, argumentos))
        if nombre == "buscar_restaurantes":
            resultado = {"total": len(LOCALES_EJEMPLO), "restaurants": LOCALES_EJEMPLO}
        else:
            resultado = {"error": "En esta prueba solo hay datos de ejemplo para buscar_restaurantes."}
        return diseno.compactar_para_ia(resultado)

    mostrar("Mensaje:   %s\n" % args.mensaje)
    inicio = time.monotonic()
    try:
        texto = respaldo_ia.conversar(args.mensaje, [], ejecutar)
        error = None
    except respaldo_ia.RespaldoNoDisponible as e:
        texto, error = None, str(e)
    segundos = time.monotonic() - inicio

    for nombre, argumentos in herramientas:
        mostrar("Herramienta pedida: %s %s" % (nombre, json.dumps(argumentos, ensure_ascii=False)))
    mostrar("Respondió: %s" % ("sí" if texto else "NO"))
    mostrar("Tardó:     %.2f s" % segundos)
    if error:
        mostrar("Motivo:    %s" % error)
        return 1

    # Se valida contra lo que el modelo recibió (si no pidió la búsqueda, no recibió ningún local).
    resultados = LOCALES_EJEMPLO if any(n == "buscar_restaurantes" for n, _ in herramientas) else []
    ok, problemas = diseno.validar_respuesta_ia(texto, resultados)
    mostrar("Validación: %s" % ("pasa" if ok else "NO pasa"))
    for problema in problemas:
        mostrar("   - %s" % problema)
    mostrar("\n--- respuesta del respaldo (tal cual) ---\n%s" % texto)
    if ok:
        # Lo mismo que hace el orquestador en producción antes de mostrarla.
        final = diseno.corregir_datos_inventados(diseno.corregir_redaccion_ia(texto), resultados)
        if resultados:
            sin_tacc = any(a.get("requiere_sin_tacc") for n, a in herramientas if n == "buscar_restaurantes") \
                or bool(diseno.interpretar_consulta_local(args.mensaje).get("requiere_sin_tacc"))
            final = diseno.agregar_nota_verificacion(final, sin_tacc)
        mostrar("\n--- como la vería la persona en el chat ---\n%s" % final)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
