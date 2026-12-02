"""Prueba de carga de FleetFlow AI con datos FICTICIOS.

Simula N conductores que envían su GPS en lotes y P personas que miran el mapa y el tablero, durante D segundos.
Entrada: el JSON que imprime `manage.py preparar_prueba_carga`. Salida: tiempos p50/p95/p99 y errores por ruta.

    python docs/herramientas/prueba_carga.py carga.json --url https://localhost --segundos 300 --sin-verificar-tls

--sin-verificar-tls solo para la copia local con certificado de prueba; nunca contra el servidor real.
"""

import argparse
import json
import random
import statistics
import threading
import time
import uuid
from collections import defaultdict
from datetime import UTC, datetime

import requests
import urllib3

LOCK = threading.Lock()
TIMES: dict[str, list[float]] = defaultdict(list)
CODES: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))


def record(name, started, status):
    with LOCK:
        TIMES[name].append((time.perf_counter() - started) * 1000)
        CODES[name][status] += 1


def call(session, name, method, url, **kw):
    t = time.perf_counter()
    try:
        r = session.request(method, url, timeout=30, **kw)
        record(name, t, r.status_code)
        return r
    except requests.RequestException:
        record(name, t, 0)  # 0 = sin respuesta (tiempo agotado o conexión rechazada)
        return None


def driver(base, tenant, d, stop, every, per_batch, verify):
    s = requests.Session()
    s.verify = verify
    s.headers.update({"Authorization": f"Bearer {d['token']}", "X-Tenant-ID": tenant})
    # Punto de partida inventado dentro del Valle de Aburrá; no corresponde a ninguna persona real.
    lat, lon = 6.20 + random.uniform(-0.08, 0.08), -75.57 + random.uniform(-0.05, 0.05)
    time.sleep(random.uniform(0, every))  # que no lleguen todos al mismo segundo
    while not stop.is_set():
        points = []
        for _ in range(per_batch):
            lat += random.uniform(-0.0004, 0.0004)
            lon += random.uniform(-0.0004, 0.0004)
            points.append({
                "id": str(uuid.uuid4()), "service_id": d["service_id"], "lat": round(lat, 6), "lon": round(lon, 6),
                "accuracy": 8, "speed_kmh": round(random.uniform(20, 60), 1), "heading": None,
                "captured_at": datetime.now(UTC).isoformat(),
            })  # fmt: skip
        r = call(s, "POST tracking/batch", "POST", f"{base}/api/v1/tracking/batch", json={"device_id": d["device_id"], "points": points})
        if r is not None and r.status_code == 200 and r.json().get("accepted", 0) != per_batch:
            record("lote con puntos no aceptados", time.perf_counter(), 299)
        stop.wait(every)


def viewer(base, tenant, token, stop, every, verify):
    s = requests.Session()
    s.verify = verify
    s.headers.update({"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant})
    time.sleep(random.uniform(0, every))
    while not stop.is_set():
        call(s, "GET tracking/latest", "GET", f"{base}/api/v1/tracking/latest")
        if random.random() < 0.3:
            call(s, "GET dashboard", "GET", f"{base}/api/v1/dashboard")
        stop.wait(every)


def pct(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, int(round(p / 100 * (len(values) - 1))))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("datos")
    ap.add_argument("--url", required=True)
    ap.add_argument("--segundos", type=int, default=300)
    ap.add_argument("--cada", type=float, default=15, help="segundos entre lotes de cada conductor")
    ap.add_argument("--puntos", type=int, default=5, help="posiciones por lote")
    ap.add_argument("--personas", type=int, default=10, help="personas mirando el mapa")
    ap.add_argument("--sin-verificar-tls", action="store_true")
    a = ap.parse_args()
    verify = not a.sin_verificar_tls
    if not verify:
        urllib3.disable_warnings()
    data = json.load(open(a.datos, encoding="utf-8"))
    base, tenant = a.url.rstrip("/"), data["tenant_id"]
    stop = threading.Event()
    threads = [threading.Thread(target=driver, args=(base, tenant, d, stop, a.cada, a.puntos, verify)) for d in data["drivers"]]
    threads += [threading.Thread(target=viewer, args=(base, tenant, data["owner_token"], stop, 3, verify)) for _ in range(a.personas)]
    started = time.time()
    for t in threads:
        t.start()
    time.sleep(a.segundos)
    stop.set()
    for t in threads:
        t.join()
    elapsed = time.time() - started
    total = sum(len(v) for k, v in TIMES.items() if not k.startswith("lote"))
    print(
        f"Duración {elapsed:.0f} s | {len(data['drivers'])} conductores | {a.personas} personas | {total} solicitudes | {total / elapsed:.1f} por segundo"
    )
    print(f"{'ruta':28} {'n':>6} {'p50 ms':>8} {'p95 ms':>8} {'p99 ms':>8} {'máx ms':>8}  códigos")
    for name in sorted(TIMES):
        v = TIMES[name]
        codes = ", ".join(f"{c}: {n}" for c, n in sorted(CODES[name].items()))
        if name.startswith("lote"):
            print(f"{name:28} {len(v):>6}  {codes}")
            continue
        print(f"{name:28} {len(v):>6} {pct(v, 50):>8.0f} {pct(v, 95):>8.0f} {pct(v, 99):>8.0f} {max(v):>8.0f}  {codes}")
    errors = sum(n for name in CODES for c, n in CODES[name].items() if c == 0 or c >= 400)
    print(
        f"Errores: {errors} ({errors / max(total, 1):.2%}); media general {statistics.mean([x for v in TIMES.values() for x in v]):.0f} ms"
    )


if __name__ == "__main__":
    main()
