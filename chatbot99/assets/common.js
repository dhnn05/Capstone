"use strict";

let catalog = {products: {}, statuses: {}, whatsapp: "https://wa.me/6281804259638"};

async function request(url, options = {}) {
  const response = await fetch(url, {cache: "no-store", ...options});
  const data = await response.json();
  if (!response.ok) {
    const message = typeof data.detail === "string" ? data.detail : "Permintaan belum dapat diproses.";
    throw Object.assign(new Error(message), {status: response.status});
  }
  return data;
}

async function loadCatalog() {
  catalog = await request("/api/catalog");
}

function productName(item) {
  return catalog.products[item.product_code]?.name || item.product_code;
}

function itemFields(item, label) {
  const product = catalog.products[item.product_code];
  const material = item.material_code === "TBD" ? "Dibantu admin"
    : product?.materials?.[item.material_code] || item.material_code;
  const fields = [[label, productName(item)]];
  if (material || Object.keys(product?.materials || {}).length) fields.push(["Bahan", material]);
  fields.push(["Jumlah", item.quantity == null ? null : item.quantity + " pcs"]);
  if (item.size_mode === "chart") {
    const breakdown = Object.entries(item.sizes || {}).map(([size, qty]) => size + " " + qty);
    fields.push(["Jumlah per ukuran", breakdown.join(", ") || null]);
  } else if (item.size_mode === "custom") {
    const spec = item.custom_spec;
    fields.push(["Ukuran custom", spec ? spec.width_cm + " × " + spec.height_cm + " cm" : null]);
  }
  if (item.color_name) fields.push(["Warna", item.color_name]);
  if (item.notes) fields.push(["Catatan", item.notes]);
  return fields;
}

function pickupDate(value, time) {
  if (!value) return null;
  const date = /^\d{8}$/.test(value) ? value.replace(/^(\d{4})(\d{2})(\d{2})$/, "$3/$2/$1") : value;
  return time ? date + " · " + time + " WIB" : date;
}

function draftFields(draft) {
  return [
    ["Atas nama", draft.customer_name],
    ...draft.items.flatMap((item, index) => itemFields(item, draft.items.length > 1 ? "Produk " + (index + 1) : "Produk")),
    ["Target pengambilan", pickupDate(draft.deadline, draft.pickup_time)],
  ];
}

function renderFields(list, fields) {
  list.replaceChildren();
  for (const [name, value] of fields) {
    const row = document.createElement("div");
    row.className = "field";
    const label = document.createElement("dt");
    label.textContent = name;
    const description = document.createElement("dd");
    description.textContent = value ?? "Belum diisi";
    row.append(label, description);
    list.append(row);
  }
}

function statusLabel(status) {
  return catalog.statuses[status] ?? status;
}
