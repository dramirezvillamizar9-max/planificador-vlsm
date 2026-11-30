"""
Construye el plan completo a partir de los requisitos validados:
tabla VLSM, asignación de interfaces a cada router, tabla de direccionamiento
y estimación de ancho de banda. Todo determinista.

Supuesto de hardware (Packet Tracer): router Cisco 2911 con módulos HWIC-2T.
  - LAN y enlaces Ethernet: GigabitEthernet0/0, 0/1, 0/2
  - Seriales: Serial0/0/0, Serial0/0/1 (HWIC en ranura 0), Serial0/1/0, ...
"""
from .vlsm import calcular_vlsm
from .modelo import hostname_de
from .ancho_banda import demanda_por_enlace


def _serial(k: int) -> str:
    return f"Serial0/{k // 2}/{k % 2}"


def _gig(k: int) -> str:
    return f"GigabitEthernet0/{k}"


def construir_plan(req: dict, contar_gateway: bool = True, simultaneidad: float = 0.3,
                   sobrecarga: float = 0.2, kbps=None) -> dict:
    adv = []

    # 1. Segmentos para el VLSM
    segmentos = []
    for i, l in enumerate(req["lans"]):
        segmentos.append({"id": f"lan{i}", "nombre": l["nombre"], "tipo": "LAN",
                          "hosts": l["hosts"] + (1 if contar_gateway else 0),
                          "hosts_solicitados": l["hosts"]})
    for i, e in enumerate(req["enlaces"]):
        segmentos.append({"id": f"wan{i}", "nombre": f"WAN {e['a']}-{e['b']}", "tipo": "WAN", "hosts": 2})
    filas = calcular_vlsm(req["red_base"], segmentos, req["prefijo_p2p"])
    por_id = {f["id"]: f for f in filas}

    # 2. Ancho de banda (define el clock rate de los seriales)
    bw_enlaces, bw_sedes = demanda_por_enlace(req, simultaneidad, sobrecarga, kbps)

    # 3. Routers e interfaces
    routers = {}
    for n, s in enumerate(req["sedes"], start=1):
        rid = f"{n}.{n}.{n}.{n}" if n < 256 else f"10.255.{n // 256}.{n % 256}"
        routers[s["nombre"]] = {"hostname": hostname_de(s["nombre"]), "sede": s["nombre"],
                                "router_id": rid, "interfaces": [], "_gig": 0, "_ser": 0}

    for i, l in enumerate(req["lans"]):
        r = routers[l["sede"]]
        f = por_id[f"lan{i}"]
        r["interfaces"].append({"nombre": _gig(r["_gig"]), "tipo": "LAN", "descripcion": f"LAN {l['nombre']}",
                                "ip": f["primera"], "mascara": f["mascara"], "red": f["red"],
                                "wildcard": f["wildcard"], "prefijo": f["prefijo"], "lan": l["nombre"],
                                "ultima": f["ultima"]})
        r["_gig"] += 1

    for i, e in enumerate(req["enlaces"]):
        f = por_id[f"wan{i}"]
        bw = bw_enlaces[i]
        for lado, otro, ip, dce in ((e["a"], e["b"], f["primera"], True), (e["b"], e["a"], f["ultima"], False)):
            r = routers[lado]
            if e["medio"] == "serial":
                nombre = _serial(r["_ser"])
                r["_ser"] += 1
            else:
                nombre = _gig(r["_gig"])
                r["_gig"] += 1
            r["interfaces"].append({
                "nombre": nombre, "tipo": "WAN", "medio": e["medio"],
                "descripcion": f"WAN hacia {hostname_de(otro)}", "peer": hostname_de(otro),
                "ip": ip, "mascara": f["mascara"], "red": f["red"], "wildcard": f["wildcard"],
                "prefijo": f["prefijo"], "dce": dce and e["medio"] == "serial",
                "clock_rate": bw["clock_rate_bps"] if (dce and e["medio"] == "serial") else None,
                "bandwidth_kbps": (bw["clock_rate_bps"] // 1000) if e["medio"] == "serial" else None,
            })

    for r in routers.values():
        if r["_gig"] > 3:
            adv.append(f"{r['hostname']} necesita {r['_gig']} puertos Gigabit; el 2911 trae 3 "
                       f"(agregue un módulo o use un switch con subinterfaces).")
        if r["_ser"] > 8:
            adv.append(f"{r['hostname']} necesita {r['_ser']} seriales; el 2911 admite 4 HWIC-2T (8 puertos).")
        del r["_gig"], r["_ser"]

    # 4. Tabla de direccionamiento (formato de las prácticas de Cisco)
    tabla = []
    for r in routers.values():
        for it in r["interfaces"]:
            tabla.append({"Dispositivo": r["hostname"], "Interfaz": it["nombre"], "Dirección IP": it["ip"],
                          "Máscara": it["mascara"], "Gateway": "N/A"})
    for r in routers.values():
        for it in r["interfaces"]:
            if it["tipo"] == "LAN":
                tabla.append({"Dispositivo": f"PC-{it['lan']}", "Interfaz": "NIC", "Dirección IP": it["ultima"],
                              "Máscara": it["mascara"], "Gateway": it["ip"]})

    return {"filas_vlsm": filas, "routers": routers, "tabla": tabla,
            "ancho_banda": bw_enlaces, "demanda_sedes": bw_sedes, "advertencias": adv}
