"""Pruebas del núcleo determinista.  Ejecutar:  python -m pytest -q"""
import ipaddress
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.ancho_banda import elegir_clock_rate  # noqa: E402
from core.extractor_reglas import extraer_por_reglas  # noqa: E402
from core.ios import generar_todas  # noqa: E402
from core.modelo import normalizar  # noqa: E402
from core.plan import construir_plan  # noqa: E402
from core.vlsm import ErrorVLSM, calcular_vlsm, operaciones_and_or, prefijo_para_hosts  # noqa: E402


def _plan(texto):
    req, errores, _ = normalizar(extraer_por_reglas(texto))
    assert not errores, errores
    return req, construir_plan(req)


def test_prefijo_para_hosts():
    assert prefijo_para_hosts(2) == 30
    assert prefijo_para_hosts(6) == 29
    assert prefijo_para_hosts(62) == 26
    assert prefijo_para_hosts(63) == 25
    assert prefijo_para_hosts(126) == 25
    assert prefijo_para_hosts(127) == 24
    assert prefijo_para_hosts(510) == 23


def test_escenario_enunciado():
    req, plan = _plan("Sede principal con 120 hosts, dos sucursales de 50 y 20, enlaces seriales con PPP, "
                      "OSPF en área 0. Red 192.168.10.0/24")
    redes = [f["cidr"] for f in plan["filas_vlsm"]]
    assert redes == ["192.168.10.0/25", "192.168.10.128/26", "192.168.10.192/27",
                     "192.168.10.224/30", "192.168.10.228/30"]
    assert req["enrutamiento"]["protocolo"] == "OSPF" and req["encapsulamiento"] == "PPP"
    assert len(req["enlaces"]) == 2


def test_eigrp_hdlc():
    req, plan = _plan("Sede principal con 200 hosts, sucursal norte con 100, sucursal sur con 60 y "
                      "sucursal este con 25. EIGRP AS 100, encapsulamiento HDLC, red 172.16.0.0/22")
    redes = {f["nombre"]: f["cidr"] for f in plan["filas_vlsm"]}
    assert redes["LAN-Principal"] == "172.16.0.0/24"
    assert redes["LAN-Norte"] == "172.16.1.0/25"
    assert redes["LAN-Sur"] == "172.16.1.128/26"
    assert redes["LAN-Este"] == "172.16.1.192/27"
    cfg = "\n".join(generar_todas(plan, req).values())
    assert "router eigrp 100" in cfg and "encapsulation hdlc" in cfg and "no auto-summary" in cfg


def test_anillo():
    req, plan = _plan("Tres sedes en anillo: sede principal con 500 hosts, sede norte con 250 y sede sur con 100. "
                      "OSPF área 0, red 10.10.0.0/16")
    assert len(req["enlaces"]) == 3
    assert plan["filas_vlsm"][0]["cidr"] == "10.10.0.0/23"


def test_enlace_respaldo_anillo():
    req, plan = _plan("Tres sedes en anillo: sede principal con 500 hosts, sede norte con 250 y sede sur con 100. "
                      "OSPF área 0, red 10.10.0.0/16")
    bw = {b["enlace"]: b for b in plan["ancho_banda"]}
    respaldo = [b for k, b in bw.items() if "respaldo" in k]
    assert len(respaldo) == 1
    assert respaldo[0]["clock_rate_bps"] >= 64000
    assert respaldo[0]["demanda_kbps"] == max(b["demanda_kbps"] for b in plan["ancho_banda"])


def test_sin_solapamientos_y_dentro_de_base():
    segs = [{"id": str(i), "nombre": str(i), "tipo": "LAN", "hosts": h} for i, h in enumerate([5, 300, 12, 60, 2, 1000])]
    segs += [{"id": f"w{i}", "nombre": f"w{i}", "tipo": "WAN", "hosts": 2} for i in range(5)]
    filas = calcular_vlsm("10.0.0.0/20", segs)
    redes = [ipaddress.IPv4Network(f["cidr"]) for f in filas]
    for i, a in enumerate(redes):
        assert a.subnet_of(ipaddress.IPv4Network("10.0.0.0/20"))
        for b in redes[i + 1:]:
            assert not a.overlaps(b)


def test_no_cabe():
    try:
        calcular_vlsm("192.168.1.0/24", [{"id": "a", "nombre": "a", "tipo": "LAN", "hosts": 300}])
    except ErrorVLSM:
        return
    raise AssertionError("debió fallar")


def test_p2p_31():
    filas = calcular_vlsm("10.0.0.0/29", [{"id": "w", "nombre": "w", "tipo": "WAN", "hosts": 2}], 31)
    assert filas[0]["cidr"] == "10.0.0.0/31" and filas[0]["primera"] == "10.0.0.0" and filas[0]["ultima"] == "10.0.0.1"


def test_extremos_wan_y_dce():
    req, plan = _plan("Sede principal con 120 hosts, sucursal norte con 50. Red 192.168.10.0/24")
    p = plan["routers"]["Principal"]["interfaces"]
    n = plan["routers"]["Norte"]["interfaces"]
    wan_p = [i for i in p if i["tipo"] == "WAN"][0]
    wan_n = [i for i in n if i["tipo"] == "WAN"][0]
    assert wan_p["ip"] == "192.168.10.193" and wan_n["ip"] == "192.168.10.194"
    assert wan_p["dce"] and not wan_n["dce"] and wan_p["clock_rate"]


def test_and_or():
    ops = operaciones_and_or("192.168.10.130", 26)
    assert ops["red (IP AND máscara)"][0] == "192.168.10.128"
    assert ops["broadcast (IP OR wildcard)"][0] == "192.168.10.191"


def test_clock_rate():
    assert elegir_clock_rate(100) == 125000
    assert elegir_clock_rate(1544) == 2000000
    assert elegir_clock_rate(99999) == 4000000


if __name__ == "__main__":
    for nombre, f in list(globals().items()):
        if nombre.startswith("test_"):
            f()
            print("OK", nombre)
