# Escenarios de validación en Packet Tracer (mínimo 4)

Para cada escenario: pegue la descripción en la app, confirme, descargue el ZIP,
arme la topología en Packet Tracer (routers **2911** con módulo **HWIC-2T**, un
switch 2960 y una PC por LAN), pegue cada script en la CLI de su router,
configure la PC con la IP/gateway de la tabla de direccionamiento y pruebe
`ping` y `tracert` entre PCs de sedes distintas.

> Al conectar el cable **Serial DCE**, el extremo con el reloj debe ir en el router
> que el script marca como DCE (el que tiene `clock rate`).

| # | Descripción para pegar en la app | Resultado esperado (contando gateway) |
|---|---|---|
| 1 | Sede principal con 120 hosts, dos sucursales de 50 y 20, enlaces seriales con PPP, OSPF en área 0. Red 192.168.10.0/24 | Principal 192.168.10.0/25 · Sucursal1 .128/26 · Sucursal2 .192/27 · WAN .224/30 y .228/30 |
| 2 | Sede principal con 200 hosts, sucursal norte con 100, sucursal sur con 60 y sucursal este con 25. EIGRP AS 100, encapsulamiento HDLC, red 172.16.0.0/22 | Principal 172.16.0.0/24 · Norte 172.16.1.0/25 · Sur 172.16.1.128/26 · Este 172.16.1.192/27 · WAN .224, .228, .232 /30 |
| 3 | Tres sedes en anillo: sede principal con 500 hosts, sede norte con 250 y sede sur con 100. OSPF área 0, red 10.10.0.0/16, enlaces seriales PPP | Principal 10.10.0.0/23 · Norte 10.10.2.0/24 · Sur 10.10.3.0/25 · 3 WAN 10.10.3.128, .132, .136 /30 (anillo: prueba redundancia apagando un enlace) |
| 4 | Sede Pamplona con 60 hosts, sede Cúcuta con 28, sede Ocaña con 12 y sede Tibú con 5. PPP con autenticación CHAP, OSPF área 0, red 192.168.50.0/24 | Pamplona .0/26 · Cucuta .64/27 · Ocana .96/28 · Tibu .112/29 · WAN .120, .124, .128 /30 |

## Plantilla de registro de resultados (para el informe)

| Escenario | Routers | Vecinos OSPF/EIGRP formados | `show ip route` completo | ping extremo a extremo | traceroute correcto | Observaciones |
|---|---|---|---|---|---|---|
| 1 | 3 | ✅ 2.2.2.2 y 3.3.3.3 en FULL | ✅ .128/26 y .192/27 por OSPF (costo 26) | ✅ PC2→PC1 (TTL 125), PC2→PC0 (TTL 126) | ✅ .193 → .229 → .226 → .190 | Configs pegadas sin errores. Archivo `esc1_ospf_ppp.pkt`, capturas en `evidencias/` |
| 2 | 4 | ✅ EIGRP AS 100 con las 3 sucursales | ✅ (rutas D) | ✅ PC-Este→PC-Norte (TTL 125); R-SUR .230 responde | ✅ .193 → .233 → .226 → .126 | HDLC en los 3 enlaces; R-PRINCIPAL usa 2 módulos HWIC-2T (Serial0/1/0). `esc2_eigrp_hdlc.pkt` |
| 3 | 3 | ✅ OSPF FULL en los 3 enlaces del anillo | ✅ | ✅ PC-Sur→PC-Norte (TTL 126) | ✅ directo: .1 → .133 → .254; **con el enlace Sur–Norte apagado**: .1 → .138 → .130 → .254 | Prueba de redundancia OK (OSPF reconverge por R-PRINCIPAL). Por esta prueba se corrigió el dimensionamiento del enlace de respaldo. `esc3_anillo_ospf.pkt` |
| 4 | 4 | ✅ OSPF FULL tras autenticar PPP CHAP | ✅ (.64/27 vía .129) | ✅ PC-Tibú→PC-Cúcuta, 0 % pérdida (TTL 125) | ✅ .113 → .129 → .122 → .94 | CHAP OK en los 3 enlaces; clock rate distinto por enlace (4 M / 1,3 M / 800 k) según el cálculo de ancho de banda. El primer ping falló porque se probó antes de que OSPF convergiera (~40 s). `esc4_ppp_chap.pkt` |

**Resultado global: 4/4 escenarios con conectividad extremo a extremo usando las configuraciones generadas sin modificarlas.**

## Hallazgos durante la validación

* **Enlace de respaldo mal dimensionado (corregido):** en el anillo, el enlace Norte–Sur no lo usa
  ninguna ruta más corta, y el cálculo le asignaba 1 kbps / `clock rate 1200`. La prueba de
  redundancia del escenario 3 muestra que ese enlace debe poder transportar el tráfico de otro que
  falle, así que ahora los enlaces de respaldo se dimensionan como el enlace más cargado (mínimo
  64 kbps). Hay una prueba automática (`test_enlace_respaldo_anillo`).
* **Esperar la convergencia:** tras cablear, OSPF tarda unos segundos en formar adyacencias (más con
  CHAP). Un ping inmediato puede fallar aunque la configuración esté bien; verificar con
  `show ip ospf neighbor` antes de concluir.
* **Puertos:** conectar las PC a `GigabitEthernet0/0`, que es la interfaz que configuran los scripts.

## Comandos de verificación

```
show ip interface brief
show controllers serial 0/0/0      (ver qué extremo es DCE)
show interfaces serial 0/0/0       (encapsulamiento PPP/HDLC, line protocol up)
show ip ospf neighbor              (o show ip eigrp neighbors)
show ip route
ping 192.168.10.190                (desde una PC a la PC de otra sede)
tracert 192.168.10.190
```

## Fallas que conviene mostrar en la sustentación

* Encapsulamiento distinto en los dos extremos (PPP vs HDLC) → `line protocol down`.
* Falta `clock rate` en el DCE → la interfaz no sube.
* Clave CHAP distinta → PPP no autentica.
* La herramienta evita estos errores porque genera ambos extremos desde el mismo plan.
