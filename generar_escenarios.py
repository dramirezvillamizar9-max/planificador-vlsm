"""
Genera las configuraciones de los 4 escenarios de validación en
escenarios/configs/escN/ (sin IA, con el extractor por reglas).
Uso:  python generar_escenarios.py
"""
import csv
import os

from core.extractor_reglas import extraer_por_reglas
from core.ios import generar_todas
from core.modelo import normalizar
from core.plan import construir_plan

ESCENARIOS = [
    "Sede principal con 120 hosts, dos sucursales de 50 y 20, enlaces seriales con PPP, OSPF en área 0. Red 192.168.10.0/24",
    "Sede principal con 200 hosts, sucursal norte con 100, sucursal sur con 60 y sucursal este con 25. EIGRP AS 100, encapsulamiento HDLC, red 172.16.0.0/22",
    "Tres sedes en anillo: sede principal con 500 hosts, sede norte con 250 y sede sur con 100. OSPF área 0, red 10.10.0.0/16, enlaces seriales PPP",
    "Sede Pamplona con 60 hosts, sede Cúcuta con 28, sede Ocaña con 12 y sede Tibú con 5. PPP con autenticación CHAP, OSPF área 0, red 192.168.50.0/24",
]

base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "escenarios", "configs")
for n, texto in enumerate(ESCENARIOS, 1):
    req, errores, _ = normalizar(extraer_por_reglas(texto))
    assert not errores, errores
    plan = construir_plan(req)
    carpeta = os.path.join(base, f"esc{n}")
    os.makedirs(carpeta, exist_ok=True)
    with open(os.path.join(carpeta, "descripcion.txt"), "w", encoding="utf-8") as f:
        f.write(texto + "\n")
    for h, cfg in generar_todas(plan, req).items():
        with open(os.path.join(carpeta, f"{h}.txt"), "w", encoding="utf-8") as f:
            f.write(cfg)
    with open(os.path.join(carpeta, "tabla_direccionamiento.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(plan["tabla"][0]))
        w.writeheader()
        w.writerows(plan["tabla"])
    print(f"esc{n}: {', '.join(r['hostname'] for r in plan['routers'].values())}")
