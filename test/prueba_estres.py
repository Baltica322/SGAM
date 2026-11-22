import time
import math
import statistics
from getpass import getpass
from urllib.request import Request, urlopen
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError

URL = input("URL del módulo: ").strip()
SESSION_ID = getpass("Session ID: ")
TOTAL = int(input("Total de solicitudes: "))
CONCURRENCIA = int(input("Concurrencia: "))


def solicitud(_):
    inicio = time.perf_counter()

    try:
        request = Request(
            URL,
            headers={
                "Cookie": f"sessionid={SESSION_ID}"
            }
        )

        with urlopen(request, timeout=10) as respuesta:
            respuesta.read()
            codigo = (
                respuesta.status
                if respuesta.geturl() == URL
                else 302
            )

    except HTTPError as error:
        codigo = error.code
        print(f"Error HTTP: {error.code}")

    except Exception as error:
        codigo = 0
        print(f"Error de conexión: {type(error).__name__}: {error}")
    
    duracion = time.perf_counter() - inicio

    return codigo, duracion


inicio_prueba = time.perf_counter()

with ThreadPoolExecutor(max_workers=CONCURRENCIA) as executor:
    resultados = list(executor.map(solicitud, range(TOTAL)))

duracion_total = time.perf_counter() - inicio_prueba

tiempos = sorted(t for _, t in resultados)

exitosas = sum(1 for c, _ in resultados if c == 200)
fallidas = TOTAL - exitosas

p95 = tiempos[math.ceil(len(tiempos) * 0.95) - 1]

print("\n========== RESULTADOS ==========")
print(f"Solicitudes totales: {TOTAL}")
print(f"Concurrencia: {CONCURRENCIA}")
print(f"Exitosas: {exitosas}")
print(f"Fallidas: {fallidas}")
print(f"Tasa de éxito: {exitosas / TOTAL * 100:.2f}%")
print(f"Duración total: {duracion_total:.3f} s")
print(f"Latencia promedio: {statistics.mean(tiempos):.3f} s")
print(f"Latencia mínima: {min(tiempos):.3f} s")
print(f"Latencia máxima: {max(tiempos):.3f} s")
print(f"Percentil 95: {p95:.3f} s")
print(f"Solicitudes/segundo: {TOTAL / duracion_total:.2f}")