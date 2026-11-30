"""Diagrama de la topología con NetworkX + Matplotlib."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import networkx as nx  # noqa: E402


def dibujar_topologia(plan: dict, req: dict):
    G = nx.Graph()
    routers = plan["routers"]
    for r in routers.values():
        G.add_node(r["hostname"], tipo="router")
    etiquetas_aristas = {}
    for r in routers.values():
        for it in r["interfaces"]:
            if it["tipo"] == "LAN":
                nodo = f"{it['lan']}\n{it['red']}/{it['prefijo']}"
                G.add_node(nodo, tipo="lan")
                G.add_edge(r["hostname"], nodo)
                etiquetas_aristas[(r["hostname"], nodo)] = it["nombre"].replace("GigabitEthernet", "G")
    vistos = set()
    for r in routers.values():
        for it in r["interfaces"]:
            if it["tipo"] != "WAN":
                continue
            clave = frozenset((r["hostname"], it["peer"], it["red"]))
            if clave in vistos:
                continue
            vistos.add(clave)
            G.add_edge(r["hostname"], it["peer"], wan=True)
            etiquetas_aristas[(r["hostname"], it["peer"])] = f"{it['red']}/{it['prefijo']}"

    pos = nx.spring_layout(G, seed=7, k=1.2)
    fig, ax = plt.subplots(figsize=(10, 7))
    nodos_r = [n for n, d in G.nodes(data=True) if d.get("tipo") == "router"]
    nodos_l = [n for n, d in G.nodes(data=True) if d.get("tipo") == "lan"]
    wan = [(u, v) for u, v, d in G.edges(data=True) if d.get("wan")]
    lan = [(u, v) for u, v, d in G.edges(data=True) if not d.get("wan")]
    nx.draw_networkx_edges(G, pos, edgelist=wan, width=2.5, edge_color="#c0392b", style="dashed", ax=ax)
    nx.draw_networkx_edges(G, pos, edgelist=lan, width=1.5, edge_color="#7f8c8d", ax=ax)
    nx.draw_networkx_nodes(G, pos, nodelist=nodos_r, node_color="#2e86c1", node_size=1400, node_shape="o", ax=ax)
    nx.draw_networkx_nodes(G, pos, nodelist=nodos_l, node_color="#abebc6", node_size=2600, node_shape="s", ax=ax)
    pos_etq = {n: (x, y - 0.11) for n, (x, y) in pos.items()}
    nx.draw_networkx_labels(G, pos_etq, labels={n: n for n in nodos_r}, font_color="#1b4f72", font_size=9,
                            font_weight="bold", ax=ax,
                            bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.8, "pad": 1})
    nx.draw_networkx_labels(G, pos, labels={n: "R" for n in nodos_r}, font_color="white", font_size=12,
                            font_weight="bold", ax=ax)
    nx.draw_networkx_labels(G, pos, labels={n: n for n in nodos_l}, font_size=7, ax=ax)
    nx.draw_networkx_edge_labels(G, pos, edge_labels=etiquetas_aristas, font_size=7, ax=ax)
    ax.set_title(f"Topología — {req['enrutamiento']['protocolo']} / {req['encapsulamiento']} "
                 f"(rojo: WAN, gris: LAN)")
    ax.axis("off")
    fig.tight_layout()
    return fig
