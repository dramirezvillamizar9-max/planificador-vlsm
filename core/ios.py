"""
Generación de configuraciones Cisco IOS a partir del plan (plantillas
deterministas: la IA nunca escribe comandos).
Los scripts están pensados para pegarse en la CLI de Packet Tracer
desde el modo EXEC de usuario (Router>).
"""


def generar_config(router: dict, req: dict, clave_enable: str = "class",
                   clave_lineas: str = "cisco", clave_chap: str = "cisco123") -> str:
    h = router["hostname"]
    enr = req["enrutamiento"]
    enc = req["encapsulamiento"]
    chap = req.get("autenticacion_chap", False)
    L = []
    w = L.append

    w(f"! ===== Configuración de {h} (sede {router['sede']}) =====")
    w("! Generada por el Planificador VLSM. Pegar desde el modo Router>")
    w("enable")
    w("configure terminal")
    w(f"hostname {h}")
    w("no ip domain-lookup")
    w(f"enable secret {clave_enable}")
    w("service password-encryption")
    w("banner motd #Acceso solo para personal autorizado#")
    w("line console 0")
    w(f" password {clave_lineas}")
    w(" login")
    w(" logging synchronous")
    w(" exit")
    w("line vty 0 4")
    w(f" password {clave_lineas}")
    w(" login")
    w(" exit")

    wan_serial = [i for i in router["interfaces"] if i["tipo"] == "WAN" and i["medio"] == "serial"]
    if chap and enc == "PPP":
        w("! Autenticación PPP CHAP: un usuario por cada vecino (misma clave en ambos lados)")
        for p in sorted({i["peer"] for i in wan_serial}):
            w(f"username {p} password {clave_chap}")

    for it in router["interfaces"]:
        w("!")
        w(f"interface {it['nombre']}")
        w(f" description {it['descripcion']}")
        if it["tipo"] == "WAN" and it["medio"] == "serial":
            w(f" bandwidth {it['bandwidth_kbps']}")
            w(f" encapsulation {enc.lower()}")
            if chap and enc == "PPP":
                w(" ppp authentication chap")
            if it["dce"]:
                w(f" ! Este extremo debe ser el DCE del cable serial")
                w(f" clock rate {it['clock_rate']}")
        w(f" ip address {it['ip']} {it['mascara']}")
        w(" no shutdown")
        w(" exit")

    w("!")
    lan = [i for i in router["interfaces"] if i["tipo"] == "LAN"]
    if enr["protocolo"] == "OSPF":
        w(f"router ospf {enr['proceso']}")
        w(f" router-id {router['router_id']}")
        for it in router["interfaces"]:
            w(f" network {it['red']} {it['wildcard']} area {enr['area']}")
        for it in lan:
            w(f" passive-interface {it['nombre']}")
        w(" exit")
    else:
        w(f"router eigrp {enr['as']}")
        w(f" eigrp router-id {router['router_id']}")
        w(" no auto-summary")
        for it in router["interfaces"]:
            w(f" network {it['red']} {it['wildcard']}")
        for it in lan:
            w(f" passive-interface {it['nombre']}")
        w(" exit")

    w("end")
    w("write memory")
    return "\n".join(L) + "\n"


def generar_todas(plan: dict, req: dict, **claves) -> dict:
    return {r["hostname"]: generar_config(r, req, **claves) for r in plan["routers"].values()}


def comandos_verificacion(req: dict) -> str:
    p = req["enrutamiento"]["protocolo"]
    extra = ("show ip ospf neighbor\nshow ip ospf interface brief" if p == "OSPF"
             else "show ip eigrp neighbors\nshow ip eigrp topology")
    return ("show ip interface brief\nshow interfaces serial 0/0/0\nshow controllers serial 0/0/0\n"
            f"{extra}\nshow ip route\nping <ip-de-PC-remoto>\ntraceroute <ip-de-PC-remoto>\n")
