const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (n) => "$" + Number(n).toLocaleString("en-US");

async function api(path, options = {}) {
  const res = await fetch(path, options);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) {}
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.status === 204 ? null : res;
}
const json = (method, body) => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

let dealerships = [];

// ---------- tabs ----------

document.querySelectorAll("nav button").forEach((btn) =>
  btn.addEventListener("click", () => {
    document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === `tab-${btn.dataset.tab}`));
    if (btn.dataset.tab === "sync") loadSync();
    if (btn.dataset.tab === "inventory") loadVehicles();
    if (btn.dataset.tab === "dealerships") loadDealerships();
  })
);

// ---------- modal form ----------

function openForm({ title, fields, values = {}, onSubmit }) {
  const dialog = $("#modal");
  const form = $("#modal-form");
  form.innerHTML = "";
  const heading = document.createElement("h3");
  heading.className = "wide";
  heading.textContent = title;
  form.appendChild(heading);

  for (const f of fields) {
    const label = document.createElement("label");
    if (f.wide) label.className = "wide";
    label.append(f.label);
    let input;
    if (f.options) {
      input = document.createElement("select");
      for (const [val, text] of f.options) {
        const opt = new Option(text, val);
        input.appendChild(opt);
      }
    } else {
      input = document.createElement("input");
      input.type = f.type || "text";
      if (f.required) input.required = true;
      if (f.min !== undefined) input.min = f.min;
      if (f.max !== undefined) input.max = f.max;
      if (f.minLength) input.minLength = f.minLength;
    }
    input.name = f.name;
    const current = values[f.name];
    if (current !== undefined && current !== null) input.value = current;
    label.appendChild(input);
    form.appendChild(label);
  }

  const error = document.createElement("div");
  error.className = "error";
  form.appendChild(error);

  const actions = document.createElement("div");
  actions.className = "actions";
  actions.innerHTML = `<button type="button" class="link" id="modal-cancel">Cancel</button><button type="submit" class="primary">Save</button>`;
  form.appendChild(actions);

  $("#modal-cancel").onclick = () => dialog.close();
  form.onsubmit = async (e) => {
    e.preventDefault();
    const data = {};
    for (const f of fields) {
      const raw = form.elements[f.name].value;
      if (raw === "") {
        if (!f.number) data[f.name] = null; // clearing a text field
        continue;                            // empty numbers are simply omitted
      }
      data[f.name] = f.number ? Number(raw) : raw;
    }
    try {
      await onSubmit(data);
      dialog.close();
    } catch (err) {
      error.textContent = err.message;
    }
  };
  dialog.showModal();
}

// ---------- dealerships ----------

const dealerFields = [
  { name: "name", label: "Name", required: true },
  { name: "city", label: "City", required: true },
  { name: "state", label: "State", required: true },
  { name: "address", label: "Address", wide: true },
  { name: "phone", label: "Phone" },
];

function dealerOptions(includeAll) {
  const opts = dealerships.map((d) => [d.id, d.name]);
  return includeAll ? [["", "All dealerships"], ...opts] : opts;
}

async function refreshDealerships() {
  dealerships = await (await api("/api/dealerships")).json();
  for (const sel of ["#inv-dealer-filter", "#chat-dealer"]) {
    const el = $(sel);
    const current = el.value;
    el.innerHTML = "";
    dealerOptions(true).forEach(([v, t]) => el.appendChild(new Option(t, v)));
    el.value = current;
  }
}

async function loadDealerships() {
  await refreshDealerships();
  const rows = dealerships.map((d) => `
    <tr>
      <td>${esc(d.name)}</td><td>${esc(d.city)}</td><td>${esc(d.state)}</td>
      <td>${esc(d.address || "")}</td><td>${esc(d.phone || "")}</td>
      <td>
        <button class="link" data-edit-dealer="${d.id}">Edit</button>
        <button class="danger" data-del-dealer="${d.id}">Delete</button>
      </td>
    </tr>`).join("");
  $("#dealer-body").innerHTML = rows || `<tr><td colspan="6">No dealerships yet.</td></tr>`;
}

$("#dealer-add").onclick = () =>
  openForm({
    title: "Add dealership",
    fields: dealerFields,
    onSubmit: async (data) => { await api("/api/dealerships", json("POST", data)); await loadDealerships(); },
  });

$("#dealer-body").addEventListener("click", async (e) => {
  const edit = e.target.dataset.editDealer;
  const del = e.target.dataset.delDealer;
  if (edit) {
    const d = dealerships.find((x) => x.id == edit);
    openForm({
      title: "Edit dealership",
      fields: dealerFields,
      values: d,
      onSubmit: async (data) => { await api(`/api/dealerships/${edit}`, json("PUT", data)); await loadDealerships(); },
    });
  }
  if (del) {
    if (!confirm("Delete this dealership and all of its vehicles?")) return;
    await api(`/api/dealerships/${del}`, { method: "DELETE" });
    await loadDealerships();
  }
});

// ---------- inventory ----------

const vehicleFields = (isNew) => [
  { name: "dealership_id", label: "Dealership", options: dealerships.map((d) => [d.id, d.name]), wide: true },
  { name: "vin", label: "VIN", required: true, minLength: 11, wide: true },
  { name: "year", label: "Year", type: "number", number: true, required: true, min: 1950, max: 2100 },
  { name: "make", label: "Make", required: true },
  { name: "model", label: "Model", required: true },
  { name: "trim", label: "Trim" },
  { name: "body_type", label: "Body type" },
  { name: "fuel_type", label: "Fuel" },
  { name: "transmission", label: "Transmission" },
  { name: "color", label: "Color" },
  { name: "mileage", label: "Mileage", type: "number", number: true, min: 0 },
  { name: "price_usd", label: "Price (USD)", type: "number", number: true, required: true, min: 0 },
  { name: "condition", label: "Condition", options: [["new", "New"], ["used", "Used"], ["certified", "Certified"]] },
  { name: "status", label: "Status", options: [["available", "Available"], ["reserved", "Reserved"], ["sold", "Sold"]] },
  { name: "description", label: "Notes", wide: true },
];

async function loadVehicles() {
  const params = new URLSearchParams();
  if ($("#inv-dealer-filter").value) params.set("dealership_id", $("#inv-dealer-filter").value);
  if ($("#inv-status-filter").value) params.set("status", $("#inv-status-filter").value);
  if ($("#inv-search").value) params.set("q", $("#inv-search").value);
  const vehicles = await (await api(`/api/vehicles?${params}`)).json();
  const rows = vehicles.map((v) => `
    <tr>
      <td>${esc(v.dealership_name)}</td>
      <td>${esc(`${v.year} ${v.make} ${v.model} ${v.trim || ""}`)}</td>
      <td><code>${esc(v.vin)}</code></td>
      <td>${money(v.price_usd)}</td>
      <td>${Number(v.mileage).toLocaleString("en-US")}</td>
      <td><span class="badge ${esc(v.status)}">${esc(v.status)}</span></td>
      <td><span class="badge ${esc(v.vector_sync_status)}">${esc(v.vector_sync_status)}</span></td>
      <td>
        <button class="link" data-edit-vehicle="${v.id}">Edit</button>
        <button class="danger" data-del-vehicle="${v.id}">Delete</button>
      </td>
    </tr>`).join("");
  $("#inv-body").innerHTML = rows || `<tr><td colspan="8">No vehicles match.</td></tr>`;
  window.__vehicles = vehicles;
}

$("#inv-add").onclick = () =>
  openForm({
    title: "Add vehicle",
    fields: vehicleFields(true),
    values: { dealership_id: dealerships[0]?.id, condition: "used", status: "available", fuel_type: "gasoline", transmission: "automatic", body_type: "sedan" },
    onSubmit: async (data) => { await api("/api/vehicles", json("POST", numericFix(data))); await loadVehicles(); },
  });

function numericFix(data) {
  // Form values are strings; the API expects ints for dealership_id.
  if (data.dealership_id != null) data.dealership_id = Number(data.dealership_id);
  return data;
}

$("#inv-body").addEventListener("click", async (e) => {
  const edit = e.target.dataset.editVehicle;
  const del = e.target.dataset.delVehicle;
  if (edit) {
    const v = window.__vehicles.find((x) => x.id == edit);
    openForm({
      title: "Edit vehicle",
      fields: vehicleFields(false),
      values: v,
      onSubmit: async (data) => { await api(`/api/vehicles/${edit}`, json("PUT", numericFix(data))); await loadVehicles(); },
    });
  }
  if (del) {
    if (!confirm("Delete this vehicle?")) return;
    await api(`/api/vehicles/${del}`, { method: "DELETE" });
    await loadVehicles();
  }
});

["#inv-dealer-filter", "#inv-status-filter"].forEach((s) => $(s).addEventListener("change", loadVehicles));
let searchTimer;
$("#inv-search").addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(loadVehicles, 250); });

// ---------- sync ----------

async function loadSync() {
  const s = await (await api("/api/sync/status")).json();
  $("#sync-stats").innerHTML = [
    ["Synced", s.synced], ["Pending", s.pending], ["Failed", s.failed], ["In vector index", s.vector_index_count],
  ].map(([label, n]) => `<div><b>${n}</b>${label}</div>`).join("");
}

$("#resync").onclick = async () => {
  $("#resync").disabled = true;
  try {
    const r = await (await api("/api/sync/resync", { method: "POST" })).json();
    alert(`Resynced ${r.total} vehicles: ${r.synced} synced, ${r.failed} failed.`);
  } catch (err) {
    alert(err.message);
  } finally {
    $("#resync").disabled = false;
    loadSync();
  }
};

// ---------- chatbot: text mode and speech mode ----------

const chat = { mode: "text", recorder: null, chunks: [], busy: false };

function addMessage(role, text, extra = {}) {
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  div.textContent = text;
  if (extra.sources && extra.sources.length) {
    const s = document.createElement("div");
    s.className = "sources";
    s.textContent = "Sources: " + extra.sources.map((x) => `${x.title} (${x.dealership}, ${money(x.price_usd)})`).join(" · ");
    div.appendChild(s);
  }
  if (extra.speak) {
    const btn = document.createElement("button");
    btn.className = "link play";
    btn.textContent = "▶ Play";
    btn.onclick = () => speak(text, btn);
    div.appendChild(btn);
  }
  $("#chat-log").appendChild(div);
  $("#chat-log").scrollTop = $("#chat-log").scrollHeight;
  return div;
}

function chatFilters() {
  const dealer = $("#chat-dealer").value;
  const max = $("#chat-max-price").value;
  return {
    ...(dealer ? { dealership_id: Number(dealer) } : {}),
    ...(max ? { max_price_usd: Number(max) } : {}),
  };
}

function setMode(mode) {
  if (chat.recorder && chat.recorder.state === "recording") chat.recorder.stop();
  chat.mode = mode;
  document.querySelectorAll(".mode-toggle button").forEach((b) => {
    const active = b.dataset.mode === mode;
    b.classList.toggle("active", active);
    b.setAttribute("aria-selected", String(active));
  });
  $("#chat-text-form").hidden = mode !== "text";
  $("#chat-speech").hidden = mode !== "speech";
}

document.querySelectorAll(".mode-toggle button").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));

// Text mode
$("#chat-text-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = $("#chat-text");
  const question = input.value.trim();
  if (!question || chat.busy) return;
  input.value = "";
  addMessage("user", question);
  chat.busy = true;
  try {
    const res = await api("/api/chat", json("POST", { question, ...chatFilters() }));
    const body = await res.json();
    addMessage("bot", body.answer, { sources: body.sources });
  } catch (err) {
    addMessage("bot", `Error: ${err.message}`);
  } finally {
    chat.busy = false;
  }
});

// Speech mode: press and hold to record, release to send
const mic = $("#mic");
mic.addEventListener("pointerdown", async (e) => {
  e.preventDefault();
  if (chat.busy || chat.recorder) return;
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    chat.chunks = [];
    chat.recorder = new MediaRecorder(stream);
    chat.recorder.ondataavailable = (ev) => ev.data.size && chat.chunks.push(ev.data);
    chat.recorder.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      const blob = new Blob(chat.chunks, { type: chat.recorder.mimeType || "audio/webm" });
      chat.recorder = null;
      sendVoice(blob);
    };
    chat.recorder.start();
    mic.classList.add("recording");
    $("#mic-status").textContent = "Listening… release to send.";
  } catch (err) {
    $("#mic-status").textContent = "Microphone unavailable: " + err.message;
  }
});

["pointerup", "pointerleave"].forEach((evt) =>
  mic.addEventListener(evt, () => {
    if (chat.recorder && chat.recorder.state === "recording") {
      mic.classList.remove("recording");
      $("#mic-status").textContent = "Transcribing…";
      chat.recorder.stop();
    }
  })
);

async function sendVoice(blob) {
  chat.busy = true;
  const form = new FormData();
  form.append("audio", blob, "question.webm");
  const params = new URLSearchParams(chatFilters());
  try {
    const res = await api(`/api/voice/chat?${params}`, { method: "POST", body: form });
    const body = await res.json();
    addMessage("user", body.transcript);
    addMessage("bot", body.answer, { sources: body.sources, speak: true });
    $("#mic-status").textContent = "Press and hold, then release to send.";
    speak(body.answer);
  } catch (err) {
    addMessage("bot", `Error: ${err.message}`);
    $("#mic-status").textContent = "Press and hold, then release to send.";
  } finally {
    chat.busy = false;
  }
}

async function speak(text, button) {
  try {
    if (button) button.textContent = "Loading audio…";
    const res = await api("/api/tts", json("POST", { text }));
    const url = URL.createObjectURL(await res.blob());
    const audio = new Audio(url);
    audio.onended = () => { if (button) button.textContent = "▶ Play"; };
    if (button) button.textContent = "■ Playing";
    await audio.play();
  } catch (err) {
    if (button) button.textContent = "▶ Play";
    console.warn("TTS failed", err);
  }
}

// ---------- boot ----------

(async () => {
  await refreshDealerships();
  loadVehicles();
})();
