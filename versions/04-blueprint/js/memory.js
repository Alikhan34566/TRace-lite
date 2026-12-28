/**
 * Загружал ли этот браузер файл. Cookie сессии скриптам не видна, а спрашивать сервер впустую не хочется:
 * при первом заходе он ответил бы ошибкой. Хранилище закрыто: считаем, что загружал, и спросим сервер.
 */
export function remember(loaded) {
  try { loaded ? localStorage.setItem("loaded", "1") : localStorage.removeItem("loaded"); } catch { /* спросим сервер */ }
}
export function wasLoaded() {
  try { return localStorage.getItem("loaded") !== null; } catch { return true; }
}
