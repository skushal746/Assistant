const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (n, currency = "USD") => `${currency} ${Number(n).toLocaleString("en-US")}`;

async function api(path, options = {}) {
  const res = await fetch(path, options);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) {}
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.status === 204 ? null : res;
}
const json = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

// Loaded from the API at boot. The UI never hard-codes listing attributes.
let organizations = [];
let listingTypes = {}; // key -> { key, label, price_label, attributes: [...] }
let listingsCache = [];

// ---------- tabs ----------

document.querySelectorAll("nav button").forEach((btn) =>
  btn.addEventListener("click", () => {
    document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === `tab-${btn.dataset.tab}`));
    if (btn.dataset.tab === "sync") loadSync();
    if (btn.dataset.tab === "listings") loadListings();
    if (btn.dataset.tab === "organizations") loadOrganizations();
  })
);

// ---------- generic form dialog ----------
// A field spec: { name, label, kind: text|long|number|choice, required, choices: [value | [value, text]], wide }

function inputFor(spec, value) {
  const label = document.createElement("label");
  if (spec.wide || spec.kind === "long") label.className = "wide";
  label.append(spec.label + (spec.required ? " *" : ""));
  let input;
  if (spec.kind === "choice") {
    input = document.createElement("select");
    for (const c of spec.choices || []) {
      const [v, t] = Array.isArray(c) ? c : [c, c];
      input.appendChild(new Option(t, v));
    }
  } else if (spec.kind === "long") {
    input = document.createElement("textarea");
    input.rows = 3;
  } else {
    input = document.createElement("input");
    input.type = spec.kind === "number" ? "number" : "text";
    if (spec.kind === "number") input.step = "any";
  }
  input.name = spec.name;
  if (spec.required) input.required = true;
  if (value !== undefined && value !== null) input.value = value;
  label.appendChild(input);
  return label;
}

function readRaw(form) {
  const out = {};
  for (const el of form.elements) if (el.name) out[el.name] = el.value;
  return out;
}

function collect(form, specs) {
  const out = {};
  for (const s of specs) {
    const raw = form.elements[s.name]?.value ?? "";
    if (raw === "") {
      // Empty numbers are omitted; empty text is sent as null so an update can clear it.
      if (s.kind !== "number" && !s.required) out[s.name] = null;
      continue;
    }
    out[s.name] = s.kind === "number" ? Number(raw) : raw;
  }
  return out;
}

/**
 * openForm options:
 *  title, values, onSubmit(data)
 *  specs: array, or function(values) -> array
 *  typeField + typeSpecs(typeKey): optional second group of fields that depends on a type select
 *  attrKey: when typeSpecs is used, those values are sent under this key (e.g. "attributes")
 */
function openForm({ title, specs, values = {}, onSubmit, typeField, typeSpecs, attrKey = "attributes" }) {
  const dialog = $("#modal");
  const form = $("#modal-form");

  const draw = (vals) => {
    form.innerHTML = "";
    const heading = document.createElement("h3");
    heading.className = "wide";
    heading.textContent = title;
    form.appendChild(heading);

    const baseSpecs = typeof specs === "function" ? specs(vals) : specs;
    const extraSpecs = typeSpecs ? typeSpecs(vals[typeField]) : [];
    for (const s of [...baseSpecs, ...extraSpecs]) form.appendChild(inputFor(s, vals[s.name]));

    if (typeField) {
      form.elements[typeField].addEventListener("change", () => draw(readRaw(form)));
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
      const data = collect(form, [...baseSpecs, ...extraSpecs]);
      if (typeSpecs) {
        const attrs = {};
        for (const s of extraSpecs) {
          if (s.name in data) attrs[s.name] = data[s.name];
          delete data[s.name];
        }
        data[attrKey] = attrs;
      }
      try {
        await onSubmit(data);
        dialog.close();
      } catch (err) {
        error.textContent = err.message;
      }
    };
  };

  draw(values);
  dialog.showModal();
}

// ---------- organizations ----------

const orgSpecs = [
  { name: "name", label: "Name", required: true },
  { name: "city", label: "City", required: true },
  { name: "state", label: "State", required: true },
  { name: "address", label: "Address", wide: true },
  { name: "phone", label: "Phone" },
];

async function refreshOrganizations() {
  organizations = await (await api("/api/organizations")).json();
  for (const sel of ["#list-org-filter", "#chat-org"]) {
    const el = $(sel);
    const current = el.value;
    el.innerHTML = "";
    el.appendChild(new Option("All organizations", ""));
    organizations.forEach((o) => el.appendChild(new Option(o.name, o.id)));
    el.value = current;
  }
}

async function loadOrganizations() {
  await refreshOrganizations();
  const rows = organizations.map((o) => `
    <tr>
      <td>${esc(o.name)}</td><td>${esc(o.city)}</td><td>${esc(o.state)}</td>
      <td>${esc(o.address || "")}</td><td>${esc(o.phone || "")}</td>
      <td>
        <button class="link" data-edit-org="${o.id}">Edit</button>
        <button class="danger" data-del-org="${o.id}">Delete</button>
      </td>
    </tr>`).join("");
  $("#org-body").innerHTML = rows || `<tr><td colspan="6">No organizations yet.</td></tr>`;
}

$("#org-add").onclick = () =>
  openForm({
    title: "Add organization",
    specs: orgSpecs,
    onSubmit: async (data) => { await api("/api/organizations", json("POST", data)); await loadOrganizations(); },
  });

$("#org-body").addEventListener("click", async (e) => {
  const edit = e.target.dataset.editOrg;
  const del = e.target.dataset.delOrg;
  if (edit) {
    const o = organizations.find((x) => x.id == edit);
    openForm({
      title: "Edit organization",
      specs: orgSpecs,
      values: o,
      onSubmit: async (data) => { await api(`/api/organizations/${edit}`, json("PUT", data)); await loadOrganizations(); },
    });
  }
  if (del) {
    if (!confirm("Delete this organization and all of its listings?")) return;
    await api(`/api/organizations/${del}`, { method: "DELETE" });
    await loadOrganizations();
  }
});

// ---------- listings ----------

function typeLabel(key) {
  return listingTypes[key]?.label || key;
}

function listingBaseSpecs(vals) {
  const priceLabel = listingTypes[vals.listing_type]?.price_label || "Price";
  return [
    { name: "organization_id", label: "Organization", kind: "choice", choices: organizations.map((o) => [o.id, o.name]), required: true, wide: true },
    { name: "listing_type", label: "Type", kind: "choice", choices: Object.values(listingTypes).map((t) => [t.key, t.label]), required: true },
    { name: "reference", label: "Reference (unique per organization)", required: true },
    { name: "title", label: "Title", required: true, wide: true },
    { name: "price", label: priceLabel, kind: "number" },
    { name: "currency", label: "Currency", required: true },
    { name: "status", label: "Status", kind: "choice", choices: [["available", "Available"], ["reserved", "Reserved"], ["unavailable", "Unavailable"]], required: true },
    { name: "description", label: "Notes", kind: "long", wide: true },
  ];
}

const typeAttributeSpecs = (typeKey) => listingTypes[typeKey]?.attributes || [];

async function loadTypes() {
  const types = await (await api("/api/listing-types")).json();
  listingTypes = Object.fromEntries(types.map((t) => [t.key, t]));
  const sel = $("#list-type-filter");
  sel.innerHTML = "";
  sel.appendChild(new Option("All types", ""));
  types.forEach((t) => sel.appendChild(new Option(t.label, t.key)));
  const chatSel = $("#chat-type");
  chatSel.innerHTML = "";
  chatSel.appendChild(new Option("All types", ""));
  types.forEach((t) => chatSel.appendChild(new Option(t.label, t.key)));
}

async function loadListings() {
  const params = new URLSearchParams();
  if ($("#list-org-filter").value) params.set("organization_id", $("#list-org-filter").value);
  if ($("#list-type-filter").value) params.set("listing_type", $("#list-type-filter").value);
  if ($("#list-status-filter").value) params.set("status", $("#list-status-filter").value);
  if ($("#list-search").value) params.set("q", $("#list-search").value);
  listingsCache = await (await api(`/api/listings?${params}`)).json();
  const rows = listingsCache.map((x) => `
    <tr>
      <td>${esc(x.organization_name)}</td>
      <td>${esc(typeLabel(x.listing_type))}</td>
      <td>${esc(x.title)}</td>
      <td><code>${esc(x.reference)}</code></td>
      <td>${x.price == null ? "—" : money(x.price, x.currency)}</td>
      <td><span class="badge ${esc(x.status)}">${esc(x.status)}</span></td>
      <td><span class="badge ${esc(x.vector_sync_status)}">${esc(x.vector_sync_status)}</span></td>
      <td>
        <button class="link" data-edit-listing="${x.id}">Edit</button>
        <button class="danger" data-del-listing="${x.id}">Delete</button>
      </td>
    </tr>`).join("");
  $("#list-body").innerHTML = rows || `<tr><td colspan="8">No listings match.</td></tr>`;
}

$("#list-add").onclick = () =>
  openForm({
    title: "Add listing",
    specs: listingBaseSpecs,
    typeField: "listing_type",
    typeSpecs: typeAttributeSpecs,
    values: {
      listing_type: listingTypes.vehicle ? "vehicle" : Object.keys(listingTypes)[0],
      organization_id: organizations[0]?.id,
      status: "available",
      currency: "USD",
    },
    onSubmit: async (data) => {
      data.organization_id = Number(data.organization_id);
      await api("/api/listings", json("POST", data));
      await loadListings();
    },
  });

$("#list-body").addEventListener("click", async (e) => {
  const edit = e.target.dataset.editListing;
  const del = e.target.dataset.delListing;
  if (edit) {
    const x = listingsCache.find((l) => l.id == edit);
    openForm({
      title: "Edit listing",
      specs: listingBaseSpecs,
      typeField: "listing_type",
      typeSpecs: typeAttributeSpecs,
      values: { ...x, ...x.attributes },
      onSubmit: async (data) => {
        data.organization_id = Number(data.organization_id);
        await api(`/api/listings/${edit}`, json("PUT", data));
        await loadListings();
      },
    });
  }
  if (del) {
    if (!confirm("Delete this listing?")) return;
    await api(`/api/listings/${del}`, { method: "DELETE" });
    await loadListings();
  }
});

["#list-org-filter", "#list-type-filter", "#list-status-filter"].forEach((s) =>
  $(s).addEventListener("change", loadListings)
);
let searchTimer;
$("#list-search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadListings, 250);
});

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
    alert(`Resynced ${r.total} listings: ${r.synced} synced, ${r.failed} failed.`);
  } catch (err) {
    alert(err.message);
  } finally {
    $("#resync").disabled = false;
    loadSync();
  }
};

// ---------- assistant: text mode and speech mode ----------

const chat = { mode: "text", recorder: null, chunks: [], busy: false };

function addMessage(role, text, extra = {}) {
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  div.textContent = text;
  if (extra.sources && extra.sources.length) {
    const s = document.createElement("div");
    s.className = "sources";
    s.textContent = "Sources: " + extra.sources
      .map((x) => `${x.title} (${x.organization}${x.price != null ? ", " + money(x.price, x.currency) : ""})`)
      .join(" · ");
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
  const org = $("#chat-org").value;
  const type = $("#chat-type").value;
  const max = $("#chat-max-price").value;
  return {
    ...(org ? { organization_id: Number(org) } : {}),
    ...(type ? { listing_type: type } : {}),
    ...(max ? { max_price: Number(max) } : {}),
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
  try {
    const cfg = await (await api("/api/config")).json();
    $("#app-title").textContent = cfg.assistant_name;
    document.title = cfg.assistant_name;
  } catch (_) {}
  await loadTypes();
  await refreshOrganizations();
  loadListings();
})();
