"""
Algoritmo VLSM determinista (sin IA).

Pasos:
  1. Para cada segmento se calcula el prefijo mínimo que alcanza sus hosts.
  2. Se ordenan de mayor a menor tamaño (prefijo más corto primero).
  3. Se asignan secuencialmente desde la red base, alineando cada bloque
     a su tamaño (salto de bloque), así nunca hay solapamientos.
  4. Se verifica que todo quepa en la red base y que no haya solapamientos.
"""
import ipaddress


class ErrorVLSM(Exception):
    """Error de planificación (no cabe, datos inválidos, solapamiento)."""


def prefijo_para_hosts(hosts: int) -> int:
    """Prefijo mínimo cuyo número de hosts útiles (2^n - 2) alcanza `hosts`."""
    if hosts < 1:
        raise ErrorVLSM(f"Número de hosts inválido: {hosts}")
    bits = 2
    while (2 ** bits) - 2 < hosts:
        bits += 1
        if bits > 30:
            raise ErrorVLSM(f"Demasiados hosts para IPv4: {hosts}")
    return 32 - bits


def _info_red(red: ipaddress.IPv4Network) -> dict:
    """Datos de una subred: máscara, wildcard, rango útil y broadcast."""
    p = red.prefixlen
    ini = int(red.network_address)
    fin = int(red.broadcast_address)
    if p == 31:  # RFC 3021: ambas direcciones son utilizables, sin broadcast
        primera, ultima, broadcast, utiles = ini, fin, None, 2
    elif p == 32:
        primera, ultima, broadcast, utiles = ini, ini, None, 1
    else:
        primera, ultima, broadcast, utiles = ini + 1, fin - 1, fin, red.num_addresses - 2
    a = ipaddress.IPv4Address
    return {
        "red": str(red.network_address),
        "prefijo": p,
        "cidr": str(red),
        "mascara": str(red.netmask),
        "wildcard": str(red.hostmask),
        "primera": str(a(primera)),
        "ultima": str(a(ultima)),
        "broadcast": str(a(broadcast)) if broadcast is not None else "N/A",
        "hosts_utiles": utiles,
        "salto_bloque": red.num_addresses,
    }


def calcular_vlsm(red_base: str, segmentos: list, prefijo_p2p: int = 30) -> list:
    """
    segmentos: lista de dict con al menos
        {"id": str, "nombre": str, "tipo": "LAN" | "WAN", "hosts": int}
    Para tipo WAN se usa `prefijo_p2p` (30 o 31) e `hosts` se ignora.
    Devuelve la lista de filas asignadas en orden de asignación.
    """
    if prefijo_p2p not in (30, 31):
        raise ErrorVLSM("El prefijo de los enlaces punto a punto debe ser 30 o 31")
    try:
        base = ipaddress.IPv4Network(red_base, strict=False)
    except ValueError as e:
        raise ErrorVLSM(f"Red base inválida '{red_base}': {e}") from e

    pedidos = []
    for i, s in enumerate(segmentos):
        p = prefijo_p2p if s["tipo"] == "WAN" else prefijo_para_hosts(int(s["hosts"]))
        pedidos.append((p, s["tipo"] == "WAN", i, s))

    # Mayor bloque primero; a igual tamaño LAN antes que WAN; luego orden original.
    pedidos.sort(key=lambda x: (x[0], x[1], x[2]))

    total = sum(2 ** (32 - p) for p, *_ in pedidos)
    if total > base.num_addresses:
        raise ErrorVLSM(
            f"Los segmentos necesitan {total} direcciones y la red base {base} "
            f"solo tiene {base.num_addresses}. Use una red base más grande."
        )

    actual = int(base.network_address)
    fin_base = int(base.broadcast_address)
    filas = []
    for p, _, _, s in pedidos:
        tam = 2 ** (32 - p)
        if p < base.prefixlen:
            raise ErrorVLSM(f"El segmento '{s['nombre']}' (/{p}) es más grande que la red base {base}")
        if actual % tam:
            actual += tam - (actual % tam)  # alinear al salto de bloque
        if actual + tam - 1 > fin_base:
            raise ErrorVLSM(f"No queda espacio en {base} para '{s['nombre']}' (/{p})")
        red = ipaddress.IPv4Network((actual, p))
        actual += tam
        fila = {"id": s["id"], "nombre": s["nombre"], "tipo": s["tipo"],
                "hosts_pedidos": s.get("hosts_solicitados", s.get("hosts")) if s["tipo"] == "LAN" else 2}
        fila.update(_info_red(red))
        filas.append(fila)

    verificar_sin_solapamientos(filas, base)
    return filas


def verificar_sin_solapamientos(filas: list, base: ipaddress.IPv4Network) -> None:
    """Comprobación independiente: todas dentro de la base y ninguna solapada."""
    redes = [ipaddress.IPv4Network(f["cidr"]) for f in filas]
    for i, r in enumerate(redes):
        if not r.subnet_of(base):
            raise ErrorVLSM(f"{r} queda fuera de la red base {base}")
        for r2 in redes[i + 1:]:
            if r.overlaps(r2):
                raise ErrorVLSM(f"Solapamiento detectado entre {r} y {r2}")


# ---------------------------------------------------------------------------
# Operaciones AND / OR (Unidad 1): para mostrar al estudiante cómo se obtienen
# la red y el broadcast a partir de una IP y su máscara.
# ---------------------------------------------------------------------------
def a_binario(ip: str) -> str:
    return ".".join(f"{int(o):08b}" for o in ip.split("."))


def operaciones_and_or(ip: str, prefijo: int) -> dict:
    ip_i = int(ipaddress.IPv4Address(ip))
    mask_i = (0xFFFFFFFF << (32 - prefijo)) & 0xFFFFFFFF
    wild_i = (~mask_i) & 0xFFFFFFFF
    red_i = ip_i & mask_i
    bc_i = ip_i | wild_i
    a = lambda x: str(ipaddress.IPv4Address(x))
    return {
        "ip": (a(ip_i), a_binario(a(ip_i))),
        "mascara": (a(mask_i), a_binario(a(mask_i))),
        "red (IP AND máscara)": (a(red_i), a_binario(a(red_i))),
        "wildcard (NOT máscara)": (a(wild_i), a_binario(a(wild_i))),
        "broadcast (IP OR wildcard)": (a(bc_i), a_binario(a(bc_i))),
    }
