/** Панель 2: граф выбранного счёта и таблица переводов по стрелке. Роли и шаги приходят с сервера. */
import { $, css, el } from "./dom.js";
import { fold, ringOrder, routeOrder } from "./fold.js";
import { dateText, money, shortName } from "./format.js";
import { plural, t } from "./i18n.js";
import { revealTrail, stopTrail } from "./motion.js";
import { TIMES } from "./player.js";

const ROLES = ["source", "transit", "receiver", "victim", "normal"];
const ROW = 62, COLUMN = 104; // меньше нельзя: подписи под узлами налезут друг на друга
const TIGHT = 78; // столбцы ближе уже не ставим: подписи рядом стоящих счетов сольются
const SIDE = 44; // от края панели до середины крайнего узла: половина подписи и запас
const ROOMY = 600, LARGEST = 1.35; // px: панель больше этого, и граф растёт вместе с ней, но не сильнее чем в 1,35 раза
const READABLE = 12; // px: мельче подписи не сжимаем, дальше граф двигают мышью
let cy, trail, edge, onOpen, onHint, onChange;
let hasReasons = false, partners = 0, expanded = false, free = false, hiddenRoles = new Set(), at = -1;
let placed = "", showing = false; // при каком размере разложен граф; идёт ли «Показать путь»

const icon = (role) => `static/icons/${role}.svg`;
const nameOf = (node) => (node.group ? t("ui/more_accounts", { size: node.size }) : shortName(node.account));

/** Кольцо: счета по кругу, соседи снаружи рядом со своим счётом. */
function ringPlaces(ring, nodes, edges, width, height) {
  const places = {}, rx = width * 0.25, ry = height * 0.25;
  const put = (name, angle, far) => {
    places[name] = { x: width / 2 + rx * far * Math.cos(angle), y: height / 2 + ry * far * Math.sin(angle) };
  };
  const angleOf = (n) => (n / ring.length - 0.25) * Math.PI * 2, around = new Map(ring.map((name) => [name, []]));
  ring.forEach((name, n) => put(name, angleOf(n), 1));
  for (const { account } of nodes.filter((node) => !around.has(node.account))) {
    const link = edges.find(({ from, to }) => (from === account && around.has(to)) || (to === account && around.has(from)));
    around.get(link ? (link.from === account ? link.to : link.from) : ring[0]).push(account);
  }
  ring.forEach((name, n) => around.get(name).forEach((other, k, all) => put(other, angleOf(n) + (k - (all.length - 1) / 2) * 0.42, 1.78)));
  return places;
}

/** Цепочка: счета слева направо по порядку, через один выше и ниже, чтобы подписи не слились. Соседи рядом со своим счётом. */
function chainPlaces(chain, nodes, edges, width, height) {
  const places = {}, step = (width - 2 * SIDE) / (chain.length - 1), shift = step < COLUMN ? ROW / 2 : 0, beside = new Map();
  chain.forEach((name, n) => { places[name] = { x: SIDE + step * n, y: height / 2 + (n % 2 ? shift : -shift) }; });
  for (const { account } of nodes.filter((node) => !places[node.account])) {
    const link = edges.find(({ from, to }) => (from === account && chain.includes(to)) || (to === account && chain.includes(from)));
    const near = link ? (link.from === account ? link.to : link.from) : chain[0], n = beside.get(near) ?? 0, { x, y } = places[near];
    beside.set(near, n + 1);
    places[account] = { x, y: y + (n % 2 ? 1 : -1) * ROW * 1.4 * (Math.floor(n / 2) + 1) };
  }
  return places;
}

/** Остальные схемы: деньги идут слева направо, кто прислал — слева, кто получил — справа. */
function flowPlaces(account, nodes, edges, width, height) {
  const senders = new Set(edges.filter((one) => one.to === account).map((one) => one.from));
  const inColumn = Math.max(1, Math.floor((height - 20) / ROW)), columnsOf = (group) => Math.ceil(group.length / inColumn);
  const left = nodes.filter((node) => senders.has(node.account)), right = nodes.filter((node) => node.account !== account && !senders.has(node.account));
  // Столбцы не помещаются в свою половину: счёт сдвигается туда, где соседей меньше
  const crowded = COLUMN * (Math.max(columnsOf(left), columnsOf(right)) + 0.6) > width / 2;
  const step = crowded ? Math.max(TIGHT, (width - 2 * SIDE) / (columnsOf(left) + columnsOf(right))) : COLUMN;
  // Соседи только с одной стороны: сдвигаем счёт в другую, иначе половина панели пустая
  const middle = crowded ? SIDE + step * columnsOf(left) : width * (!left.length ? 0.3 : !right.length ? 0.7 : 0.5);
  const places = { [account]: { x: middle, y: height / 2 } };
  for (const [side, group] of [[-1, left], [1, right]]) {
    const columns = columnsOf(group), each = Math.ceil(group.length / columns), edgeX = crowded ? step * columns : width / 2 - 60;
    group.forEach((node, n) => {
      const column = Math.floor(n / each), inThis = Math.min(each, group.length - column * each);
      const gap = Math.min(height / inThis, ROW * 1.7);
      places[node.account] = { x: middle + side * (edgeX - column * step),
        y: height / 2 + (n % each - (inThis - 1) / 2) * gap + (column % 2 ? 12 : -8) };
    });
  }
  return places;
}

/** Свободный вид шире панели: сдвигаем узлы ближе, а подписи не уменьшаем. */
function squeeze(width, height) {
  const nodes = cy.nodes(), limits = { x: [SIDE, width - SIDE], y: [26, height - 46] }; // снизу больше: под узлом подпись
  const spots = nodes.map((node) => ({ ...node.position() })), keep = (value, [from, to]) => Math.min(to, Math.max(from, value));
  for (const axis of ["x", "y"]) {
    const all = spots.map((spot) => spot[axis]), low = Math.min(...all), span = Math.max(...all) - low || 1, [from, to] = limits[axis];
    spots.forEach((spot, n) => { spot[axis] = from + (all[n] - low) / span * (to - from); });
  }
  // Сблизили, и соседи могли налезть друг на друга: раздвигаем по той оси, где ближе до свободного места
  for (let turn = 0; turn < 80; turn++) for (const a of spots) for (const b of spots) {
    const gapX = TIGHT - Math.abs(a.x - b.x), gapY = ROW - Math.abs(a.y - b.y);
    if (a === b || gapX <= 0 || gapY <= 0) continue;
    const axis = gapX < gapY ? "x" : "y", push = Math.min(gapX, gapY) / 2 * (a[axis] < b[axis] ? -1 : 1);
    a[axis] = keep(a[axis] + push, limits[axis]);
    b[axis] = keep(b[axis] - push, limits[axis]);
  }
  nodes.forEach((node, n) => { node.position(spots[n]); });
}

/** Номер шага стоит у крайнего счёта. Если там чужой узел, подпись или другой номер, сдвигаем его дальше по стрелке. */
function clearSteps() {
  const busy = cy.nodes().flatMap((node) => {
    const { x, y } = node.position(), r = node.width() / 2;
    return [[x - r, y - r, x + r, y + r], [x - 36, y + r + 2, x + 36, y + r + 22]];
  });
  for (const edge of cy.edges(".gather, .scatter")) {
    const side = edge.hasClass("gather") ? "source" : "target", near = edge[side](), far = side === "source" ? edge.target() : edge.source();
    const from = near.position(), to = far.position(), length = Math.hypot(to.x - from.x, to.y - from.y) || 1, start = near.width() / 2 + 6;
    const boxAt = (offset) => {
      const part = (start + offset) / length, x = from.x + (to.x - from.x) * part, y = from.y + (to.y - from.y) * part;
      return [x - 9, y - 11, x + 9, y + 11];
    };
    const free = (offset) => { const [x1, y1, x2, y2] = boxAt(offset); return !busy.some((box) => x1 < box[2] && x2 > box[0] && y1 < box[3] && y2 > box[1]); };
    let offset = 34;
    for (let next = 14; next < length - start - far.width() / 2 - 14; next += 4) if (free(next) && (!free(offset) || Math.abs(next - 34) < Math.abs(offset - 34))) offset = next;
    const fits = free(offset); // места нет совсем: обрывок цифры хуже, чем её отсутствие
    edge.style(`${side}-text-offset`, offset).toggleClass("quiet", !fits);
    if (fits) busy.push(boxAt(offset));
  }
}

function place() {
  onChange();
  if (!cy || !cy.width()) return;
  placed = `${cy.width()} ${cy.height()}`;
  const scale = Math.min(LARGEST, Math.max(1, Math.min(cy.width(), cy.height()) / ROOMY));
  const { nodes, edges } = view(), width = cy.width() / scale, height = cy.height() / scale - 24, ring = ringOrder(trail), route = routeOrder(trail);
  cy.edges().removeClass("quiet").removeStyle("source-text-offset target-text-offset");
  cy.edges("[step > 1]").toggleClass("scatter", free && !route.length); // в свободном виде цифры у края: в центре им тесно
  if (free) cy.layout({ name: "cose", animate: false, randomize: false, padding: 16, nodeRepulsion: 9000, idealEdgeLength: 90, nodeDimensionsIncludeLabels: true }).run();
  else {
    const places = ring.length ? ringPlaces(ring, nodes, edges, width, height)
      : route.length ? chainPlaces(route, nodes, edges, width, height) : flowPlaces(trail.account, nodes, edges, width, height);
    cy.nodes().positions((node) => places[node.id()]);
    cy.zoom(scale).pan({ x: 0, y: 0 });
  }
  const box = cy.elements().boundingBox();
  if (free || box.x1 < 0 || box.y1 < 0 || box.x2 > width || box.y2 > height + 24) cy.fit(undefined, 16);
  if (cy.zoom() > scale) cy.zoom(scale).center();
  const smallest = READABLE / parseFloat(css("--size-label"));
  if (cy.zoom() >= smallest) return clearSteps();
  const close = free && cy.zoom() > smallest * 0.7; // намного больше панели: не сжимаем, граф двигают мышью
  if (close) squeeze(cy.width() / smallest, cy.height() / smallest);
  cy.zoom(smallest);
  if (close) cy.pan({ x: 0, y: 0 });
  else cy.center(cy.getElementById(trail.account));
  clearSteps();
}

const view = () => (expanded ? trail : fold(trail));

function style() {
  const text = { "font-family": css("--mono"), "font-size": css("--size-label"), color: css("--text") };
  return [
    { selector: "node", style: { ...text, width: 32, height: 32, label: "data(label)", "text-valign": "bottom", "text-margin-y": 4,
      "background-color": "data(color)", "background-image": "data(icon)", "background-width": 18, "background-height": 18,
      "text-background-color": css("--bg"), "text-background-opacity": 0.85, "text-background-padding": 1, "overlay-opacity": 0 } },
    { selector: "node[?group]", style: { "border-width": 2, "border-style": "dashed", "border-color": css("--text"), color: css("--label") } },
    { selector: "node.opened", style: { width: 42, height: 42, "background-width": 24, "background-height": 24,
      "outline-width": 3, "outline-offset": 4, "outline-color": css("--text"), "font-weight": 500 } },
    { selector: "node.cursor", style: { "outline-width": 2, "outline-offset": 3, "outline-style": "dashed", "outline-color": css("--text") } },
    { selector: "edge", style: { width: 1.5, "line-style": "dashed", "line-dash-pattern": [5, 5], "line-color": css("--edge"),
      "target-arrow-color": css("--edge"), "target-arrow-shape": "triangle", "arrow-scale": 0.9, "curve-style": "bezier",
      "source-distance-from-node": 6, "target-distance-from-node": 6, "overlay-opacity": 0 } },
    { selector: "edge[?step]", style: { ...text, width: 2, "line-color": css("--label"), "target-arrow-color": css("--label"),
      label: "data(step)", color: css("--bg"), "font-weight": 500, "text-background-color": css("--text"), "text-background-opacity": 1,
      "text-background-shape": "roundrectangle", "text-background-padding": 4 } },
    // Много отправителей к одному счёту: цифра у отправителя, иначе посередине они налезают друг на друга
    { selector: "edge.gather", style: { label: "", "source-label": "data(step)", "source-text-offset": 34 } },
    { selector: "edge.scatter", style: { label: "", "target-label": "data(step)", "target-text-offset": 34 } },
    { selector: "edge.quiet", style: { "source-label": "", "target-label": "" } },
    // «Показать путь»: лишнее гаснет, шаг до своей очереди тише, пройденный сплошной и светлый
    { selector: ".off", style: { opacity: 0.25 } },
    { selector: ".off.fading", style: { "transition-property": "opacity", "transition-duration": `${TIMES.dim}ms`, "transition-timing-function": "ease-out" } },
    { selector: "edge.path", style: { "text-background-color": css("--label") } },
    { selector: "edge.running", style: { "line-opacity": 0 } }, // линию рисует слой под графом
    { selector: "edge.lit", style: { width: 3, "line-style": "solid", "line-color": css("--text"), "target-arrow-color": css("--text"), "text-background-color": css("--text") } },
    { selector: "edge.opened, edge.hinted, edge:active", style: { width: 3, "line-color": css("--text"), "target-arrow-color": css("--text") } },
  ];
}

function drawLegend() {
  const roles = ROLES.filter((role) => trail.nodes.some((node) => node.role === role));
  $("legend").replaceChildren(...roles.map((role) => {
    const item = el("li"), mark = el("i");
    mark.style.setProperty("--role", `var(--role-${role})`);
    mark.style.backgroundImage = `url("${icon(role)}")`;
    item.append(mark, t(`roles/${role}`));
    return item;
  }));
  if (trail.edges.some((one) => one.step)) {
    const item = el("li");
    item.append(el("b", "", "1"), t("ui/step_legend"));
    $("legend").append(item);
  }
  $("roles").replaceChildren($("roles").firstElementChild, ...roles.map((role) => {
    const label = el("label"), box = el("input");
    Object.assign(box, { type: "checkbox", checked: !hiddenRoles.has(role) });
    box.addEventListener("change", () => {
      hiddenRoles[box.checked ? "delete" : "add"](role);
      filterRoles();
    });
    label.append(box, t(`roles/${role}`));
    return label;
  }));
}

/** Счётчик считает настоящие счета: узел «ещё 17» — это семнадцать. */
function filterRoles() {
  for (const node of cy.nodes()) {
    node.style("display", hiddenRoles.has(node.data("role")) && node.id() !== trail.account ? "none" : "element");
  }
  const seen = cy.nodes().filter((node) => node.visible()), links = cy.edges().filter((one) => one.visible());
  const sum = (items, key) => items.reduce((all, one) => all + (one.data(key) || 1), 0);
  $("trail-count").textContent = `${plural("ui/accounts_count", sum(seen, "size"))} · ${plural("ui/transfers_count", sum(links, "count"))}`;
}

function draw() {
  onChange();
  stopTrail();
  cy?.destroy();
  at = -1;
  const { nodes, edges } = view();
  cy = window.cytoscape({
    container: $("graph"), style: style(), minZoom: 0.3, maxZoom: 2.5, boxSelectionEnabled: false, autounselectify: true,
    elements: [
      ...nodes.map((node) => ({ data: { id: node.account, label: nameOf(node), role: node.role, group: node.group, size: node.size,
        color: css(`--role-${node.role}`), icon: icon(node.role) }, classes: node.account === trail.account ? "opened" : "" })),
      ...edges.map((one, n) => ({ data: { id: `edge:${n}`, source: one.from, target: one.to, step: one.step, count: one.count, n },
        classes: one.step === 1 && !routeOrder(trail).length ? "gather" : "" })),
    ],
  });
  cy.on("tap", "node", ({ target }) => openNode(target));
  cy.on("tap", "edge", ({ target }) => drawTransfers(edges[target.data("n")], target));
  cy.on("mouseover", "node, edge", () => { $("graph").style.cursor = "pointer"; });
  cy.on("mouseout", "node, edge", () => { $("graph").style.cursor = ""; });
  cy.on("mouseover", "edge", ({ target }) => onHint(target.data("step") ?? null));
  cy.on("mouseout", "edge", () => onHint(null));
  const folded = fold(trail).nodes.length < trail.nodes.length;
  $("show-all").disabled = !folded;
  $("show-all").setAttribute("aria-pressed", expanded);
  $("show-all").setAttribute("aria-label", t(!folded ? "ui/all_shown" : expanded ? "ui/show_less" : "ui/show_all"));
  $("trail-note").textContent = [
    !hasReasons && t("ui/no_evidence"),
    hasReasons && !trail.hidden_accounts && partners > trail.nodes.length - 1 && t("ui/main_links", { count: partners }),
    trail.hidden_accounts && t("ui/hidden_accounts", { count: trail.hidden_accounts }),
  ].filter(Boolean).join(" ");
  drawLegend();
  filterRoles();
  place();
}

function openNode(node) {
  if (node.data("group")) toggleAll();
  else onOpen(node.id());
}

function toggleAll() {
  expanded = !expanded;
  closeTransfers();
  draw();
}

const ends = (name) => (name.startsWith("group:") ? t("ui/group") : name);

function drawTransfers(next, line) {
  onChange();
  edge = next;
  cy.edges().removeClass("opened");
  line?.addClass("opened");
  $("transfers").hidden = false;
  const proof = !edge.from;
  $("transfers").classList.toggle("proof", proof);
  $("transfers-title").textContent = proof ? proofTitle(edge) : `${ends(edge.from)} → ${ends(edge.to)}: ${money(edge.total_kzt)}`;
  $("transfers-rows").replaceChildren(...transferRows(edge));
  $("transfers-note").textContent = transfersNote(edge);
}

/** Строки таблицы. Без from это «Основание»: счета в переводах разные, поэтому видны и они. */
export const transferRows = (edge) => edge.transfers.map(({ tx_id, timestamp, from, to, amount, currency }) => {
  const row = el("tr"), sum = el("td", "num", money(amount, currency === "KZT" ? "₸" : currency));
  row.append(el("td", "", dateText(timestamp)), sum); // сумма раньше счетов: длинные номера вытолкнули бы её за край
  if (!edge.from) {
    row.prepend(el("td", "", tx_id));
    row.append(el("td", "", from), el("td", "", to));
  }
  return row;
});

export const transfersNote = (edge) => [
  edge.transfers.length < edge.count && t("ui/first_rows", { shown: edge.transfers.length, total: plural("ui/transfers_count", edge.count) }),
  edge.rule === "account_age" && t("ui/largest_only"),
].filter(Boolean).join(" ");

export function proofTitle({ step, rule, count }) {
  if (step) return `${t("ui/step", { step })}: ${money(trail.steps.find((one) => one.step === step).amount_kzt)}`;
  return `${t(`rule_names/${rule}`)}: ${plural("ui/transfers_count", count)}`;
}

const stepLines = (step) => cy.edges(`[step = ${step ?? 0}]`);

export const asProof = ({ step, rule, tx_ids, transfers }) => ({ step, rule, count: tx_ids.length, transfers });

/** Переводы одной записи «Основания». */
export function openEvidence(one) {
  drawTransfers(asProof(one), stepLines(one.step));
  $("graph-cursor").textContent = $("transfers-title").textContent; // слышно в программе чтения с экрана
  $("transfers").scrollIntoView({ block: "nearest" }); // в узком окне граф выше досье
}

/** Переводы с клавиатуры: по очереди стрелки счёта под курсором графа, а без курсора открытого счёта. */
export function nextTransfers() {
  const seen = cy.nodes().filter((node) => node.visible()), node = seen[at] ?? cy.getElementById(trail.account);
  const { edges } = view(), stepOf = (line) => line.data("step") ?? Infinity; // сначала стрелки схемы
  const lines = node.connectedEdges().filter((one) => one.visible()).toArray().sort((a, b) => stepOf(a) - stepOf(b) || 0);
  if (!lines.length) return;
  const line = lines[(lines.findIndex((one) => edges[one.data("n")] === edge) + 1) % lines.length];
  drawTransfers(edges[line.data("n")], line);
  $("graph-cursor").textContent = $("transfers-title").textContent;
}

export function closeTransfers() {
  if ($("transfers").hidden) return false;
  $("transfers").hidden = true;
  edge = null;
  cy?.edges().removeClass("opened");
  return true;
}

export function closeRoles() {
  if ($("roles").hidden) return false;
  $("roles").hidden = true;
  $("filter").setAttribute("aria-expanded", false);
  return true;
}

/** Новый счёт: прошлые фильтр и раскрытие к нему не относятся. */
export function drawTrail(next, scored = false, counterparties = 0) {
  onChange();
  $("trail-empty").hidden = Boolean(next);
  $("trail").hidden = !next;
  closeTransfers();
  closeRoles();
  trail = next;
  hasReasons = scored;
  partners = counterparties;
  expanded = free = false;
  hiddenRoles = new Set();
  if (!trail) return;
  draw();
  revealTrail(cy);
}

/** Сменился язык: граф остаётся как был, меняются подписи. */
export function redrawTrail() {
  if (!trail) return;
  const open = edge;
  draw();
  if (open) drawTransfers(open, !open.from ? stepLines(open.step) : cy.edges().filter((one) => view().edges[one.data("n")] === open));
}

/** Плашка шага в объяснении: подсвечиваем все стрелки этого шага. */
export function hintEdges(step) {
  cy?.edges().removeClass("hinted");
  if (step && !showing) cy?.edges(`[step = ${step}]`).addClass("hinted"); // во время показа горит только его шаг
}

export const isFiltered = () => hiddenRoles.size > 0;

/** Граф картинкой на белом фоне. Цвета берутся из tokens.css, поэтому на миг включаем там светлые: экран моргнуть не успевает. */
export function picture() {
  stopTrail();
  cy.edges().removeStyle("opacity line-dash-offset"); // граф мог ещё появляться
  const root = document.documentElement;
  root.classList.add("paper");
  try {
    const outline = { selector: "node[!group]", style: { "border-width": 1.5, "border-color": css("--label") } }; // светлый узел на белом без неё не виден
    cy.style().fromJson([...style(), outline]).update();
    return cy.png({ full: true, scale: 2, bg: css("--bg") });
  } finally { // картинка не вышла: экран не должен остаться белым
    root.classList.remove("paper");
    cy.style().fromJson(style()).update();
  }
}

const pathOf = (line) => {
  const [from, to, middle] = [line.sourceEndpoint(), line.targetEndpoint(), line.controlPoints()?.[0]];
  return `M${from.x} ${from.y} ${middle ? `Q${middle.x} ${middle.y}` : "L"} ${to.x} ${to.y}`; // встречные стрелки изогнуты, остальные прямые
};

/** Готовит граф к показу пути. Всё, что отдаёт, в координатах графа: масштаб и сдвиг в viewport(). */
export function openPath({ still, onMove }) {
  stopTrail();
  if (closeTransfers()) { cy.resize(); place(); } // таблица закрылась, графу досталось её место
  closeRoles();
  hintEdges(null);
  cy.edges().removeStyle("opacity line-dash-offset"); // граф мог ещё появляться
  const path = cy.edges("[?step]"), rest = cy.elements().not(path).not(path.connectedNodes()).not(cy.getElementById(trail.account));
  const of = (step) => path.filter((line) => line.data("step") === step && line.visible());
  cy.batch(() => { path.addClass("path"); rest.addClass(still ? "off" : "off fading"); });
  cy.autoungrabify(true);
  cy.on("viewport", onMove);
  showing = onMove;
  return {
    viewport: () => ({ ...cy.pan(), zoom: cy.zoom() }),
    lines: (step) => of(step).map((line) => {
      const node = line.target(), { x, y } = node.position();
      return { d: pathOf(line), to: { id: node.id(), x, y, r: node.width() / 2 + (node.hasClass("opened") ? 11 : 6) } }; // у открытого счёта уже есть своя обводка
    }),
    show: (done, running) => cy.batch(() => path.forEach((line) => {
      const step = line.data("step");
      line.toggleClass("lit", step <= done).toggleClass("running", step === running);
    })),
  };
}

export function closePath() {
  if (!cy || !showing) return;
  cy.off("viewport", showing);
  showing = false;
  cy.autoungrabify(false);
  cy.batch(() => cy.elements().removeClass("off fading path running lit"));
}

/** change: граф сейчас перерисуется или закроется, показ пути надо убрать. */
export function setUpGraph(open, hint, change) {
  onOpen = open;
  onHint = hint;
  onChange = change;
  $("layout").addEventListener("click", () => { free = !free; place(); });
  $("show-all").addEventListener("click", toggleAll);
  $("filter").addEventListener("click", () => {
    onChange();
    if (closeRoles()) return;
    $("roles").hidden = false;
    $("filter").setAttribute("aria-expanded", true);
  });
  $("transfers-close").addEventListener("click", closeTransfers);
  $("graph").addEventListener("mouseleave", () => onHint(null)); // за краем графа Cytoscape о мыши уже не сообщает
  $("graph").addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key], seen = cy.nodes().filter((node) => node.visible());
    if (!step && !(event.key === "Enter" && seen[at])) return;
    if (showing && /Left|Right/.test(event.key)) return; // во время показа это шаги пути, их слушает main.js
    event.preventDefault();
    event.stopPropagation(); // иначе та же стрелка сдвинет и список
    if (!step) return openNode(seen[at]);
    at = (at + step + seen.length + (at < 0 && step < 0 ? 1 : 0)) % seen.length;
    cy.nodes().removeClass("cursor");
    seen[at].addClass("cursor");
    $("graph-cursor").textContent = `${seen[at].data("label")}, ${t(`roles/${seen[at].data("role")}`)}`;
  });
  new ResizeObserver(() => {
    cy?.resize();
    if (trail && cy && placed !== `${cy.width()} ${cy.height()}`) place();
  }).observe($("graph"));
}
