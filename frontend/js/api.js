/** Все запросы к серверу. Пути относительные: страница и API живут на одном адресе. */
export class ApiError extends Error {
  constructor(code, details = {}) {
    super(code);
    Object.assign(this, { code, details });
  }
}

async function send(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new ApiError("offline");
  }
  if (response.ok) return response;
  // Не JSON присылает не наш сервер, а посредник перед ним, когда сам сервер лежит
  const { code, ...details } = await response.json().catch(() => ({ code: "offline" }));
  throw new ApiError(code, details);
}

/** Связь может оборваться и посреди ответа. */
async function get(path, options) {
  const response = await send(path, options);
  try {
    return await response.json();
  } catch {
    throw new ApiError("offline");
  }
}

export const getSummary = (threshold) => get(threshold === undefined ? "api/summary" : `api/summary?threshold=${threshold}`);
export const getAccounts = () => get("api/accounts?limit=500");
export const getAccount = (account) => get(`api/accounts/${encodeURIComponent(account)}`);
export const getExplanation = (account, lang) => get(`api/accounts/${encodeURIComponent(account)}/explain?lang=${lang}`);
export const getTrail = (account) => get(`api/trail?account=${encodeURIComponent(account)}`);

/** null: крипто-файл не загружали. */
export const getCrypto = () => get("api/crypto");
export const getAccountCrypto = (account) => get(`api/accounts/${encodeURIComponent(account)}/crypto`);

export const getMetrics = (threshold) => get(`api/metrics?threshold=${threshold}`);

export function sendFile(file, path = "api/upload") {
  const body = new FormData();
  body.append("file", file);
  return get(path, { method: "POST", body });
}

/** Имя файла придумывает сервер: он же убирает из него лишние знаки. */
export async function getReport(account, lang) {
  const response = await send(`api/accounts/${encodeURIComponent(account)}/report.csv?lang=${lang}`);
  try {
    return { name: response.headers.get("content-disposition").match(/"(.+)"/)[1], blob: await response.blob() };
  } catch {
    throw new ApiError("offline");
  }
}

export async function getDemo(name = "demo.csv") {
  const response = await send(name);
  try {
    return new File([await response.blob()], name);
  } catch {
    throw new ApiError("offline");
  }
}
