"""
Evaluación del componente de IA (extracción de requisitos).
Compara el extractor por reglas y el LLM contra casos con respuesta conocida.

Uso:
  python evaluar_ia.py                                   # solo reglas
  python evaluar_ia.py --proveedor gemini --modelo gemini-3.5-flash --api-key TU_KEY
  python evaluar_ia.py --proveedor ollama --modelo llama3.1
"""
import argparse
import json
import os
import time

from core.extractor_reglas import extraer_por_reglas
from core.llm import extraer_con_llm
from core.modelo import normalizar

CAMPOS = ["hosts", "protocolo", "encapsulamiento", "enlaces", "red_base"]


def resumen(req):
    r, _, _ = normalizar(req)
    return {"hosts": sorted(l["hosts"] for l in r["lans"]), "protocolo": r["enrutamiento"]["protocolo"],
            "encapsulamiento": r["encapsulamiento"], "enlaces": len(r["enlaces"]), "red_base": r["red_base"]}


def evaluar(nombre, funcion, casos):
    aciertos = {c: 0 for c in CAMPOS}
    totales = {c: 0 for c in CAMPOS}
    completos = 0
    print(f"\n=== {nombre} ===")
    for i, caso in enumerate(casos, 1):
        try:
            obtenido = resumen(funcion(caso["texto"]))
        except Exception as e:  # noqa: BLE001
            obtenido = {}
            print(f"  caso {i}: ERROR {e}")
        ok_todo = True
        for c, v in caso["esperado"].items():
            totales[c] += 1
            if obtenido.get(c) == v:
                aciertos[c] += 1
            else:
                ok_todo = False
                print(f"  caso {i}: {c} esperado={v} obtenido={obtenido.get(c)}")
        completos += ok_todo
    for c in CAMPOS:
        if totales[c]:
            print(f"  {c:<16} {aciertos[c]}/{totales[c]}  ({100 * aciertos[c] / totales[c]:.0f} %)")
    print(f"  Casos 100 % correctos: {completos}/{len(casos)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--proveedor", choices=["gemini", "openai", "ollama"])
    ap.add_argument("--modelo", default="")
    ap.add_argument("--api-key", default=os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY") or "")
    ap.add_argument("--base-url", default="")
    ap.add_argument("--casos", default=os.path.join(os.path.dirname(__file__), "escenarios", "casos_extraccion.json"))
    a = ap.parse_args()
    with open(a.casos, encoding="utf-8") as f:
        casos = json.load(f)

    evaluar("Reglas (línea base sin IA)", extraer_por_reglas, casos)
    if a.proveedor:
        def llm(t):
            time.sleep(1)  # evita límites de peticiones por minuto en planes gratuitos
            return extraer_con_llm(t, a.proveedor, a.modelo, a.api_key, a.base_url)
        evaluar(f"LLM {a.proveedor} {a.modelo}", llm, casos)
