"""
Planificador VLSM en lenguaje natural con generación de configuración IOS
Telemática II — Miniproyecto TII-2

Ejecutar:  streamlit run app.py
"""
import io
import ipaddress
import json
import os
import zipfile

import pandas as pd
import streamlit as st

from core.ancho_banda import KBPS_SERVICIO
from core.diagrama import dibujar_topologia
from core.extractor_reglas import extraer_por_reglas
from core.ios import comandos_verificacion, generar_todas
from core.llm import ErrorLLM, extraer_con_llm
from core.modelo import SERVICIOS_VALIDOS, normalizar
from core.plan import construir_plan
from core.vlsm import ErrorVLSM, operaciones_and_or

def clave_entorno(nombre: str) -> str:
    """Busca la clave en: secretos de Streamlit (despliegue en la nube), variable de entorno y,
    en Windows, las variables del usuario (si se guardó con SetEnvironmentVariable)."""
    try:
        valor = str(st.secrets.get(nombre, ""))
    except Exception:  # noqa: BLE001  (sin archivo de secretos en local)
        valor = ""
    valor = valor or os.getenv(nombre, "")
    if not valor and os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                valor = winreg.QueryValueEx(k, nombre)[0]
        except OSError:
            valor = ""
    return valor


def campo_clave(nombre: str) -> str:
    """Campo de API key que nunca envía al navegador la clave guardada en el servidor.

    Si el usuario deja el campo vacío, se usa la clave de los secretos / variables de entorno,
    pero solo en el servidor: el valor por defecto de un widget de Streamlit viaja al navegador
    y cualquiera podría leerlo con las herramientas de desarrollador.
    """
    del_servidor = clave_entorno(nombre)
    escrita = st.text_input(
        "API key", "", type="password",
        placeholder="Usando la clave del servidor" if del_servidor else "Pegue su API key",
        help="Déjelo vacío para usar la clave configurada en el servidor (si existe).")
    if not escrita and del_servidor:
        st.caption("🔒 Se usará la clave configurada en el servidor.")
    return escrita or del_servidor


st.set_page_config(page_title="Planificador VLSM + IOS", page_icon="🌐", layout="wide")
ss = st.session_state
ss.setdefault("borrador", None)
ss.setdefault("version", 0)
ss.setdefault("req", None)
ss.setdefault("origen", "")

# ----------------------------------------------------------------------------- barra lateral
with st.sidebar:
    st.header("⚙️ Interpretación (IA)")
    proveedor = st.selectbox("Motor de extracción",
                             ["Gemini", "OpenAI / compatible", "Ollama (local)", "Reglas (sin IA)"])
    modelo, api_key, base_url = "", "", ""
    if proveedor == "Gemini":
        modelo = st.text_input("Modelo", "gemini-3.5-flash",
                               help="gemini-2.5-flash ya no está disponible para claves nuevas.")
        api_key = campo_clave("GEMINI_API_KEY")
    elif proveedor == "OpenAI / compatible":
        modelo = st.text_input("Modelo", "gpt-4o-mini")
        base_url = st.text_input("Base URL", "https://api.openai.com/v1")
        api_key = campo_clave("OPENAI_API_KEY")
    elif proveedor == "Ollama (local)":
        modelo = st.text_input("Modelo", "llama3.1")
        base_url = st.text_input("URL de Ollama", "http://localhost:11434")

    st.header("📐 Parámetros del cálculo")
    contar_gateway = st.checkbox("Reservar una IP para el gateway en cada LAN", True,
                                 help="Si está activo, una LAN de 62 hosts necesita 63 direcciones útiles.")
    simult = st.slider("Simultaneidad de usuarios", 0.05, 1.0, 0.30, 0.05)
    sobrecarga = st.slider("Sobrecarga de protocolo / crecimiento", 0.0, 1.0, 0.20, 0.05)
    with st.expander("kbps por usuario activo"):
        kbps = {s: st.number_input(s, 0, 100000, v, 10) for s, v in KBPS_SERVICIO.items()}

    st.header("🔐 Claves en los scripts")
    clave_enable = st.text_input("enable secret", "class")
    clave_lineas = st.text_input("consola / vty", "cisco")
    clave_chap = st.text_input("CHAP", "cisco123")

st.title("🌐 Planificador VLSM en lenguaje natural")
st.caption("Telemática II · TII-2 — la IA interpreta el texto; el VLSM, el ancho de banda y los "
           "comandos IOS los calcula código determinista.")

# ----------------------------------------------------------------------------- paso 1
st.subheader("1. Describa la red")
ejemplo = ("Sede principal con 120 hosts, dos sucursales de 50 y 20, enlaces seriales con PPP, "
           "OSPF en área 0. Usar la red 192.168.10.0/24.")
texto = st.text_area("Descripción", ejemplo, height=110)

if st.button("🤖 Interpretar descripción", type="primary"):
    borrador, origen = None, ""
    if proveedor != "Reglas (sin IA)":
        clave_prov = {"Gemini": "gemini", "OpenAI / compatible": "openai", "Ollama (local)": "ollama"}[proveedor]
        try:
            with st.spinner("Consultando al modelo de lenguaje..."):
                borrador = extraer_con_llm(texto, clave_prov, modelo, api_key, base_url)
            origen = f"LLM ({proveedor} · {modelo})"
        except (ErrorLLM, Exception) as e:  # noqa: BLE001
            st.warning(f"No se pudo usar el LLM: {e}. Se usa el extractor por reglas.")
    if borrador is None:
        borrador, origen = extraer_por_reglas(texto), "Reglas (sin IA)"
    borrador, _, _ = normalizar(borrador)
    ss.borrador, ss.origen, ss.req = borrador, origen, None
    ss.version += 1

# ----------------------------------------------------------------------------- paso 2
if ss.borrador:
    b = ss.borrador
    v = ss.version
    st.subheader("2. Confirme o corrija los requisitos extraídos")
    st.caption(f"Extraído con: **{ss.origen}**. Revise y edite antes de calcular.")

    c1, c2, c3, c4 = st.columns(4)
    red_base = c1.text_input("Red base", b["red_base"], key=f"rb{v}")
    prefijo_p2p = c2.selectbox("Enlaces punto a punto", [30, 31], [30, 31].index(b["prefijo_p2p"]), key=f"p2p{v}")
    protocolo = c3.selectbox("Enrutamiento", ["OSPF", "EIGRP"],
                             ["OSPF", "EIGRP"].index(b["enrutamiento"]["protocolo"]), key=f"pr{v}")
    encaps = c4.selectbox("Encapsulamiento WAN", ["PPP", "HDLC"], ["PPP", "HDLC"].index(b["encapsulamiento"]),
                          key=f"en{v}")
    c5, c6, c7, c8 = st.columns(4)
    if protocolo == "OSPF":
        proceso = c5.number_input("Proceso OSPF", 1, 65535, b["enrutamiento"]["proceso"], key=f"pc{v}")
        area = c6.number_input("Área", 0, 4294967295, b["enrutamiento"]["area"], key=f"ar{v}")
        asn = b["enrutamiento"]["as"]
    else:
        asn = c5.number_input("AS EIGRP", 1, 65535, b["enrutamiento"]["as"], key=f"as{v}")
        proceso, area = b["enrutamiento"]["proceso"], b["enrutamiento"]["area"]
    chap = c7.checkbox("Autenticación CHAP", b["autenticacion_chap"], key=f"ch{v}", disabled=encaps != "PPP")
    nombres = [s["nombre"] for s in b["sedes"]] or [""]
    hub = c8.selectbox("Sede principal (hub)", nombres,
                       nombres.index(b["hub"]) if b["hub"] in nombres else 0, key=f"hub{v}")

    st.markdown("**Sedes (un router por sede)**")
    df_sedes = pd.DataFrame([{"nombre": s["nombre"], "usuarios": s["usuarios"],
                              "servicios": ", ".join(s["servicios"])} for s in b["sedes"]])
    df_sedes = st.data_editor(df_sedes, num_rows="dynamic", use_container_width=True, key=f"ds{v}",
                              column_config={"servicios": st.column_config.TextColumn(
                                  help="Separados por coma: " + ", ".join(SERVICIOS_VALIDOS))})
    cl, ce = st.columns(2)
    with cl:
        st.markdown("**LAN**")
        df_lans = st.data_editor(pd.DataFrame(b["lans"], columns=["sede", "nombre", "hosts"]),
                                 num_rows="dynamic", use_container_width=True, key=f"dl{v}")
    with ce:
        st.markdown("**Enlaces WAN**")
        df_enl = st.data_editor(pd.DataFrame(b["enlaces"], columns=["a", "b", "medio"]),
                                num_rows="dynamic", use_container_width=True, key=f"de{v}",
                                column_config={"medio": st.column_config.SelectboxColumn(
                                    options=["serial", "ethernet"])})

    if st.button("✅ Confirmar requisitos y calcular", type="primary"):
        limpio = lambda df: [{k: (None if pd.isna(x) else x) for k, x in fila.items()}
                             for fila in df.to_dict("records")]
        nuevo = {
            "red_base": red_base, "prefijo_p2p": int(prefijo_p2p),
            "enrutamiento": {"protocolo": protocolo, "proceso": int(proceso), "area": int(area), "as": int(asn)},
            "encapsulamiento": encaps, "autenticacion_chap": bool(chap), "hub": hub,
            "sedes": limpio(df_sedes), "lans": limpio(df_lans), "enlaces": limpio(df_enl),
        }
        req, errores, adv = normalizar(nuevo)
        for a in adv:
            st.info(a)
        if errores:
            for e in errores:
                st.error(e)
            ss.req = None
        else:
            ss.req = req

    with st.expander("Ver JSON estructurado"):
        st.json(b)

# ----------------------------------------------------------------------------- paso 3
if ss.req:
    req = ss.req
    try:
        plan = construir_plan(req, contar_gateway, simult, sobrecarga, kbps)
    except ErrorVLSM as e:
        st.error(f"Error en el cálculo VLSM: {e}")
        st.stop()
    configs = generar_todas(plan, req, clave_enable=clave_enable, clave_lineas=clave_lineas,
                           clave_chap=clave_chap)
    for a in plan["advertencias"]:
        st.warning(a)

    st.subheader("3. Resultados")
    t1, t2, t3, t4, t5, t6 = st.tabs(["📋 Tabla VLSM", "🔢 AND / OR", "🗺️ Diagrama",
                                      "📶 Ancho de banda", "🖥️ Configuración IOS", "💾 Exportar"])

    cols = {"nombre": "Segmento", "tipo": "Tipo", "hosts_pedidos": "Hosts pedidos", "hosts_utiles": "Hosts útiles",
            "cidr": "Red/Prefijo", "mascara": "Máscara", "wildcard": "Wildcard", "salto_bloque": "Salto",
            "primera": "Primera útil", "ultima": "Última útil", "broadcast": "Broadcast"}
    df_vlsm = pd.DataFrame(plan["filas_vlsm"])[list(cols)].rename(columns=cols)
    df_tabla = pd.DataFrame(plan["tabla"])
    df_bw = pd.DataFrame(plan["ancho_banda"]).rename(columns={
        "enlace": "Enlace", "medio": "Medio", "demanda_kbps": "Demanda (kbps)",
        "clock_rate_bps": "Clock rate (bps)", "enlace_recomendado": "Enlace comercial sugerido"})

    with t1:
        usadas = sum(f["salto_bloque"] for f in plan["filas_vlsm"])
        total = ipaddress.IPv4Network(req["red_base"]).num_addresses
        m1, m2, m3 = st.columns(3)
        m1.metric("Red base", req["red_base"])
        m2.metric("Direcciones asignadas", f"{usadas} / {total}")
        m3.metric("Uso del espacio", f"{100 * usadas / total:.1f} %")
        st.dataframe(df_vlsm, use_container_width=True, hide_index=True)
        st.markdown("**Tabla de direccionamiento**")
        st.dataframe(df_tabla, use_container_width=True, hide_index=True)
        st.caption("Orden de asignación: de la subred más grande a la más pequeña; cada bloque se alinea a "
                   "su salto, por eso no hay solapamientos (verificado por código).")

    with t2:
        opciones = {f"{f['nombre']} ({f['cidr']})": f for f in plan["filas_vlsm"]}
        sel = opciones[st.selectbox("Segmento", list(opciones))]
        ops = operaciones_and_or(sel["primera"], sel["prefijo"])
        st.code("\n".join(f"{k:<28} {v[0]:<16} {v[1]}" for k, v in ops.items()), language="text")
        st.caption("La red se obtiene con IP AND máscara; el broadcast con IP OR wildcard (NOT máscara).")

    with t3:
        st.pyplot(dibujar_topologia(plan, req))

    with t4:
        st.dataframe(df_bw, use_container_width=True, hide_index=True)
        st.markdown("**Demanda por sede**")
        st.dataframe(pd.DataFrame([{"Sede": k, "Demanda (kbps)": v} for k, v in plan["demanda_sedes"].items()]),
                     hide_index=True)
        st.latex(r"BW_{sede} = usuarios \times simultaneidad \times \sum kbps_{servicio} \times (1+sobrecarga)")
        st.caption("Cada enlace suma la demanda de las sedes cuyo camino más corto hacia la principal pasa por él. "
                   "El clock rate es el menor valor admitido por IOS ≥ demanda (máx. 4 Mbps en Packet Tracer).")

    with t5:
        for h, cfg in configs.items():
            with st.expander(h, expanded=False):
                st.code(cfg, language="text")
        st.markdown("**Comandos de verificación sugeridos**")
        st.code(comandos_verificacion(req), language="text")

    with t6:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("tabla_vlsm.csv", df_vlsm.to_csv(index=False).encode("utf-8-sig"))
            z.writestr("tabla_direccionamiento.csv", df_tabla.to_csv(index=False).encode("utf-8-sig"))
            z.writestr("ancho_banda.csv", df_bw.to_csv(index=False).encode("utf-8-sig"))
            z.writestr("requisitos.json", json.dumps(req, ensure_ascii=False, indent=2))
            for h, cfg in configs.items():
                z.writestr(f"configs/{h}.txt", cfg)
        st.download_button("⬇️ Descargar todo (ZIP)", buf.getvalue(), "plan_vlsm.zip", "application/zip")
        st.download_button("⬇️ Tabla VLSM (CSV)", df_vlsm.to_csv(index=False).encode("utf-8-sig"),
                           "tabla_vlsm.csv", "text/csv")
        st.download_button("⬇️ Tabla de direccionamiento (CSV)", df_tabla.to_csv(index=False).encode("utf-8-sig"),
                           "tabla_direccionamiento.csv", "text/csv")
