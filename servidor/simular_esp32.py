"""Simula vários ESP32 enviando temperaturas (para testar sem o hardware).

Uso:  python simular_esp32.py [URL] [CHAVE]
Ex.:  python simular_esp32.py http://localhost:5000 troque-esta-chave
"""
import math
import random
import sys
import time

import requests

URL = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:5000").rstrip("/")
CHAVE = sys.argv[2] if len(sys.argv) > 2 else "troque-esta-chave"

DISPOSITIVOS = [
    ("simulado-01", "Sala de servidores", 24.0),
    ("simulado-02", "Laboratório", 27.5),
    ("simulado-03", "Câmara fria", 4.0),
]

t0 = time.time()
print("Enviando leituras simuladas a cada 5 s (Ctrl+C para parar)")
while True:
    for disp_id, nome, base in DISPOSITIVOS:
        temp = base + 1.5 * math.sin((time.time() - t0) / 60) + random.uniform(-0.2, 0.2)
        r = requests.post(
            f"{URL}/api/leituras",
            headers={"X-API-Key": CHAVE},
            json={"id": disp_id, "nome": nome, "temperatura": round(temp, 2)},
            timeout=5,
        )
        print(f"{nome}: {temp:.2f} °C -> HTTP {r.status_code}")
    time.sleep(5)
