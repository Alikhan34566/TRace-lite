export const $ = (id) => document.getElementById(id);

/** Новый элемент. Текст ставим через textContent: в нём могут быть данные из файла. */
export function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== "") node.textContent = text;
  return node;
}

export function pair(name, value) {
  const row = el("div");
  row.append(el("dt", "", name), el("dd", "", value));
  return row;
}

export const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
export const calm = matchMedia("(prefers-reduced-motion: reduce)");
