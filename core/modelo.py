"""
Formato estructurado de requisitos (el "contrato" entre la IA y el código)
y su validación determinista.

Ejemplo de requisitos:
{
  "red_base": "192.168.10.0/24",
  "prefijo_p2p": 30,
  "enrutamiento": {"protocolo": "OSPF", "proceso": 1, "area": 0, "as": 100},
  "encapsulamiento": "PPP",
  "autenticacion_chap": false,
  "hub": "Principal",
  "sedes": [{"nombre": "Principal", "usuarios": 120, "servicios": ["web", "correo"]}],
  "lans":  [{"sede": "Principal", "nombre": "LAN-Principal", "hosts": 120}],
  "enlaces": [{"a": "Principal", "b": "Sucursal1", "medio": "serial"}]
}
"""
import copy
import ipaddress
import re
import unicodedata

SERVICIOS_VALIDOS = ["web", "correo", "voip", "videoconferencia", "streaming", "erp", "archivos"]

ESQUEMA_TEXTO = """{
  "red_base": "string CIDR, p. ej. 192.168.10.0/24 (null si el usuario no la da)",
  "prefijo_p2p": "30 o 31",
  "enrutamiento": {"protocolo": "OSPF o EIGRP", "proceso": 1, "area": 0, "as": 100},
  "encapsulamiento": "PPP o HDLC",
  "autenticacion_chap": false,
  "hub": "nombre de la sede principal o central",
  "sedes": [{"nombre": "string", "usuarios": 0, "servicios": ["web","correo","voip","videoconferencia","streaming","erp","archivos"]}],
  "lans": [{"sede": "nombre de la sede", "nombre": "string", "hosts": 0}],
  "enlaces": [{"a": "sede", "b": "sede", "medio": "serial o ethernet"}]
}"""

RED_BASE_DEFECTO = "172.16.0.0/16"


def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def hostname_de(nombre: str) -> str:
    """Convierte un nombre de sede en un hostname IOS válido: 'Sucursal Norte' -> 'R-SUCURSAL-NORTE'."""
    limpio = re.sub(r"[^A-Za-z0-9]+", "-", sin_tildes(nombre)).strip("-").upper()
    return ("R-" + limpio)[:40] if limpio else "R"


def _entero(v, defecto=None):
    try:
        if v is None or (isinstance(v, str) and not v.strip()):
            return defecto
        return int(float(v))
    except (TypeError, ValueError):
        return defecto


def _lista_servicios(v) -> list:
    if v is None:
        return []
    if isinstance(v, str):
        v = [x for x in re.split(r"[,;/]", v)]
    out = []
    for x in v:
        x = sin_tildes(str(x).strip().lower())
        if x in ("video", "videollamada"):
            x = "videoconferencia"
        if x in SERVICIOS_VALIDOS and x not in out:
            out.append(x)
    return out


def normalizar(req: dict):
    """Valida y completa los requisitos. Devuelve (requisitos, errores, advertencias)."""
    errores, adv = [], []
    r = copy.deepcopy(req) if isinstance(req, dict) else {}

    # --- Red base -----------------------------------------------------------
    rb = r.get("red_base") or RED_BASE_DEFECTO
    try:
        red = ipaddress.IPv4Network(str(rb).strip(), strict=False)
        if str(red) != str(rb).strip():
            adv.append(f"La red base '{rb}' se ajustó a {red}.")
        r["red_base"] = str(red)
    except ValueError:
        errores.append(f"Red base inválida: '{rb}'.")
        r["red_base"] = RED_BASE_DEFECTO
    if not (isinstance(req, dict) and req.get("red_base")):
        adv.append(f"No se indicó red base; se usa {r['red_base']}.")

    p2p = _entero(r.get("prefijo_p2p"), 30)
    if p2p not in (30, 31):
        adv.append("Prefijo punto a punto inválido; se usa /30.")
        p2p = 30
    r["prefijo_p2p"] = p2p

    # --- Enrutamiento y WAN -------------------------------------------------
    enr = r.get("enrutamiento") or {}
    proto = str(enr.get("protocolo", "OSPF")).upper().strip()
    if proto not in ("OSPF", "EIGRP"):
        adv.append(f"Protocolo '{proto}' no soportado; se usa OSPF.")
        proto = "OSPF"
    r["enrutamiento"] = {
        "protocolo": proto,
        "proceso": _entero(enr.get("proceso"), 1) or 1,
        "area": _entero(enr.get("area"), 0),
        "as": _entero(enr.get("as"), 100) or 100,
    }
    enc = str(r.get("encapsulamiento") or "PPP").upper().strip()
    if enc not in ("PPP", "HDLC"):
        adv.append(f"Encapsulamiento '{enc}' no soportado; se usa PPP.")
        enc = "PPP"
    r["encapsulamiento"] = enc
    r["autenticacion_chap"] = bool(r.get("autenticacion_chap")) and enc == "PPP"

    # --- Sedes ----------------------------------------------------------------
    sedes, vistos = [], {}
    for s in r.get("sedes") or []:
        nombre = str((s or {}).get("nombre") or "").strip()
        if not nombre:
            continue
        clave = nombre.lower()
        if clave in vistos:
            adv.append(f"Sede repetida '{nombre}' ignorada.")
            continue
        vistos[clave] = nombre
        sedes.append({"nombre": nombre, "usuarios": _entero(s.get("usuarios")),
                      "servicios": _lista_servicios(s.get("servicios"))})

    # --- LAN -------------------------------------------------------------------
    lans, nombres_lan = [], set()
    for l in r.get("lans") or []:
        sede = str((l or {}).get("sede") or "").strip()
        hosts = _entero(l.get("hosts"))
        if not sede:
            continue
        if hosts is None or hosts < 1:
            errores.append(f"La LAN de '{sede}' no tiene un número de hosts válido.")
            continue
        if sede.lower() not in vistos:
            vistos[sede.lower()] = sede
            sedes.append({"nombre": sede, "usuarios": None, "servicios": []})
            adv.append(f"Se agregó la sede '{sede}' porque tiene una LAN.")
        sede = vistos[sede.lower()]
        nombre = str(l.get("nombre") or f"LAN-{sede}").strip()
        base_n, k = nombre, 2
        while nombre.lower() in nombres_lan:
            nombre, k = f"{base_n}-{k}", k + 1
        nombres_lan.add(nombre.lower())
        lans.append({"sede": sede, "nombre": nombre, "hosts": hosts})

    if not sedes:
        errores.append("No se encontró ninguna sede.")
    for s in sedes:
        total = sum(l["hosts"] for l in lans if l["sede"] == s["nombre"])
        if total == 0:
            adv.append(f"La sede '{s['nombre']}' no tiene LAN (solo tránsito).")
        if s["usuarios"] is None:
            s["usuarios"] = total
        if not s["servicios"]:
            s["servicios"] = ["web", "correo"]

    # --- Hub ---------------------------------------------------------------------
    hub = str(r.get("hub") or "").strip()
    if hub.lower() in vistos:
        hub = vistos[hub.lower()]
    else:
        cand = [s["nombre"] for s in sedes if "principal" in s["nombre"].lower() or "central" in s["nombre"].lower()]
        hub = cand[0] if cand else (sedes[0]["nombre"] if sedes else "")
    r["hub"] = hub

    # --- Enlaces -----------------------------------------------------------------
    enlaces, pares = [], set()
    for e in r.get("enlaces") or []:
        a = str((e or {}).get("a") or "").strip().lower()
        b = str((e or {}).get("b") or "").strip().lower()
        if a not in vistos or b not in vistos:
            errores.append(f"Enlace con sede inexistente: {e.get('a')} - {e.get('b')}.")
            continue
        if a == b:
            continue
        par = frozenset((a, b))
        if par in pares:
            continue
        pares.add(par)
        medio = str(e.get("medio") or "serial").lower()
        medio = "ethernet" if medio.startswith("eth") or medio in ("fibra", "gigabit") else "serial"
        enlaces.append({"a": vistos[a], "b": vistos[b], "medio": medio})
    if not enlaces and len(sedes) > 1:
        enlaces = [{"a": hub, "b": s["nombre"], "medio": "serial"} for s in sedes if s["nombre"] != hub]
        adv.append(f"No se indicaron enlaces; se asume topología en estrella desde '{hub}'.")

    # --- Conectividad (BFS) ----------------------------------------------------
    if sedes:
        vecinos = {s["nombre"]: set() for s in sedes}
        for e in enlaces:
            vecinos[e["a"]].add(e["b"])
            vecinos[e["b"]].add(e["a"])
        visit, cola = {hub}, [hub]
        while cola:
            n = cola.pop(0)
            for v in vecinos[n] - visit:
                visit.add(v)
                cola.append(v)
        sueltas = [s["nombre"] for s in sedes if s["nombre"] not in visit]
        if sueltas:
            errores.append("Sedes sin conexión con la principal: " + ", ".join(sueltas))

    r["sedes"], r["lans"], r["enlaces"] = sedes, lans, enlaces
    return r, errores, adv
