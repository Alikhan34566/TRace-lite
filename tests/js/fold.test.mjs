import assert from "node:assert/strict";
import { test } from "node:test";
import { fold, ringOrder, routeOrder } from "../../frontend/js/fold.js";

const edge = (from, to, total_kzt, step = null, count = 1) => ({ from, to, total_kzt, step, count, transfers: [{ tx_id: from + to }] });

/** Дроп: 25 отправителей, 5 получателей. */
function drop() {
  const senders = Array.from({ length: 25 }, (_, n) => `S${n}`), receivers = Array.from({ length: 5 }, (_, n) => `R${n}`);
  return {
    account: "DROP",
    nodes: [{ account: "DROP", role: "transit" }, ...senders.map((account) => ({ account, role: "victim" })),
      ...receivers.map((account) => ({ account, role: "receiver" }))],
    edges: [...senders.map((from, n) => edge(from, "DROP", 1000 + n, 1)), ...receivers.map((to) => edge("DROP", to, 9000, 2))],
  };
}
const sum = (edges, key) => edges.reduce((all, one) => all + one[key], 0);

test("маленький граф не меняется", () => {
  const trail = { account: "A", nodes: [{ account: "A" }, { account: "B" }], edges: [edge("A", "B", 5)] };
  assert.deepEqual(fold(trail), { nodes: trail.nodes, edges: trail.edges });
});

test("большой граф: не больше 15 узлов, деньги и переводы не теряются", () => {
  const trail = drop(), folded = fold(trail);
  assert.ok(folded.nodes.length <= 15);
  assert.equal(folded.nodes.reduce((all, node) => all + (node.size ?? 1), 0), 31);
  assert.equal(sum(folded.edges, "total_kzt"), sum(trail.edges, "total_kzt"));
  assert.equal(sum(folded.edges, "count"), 30);
  assert.equal(folded.edges.flatMap((one) => one.transfers).length, 30);
  assert.ok(folded.nodes.some((node) => node.account === "S24") && !folded.nodes.some((node) => node.account === "S0"));
  assert.equal(folded.edges.find((one) => one.from === "group:victim").step, 1);
  assert.equal(trail.edges[0].count, 1); // исходные данные не портим: «показать всё» берёт их снова
});

test("кольцо не сворачивается, даже если суммы в нём меньше", () => {
  const trail = drop();
  for (const one of trail.edges) one.step = null; // если есть кольцо, бэкенд нумерует только его
  trail.nodes.push({ account: "X", role: "transit" }, { account: "Y", role: "source" });
  trail.edges.push(edge("DROP", "X", 1, 1), edge("X", "Y", 1, 2), edge("Y", "DROP", 1, 3));
  const names = fold(trail).nodes.map((node) => node.account);
  assert.ok(names.includes("X") && names.includes("Y"));
});

test("цепочка: счета по порядку, и это не кольцо", () => {
  const steps = [edge("C", "D", 7, 3), edge("A", "B", 9, 1), edge("B", "C", 8, 2)];
  assert.deepEqual([routeOrder({ edges: steps }), ringOrder({ edges: steps })], [["A", "B", "C", "D"], []]);
  const ring = [edge("A", "B", 9, 1), edge("B", "C", 8, 2), edge("C", "A", 7, 3)];
  assert.deepEqual([routeOrder({ edges: ring }), ringOrder({ edges: ring })], [["A", "B", "C"], ["A", "B", "C"]]);
  assert.deepEqual([routeOrder(drop()), ringOrder(drop())], [[], []]);
});
