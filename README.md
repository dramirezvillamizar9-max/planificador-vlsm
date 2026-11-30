# Planificador VLSM en lenguaje natural con generación de configuración IOS

**Telemática II (167264) · Miniproyecto TII-2 · Universidad de Pamplona**

El usuario describe una red en español (*"sede principal con 120 hosts, dos sucursales de
50 y 20, enlaces seriales con PPP, OSPF en área 0"*) y la aplicación entrega:

1. Requisitos estructurados (JSON) que el usuario **confirma o corrige**.
2. Tabla **VLSM** + tabla de direccionamiento (routers y PCs).
3. Operaciones **AND / OR** en binario para cada subred.
4. **Diagrama** de la topología.
5. **Ancho de banda WAN** estimado por enlace y el `clock rate` correspondiente.
6. **Scripts IOS** de cada router (interfaces, PPP/HDLC, CHAP, OSPF/EIGRP).
7. **Exportación** (ZIP con CSV, JSON y un .txt por router).

## ¿Qué hace el código y qué hace la IA?  (pregunta segura en la sustentación)

| Parte | Quién la resuelve | Archivo |
|---|---|---|
| Entender el texto libre y convertirlo a JSON | **IA (LLM)**: Gemini, OpenAI o Ollama | `core/llm.py` |
| Respaldo sin IA / línea base para comparar | Reglas (regex) | `core/extractor_reglas.py` |
| Validar el JSON (sedes, enlaces, conectividad) | Código | `core/modelo.py` |
| Cálculo VLSM, alineación, no solapamiento | Código | `core/vlsm.py` |
| Asignación de interfaces, DCE, tabla de direcc. | Código | `core/plan.py` |
| Ancho de banda y clock rate | Código | `core/ancho_banda.py` |
| Comandos IOS | Código (plantillas) | `core/ios.py` |

> El LLM **nunca** calcula una dirección ni escribe un comando. Si se equivoca al
> interpretar, el error se ve en la tabla de confirmación y el usuario lo corrige
> antes del cálculo.

## Arquitectura

```
Texto libre ──► LLM (o reglas) ──► JSON ──► Validación ──► Usuario confirma/edita
                                                               │
                ┌──────────────────────────────────────────────┘
                ▼
          Algoritmo VLSM ──► Asignación de interfaces ──► Plantillas IOS
                │                     │                        │
                ▼                     ▼                        ▼
         Tabla VLSM / AND-OR     Diagrama (NetworkX)     Scripts + ZIP
                                 Ancho de banda WAN
```

## Instalación y ejecución

1. Instalar **Python 3.10+** desde python.org (marcar *"Add Python to PATH"*).
2. En una terminal, dentro de la carpeta del proyecto:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

3. Se abre el navegador en `http://localhost:8501`.

### Publicar en internet (Streamlit Community Cloud, gratis)

1. Subir esta carpeta a un repositorio de GitHub (la raíz del repositorio = esta carpeta, con `app.py`).
2. Entrar a [share.streamlit.io](https://share.streamlit.io) con la cuenta de GitHub → **Create app** →
   elegir el repositorio, rama `main`, archivo principal `app.py`, Python 3.12.
3. En **Advanced settings → Secrets** pegar `GEMINI_API_KEY = "la-clave"` (nunca en el código).
4. **Deploy**: queda una dirección `https://<nombre>.streamlit.app` que abre desde cualquier navegador o celular.

Si la clave se deja en los secretos, quien use la app consume su cuota gratuita; al agotarse, la app
pasa sola al extractor por reglas.

### Configurar la IA (elegir una)

* **Gemini (gratis):** crear una API key en Google AI Studio y pegarla en la barra lateral
  (o `$env:GEMINI_API_KEY="..."` antes de ejecutar).
* **OpenAI o compatible:** API key + modelo; la *Base URL* permite usar Groq, OpenRouter, LM Studio, etc.
* **Ollama (local, sin internet):** instalar Ollama, `ollama pull llama3.1`, y elegir "Ollama (local)".
* **Reglas (sin IA):** funciona sin nada; útil si falla el internet en la sustentación.

### Pruebas

```powershell
python -m pytest -q
python evaluar_ia.py --proveedor gemini --modelo gemini-3.5-flash --api-key TU_KEY
```

`evaluar_ia.py` compara reglas vs. LLM en 10 descripciones con respuesta conocida
(`escenarios/casos_extraccion.json`) y reporta % de aciertos por campo: esas son las
**métricas del componente de IA** para el informe. Los casos 5, 6 y 9 están pensados para
mostrar dónde las reglas fallan (números en palabras, varias LAN en una sede) y el LLM aporta.

### Resultados de la evaluación de la IA (29/11/2026)

10 descripciones con respuesta conocida (`escenarios/casos_extraccion.json`), salida completa en
`escenarios/resultados_evaluacion_ia.txt`:

| Campo | Reglas (sin IA) | Gemini `gemini-3.5-flash` |
|---|---|---|
| Hosts por LAN | 9/10 (90 %) | **10/10 (100 %)** |
| Protocolo | 10/10 | 10/10 |
| Encapsulamiento | 10/10 | 10/10 |
| Número de enlaces / sedes | 7/10 (70 %) | **10/10 (100 %)** |
| Red base | 4/4 | 4/4 |
| **Casos 100 % correctos** | **7/10** | **10/10** |

Las reglas fallan donde el lenguaje es más libre: números escritos en palabras ("ciento veinte
computadores") y varias áreas dentro de un mismo edificio (las convierten en sedes distintas). El LLM
los resuelve, y aun así el usuario confirma la tabla antes del cálculo.

> Nota: `gemini-2.5-flash` ya no está disponible para claves nuevas; el modelo por defecto es
> `gemini-3.5-flash`. Si Google responde 429/503 (límite o saturación), el código reintenta 3 veces
> y, si falla, la app usa el extractor por reglas y lo avisa.

## Algoritmo VLSM (explicado)

1. Hosts necesarios por LAN = hosts pedidos + 1 (gateway; opción desactivable).
2. Prefijo = el menor *n* bits de host con 2ⁿ − 2 ≥ hosts → prefijo = 32 − n.
3. Ordenar de mayor a menor (las LAN grandes primero; los enlaces /30 o /31 al final).
4. Asignar desde la red base; cada bloque empieza en un múltiplo de su tamaño (salto de bloque).
5. Verificar: todo dentro de la red base y ningún par de subredes solapado (`ipaddress.overlaps`).

Ejemplo (192.168.10.0/24): 121 → /25 `.0`, 51 → /26 `.128`, 21 → /27 `.192`, enlaces `.224/30`, `.228/30`.

## Ancho de banda WAN

`BW_sede = usuarios × simultaneidad × Σ kbps_servicio × (1 + sobrecarga)`

Valores por usuario activo (editables): web 250, correo 50, VoIP 100, videoconferencia 1500,
streaming 3000, ERP 200, archivos 500 kbps. Cada enlace suma la demanda de las sedes cuyo
camino más corto (BFS) hacia la principal pasa por él. El `clock rate` del DCE es el menor
valor admitido por IOS ≥ la demanda (Packet Tracer llega a 4 Mbps).

## Hardware supuesto en Packet Tracer

Router **2911** + módulo **HWIC-2T** (apagar el router, insertar el módulo, encender).
LAN en `GigabitEthernet0/0..0/2`, seriales `Serial0/0/0`, `0/0/1`, `0/1/0`...
El extremo **A** de cada enlace (normalmente la sede principal) es el DCE y lleva `clock rate`.

## Validación (requisito mínimo del docente)

**Validado: 4/4 escenarios con conectividad extremo a extremo** usando las configuraciones
generadas sin modificar (OSPF/PPP, EIGRP/HDLC, anillo OSPF con prueba de redundancia, PPP-CHAP).

* `escenarios/escenarios_packet_tracer.md`: descripciones, resultados y hallazgos.
* `escenarios/esc1..4_*.pkt`: topologías listas para abrir en Packet Tracer 9.
* `escenarios/evidencias/`: capturas de ping, tracert, `show ip ospf neighbor` y `show ip route`.
* `escenarios/configs/escN/`: scripts por router y tabla de direccionamiento
  (se regeneran con `python generar_escenarios.py`).

## Limitaciones conocidas

* Una sede = un router; varias LAN por sede usan puertos Gigabit físicos (no subinterfaces/VLAN).
* Solo IPv4, OSPF de área única y EIGRP clásico.
* La estimación de ancho de banda es un modelo simplificado de dimensionamiento.
* El extractor por reglas no entiende números escritos en palabras ni descripciones complejas.
