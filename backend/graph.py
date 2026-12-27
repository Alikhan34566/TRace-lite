"""Граф переводов: счета — узлы, переводы между двумя счетами — одна стрелка."""
import networkx as nx

from backend.graph_utils import find_hubs


def build_graph(transactions, start=None, end=None, exclude_hubs=False):
    """Граф за промежуток от start (включительно) до end (не включая)."""
    hubs = set(find_hubs(transactions))  # до фильтра: за короткий промежуток магазин не похож на хаб
    if start is not None:
        transactions = transactions[transactions["timestamp"] >= start]
    if end is not None:
        transactions = transactions[transactions["timestamp"] < end]
    transactions = transactions.sort_values("timestamp", kind="stable")

    graph = nx.DiGraph()
    columns = ("from_account", "to_account", "amount_kzt", "timestamp", "tx_id")
    for src, dst, kzt, when, tx_id in zip(*(transactions[c] for c in columns)):
        if exclude_hubs and (src in hubs or dst in hubs):
            continue
        if not graph.has_edge(src, dst):
            graph.add_edge(src, dst, total_kzt=0, count=0, first_ts=when, last_ts=when, tx_ids=[])
        edge = graph.edges[src, dst]
        edge["total_kzt"] += kzt
        edge["count"] += 1
        edge["last_ts"] = when
        edge["tx_ids"].append(tx_id)
    for account, node in graph.nodes(data=True):
        node["is_hub"] = account in hubs
    return graph


def neighborhood(graph, account, steps=1):
    """Счёт и его соседи в обе стороны. Хаб среди соседей виден, но дальше через него не идём."""
    found = newest = {account}
    for _ in range(steps):
        passable = [n for n in newest if n == account or not graph.nodes[n]["is_hub"]]
        newest = {other for n in passable for other in nx.all_neighbors(graph, n)} - found
        found = found | newest
    return graph.subgraph(found)
