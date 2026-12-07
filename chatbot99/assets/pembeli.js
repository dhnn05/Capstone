"use strict";

const STORE_KEY = "konveksi99-dashboard";
const messages = document.getElementById("messages");
const input = document.getElementById("chat-input");
const actions = document.getElementById("actions");
const sendButton = document.getElementById("send");
const newChat = document.getElementById("new-chat");
const connection = document.getElementById("connection");
const chatError = document.getElementById("chat-error");
const dateForm = document.getElementById("date-form");
const dateInput = document.getElementById("deadline-input");
const timeInput = document.getElementById("pickup-time");
let session = JSON.parse(sessionStorage.getItem(STORE_KEY) || "null");
const returning = Boolean(session);
let busy = false;
let latest = null;

function startSession() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return {id: "web-" + Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("")};
}

function remember() {
  sessionStorage.setItem(STORE_KEY, JSON.stringify(session));
}

function whatsappLink(handoff) {
  const link = document.createElement("a");
  link.className = "button whatsapp";
  link.href = handoff.url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.textContent = handoff.label;
  return link;
}

function appendMessage(sender, text, handoff) {
  const message = document.createElement("div");
  message.className = sender === "Kamu" ? "message user" : "message";
  const label = document.createElement("strong");
  label.textContent = sender;
  const content = document.createElement("p");
  content.textContent = text;
  message.append(label, content);
  if (handoff) message.append(whatsappLink(handoff));
  messages.append(message);
  messages.scrollTop = messages.scrollHeight;
}

function updateWhatsApp(data) {
  const note = document.getElementById("handoff-note");
  note.textContent = data.order_summary && data.order_code ? "Kode dan ringkasan lengkap sudah terisi di pesan WhatsApp."
    : data.order_code ? "Kode pesanan sudah terisi di pesan WhatsApp."
    : "Kirim file desain atau tanyakan instruksi pembayaran kepada admin.";
  for (const [id, reason, topic] of [
    ["wa-design", "desain", "Saya ingin mengirim desain custom."],
    ["wa-payment", "pembayaran", "Saya ingin mendapat instruksi pembayaran."],
  ]) {
    const link = document.getElementById(id);
    if (data.handoff_links?.[reason]) {
      link.href = data.handoff_links[reason];
      continue;
    }
    const url = new URL(catalog.whatsapp);
    const reference = data.order_code ? " Kode pesanan saya " + data.order_code + "." : "";
    url.searchParams.set("text", "Halo Admin Konveksi 99. " + topic + reference);
    link.href = url.href;
  }
}

function renderDraft(data) {
  const draft = data.draft;
  const body = document.getElementById("draft-body");
  const empty = document.getElementById("draft-empty");
  const code = document.getElementById("order-code");
  const missing = document.getElementById("draft-missing");
  const trackingError = document.getElementById("tracking-error");
  const fieldsNeeded = data.missing_fields || [];
  const labels = {product_code: "produk", material_code: "bahan", quantity: "jumlah",
    sizes: "jumlah per ukuran", custom_spec: "dimensi custom", deadline: "tanggal pengambilan", customer_name: "nama pemesan"};
  dateForm.hidden = fieldsNeeded[0] !== "deadline" || Boolean(data.date_confirmation_pending);
  body.hidden = !draft;
  empty.hidden = Boolean(draft);
  empty.textContent = data.intent === "batal" ? "Draf dibatalkan. Kamu bisa mulai pesanan baru."
    : "Detail akan muncul saat kamu mulai memesan.";
  missing.hidden = fieldsNeeded.length === 0;
  missing.textContent = fieldsNeeded.length ? "Masih dibutuhkan · " + fieldsNeeded.map(key => labels[key] || key).join(", ") : "";
  trackingError.hidden = true;
  code.hidden = !data.order_code;
  code.textContent = data.order_code || "";
  updateWhatsApp(data);
  if (!draft) return;

  const state = document.getElementById("draft-state");
  state.textContent = data.order_code ? statusLabel(data.order_status || "draft")
    : data.ready_to_submit ? "Siap dikirim" : "Mengisi detail";
  renderFields(document.getElementById("draft-items"), draftFields(draft));
}

function renderActions(data) {
  const currentItem = data.draft?.items[data.active_item_index ?? 0];
  const addProduct = currentItem?.product_code ? [["Tambah produk", "tambah produk"]] : [];
  let options;
  if (data.size_confirmation_pending) {
    options = [["Ya, semua", "ya"], ["Bagi ukuran", "tidak"], ["Batal", "batal"]];
  } else if (data.size_addition_pending) {
    options = [["Ya, tambah", "ya"], ["Lewati tambahan", "tidak"], ["Batal", "batal"]];
  } else if (data.date_confirmation_pending) {
    options = [["Ya, catat tanggal", "ya"], ["Ganti tanggal", "tidak"], ["Batal", "batal"]];
  } else if (data.ready_to_submit) {
    options = [["Setuju dan kirim ke admin", "setuju"], ...addProduct, ["Ubah", "ubah"], ["Batal", "batal"]];
  } else if (data.can_resume) {
    options = [["Lanjut isi draf", "lanjut"], ...addProduct, ["Batal", "batal"]];
  } else if (data.state === "mengumpulkan_data") {
    options = [...addProduct, ["Batal", "batal"]];
  } else if (data.order_code) {
    options = [];
  } else {
    options = [["Mulai pesan", "pesan"], ["Cara pesan", "cara pesan gimana?"]];
  }
  actions.replaceChildren();
  for (const [label, text] of options) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.disabled = busy;
    if (["setuju", "ya", "pesan"].includes(text)) button.className = "primary";
    button.addEventListener("click", () => sendMessage(text));
    actions.append(button);
  }
}

function setBusy(value) {
  busy = value;
  const controls = [input, sendButton, newChat, dateInput, timeInput, document.getElementById("send-date"),
    ...actions.querySelectorAll("button")];
  for (const element of controls) element.disabled = value;
  sendButton.textContent = value ? "Mengirim…" : "Kirim";
}

function setConnection(online) {
  connection.textContent = online ? "Chatbot terhubung" : "Chatbot belum terhubung";
  connection.dataset.tone = online ? "ok" : "error";
}

function review(data) {
  return data.draft || !session.saved ? data : session.saved;
}

async function updateStatus() {
  const saved = session.saved;
  if (!saved || review(latest || {}).order_code !== saved.order_code) return;
  const error = document.getElementById("tracking-error");
  try {
    const status = await request("/api/buyer/orders/" + encodeURIComponent(saved.order_code), {
      headers: {"X-Order-Token": saved.tracking_token},
      signal: AbortSignal.timeout(5000),
    });
    if (session.saved !== saved || review(latest || {}).order_code !== saved.order_code) return;
    saved.order_status = status.status;
    document.getElementById("draft-state").textContent = statusLabel(status.status);
    error.hidden = true;
    remember();
  } catch {
    if (session.saved !== saved || review(latest || {}).order_code !== saved.order_code) return;
    error.textContent = "Status terbaru belum dapat diperbarui.";
    error.hidden = false;
  }
}

async function sendMessage(text) {
  text = text.trim();
  if (!text || busy) return;
  chatError.hidden = true;
  appendMessage("Kamu", text);
  input.value = "";
  setBusy(true);
  try {
    const data = await request("/chat", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({session_id: session.id, text}),
      signal: AbortSignal.timeout(60_000),
    });
    latest = data;
    if (data.tracking_token) {
      const knownStatus = session.saved?.order_code === data.order_code ? session.saved.order_status : null;
      session.saved = {...data, order_status: knownStatus || data.order_status};
      remember();
    }
    setConnection(true);
    appendMessage("Konveksi 99", data.reply, data.handoff);
    renderDraft(review(data));
    renderActions(review(data));
    updateStatus();
  } catch (error) {
    chatError.textContent = error.status ? error.message
      : text === "setuju" ? "Balasan belum diterima. Tekan Setuju lagi untuk mengecek penyimpanan."
        : "Balasan belum diterima. Periksa koneksi dan coba lagi.";
    chatError.hidden = false;
  } finally {
    setBusy(false);
    input.focus();
  }
}

document.getElementById("chat-form").addEventListener("submit", event => {
  event.preventDefault();
  sendMessage(input.value);
});
dateForm.addEventListener("submit", event => {
  event.preventDefault();
  if (!dateInput.value) return;
  const time = timeInput.value ? " pukul " + timeInput.value + " WIB" : "";
  sendMessage("Pickup: " + dateInput.value + time);
});

newChat.addEventListener("click", () => {
  session = startSession();
  remember();
  latest = null;
  messages.replaceChildren();
  input.value = dateInput.value = timeInput.value = "";
  chatError.hidden = true;
  renderDraft({});
  renderActions({});
  appendMessage("Konveksi 99", "Chat baru siap. Mau tanya produk atau mulai pesan?");
  input.focus();
});

session ||= startSession();
remember();
dateInput.min = new Intl.DateTimeFormat("sv-SE", {timeZone: "Asia/Jakarta"}).format(new Date());
renderDraft(session.saved || {});
renderActions(session.saved || {});
if (session.saved) {
  appendMessage("Konveksi 99", session.saved.reply, session.saved.handoff);
} else {
  appendMessage("Konveksi 99", returning
    ? "Selamat datang kembali. Ketik ‘lanjut’ jika masih mengisi draf."
    : "Halo, Kak! Produk apa yang ingin dipesan?");
}
Promise.all([request("/health"), loadCatalog()]).then(() => {
  setConnection(true);
  renderDraft(review(latest || {}));
  return updateStatus();
}).catch(() => setConnection(false));
setInterval(updateStatus, 6_000);
