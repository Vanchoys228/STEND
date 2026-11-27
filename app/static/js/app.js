"use strict";
const $ = (id) => document.getElementById(id);
const history = [];
let lastResult = null;
let latestRequest = 0;
const PREVIEW_LIMIT = 4096;
const clock = () => new Date().toLocaleTimeString("ru-RU");
const displayMs = (ms) => `${ms.toFixed(1)} ms`;
const byteSize = (bytes) => `${bytes.toLocaleString("ru-RU")} B`;

try {
  document.documentElement.dataset.theme =
    localStorage.getItem("lab-theme") || "dark";
} catch {
  /* Storage may be disabled. */
}
$("theme-toggle").addEventListener("click", () => {
  const theme =
    document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = theme;
  $("theme-toggle").setAttribute("aria-pressed", String(theme === "light"));
  try {
    localStorage.setItem("lab-theme", theme);
  } catch {
    /* Theme still works in memory. */
  }
});
$("base-url").textContent = location.origin;

async function fetchWithTimeout(path, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch(path, {
      ...options,
      signal: controller.signal,
      cache: "no-store",
    });
    const text = await response.text();
    return { response, text };
  } finally {
    clearTimeout(timer);
  }
}

async function refreshStatus() {
  const button = $("refresh");
  button.disabled = true;
  try {
    const { response, text } = await fetchWithTimeout("/health");
    if (!response.ok || JSON.parse(text).status !== "ok")
      throw new Error("Health check failed");
    $("health-status").textContent = "В сети";
    $("health-status").className = "healthy";
    $("health-note").textContent = `Проверено в ${clock()}`;
    try {
      const info = await fetchWithTimeout("/api/info");
      if (!info.response.ok) throw new Error("Info failed");
      const data = JSON.parse(info.text);
      $("instance").textContent = data.instance_id;
      $("pid").textContent = data.pid;
      const seconds = Math.floor(data.uptime_seconds);
      $("uptime").textContent =
        `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m ${seconds % 60}s`;
      $("python-version").textContent =
        `Python ${data.python_version} · по /api/info`;
      $("app-version").textContent = `v${data.version}`;
    } catch {
      ["instance", "pid", "uptime", "app-version"].forEach(
        (id) => ($(id).textContent = "—"),
      );
      $("python-version").textContent = "/api/info недоступен";
    }
  } catch {
    $("health-status").textContent = "Недоступен";
    $("health-status").className = "";
    $("health-note").textContent = `Нет связи · ${clock()}`;
    ["instance", "pid", "uptime"].forEach((id) => ($(id).textContent = "—"));
  } finally {
    button.disabled = false;
  }
}
$("refresh").addEventListener("click", refreshStatus);
refreshStatus();

function renderInspector(result) {
  lastResult = result;
  $("inspect-method").textContent = result.method;
  $("inspect-url").textContent = result.url;
  $("inspect-status").textContent = result.status
    ? `${result.status} ${result.statusText}`
    : "Ошибка сети";
  $("inspect-duration").textContent = displayMs(result.ms);
  $("inspect-size").textContent = byteSize(result.bytes);
  $("inspect-type").textContent = result.contentType || "—";
  $("response-headers").textContent =
    Object.entries(result.headers)
      .map(([key, value]) => `${key}: ${value}`)
      .join("\n") || "Нет ответа сервера";
  $("response-body").textContent = result.preview;
  $("preview-note").textContent = result.truncated
    ? "предпросмотр ограничен 4 096 символами"
    : "";
  $("inspector-feedback").textContent = result.error || "";
  $("copy-result").disabled = false;
}

function renderHistory() {
  const body = $("history-body");
  body.replaceChildren();
  $("history-count").textContent = `${history.length} / 30`;
  if (!history.length) {
    const cell = document.createElement("td");
    cell.colSpan = 5;
    cell.className = "empty-history";
    cell.textContent = "История пока пуста. Начните с GET /api/fast.";
    const row = document.createElement("tr");
    row.append(cell);
    body.append(row);
  }
  for (const item of history) {
    const row = document.createElement("tr");
    for (const value of [
      item.time,
      item.method,
      item.path,
      item.status || "Сеть / тайм-аут",
      displayMs(item.ms),
    ]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    body.append(row);
  }
}

document.querySelectorAll(".endpoint-card").forEach((form) => {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const endpoint = form.dataset.endpoint;
    const output = form.querySelector("output");
    const button = form.querySelector("button");
    if (button.disabled) return;
    let path = `/api/${endpoint}`;
    const options = { method: endpoint === "echo" ? "POST" : "GET" };
    if (endpoint === "echo") {
      try {
        JSON.parse(form.elements.json.value);
        if (new TextEncoder().encode(form.elements.json.value).length > 65536)
          throw new Error("Лимит тела — 64 KiB.");
      } catch (error) {
        output.textContent =
          error instanceof SyntaxError ? "Невалидный JSON" : error.message;
        output.classList.add("error");
        return;
      }
      options.headers = { "Content-Type": "application/json" };
      options.body = form.elements.json.value;
    } else if (endpoint === "status") path += `/${form.elements.code.value}`;
    else if (endpoint === "delay" || endpoint === "cpu")
      path += `?ms=${form.elements.ms.value}`;
    else if (endpoint === "payload") path += `?kb=${form.elements.kb.value}`;
    const requestNumber = ++latestRequest;
    const started = performance.now();
    button.disabled = true;
    button.textContent = "Отправка…";
    output.textContent = "Ожидание ответа…";
    output.classList.remove("error");
    form.setAttribute("aria-busy", "true");
    const result = {
      url: new URL(path, location.origin).href,
      path,
      method: options.method,
      headers: {},
      status: null,
      bytes: 0,
      contentType: "",
      time: clock(),
    };
    try {
      const { response, text } = await fetchWithTimeout(path, options);
      result.status = response.status;
      result.statusText = response.statusText;
      result.headers = Object.fromEntries(response.headers.entries());
      result.contentType =
        response.headers.get("content-type")?.split(";")[0] || "";
      result.bytes = new TextEncoder().encode(text).length;
      let formatted = text;
      if (
        result.contentType === "application/json" &&
        text.length <= PREVIEW_LIMIT
      ) {
        try {
          formatted = JSON.stringify(JSON.parse(text), null, 2);
        } catch {
          /* Show raw response. */
        }
      }
      result.truncated = formatted.length > PREVIEW_LIMIT;
      result.preview =
        formatted.slice(0, PREVIEW_LIMIT) +
        (result.truncated ? "\n… [предпросмотр сокращён]" : "");
    } catch (error) {
      result.error =
        error.name === "AbortError"
          ? "Тайм-аут: сервер не ответил за 15 секунд."
          : "Не удалось связаться с сервером. Проверьте, запущен ли сервис.";
      result.preview = result.error;
    } finally {
      result.ms = performance.now() - started;
      output.textContent = `${result.status || "Ошибка сети"} · ${displayMs(result.ms)}`;
      output.classList.toggle("error", !result.status || result.status >= 400);
      history.unshift({
        time: result.time,
        method: result.method,
        path: result.path,
        status: result.status,
        ms: result.ms,
      });
      history.splice(30);
      renderHistory();
      // A slower earlier request cannot replace the most recently submitted request.
      if (requestNumber === latestRequest) {
        renderInspector(result);
        $("last-duration").textContent = displayMs(result.ms);
        $("last-status").textContent = result.status
          ? `HTTP ${result.status}`
          : "Ошибка сети";
        $("last-time").textContent = clock();
        if (result.headers["x-worker-pid"])
          $("pid").textContent = result.headers["x-worker-pid"];
        if (result.headers["x-instance-id"])
          $("instance").textContent = result.headers["x-instance-id"];
      }
      button.disabled = false;
      button.textContent = "Отправить ↗";
      form.removeAttribute("aria-busy");
    }
  });
});
$("clear-history").addEventListener("click", () => {
  history.length = 0;
  renderHistory();
});
$("copy-result").addEventListener("click", async () => {
  if (!lastResult) return;
  try {
    await navigator.clipboard.writeText(JSON.stringify(lastResult, null, 2));
    $("inspector-feedback").textContent =
      "Результат скопирован. Большие ответы включают только предпросмотр.";
  } catch {
    $("inspector-feedback").textContent =
      "Буфер обмена недоступен. Выделите и скопируйте текст ответа вручную.";
  }
});
document.querySelectorAll('nav a[href^="#"]').forEach((link) =>
  link.addEventListener("click", () => {
    document
      .querySelectorAll("nav a")
      .forEach((item) => item.classList.remove("active"));
    link.classList.add("active");
  }),
);
