"""
Extractor de respaldo basado en reglas (expresiones regulares).
Sirve para trabajar sin conexión / sin API y como línea base para comparar
contra el LLM en la evaluación del componente de IA.
"""
import re
from .modelo import sin_tildes

TIPOS = ["sucursal", "sede", "oficina", "campus", "edificio", "bloque", "agencia", "planta", "piso"]
PALABRAS_NO_NOMBRE = {"de", "con", "y", "principal", "central", "que", "tiene", "es", "en", "la", "el",
                      "para", "una", "un", "dos", "tres", "cuatro", "cinco", "seis"}
SERVICIOS_CLAVE = {
    "voip": ["voip", "telefonia ip", "voz"],
    "videoconferencia": ["videoconferencia", "video conferencia", "videollamada"],
    "streaming": ["streaming", "video bajo demanda", "iptv"],
    "erp": ["erp", "aplicaciones empresariales", "sistema contable"],
    "archivos": ["archivos", "ftp", "backup", "copias de seguridad"],
    "correo": ["correo", "email", "e-mail"],
    "web": ["web", "internet", "navegacion"],
}


def _tipo_en(seg: str):
    for t in TIPOS:
        if re.search(rf"\b{t}(es|s)?\b", seg):
            return t
    return None


def extraer_por_reglas(texto: str) -> dict:
    tl = sin_tildes(texto.lower())

    req = {"enrutamiento": {}, "sedes": [], "lans": [], "enlaces": []}

    m = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})\s*/\s*(\d{1,2})", tl)
    if m:
        req["red_base"] = f"{m.group(1)}/{m.group(2)}"
    req["prefijo_p2p"] = 31 if re.search(r"(?<![\d.])/\s*31\b", tl) else 30

    req["enrutamiento"]["protocolo"] = "EIGRP" if "eigrp" in tl else "OSPF"
    ma = re.search(r"\barea\s+(\d+)", tl)
    if ma:
        req["enrutamiento"]["area"] = int(ma.group(1))
    mas = re.search(r"\b(?:as|asn|sistema autonomo)\s*(?:numero\s*)?(\d+)", tl)
    if mas:
        req["enrutamiento"]["as"] = int(mas.group(1))
    req["encapsulamiento"] = "HDLC" if "hdlc" in tl else "PPP"
    req["autenticacion_chap"] = "chap" in tl

    servicios = [s for s, claves in SERVICIOS_CLAVE.items() if any(re.search(rf"\b{c}\b", tl) for c in claves)]

    # Quitar números que no son hosts (IPs, prefijos, área, AS, velocidades)
    limpio = re.sub(r"\d{1,3}(?:\.\d{1,3}){3}\s*(/\s*\d{1,2})?", " ", tl)
    limpio = re.sub(r"/\s*\d{1,2}\b", " ", limpio)
    limpio = re.sub(r"\barea\s+\d+", " ", limpio)
    limpio = re.sub(r"\b(?:as|asn|sistema autonomo)\s*(?:numero\s*)?\d+", " ", limpio)
    limpio = re.sub(r"\d+\s*(kbps|mbps|gbps|%|routers?|enlaces?|switch(es)?|vlans?)\b", " ", limpio)
    limpio = re.sub(r"\b(vlan|eigrp|ospf|proceso)\s*\d+", " ", limpio)

    segmentos = re.split(r"[,;\n]|\.\s|\.$|\by\b|\be\b", limpio)
    ultimo_tipo, contador, nombres = None, {}, []
    for seg in segmentos:
        nums = [int(n) for n in re.findall(r"\b(\d+)\b", seg)]
        if not nums:
            t = _tipo_en(seg)
            if t:
                ultimo_tipo = t
            continue
        t = _tipo_en(seg) or ultimo_tipo
        for n in nums:
            if n < 1 or n > 16_000_000:
                continue
            nombre = None
            if "principal" in seg or "central" in seg or "matriz" in seg:
                nombre = "Principal"
            else:
                mn = re.search(rf"\b(?:{'|'.join(TIPOS)})\s+([a-z][a-z0-9]*(?:\s+[a-z][a-z0-9]*)?)", seg)
                if mn:
                    palabras = [p for p in mn.group(1).split() if p not in PALABRAS_NO_NOMBRE]
                    # solo la primera palabra válida y consecutiva
                    if palabras and mn.group(1).split()[0] == palabras[0]:
                        nombre = palabras[0].capitalize()
            if nombre is None or nombre in nombres:
                base = (t or "sede").capitalize()
                contador[base] = contador.get(base, 0) + 1
                nombre = f"{base}{contador[base]}"
                while nombre in nombres:
                    contador[base] += 1
                    nombre = f"{base}{contador[base]}"
            nombres.append(nombre)
            req["sedes"].append({"nombre": nombre, "servicios": servicios})
            req["lans"].append({"sede": nombre, "nombre": f"LAN-{nombre}", "hosts": n})
        if t:
            ultimo_tipo = t

    # Topología
    if nombres:
        hub = "Principal" if "Principal" in nombres else nombres[0]
        req["hub"] = hub
        medio = "ethernet" if re.search(r"\b(ethernet|fibra|gigabit)\b", tl) and "serial" not in tl else "serial"
        otros = [n for n in nombres if n != hub]
        if "malla" in tl:
            req["enlaces"] = [{"a": x, "b": y, "medio": medio}
                              for i, x in enumerate(nombres) for y in nombres[i + 1:]]
        elif "anillo" in tl:
            req["enlaces"] = [{"a": nombres[i], "b": nombres[(i + 1) % len(nombres)], "medio": medio}
                              for i in range(len(nombres))] if len(nombres) > 2 else \
                             [{"a": hub, "b": o, "medio": medio} for o in otros]
        else:
            req["enlaces"] = [{"a": hub, "b": o, "medio": medio} for o in otros]
    return req
