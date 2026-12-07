"use strict";

const loginPanel = document.getElementById("login-panel");
const adminPanel = document.getElementById("admin-panel");
const logout = document.getElementById("logout");
const search = document.getElementById("search");
const rows = document.getElementById("order-rows");
const filter = document.getElementById("status-filter");
const editor = document.getElementById("edit-status");
const save = document.getElementById("save-status");
const boot = document.getElementById("boot-message");
const listError = document.getElementById("list-error");
const feedback = document.getElementById("status-message");
const refresh = document.getElementById("refresh");
const ordersPath = "/api/admin/orders";
const loginPath = "/api/admin/session";
let orders = [];
let selectedCode = null;
let authenticated = false;
let loading = false;
let saving = false;
let catalogReady = false;

function setView(loggedIn) {
  authenticated = loggedIn;
  loginPanel.hidden = loggedIn;
  adminPanel.hidden = !loggedIn;
  logout.hidden = !loggedIn;
  boot.hidden = true;
  if (loggedIn) return;
  orders = [];
  selectedCode = null;
  rows.replaceChildren();
  renderDetail();
}

function fillStatusOptions() {
  for (const [status, label] of Object.entries(catalog.statuses)) {
    filter.append(new Option(label, status));
    editor.append(new Option(label, status));
  }
}

function selectedOrder() {
  return orders.find(order => order.order_code === selectedCode);
}

function renderDetail({keepChoice = false} = {}) {
  const order = selectedOrder();
  document.getElementById("detail-body").hidden = !order;
  document.getElementById("detail-empty").hidden = Boolean(order);
  document.getElementById("saved-summary").hidden = !order?.order_summary;
  document.getElementById("saved-summary-text").textContent = order?.order_summary ?? "";
  if (!order) {
    document.getElementById("detail-fields").replaceChildren();
    document.getElementById("order-code").textContent = "";
    document.getElementById("current-status").textContent = "";
    feedback.textContent = "";
    editor.disabled = save.disabled = true;
    return;
  }
  document.getElementById("order-code").textContent = order.order_code;
  document.getElementById("current-status").textContent = statusLabel(order.status);
  renderFields(document.getElementById("detail-fields"), draftFields(order));
  if (!keepChoice) editor.value = order.status;
  editor.disabled = saving;
  save.disabled = saving || editor.value === order.status;
}

function selectOrder(code) {
  selectedCode = code;
  for (const button of rows.querySelectorAll("button")) {
    const selected = button.dataset.code === selectedCode;
    button.setAttribute("aria-pressed", String(selected));
    button.closest("tr").classList.toggle("selected", selected);
  }
  feedback.textContent = "";
  renderDetail();
}

function renderList() {
  const query = search.value.trim().toLocaleLowerCase("id");
  const shown = orders.filter(order => {
    const haystack = [order.order_code, order.customer_name, ...order.items.map(productName)].join(" ").toLocaleLowerCase("id");
    return haystack.includes(query) && (!filter.value || order.status === filter.value);
  });
  const fragment = document.createDocumentFragment();
  for (const order of shown) {
    const row = document.createElement("tr");
    const selected = order.order_code === selectedCode;
    row.classList.toggle("selected", selected);
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = order.order_code;
    button.dataset.code = order.order_code;
    button.setAttribute("aria-pressed", String(selected));
    button.addEventListener("click", () => selectOrder(order.order_code));
    row.insertCell().append(button);
    row.insertCell().textContent = order.customer_name;
    row.insertCell().textContent = order.items.map(productName).join(", ");
    const pill = document.createElement("span");
    pill.className = "pill";
    pill.textContent = statusLabel(order.status);
    row.insertCell().append(pill);
    fragment.append(row);
  }
  rows.replaceChildren(fragment);
  const count = document.getElementById("order-count");
  count.textContent = orders.length === 0 ? "Belum ada pesanan dari chatbot."
    : shown.length === 0 ? "Tidak ada pesanan yang cocok."
      : shown.length + " dari " + orders.length + " pesanan";
}

function showListError(error) {
  listError.textContent = error.message || "Daftar pesanan belum dapat dimuat.";
  listError.hidden = false;
}

async function loadOrders({force = false} = {}) {
  if (loading || saving) return;
  loading = true;
  refresh.disabled = true;
  try {
    if (!catalogReady) {
      await loadCatalog();
      fillStatusOptions();
      catalogReady = true;
    }
    const next = await request(ordersPath, {signal: AbortSignal.timeout(5000)});
    if (force || !authenticated || JSON.stringify(orders) !== JSON.stringify(next)) {
      const oldStatus = selectedOrder()?.status;
      const keepChoice = Boolean(oldStatus && editor.value !== oldStatus);
      orders = next;
      renderList();
      renderDetail({keepChoice});
    }
    listError.hidden = true;
    setView(true);
  } catch (error) {
    if (error.status === 401) {
      setView(false);
    } else if (authenticated) {
      showListError(error);
    } else {
      boot.textContent = "Dashboard belum bisa dimuat. Muat ulang halaman untuk mencoba lagi.";
    }
  } finally {
    loading = false;
    refresh.disabled = false;
  }
}

document.getElementById("login-form").addEventListener("submit", async event => {
  event.preventDefault();
  const password = document.getElementById("login-password");
  const button = document.getElementById("login-submit");
  const errorMessage = document.getElementById("login-error");
  button.disabled = true;
  errorMessage.hidden = true;
  try {
    await request(loginPath, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({password: password.value}),
      signal: AbortSignal.timeout(5000),
    });
    password.value = "";
    setView(true);
    await loadOrders({force: true});
  } catch (error) {
    errorMessage.textContent = error.message;
    errorMessage.hidden = false;
  } finally {
    button.disabled = false;
  }
});

logout.addEventListener("click", async () => {
  if (saving || loading) return;
  logout.disabled = true;
  try {
    await request(loginPath, {method: "DELETE", signal: AbortSignal.timeout(5000)});
    setView(false);
  } catch (error) {
    if (error.status === 401) setView(false);
    else showListError(error);
  } finally {
    logout.disabled = false;
  }
});

document.getElementById("status-form").addEventListener("submit", async event => {
  event.preventDefault();
  const order = selectedOrder();
  if (!order || saving || editor.value === order.status) return;
  const code = order.order_code;
  saving = true;
  save.disabled = editor.disabled = true;
  feedback.textContent = "Menyimpan…";
  try {
    const changed = await request(ordersPath + "/" + encodeURIComponent(code), {
      method: "PATCH",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({status: editor.value, expected_status: order.status}),
      signal: AbortSignal.timeout(5000),
    });
    order.status = changed.status;
    if (selectedCode === code) {
      feedback.textContent = "Status tersimpan.";
      feedback.dataset.tone = "ok";
    }
    renderList();
  } catch (error) {
    if (error.status === 401) setView(false);
    else if (selectedCode === code) {
      feedback.textContent = error.message;
      feedback.dataset.tone = "error";
    }
  } finally {
    saving = false;
    renderDetail({keepChoice: true});
  }
});

editor.addEventListener("change", () => {
  save.disabled = editor.value === selectedOrder()?.status;
  feedback.textContent = "";
});
search.addEventListener("input", renderList);
filter.addEventListener("change", renderList);
refresh.addEventListener("click", () => loadOrders({force: true}));
loadOrders();
setInterval(() => {
  if (authenticated && !document.hidden) loadOrders();
}, 5_000);
