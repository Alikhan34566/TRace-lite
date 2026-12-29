/** Большой граф: самые крупные соседи остаются, остальные собираются в узел «ещё N» своей роли. */
const LIMIT = 15;
const NEIGHBORS = 12; // вместе с самим счётом и двумя узлами «ещё N» выходит 15
const RING_MIN = 3;

/** Счета кольца или цепочки по порядку: у них три и больше разных шагов, у сбора-раздачи только два. */
export function routeOrder({ edges }) {
  const steps = edges.filter((edge) => edge.step).sort((a, b) => a.step - b.step);
  return new Set(steps.map((edge) => edge.step)).size >= RING_MIN ? [...new Set(steps.flatMap((edge) => [edge.from, edge.to]))] : [];
}

/** Счета кольца: деньги вернулись к первому. У цепочки пусто. */
export function ringOrder(trail) {
  const route = routeOrder(trail), last = Math.max(...trail.edges.map((edge) => edge.step ?? 0));
  return trail.edges.some((edge) => edge.step === last && edge.to === route[0]) ? route : [];
}

export function fold(trail) {
  const { account, nodes, edges } = trail;
  if (nodes.length <= LIMIT) return { nodes, edges };
  const ring = new Set(routeOrder(trail)), money = new Map();
  for (const { from, to, total_kzt } of edges) {
    for (const name of [from, to]) money.set(name, (money.get(name) ?? 0) + total_kzt);
  }
  const rank = (node) => (ring.has(node.account) ? Infinity : money.get(node.account) ?? 0);
  const others = nodes.filter((node) => node.account !== account).sort((a, b) => rank(b) === rank(a) ? 0 : rank(b) - rank(a));
  const kept = [nodes.find((node) => node.account === account), ...others.slice(0, NEIGHBORS)];

  const groups = new Map(), nameOf = new Map(kept.map((node) => [node.account, node.account]));
  for (const { account: hidden, role } of others.slice(NEIGHBORS)) {
    const name = `group:${role}`; // двоеточия в номере счёта не бывает, поэтому имена не совпадут
    if (!groups.has(name)) groups.set(name, { account: name, group: role, role, size: 0 });
    groups.get(name).size += 1;
    nameOf.set(hidden, name);
  }
  const merged = new Map();
  for (const edge of edges) {
    const from = nameOf.get(edge.from), to = nameOf.get(edge.to), key = `${from}>${to}>${edge.step}`;
    const same = merged.get(key);
    merged.set(key, same ? { ...same, count: same.count + edge.count, total_kzt: same.total_kzt + edge.total_kzt,
      transfers: [...same.transfers, ...edge.transfers] } : { ...edge, from, to });
  }
  return { nodes: [...kept, ...groups.values()], edges: [...merged.values()] };
}
