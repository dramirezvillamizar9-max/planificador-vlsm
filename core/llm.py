"""
Componente de IA: el LLM SOLO convierte la descripción en lenguaje natural
en requisitos estructurados (JSON). No calcula direcciones ni escribe comandos.

Proveedores soportados (vía HTTP con `requests`, sin SDKs):
  - gemini  : Google Gemini (API key de Google AI Studio)
  - openai  : OpenAI o cualquier API compatible (Groq, OpenRouter, LM Studio...) cambiando base_url
  - ollama  : modelo local con Ollama (http://localhost:11434)
"""
import json
import re
import time

import requests

from .modelo import ESQUEMA_TEXTO, SERVICIOS_VALIDOS

PROMPT_SISTEMA = f"""Eres un asistente que extrae requisitos de red de una descripción en español.
Devuelve EXCLUSIVAMENTE un objeto JSON válido con este esquema:
{ESQUEMA_TEXTO}

Reglas:
- No calcules subredes, máscaras ni direcciones: solo extrae datos.
- Cada sede (sede principal, sucursal, oficina, edificio...) es un router. Crea una LAN por cada grupo de hosts mencionado.
- Si dice "dos sucursales de 50 y 20", crea dos sedes distintas (p. ej. "Sucursal1" con 50 y "Sucursal2" con 20).
- Si la sede tiene un nombre propio (p. ej. "sede Cúcuta"), úsalo como nombre.
- Si una sede tiene varias áreas o VLAN con hosts distintos, crea varias LAN para la misma sede.
- "hosts", "equipos", "PCs", "usuarios" o "estaciones" cuentan como hosts. "usuarios" también llena el campo usuarios.
- servicios: solo valores de {SERVICIOS_VALIDOS}; si no se mencionan, usa ["web","correo"].
- Si no se describe cómo se conectan las sedes, conecta todas a la sede principal (estrella).
  "anillo" = cada sede con la siguiente y la última con la primera; "malla" = todas con todas.
- medio = "serial" salvo que se diga Ethernet, fibra o Gigabit entre routers.
- Si no se menciona red base usa null. Si no se menciona protocolo usa "OSPF"; encapsulamiento por defecto "PPP".
- autenticacion_chap = true solo si se menciona CHAP o autenticación PPP.
- prefijo_p2p = 31 solo si se pide /31 para los enlaces; si no, 30.
- No inventes sedes ni hosts que no estén en el texto.
"""

EJEMPLO_USUARIO = "Sede principal con 120 hosts, dos sucursales de 50 y 20, enlaces seriales con PPP, OSPF en área 0"
EJEMPLO_RESPUESTA = json.dumps({
    "red_base": None, "prefijo_p2p": 30,
    "enrutamiento": {"protocolo": "OSPF", "proceso": 1, "area": 0, "as": 100},
    "encapsulamiento": "PPP", "autenticacion_chap": False, "hub": "Principal",
    "sedes": [{"nombre": "Principal", "usuarios": 120, "servicios": ["web", "correo"]},
              {"nombre": "Sucursal1", "usuarios": 50, "servicios": ["web", "correo"]},
              {"nombre": "Sucursal2", "usuarios": 20, "servicios": ["web", "correo"]}],
    "lans": [{"sede": "Principal", "nombre": "LAN-Principal", "hosts": 120},
             {"sede": "Sucursal1", "nombre": "LAN-Sucursal1", "hosts": 50},
             {"sede": "Sucursal2", "nombre": "LAN-Sucursal2", "hosts": 20}],
    "enlaces": [{"a": "Principal", "b": "Sucursal1", "medio": "serial"},
                {"a": "Principal", "b": "Sucursal2", "medio": "serial"}],
}, ensure_ascii=False)


class ErrorLLM(Exception):
    pass


def _extraer_json(texto: str) -> dict:
    """Tolera respuestas con ```json ... ``` o texto alrededor."""
    texto = re.sub(r"```(?:json)?", "", texto).strip()
    ini, fin = texto.find("{"), texto.rfind("}")
    if ini < 0 or fin < 0:
        raise ErrorLLM(f"La respuesta del modelo no contiene JSON: {texto[:300]}")
    try:
        return json.loads(texto[ini:fin + 1])
    except json.JSONDecodeError as e:
        raise ErrorLLM(f"JSON inválido devuelto por el modelo: {e}") from e


def _mensajes(descripcion: str) -> list:
    return [
        {"role": "system", "content": PROMPT_SISTEMA},
        {"role": "user", "content": EJEMPLO_USUARIO},
        {"role": "assistant", "content": EJEMPLO_RESPUESTA},
        {"role": "user", "content": descripcion},
    ]


REINTENTOS = 3  # para 429 (límite de peticiones) y 5xx (modelo saturado)


def _post(url, cuerpo, timeout, headers=None, nombre="El servicio"):
    """POST con reintentos y espera creciente; convierte errores de red en ErrorLLM."""
    ultimo = ""
    for intento in range(REINTENTOS):
        try:
            r = requests.post(url, headers=headers or {}, json=cuerpo, timeout=timeout)
        except requests.Timeout:
            ultimo = f"{nombre} no respondió en {timeout} s."
        except requests.ConnectionError as e:
            raise ErrorLLM(f"No se pudo conectar con {nombre}: revise la conexión a internet.") from e
        else:
            if r.status_code == 200:
                return r
            ultimo = f"{nombre} respondió {r.status_code}: {r.text[:300]}"
            if r.status_code not in (429, 500, 502, 503, 504):
                raise ErrorLLM(ultimo)
        time.sleep(2 * (intento + 1))
    raise ErrorLLM(ultimo + f" (tras {REINTENTOS} intentos)")


def _gemini(descripcion, api_key, modelo, timeout):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
    contenido = []
    for m in _mensajes(descripcion)[1:]:
        contenido.append({"role": "model" if m["role"] == "assistant" else "user",
                          "parts": [{"text": m["content"]}]})
    cuerpo = {
        "systemInstruction": {"parts": [{"text": PROMPT_SISTEMA}]},
        "contents": contenido,
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    r = _post(url, cuerpo, timeout, headers={"x-goog-api-key": api_key}, nombre="Gemini")
    try:
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError) as e:
        raise ErrorLLM(f"Respuesta inesperada de Gemini: {r.text[:300]}") from e


def _openai(descripcion, api_key, modelo, timeout, base_url):
    url = base_url.rstrip("/") + "/chat/completions"
    cuerpo = {"model": modelo, "messages": _mensajes(descripcion), "temperature": 0,
              "response_format": {"type": "json_object"}}
    r = _post(url, cuerpo, timeout, headers={"Authorization": f"Bearer {api_key}"}, nombre="La API")
    return r.json()["choices"][0]["message"]["content"]


def _ollama(descripcion, modelo, timeout, base_url):
    url = base_url.rstrip("/") + "/api/chat"
    cuerpo = {"model": modelo, "messages": _mensajes(descripcion), "stream": False,
              "format": "json", "options": {"temperature": 0}}
    try:
        r = requests.post(url, json=cuerpo, timeout=timeout)
    except requests.ConnectionError as e:
        raise ErrorLLM("No se pudo conectar con Ollama. ¿Está ejecutándose `ollama serve`?") from e
    if r.status_code != 200:
        raise ErrorLLM(f"Ollama respondió {r.status_code}: {r.text[:300]}")
    return r.json()["message"]["content"]


def extraer_con_llm(descripcion: str, proveedor: str, modelo: str, api_key: str = "",
                    base_url: str = "", timeout: int = 60) -> dict:
    proveedor = proveedor.lower()
    if proveedor == "gemini":
        if not api_key:
            raise ErrorLLM("Falta la API key de Gemini.")
        texto = _gemini(descripcion, api_key, modelo, timeout)
    elif proveedor == "openai":
        if not api_key:
            raise ErrorLLM("Falta la API key.")
        texto = _openai(descripcion, api_key, modelo, timeout, base_url or "https://api.openai.com/v1")
    elif proveedor == "ollama":
        texto = _ollama(descripcion, modelo, timeout, base_url or "http://localhost:11434")
    else:
        raise ErrorLLM(f"Proveedor desconocido: {proveedor}")
    return _extraer_json(texto)
