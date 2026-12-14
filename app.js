"use strict";

const state = {
  transactions: [],
  filtered: [],
  page: 0,
  pageSize: 25,
};

const numberFormat = new Intl.NumberFormat("ru-RU");
const amountFormat = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });
const pageMeta = {
  overview: ["Обзор системы", "Обзор"],
  transactions: ["Транзакции", "Транзакции"],
  models: ["Ансамбль ML-моделей", "ML-модели"],
};
const fieldLabels = {
  timestamp: "Дата и время",
  transaction_id: "ID транзакции",
  client_id: "ID клиента",
  type: "Тип операции",
  amount: "Сумма",
  status: "Статус",
  merchant_id: "ID мерчанта",
  merchant_category: "Категория мерчанта",
  recipient_id: "ID получателя",
  client_registration: "Регистрация клиента",
  client_age_days: "Возраст аккаунта, дней",
  merchant_registration: "Регистрация мерчанта",
  merchant_age_days: "Возраст мерчанта, дней",
  risk_score: "Risk score",
  combined_score: "Итоговый score",
  risk_level: "Уровень риска",
  is_fraud: "Флаг алгоритма",
  reasons: "Причины риска",
  amount_ratio: "Отношение к обычной сумме",
  rapid_chain: "Быстрая серия операций",
  minutes_from_previous: "Минут с прошлой операции",
  ml_anomaly: "Итоговый ML-сигнал",
  ml_model_count: "Голоса моделей",
  ml_isolation_forest: "Isolation Forest",
  ml_lof: "Local Outlier Factor",
  ml_sgd_svm: "One-Class SVM",
};

function parseCsv(text) {
  const rows = [];
  let row = [];
  let field = "";
  let quoted = false;

  for (let i = 0; i < text.length; i += 1) {
    const char = text[i];
    if (quoted) {
      if (char === '"' && text[i + 1] === '"') {
        field += '"';
        i += 1;
      } else if (char === '"') {
        quoted = false;
      } else {
        field += char;
      }
    } else if (char === '"' && field.length === 0) {
      quoted = true;
    } else if (char === ",") {
      row.push(field);
      field = "";
    } else if (char === "\n" || char === "\r") {
      if (char === "\r" && text[i + 1] === "\n") i += 1;
      row.push(field);
      if (row.some((cell) => cell.length > 0)) rows.push(row);
      row = [];
      field = "";
    } else {
      field += char;
    }
  }

  if (field.length || row.length) {
    row.push(field);
    if (row.some((cell) => cell.length > 0)) rows.push(row);
  }
  if (!rows.length) return [];

  const headers = rows[0].map((header) => header.replace(/^\uFEFF/, "").trim());
  return rows.slice(1).map((cells) =>
    Object.fromEntries(headers.map((header, index) => [header, cells[index] ?? ""]))
  );
}

async function loadCsv(path) {
  const response = await fetch(`${path}?v=${Date.now()}`, { cache: "no-store" });
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
  return parseCsv(await response.text());
}

function safeNumber(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function formatNumber(value) {
  return numberFormat.format(safeNumber(value));
}

function formatAmount(value) {
  return `${amountFormat.format(safeNumber(value))} сум`;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function riskClass(level) {
  if (level === "Подозрительный") return "risk-high";
  if (level === "Простой") return "risk-medium";
  return "risk-low";
}

function renderRiskChart() {
  const order = ["Подозрительный", "Простой", "Лёгкий"];
  const counts = Object.fromEntries(order.map((level) => [level, 0]));
  state.transactions.forEach((row) => {
    if (Object.hasOwn(counts, row.risk_level)) counts[row.risk_level] += 1;
  });
  const max = Math.max(1, ...Object.values(counts));
  const classes = ["", "medium", "low"];
  document.querySelector("#risk-chart").innerHTML = order.map((level, index) => `
    <div class="bar-row">
      <span class="bar-label">${level}</span>
      <div class="bar-track"><div class="bar-fill ${classes[index]}" style="width:${(counts[level] / max) * 100}%"></div></div>
      <span class="bar-value">${formatNumber(counts[level])}</span>
    </div>
  `).join("");
}

function modelVotes() {
  return [0, 1, 2, 3].map((votes) =>
    state.transactions.filter((row) => safeNumber(row.ml_model_count) === votes).length
  );
}

function renderConsensus(containerSelector) {
  const container = document.querySelector(containerSelector);
  const counts = modelVotes();
  const max = Math.max(1, ...counts);
  const labels = ["0 моделей", "1 модель", "2 модели", "3 модели"];
  if (containerSelector === "#consensus-chart") {
    container.innerHTML = counts.map((count, index) => `
      <div class="consensus-column">
        <span class="consensus-value">${formatNumber(count)}</span>
        <div class="consensus-bar" style="height:${Math.max(3, (count / max) * 77)}px"></div>
        <span class="consensus-label">${index} гол.</span>
      </div>
    `).join("");
  } else {
    container.innerHTML = counts.map((count, index) => `
      <div class="consensus-stat"><strong>${formatNumber(count)}</strong><span>${labels[index]} совпали</span></div>
    `).join("");
  }
}

function badgeForRisk(level) {
  return `<span class="risk-badge ${riskClass(level)}">${escapeHtml(level || "Не указан")}</span>`;
}

function renderRecent() {
  const rows = state.transactions.slice(0, 6);
  document.querySelector("#recent-table").innerHTML = rows.map((row) => `
    <tr>
      <td class="id-cell">${escapeHtml(row.transaction_id)}</td>
      <td>${escapeHtml(row.type || "—")}</td>
      <td class="amount-cell">${formatAmount(row.amount)}</td>
      <td class="score-cell">${formatNumber(row.combined_score ?? row.risk_score)}</td>
      <td>${badgeForRisk(row.risk_level)}</td>
      <td><span class="vote-badge">${formatNumber(row.ml_model_count)} / 3</span></td>
    </tr>
  `).join("");
}

function applyFilters() {
  const query = document.querySelector("#search-input").value.trim().toLocaleLowerCase("ru");
  const risk = document.querySelector("#risk-filter").value;
  const type = document.querySelector("#type-filter").value;
  const status = document.querySelector("#status-filter").value;
  const modelCount = document.querySelector("#model-filter").value;
  state.filtered = state.transactions.filter((row) => {
    const text = Object.values(row).join(" ").toLocaleLowerCase("ru");
    return (!query || text.includes(query))
      && (!risk || row.risk_level === risk)
      && (!type || row.type === type)
      && (!status || row.status === status)
      && (modelCount === "" || safeNumber(row.ml_model_count) === Number(modelCount));
  });
  state.page = 0;
  renderTransactions();
}

function renderTransactions() {
  const tbody = document.querySelector("#transactions-table");
  const start = state.page * state.pageSize;
  const rows = state.filtered.slice(start, start + state.pageSize);
  tbody.innerHTML = rows.map((row, index) => `
    <tr>
      <td class="id-cell">${escapeHtml(row.transaction_id)}</td>
      <td>${escapeHtml(row.timestamp || "—")}</td>
      <td>${escapeHtml(row.client_id || "—")}</td>
      <td>${escapeHtml(row.type || "—")}</td>
      <td class="amount-cell">${formatAmount(row.amount)}</td>
      <td><span class="status-badge ${row.status === "failed" ? "status-failed" : "status-success"}">${row.status === "failed" ? "Отклонена" : "Успешна"}</span></td>
      <td class="score-cell">${formatNumber(row.combined_score ?? row.risk_score)}</td>
      <td>${badgeForRisk(row.risk_level)}</td>
      <td><span class="vote-badge">${formatNumber(row.ml_model_count)} / 3</span></td>
      <td><button class="detail-button" data-row="${start + index}">Подробнее</button></td>
    </tr>
  `).join("");
  document.querySelector("#empty-state").hidden = state.filtered.length !== 0;
  const end = Math.min(start + state.pageSize, state.filtered.length);
  document.querySelector("#page-summary").textContent = state.filtered.length
    ? `Показано ${formatNumber(start + 1)}–${formatNumber(end)} из ${formatNumber(state.filtered.length)}`
    : "Нет операций";
  document.querySelector("#prev-page").disabled = state.page === 0;
  document.querySelector("#next-page").disabled = end >= state.filtered.length;
}

function openTransaction(row) {
  const fields = Object.entries(row);
  document.querySelector("#dialog-title").textContent = `Транзакция ${row.transaction_id || ""}`;
  document.querySelector("#dialog-content").innerHTML = fields.map(([label, value], index) => `
    <div class="detail-field ${label === "reasons" ? "wide" : ""}">
      <span>${escapeHtml(fieldLabels[label] || label)}</span><strong class="${label === "reasons" ? "reason-list" : ""}">${escapeHtml(displayFieldValue(label, value))}</strong>
    </div>
  `).join("");
  document.querySelector("#transaction-dialog").showModal();
}

function displayFieldValue(field, value) {
  if (value === "" || value === null || value === undefined) return "—";
  if (field === "amount") return formatAmount(value);
  if (field === "status") return value === "failed" ? "Отклонена" : "Успешна";
  if (field === "risk_score" || field === "combined_score" || field === "ml_model_count") {
    return formatNumber(value);
  }
  return value;
}

function changeView(view) {
  if (!pageMeta[view]) return;
  document.querySelectorAll(".view-panel").forEach((panel) => panel.classList.remove("active"));
  document.querySelector(`#view-${view}`).classList.add("active");
  document.querySelectorAll(".nav-link").forEach((button) => {
    button.classList.toggle("active", button.dataset.view === view);
  });
  document.querySelector("#page-title").textContent = pageMeta[view][0];
  document.querySelector("#crumb").textContent = pageMeta[view][1];
}

async function refreshData() {
  const error = document.querySelector("#load-error");
  const refresh = document.querySelector("#refresh-button");
  refresh.disabled = true;
  error.hidden = true;
  try {
    const transactions = await loadCsv("/all_transaction_results.csv");
    if (!transactions.length || !("transaction_id" in transactions[0])) {
      throw new Error("all_transaction_results.csv пуст или не содержит transaction_id. Сначала запустите алгоритм анализа.");
    }
    state.transactions = transactions;
    const flagged = transactions.reduce((count, row) => count + (safeNumber(row.is_fraud) === 1 ? 1 : 0), 0);
    const mlAnomalies = transactions.reduce((count, row) => count + (safeNumber(row.ml_anomaly) === 1 ? 1 : 0), 0);
    document.querySelector("#metric-total").textContent = formatNumber(transactions.length);
    document.querySelector("#metric-flagged").textContent = formatNumber(flagged);
    document.querySelector("#metric-rate").textContent = `${((flagged / transactions.length) * 100).toFixed(2)}%`;
    document.querySelector("#metric-ml").textContent = formatNumber(mlAnomalies);
    document.querySelector("#review-count").textContent = formatNumber(transactions.length);
    document.querySelector("#updated-at").textContent = `Обновлено ${new Date().toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" })}`;
    renderRiskChart();
    renderConsensus("#consensus-chart");
    renderConsensus("#consensus-detail");
    renderRecent();
    applyFilters();
  } catch (cause) {
    error.textContent = `Не удалось загрузить CSV: ${cause.message}. Проверьте, что файлы лежат рядом с index.html и сервер запущен из папки проекта.`;
    error.hidden = false;
    document.querySelector("#updated-at").textContent = "Нет соединения с данными";
  } finally {
    refresh.disabled = false;
  }
}

document.querySelectorAll(".nav-link").forEach((button) =>
  button.addEventListener("click", () => changeView(button.dataset.view))
);
document.querySelectorAll("[data-open-view]").forEach((button) =>
  button.addEventListener("click", () => changeView(button.dataset.openView))
);
document.querySelector("#refresh-button").addEventListener("click", refreshData);
document.querySelector("#search-input").addEventListener("input", applyFilters);
document.querySelector("#risk-filter").addEventListener("change", applyFilters);
document.querySelector("#type-filter").addEventListener("change", applyFilters);
document.querySelector("#status-filter").addEventListener("change", applyFilters);
document.querySelector("#model-filter").addEventListener("change", applyFilters);
document.querySelector("#prev-page").addEventListener("click", () => {
  if (state.page > 0) { state.page -= 1; renderTransactions(); }
});
document.querySelector("#next-page").addEventListener("click", () => {
  if ((state.page + 1) * state.pageSize < state.filtered.length) { state.page += 1; renderTransactions(); }
});
document.querySelector("#transactions-table").addEventListener("click", (event) => {
  const button = event.target.closest("[data-row]");
  if (button) openTransaction(state.filtered[Number(button.dataset.row)]);
});
document.querySelector("#close-dialog").addEventListener("click", () =>
  document.querySelector("#transaction-dialog").close()
);
document.querySelector("#transaction-dialog").addEventListener("click", (event) => {
  if (event.target === event.currentTarget) event.currentTarget.close();
});

refreshData();
