"""
Estimación determinista del ancho de banda WAN (Unidad 4: planeación).

Modelo:
    demanda_sede = usuarios * simultaneidad * SUM(kbps_por_usuario_activo[servicio]) * (1 + sobrecarga)

La demanda de cada sede viaja hacia la sede principal (hub) por la ruta
más corta (BFS), así que cada enlace WAN transporta la suma de las demandas
de las sedes que dependen de él.
"""

# kbps por usuario activo (valores de referencia, ajustables en la interfaz)
KBPS_SERVICIO = {
    "web": 250,
    "correo": 50,
    "voip": 100,            # G.711 con cabeceras IP/UDP/RTP ~ 87-100 kbps
    "videoconferencia": 1500,
    "streaming": 3000,
    "erp": 200,
    "archivos": 500,
}

# Valores de clock rate que acepta Packet Tracer / IOS en interfaces seriales DCE (bps)
CLOCK_RATES = [1200, 2400, 4800, 9600, 19200, 38400, 56000, 64000, 72000, 125000,
               128000, 148000, 250000, 500000, 800000, 1000000, 1300000, 2000000, 4000000]

# Enlaces comerciales típicos para la recomendación (nombre, kbps)
ENLACES_COMERCIALES = [("64 kbps (DS0)", 64), ("128 kbps", 128), ("512 kbps", 512),
                       ("T1 1,544 Mbps", 1544), ("E1 2,048 Mbps", 2048), ("4 Mbps", 4000),
                       ("10 Mbps", 10000), ("20 Mbps", 20000), ("50 Mbps", 50000),
                       ("100 Mbps", 100000), ("1 Gbps", 1000000)]


def demanda_sede(usuarios: int, servicios: list, simultaneidad: float = 0.3,
                 sobrecarga: float = 0.2, kbps=None) -> float:
    tabla = kbps or KBPS_SERVICIO
    por_usuario = sum(tabla.get(s, 0) for s in (servicios or ["web", "correo"]))
    return usuarios * simultaneidad * por_usuario * (1 + sobrecarga)


def elegir_clock_rate(kbps: float) -> int:
    """Menor clock rate admitido >= la demanda (tope: 4 Mbps)."""
    bps = kbps * 1000
    for c in CLOCK_RATES:
        if c >= bps:
            return c
    return CLOCK_RATES[-1]


def enlace_comercial(kbps: float) -> str:
    for nombre, cap in ENLACES_COMERCIALES:
        if cap >= kbps:
            return nombre
    return "> 1 Gbps"


def _ruta(vecinos: dict, origen: str, destino: str) -> list:
    """BFS: lista de nodos de origen a destino."""
    previo, cola = {origen: None}, [origen]
    while cola:
        n = cola.pop(0)
        if n == destino:
            break
        for v in sorted(vecinos[n]):
            if v not in previo:
                previo[v] = n
                cola.append(v)
    if destino not in previo:
        return []
    camino, n = [], destino
    while n is not None:
        camino.append(n)
        n = previo[n]
    return camino[::-1]


def demanda_por_enlace(req: dict, simultaneidad: float = 0.3, sobrecarga: float = 0.2, kbps=None) -> list:
    """Devuelve, para cada enlace de req['enlaces'], la demanda estimada y la recomendación."""
    sedes = {s["nombre"]: s for s in req["sedes"]}
    dem = {n: demanda_sede(s["usuarios"] or 0, s["servicios"], simultaneidad, sobrecarga, kbps)
           for n, s in sedes.items()}
    vecinos = {n: set() for n in sedes}
    for e in req["enlaces"]:
        vecinos[e["a"]].add(e["b"])
        vecinos[e["b"]].add(e["a"])

    carga = {frozenset((e["a"], e["b"])): 0.0 for e in req["enlaces"]}
    hub = req["hub"]
    for n in sedes:
        if n == hub:
            continue
        camino = _ruta(vecinos, n, hub)
        for x, y in zip(camino, camino[1:]):
            carga[frozenset((x, y))] += dem[n]

    # Enlaces de respaldo (ninguna ruta más corta pasa por ellos, p. ej. en anillo o malla):
    # se dimensionan como el enlace más cargado para que puedan asumir el tráfico si este falla.
    maxima = max(carga.values(), default=0.0)
    salida = []
    for e in req["enlaces"]:
        k = carga[frozenset((e["a"], e["b"]))]
        respaldo = k == 0 and maxima > 0
        if respaldo:
            k = maxima
        k = max(k, 64.0)  # mínimo práctico: un DS0
        salida.append({
            "enlace": f"{e['a']} - {e['b']}" + (" (respaldo)" if respaldo else ""),
            "medio": e["medio"],
            "demanda_kbps": round(k, 1),
            "clock_rate_bps": elegir_clock_rate(k) if e["medio"] == "serial" else None,
            "enlace_recomendado": enlace_comercial(k),
        })
    return salida, {n: round(v, 1) for n, v in dem.items()}
