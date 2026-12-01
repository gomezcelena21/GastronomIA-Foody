#!/bin/sh
# Espera a que PostgreSQL/PostGIS acepte conexiones y arranca la API.
# Sirve tanto para el PostGIS del compose como para Neon/Supabase.
set -e

python - <<'PY'
import os
import time

url = os.environ.get("DATABASE_URL")
if url:
    try:
        import psycopg2
    except Exception as e:
        print("No pude importar psycopg2:", e, flush=True)
    else:
        for intento in range(1, 61):
            try:
                psycopg2.connect(url, connect_timeout=3).close()
                print("Base de datos disponible.", flush=True)
                break
            except Exception as e:
                print("Esperando la base (%d/60): %s" % (intento, e), flush=True)
                time.sleep(2)
        else:
            print("La base no respondió; arranco igual (el healthcheck fallará).", flush=True)
PY

# FORWARDED_ALLOW_IPS: de qué IPs se acepta la cabecera X-Forwarded-For (la IP real del visitante).
# NO usar "*": así uvicorn toma el primer valor de la cabecera, que lo escribe el cliente, y cualquiera
# puede inventarse IPs para saltarse el cupo de invitados.
# Por defecto se confía en las redes privadas (el balanceador de Render y la red de Docker) y en
# Cloudflare: Render hace pasar todo el tráfico de *.onrender.com por Cloudflare, así que sin sus rangos
# uvicorn se quedaba con la IP del nodo de Cloudflare y no con la del visitante (visto en los logs del
# 1/12/2026). Eso hacía que gente sin relación compartiera el cupo de invitados y el límite por IP.
# uvicorn recorre X-Forwarded-For de derecha a izquierda, salta los proxies de confianza y se queda con
# la primera IP que no lo es: la que agregó Cloudflare, que el cliente no puede falsear.
# En docker-compose.yml se restringe aún más (solo Caddy).
# Rangos oficiales: https://www.cloudflare.com/ips-v4 y https://www.cloudflare.com/ips-v6 (revisados el 1/12/2026).
PROXIES_PRIVADOS="10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,127.0.0.1"
CLOUDFLARE="173.245.48.0/20,103.21.244.0/22,103.22.200.0/22,103.31.4.0/22,141.101.64.0/18,108.162.192.0/18,190.93.240.0/20,188.114.96.0/20,197.234.240.0/22,198.41.128.0/17,162.158.0.0/15,104.16.0.0/13,104.24.0.0/14,172.64.0.0/13,131.0.72.0/22,2400:cb00::/32,2606:4700::/32,2803:f800::/32,2405:b500::/32,2405:8100::/32,2a06:98c0::/29,2c0f:f248::/32"
exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}" --no-server-header --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-$PROXIES_PRIVADOS,$CLOUDFLARE}"
