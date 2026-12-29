/** Экран загрузки: выбор файла, ожидание, итог или ошибка. */
import { ApiError, getDemo, getSummary, sendFile } from "./api.js";
import { $, pair } from "./dom.js";
import { number, tileCounts } from "./format.js";
import { lang, plural, t } from "./i18n.js";
import { remember } from "./memory.js";

let shown = { part: "start" }; // что на экране сейчас: нужно, чтобы перерисовать при смене языка
let busy = false;
const { maxRows, demo } = document.body.dataset; // от сервера; demo есть только у открытого: там анализ долгий

// Сцену грузим отдельно и после формы: без неё загрузка файла работает так же
let runScene = () => {};
import("./scene.js").then((scene) => {
  ({ runScene } = scene);
  runScene(shown.part === "wait");
}).catch(() => { $("scene").hidden = $("steps").hidden = true; });

export function errorText({ code, details }) {
  if (code === "offline") return [t("ui/offline_title"), t("ui/offline")];
  return [t("ui/problem_title"), t(`upload_errors/${code}`, details)];
}

export function drawUpload(next = shown) {
  if (next.part !== shown.part) runScene(next.part === "wait");
  shown = next;
  const { part, rows, report, summary, error } = shown;
  $("upload-start").hidden = part !== "start";
  $("upload-wait").hidden = part !== "wait";
  $("upload-report").hidden = part !== "report";
  $("upload-error").hidden = !error;
  for (const link of document.querySelectorAll(".skipped-link")) link.href = `api/skipped?lang=${lang}`;
  $("file-rules").textContent = t("ui/file_rules", { rows: Number(maxRows) });
  if (part === "wait") $("checking").textContent = rows > 0 ? t(demo === undefined ? "ui/checking" : "ui/checking_demo", { rows: plural("ui/rows_count", rows) }) : t("ui/checking_file");
  if (part === "report") {
    $("found").hidden = !summary;
    if (summary) for (const [name, count] of Object.entries(tileCounts(summary))) $(`found-${name}`).textContent = number(count);
    $("accepted").textContent = number(report.accepted);
    $("skipped").textContent = number(report.skipped);
    $("without-time").textContent = report.without_time ? t("upload_warnings/without_time", report) : "";
    $("skip-details").hidden = !report.skipped;
    $("skip-reasons").replaceChildren(...Object.entries(report.reasons).map(([why, count]) => pair(t(`skip_reasons/${why}`), number(count))));
  }
  if (error) {
    const expired = ["session_expired", "server_restarted", "no_file"].includes(error.code);
    const [title, text] = error.code === "offline" ? [t("ui/offline_title"), t("ui/offline_upload")] : errorText(error);
    $("upload-error-title").textContent = expired || error.code === "offline" ? title : t("ui/file_refused");
    $("upload-error-text").textContent = text;
    $("example-link").hidden = error.code !== "missing_columns";
    $("refused-link").hidden = error.code !== "too_many_broken";
  }
}

async function take(getFile) {
  if (busy) return;
  busy = true;
  try {
    const file = await getFile();
    drawUpload({ part: "wait" });
    // Считаем строки только для надписи. Не вышло: файл слишком большой или изменился, тогда ответит сервер
    const text = await file.text().catch(() => "");
    drawUpload({ part: "wait", rows: text.split("\n").filter((line) => line.trim()).length - 1 });
    const report = await sendFile(file);
    // Итог по риску необязателен: не пришёл, файл всё равно загружен
    drawUpload({ part: "report", report, summary: await getSummary().catch(() => null) });
    remember(true);
    $("open-accounts").focus();
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    drawUpload({ part: "start", error });
  } finally {
    busy = false;
  }
}

export function setUpUpload(onReady) {
  const zone = $("upload"), input = $("file");
  $("choose").addEventListener("click", () => input.click());
  $("demo").addEventListener("click", () => take(getDemo));
  $("open-accounts").addEventListener("click", onReady);
  input.addEventListener("change", () => {
    const [file] = input.files;
    if (file) take(() => file);
    input.value = ""; // иначе тот же исправленный файл второй раз не выберется
  });
  // Ловим на всей странице: файл, отпущенный мимо, браузер открыл бы вместо экрана
  for (const type of ["dragover", "drop", "dragleave"]) {
    addEventListener(type, (event) => {
      event.preventDefault();
      const here = document.body.dataset.view === "upload" && shown.part === "start";
      zone.classList.toggle("dragging", type === "dragover" && here);
      if (type === "drop" && here && event.dataTransfer.files[0]) {
        const [file] = event.dataTransfer.files;
        take(() => file);
      }
    });
  }
}
