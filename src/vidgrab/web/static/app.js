// VidGrab front-end. Plain ES module, no build step, no dependencies.
// All remote text (titles, URLs, errors) is inserted with textContent — never innerHTML.
import { STRINGS } from "./i18n.js";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

// ---------------------------------------------------------------- storage --
const makeStore = (backend) => ({
  get(key, fallback) {
    try {
      const raw = backend.getItem(key);
      return raw === null ? fallback : JSON.parse(raw);
    } catch { return fallback; }
  },
  set(key, value) { try { backend.setItem(key, JSON.stringify(value)); } catch { /* private mode */ } },
  del(key) { try { backend.removeItem(key); } catch { /* ignore */ } },
});
const local = makeStore(window.localStorage);
const session = makeStore(window.sessionStorage);

const TERMINAL = new Set(["done", "error", "cancelled"]);
const HISTORY_MAX = 50;

const browserLang = (navigator.language || "pt").slice(0, 2).toLowerCase() === "en" ? "en" : "pt";
const state = {
  lang: local.get("vg_lang", null) || browserLang,
  config: null,
  token: local.get("vg_token", ""),
  adultOk: session.get("vg_adult_ok", false),
  detected: new Map(), // url -> detect result
  cards: new Map(), // id -> card
};

// ------------------------------------------------------------------- i18n --
function t(key, params = {}) {
  let text = STRINGS[state.lang]?.[key] ?? STRINGS.en[key] ?? key;
  for (const [k, v] of Object.entries(params)) text = text.replaceAll(`{${k}}`, String(v));
  return text;
}

function applyI18n() {
  document.documentElement.lang = state.lang === "pt" ? "pt-BR" : "en";
  $$("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
  $$("[data-i18n-placeholder]").forEach((el) => { el.placeholder = t(el.dataset.i18nPlaceholder); });
  $$(".lang-switch button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === state.lang)));
  const cfg = state.config;
  if (cfg) {
    $("#footer-disclaimer").textContent = t("footer.disclaimer", { ttl: cfg.file_ttl_minutes });
    const label = $("#playlist-toggle span:last-child");
    label.textContent = cfg.max_playlist_items ? t("opt.playlist_max", { n: cfg.max_playlist_items }) : t("opt.playlist");
  }
  state.cards.forEach((card) => { card.renderedKey = null; renderCard(card); });
  renderHistory();
  renderChips();
}

// ------------------------------------------------------------- formatting --
const nf = () => new Intl.NumberFormat(state.lang === "pt" ? "pt-BR" : "en-US", { maximumFractionDigits: 1 });
function fmtBytes(n) {
  if (n === null || n === undefined || Number.isNaN(n)) return "?";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (n >= 1000 && i < units.length - 1) { n /= 1024; i += 1; }
  return `${nf().format(n)} ${units[i]}`;
}
function fmtEta(s) {
  if (s === null || s === undefined) return "?";
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = Math.floor(s % 60);
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
}
const fmtClock = (epoch) => new Date(epoch * 1000).toLocaleTimeString(state.lang === "pt" ? "pt-BR" : "en-US", { hour: "2-digit", minute: "2-digit" });
const fmtDate = (ms) => new Date(ms).toLocaleString(state.lang === "pt" ? "pt-BR" : "en-US", { dateStyle: "short", timeStyle: "short" });
function qualityLabel(q) {
  return { best: t("q.best"), audio_mp3: t("q.audio_mp3"), audio_m4a: t("q.audio_m4a") }[q] || `${q}p`;
}
function hostOf(url) {
  try { return new URL(url.includes("://") ? url : `https://${url}`).hostname.replace(/^www\./, ""); } catch { return url; }
}

let toastTimer;
function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 4500);
}

// -------------------------------------------------------------------- API --
function withParams(path) {
  const url = new URL(path, window.location.origin);
  url.searchParams.set("lang", state.lang);
  if (state.token) url.searchParams.set("token", state.token);
  return url.pathname + url.search;
}

async function api(path, { method = "GET", body } = {}) {
  const headers = { "Accept-Language": state.lang };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (state.token) headers["X-Access-Token"] = state.token;
  let response;
  try {
    response = await fetch(`${path}${path.includes("?") ? "&" : "?"}lang=${state.lang}`, {
      method, headers, body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw { status: 0, error: { message: t("toast.server") } };
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw { status: response.status, ...data };
  return data;
}

// --------------------------------------------------------------- dialogs --
function ask(dialog) {
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue), { once: true });
    dialog.returnValue = "";
    dialog.showModal();
  });
}

async function ensureTerms() {
  if (local.get("vg_terms_v1", false)) return;
  const dialog = $("#terms-dialog");
  dialog.addEventListener("cancel", (e) => e.preventDefault()); // must accept explicitly
  await ask(dialog);
  local.set("vg_terms_v1", true);
}

async function confirmAdult() {
  if (state.adultOk) return true;
  const ok = (await ask($("#adult-dialog"))) === "confirm";
  if (ok) { state.adultOk = true; session.set("vg_adult_ok", true); }
  return ok;
}

async function ensureToken() {
  if (!state.config?.auth_required) return;
  const dialog = $("#token-dialog");
  dialog.addEventListener("cancel", (e) => e.preventDefault());
  for (;;) {
    if (state.token) {
      try { await api("/api/auth/check"); return; } catch (err) { if (err.status !== 401) return; }
      $("#token-error").hidden = false;
    }
    await ask(dialog);
    state.token = $("#token-input").value.trim();
    local.set("vg_token", state.token);
  }
}

// ------------------------------------------------------------- detection --
function parseUrls() {
  const seen = new Set();
  return $("#urls").value.split(/[\s,]+/).map((u) => u.trim()).filter((u) => u && !seen.has(u) && seen.add(u));
}

let detectTimer;
async function detectNow() {
  const urls = parseUrls().slice(0, 100);
  const missing = urls.filter((u) => !state.detected.has(u));
  if (missing.length) {
    try {
      const data = await api("/api/detect", { method: "POST", body: { urls: missing } });
      data.results.forEach((r) => state.detected.set(r.url, r));
    } catch { /* offline: chips just won't show */ }
  }
  renderChips();
  return urls.map((u) => state.detected.get(u)).filter(Boolean);
}

function renderChips() {
  const list = $("#detected");
  list.replaceChildren();
  for (const url of parseUrls().slice(0, 30)) {
    const r = state.detected.get(url);
    if (!r) continue;
    const li = document.createElement("li");
    li.className = `chip${r.valid ? "" : " invalid"}`;
    const dot = document.createElement("span");
    dot.className = "dot";
    const name = document.createElement("strong");
    const host = document.createElement("span");
    host.className = "chip-host";
    if (r.valid) {
      dot.style.background = r.platform.color;
      name.textContent = r.platform.key === "generic" ? hostOf(url) : r.platform.name;
      host.textContent = r.platform.key === "generic" ? "" : hostOf(url);
    } else {
      name.textContent = t("detected.invalid");
      host.textContent = url;
    }
    li.append(dot, name, host);
    if (r.valid && r.platform.adult) {
      const badge = document.createElement("span");
      badge.className = "badge adult";
      badge.textContent = "18+";
      li.append(badge);
    }
    list.append(li);
  }
}

// ------------------------------------------------------------------- jobs --
function prefs() {
  return {
    quality: $("input[name=quality]:checked").value,
    subtitles: $("#subtitles").value,
    playlist: $("#playlist").checked,
  };
}

async function submit(urls, options, { adultConfirmed = false } = {}) {
  if (!urls.length) { toast(t("toast.no_urls")); return false; }
  const max = state.config?.max_urls_per_request ?? 10;
  if (urls.length > max) { toast(t("toast.too_many", { n: max })); return false; }

  if (urls.some((u) => !state.detected.has(u))) await detectNowFor(urls);
  const needsAdult = urls.some((u) => state.detected.get(u)?.platform?.adult);
  if ((needsAdult || adultConfirmed) && !(await confirmAdult())) return false;

  const button = $("#submit-btn");
  button.disabled = true;
  $("#submit-btn span").textContent = t("btn.sending");
  try {
    const data = await api("/api/jobs", {
      method: "POST",
      body: { urls, ...options, adult_confirmed: state.adultOk },
    });
    for (const r of data.results) {
      if (r.job) addCard(r.job, { fresh: true });
      else addErrorCard(r.url, r.error, options);
    }
    return true;
  } catch (err) {
    toast(err.error?.message || t("toast.server"));
    if (err.status === 401) { state.token = ""; await ensureToken(); }
    return false;
  } finally {
    button.disabled = false;
    $("#submit-btn span").textContent = t("btn.download");
  }
}

async function detectNowFor(urls) {
  try {
    const data = await api("/api/detect", { method: "POST", body: { urls } });
    data.results.forEach((r) => state.detected.set(r.url, r));
  } catch { /* ignore */ }
}

function saveSessionJobs() {
  session.set("vg_jobs", [...state.cards.values()].filter((c) => !c.local).map((c) => c.job.id));
}

function newCardElement() {
  const el = $("#job-template").content.firstElementChild.cloneNode(true);
  $("#jobs").prepend(el);
  $("#jobs-empty").hidden = true;
  return el;
}

function addCard(job, { fresh = false } = {}) {
  const card = { el: newCardElement(), job, fresh, renderedKey: null, es: null, local: false };
  state.cards.set(job.id, card);
  renderCard(card);
  if (!TERMINAL.has(job.status)) subscribe(card);
  saveSessionJobs();
  return card;
}

function addErrorCard(url, error, options) {
  const id = `local-${Math.random().toString(36).slice(2)}`;
  const platform = state.detected.get(url)?.platform || { name: hostOf(url), color: "#64748b", adult: false, key: "generic" };
  const job = {
    id, url, platform, status: "error", title: url, error, options, files: [], percent: null,
  };
  const card = { el: newCardElement(), job, fresh: false, renderedKey: null, es: null, local: true };
  state.cards.set(id, card);
  renderCard(card);
}

function removeCard(card) {
  card.es?.close();
  card.el.remove();
  state.cards.delete(card.job.id);
  if (!card.local) api(`/api/jobs/${card.job.id}`, { method: "DELETE" }).catch(() => {});
  $("#jobs-empty").hidden = state.cards.size > 0;
  saveSessionJobs();
}

function subscribe(card) {
  if (!("EventSource" in window)) { poll(card); return; }
  const es = new EventSource(withParams(`/api/jobs/${card.job.id}/events`));
  card.es = es;
  es.onmessage = (event) => update(card, JSON.parse(event.data));
  es.addEventListener("end", () => es.close());
  es.onerror = () => {
    if (TERMINAL.has(card.job.status)) { es.close(); return; }
    if (es.readyState === EventSource.CLOSED) poll(card);
  };
}

async function poll(card) {
  while (state.cards.has(card.job.id) && !TERMINAL.has(card.job.status)) {
    await new Promise((r) => setTimeout(r, 1500));
    try {
      update(card, await api(`/api/jobs/${card.job.id}`));
    } catch (err) {
      if (err.status === 404) { removeCard(card); return; }
    }
  }
}

function update(card, job) {
  const previous = card.job.status;
  card.job = job;
  renderCard(card);
  if (job.status === "done" && previous !== "done") {
    addHistory(job);
    if (card.fresh && $("#autosave").checked) triggerDownload(withParams(`/api/jobs/${job.id}/file`));
  }
}

function triggerDownload(href) {
  const a = document.createElement("a");
  a.href = href;
  a.download = "";
  document.body.append(a);
  a.click();
  a.remove();
}

function button(label, className, onClick) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = `small ${className}`;
  b.textContent = label;
  b.addEventListener("click", onClick);
  return b;
}

function link(label, href, className = "small accent") {
  const a = document.createElement("a");
  a.className = className;
  a.href = href;
  a.download = "";
  a.textContent = label;
  return a;
}

function stageLabel(stage) {
  const s = (stage || "").toLowerCase();
  if (s.includes("merge")) return t("stage.merge");
  if (s.includes("extractaudio")) return t("stage.audio");
  if (s.includes("thumbnail")) return t("stage.thumbnail");
  if (s.includes("subtitle")) return t("stage.subtitle");
  if (s.includes("metadata")) return t("stage.metadata");
  return t("status.processing");
}

function renderCard(card) {
  const { el, job } = card;
  el.dataset.status = job.status;
  const audio = String(job.options?.quality || "").startsWith("audio");

  // header
  const badge = $(".badge.platform", el);
  badge.replaceChildren();
  const dot = document.createElement("span");
  dot.className = "dot";
  dot.style.background = job.platform?.color || "#64748b";
  badge.append(dot, document.createTextNode(job.platform?.key === "generic" ? hostOf(job.url) : job.platform?.name || "?"));
  $(".badge.adult", el).hidden = !job.platform?.adult;

  let status = t(`status.${job.status}`);
  if (job.status === "downloading" && job.percent !== null && job.percent !== undefined) status += ` ${nf().format(job.percent)}%`;
  if (job.status === "processing") status = stageLabel(job.stage);
  $(".status", el).textContent = status;

  $(".job-title", el).textContent = job.title || job.url;
  $(".job-url", el).textContent = job.url;
  const img = $(".thumb img", el);
  if (job.thumbnail && /^https:\/\//.test(job.thumbnail) && img.getAttribute("src") !== job.thumbnail) img.src = job.thumbnail;
  $(".thumb-icon", el).textContent = audio ? "♪" : "▶";

  // progress
  const progress = $(".progress", el);
  const indeterminate = ["queued", "fetching", "processing"].includes(job.status)
    || (job.status === "downloading" && (job.percent === null || job.percent === undefined));
  progress.classList.toggle("indeterminate", indeterminate);
  const pct = job.status === "done" ? 100 : (job.percent ?? 0);
  $(".bar", progress).style.width = `${pct}%`;
  progress.setAttribute("aria-valuenow", String(Math.round(pct)));

  // meta line
  const meta = [];
  if (job.status === "downloading") {
    if (job.downloaded_bytes) meta.push(job.total_bytes ? `${fmtBytes(job.downloaded_bytes)} / ${fmtBytes(job.total_bytes)}` : fmtBytes(job.downloaded_bytes));
    if (job.speed) meta.push(`${fmtBytes(job.speed)}/s`);
    if (job.eta !== null && job.eta !== undefined) meta.push(t("meta.left", { t: fmtEta(job.eta) }));
  }
  if (job.item_count > 1 && !TERMINAL.has(job.status)) meta.push(t("meta.item", { i: job.item_index, n: job.item_count }));
  if (job.status === "done") {
    const files = job.files || [];
    meta.push(files.length > 1 ? t("meta.files", { n: files.length }) : fmtBytes(files[0]?.size));
    meta.push(qualityLabel(job.options?.quality));
    if (job.expires_at && !job.expired) meta.push(t("meta.expires", { t: fmtClock(job.expires_at) }));
  }
  $(".job-meta", el).textContent = job.expired ? t("meta.expired") : meta.join(" · ");

  const warning = $(".job-warning", el);
  warning.hidden = !job.warning;
  warning.textContent = job.warning || "";

  const errorEl = $(".job-error", el);
  errorEl.hidden = !job.error || job.status === "cancelled";
  errorEl.replaceChildren();
  if (job.error) {
    errorEl.append(document.createTextNode(job.error.message));
    if (job.error.detail) {
      const small = document.createElement("small");
      small.textContent = job.error.detail;
      errorEl.append(small);
    }
  }

  // actions (rebuilt only when the state that drives them changes, to keep focus stable)
  const key = `${job.status}|${job.expired}|${(job.files || []).length}|${state.lang}`;
  if (card.renderedKey === key) return;
  card.renderedKey = key;
  const actions = $(".job-actions", el);
  actions.replaceChildren();
  const files = job.files || [];
  const retry = (opts = {}) => {
    removeCard(card);
    submit([job.url], { quality: job.options?.quality || "best", subtitles: job.options?.subtitles || "none", playlist: !!job.options?.playlist }, opts);
  };
  if (!TERMINAL.has(job.status)) {
    actions.append(button(t("action.cancel"), "danger", () => api(`/api/jobs/${job.id}/cancel`, { method: "POST" }).then((j) => update(card, j)).catch(() => {})));
  } else if (job.status === "done" && !job.expired) {
    actions.append(link(files.length > 1 ? t("action.save_zip") : t("action.save"), withParams(`/api/jobs/${job.id}/file`)));
    actions.append(button(t("action.remove"), "", () => removeCard(card)));
  } else {
    if (job.error?.code === "adult_confirmation_required") {
      actions.append(button(t("action.adult_retry"), "accent", () => retry({ adultConfirmed: true })));
    } else {
      actions.append(button(t("action.retry"), "accent", () => retry()));
    }
    actions.append(button(t("action.remove"), "", () => removeCard(card)));
  }

  const list = $(".job-files", el);
  list.replaceChildren();
  list.hidden = !(job.status === "done" && !job.expired && files.length > 1);
  if (!list.hidden) {
    files.forEach((f) => {
      const li = document.createElement("li");
      const a = link("", withParams(`/api/jobs/${job.id}/files/${f.index}`), "");
      const name = document.createElement("span");
      name.className = "name";
      name.textContent = f.name;
      const size = document.createElement("span");
      size.className = "muted";
      size.textContent = fmtBytes(f.size);
      a.append(name, size);
      li.append(a);
      list.append(li);
    });
  }
}

// ---------------------------------------------------------------- history --
function addHistory(job) {
  const items = local.get("vg_history", []).filter((h) => h.url !== job.url);
  items.unshift({
    url: job.url,
    title: job.title || job.url,
    platform: job.platform?.key === "generic" ? hostOf(job.url) : job.platform?.name,
    quality: job.options?.quality,
    at: Date.now(),
  });
  local.set("vg_history", items.slice(0, HISTORY_MAX));
  renderHistory();
}

function renderHistory() {
  const items = local.get("vg_history", []);
  const list = $("#history");
  list.replaceChildren();
  $("#history-empty").hidden = items.length > 0;
  $("#history-clear").hidden = items.length === 0;
  for (const item of items) {
    const li = document.createElement("li");
    const main = document.createElement("div");
    main.className = "h-main";
    const title = document.createElement("div");
    title.className = "h-title";
    title.textContent = item.title;
    title.title = item.url;
    const sub = document.createElement("div");
    sub.className = "h-sub";
    sub.textContent = [item.platform, qualityLabel(item.quality), fmtDate(item.at)].filter(Boolean).join(" · ");
    main.append(title, sub);
    li.append(main, button(t("history.again"), "", () => {
      const box = $("#urls");
      box.value = item.url;
      const radio = $(`input[name=quality][value="${CSS.escape(item.quality || "best")}"]`);
      if (radio) radio.checked = true;
      box.dispatchEvent(new Event("input"));
      box.focus();
      window.scrollTo({ top: 0, behavior: "smooth" });
    }));
    list.append(li);
  }
}

// ------------------------------------------------------------------- init --
function restorePrefs() {
  const p = local.get("vg_prefs", {});
  if (p.quality) { const r = $(`input[name=quality][value="${CSS.escape(p.quality)}"]`); if (r) r.checked = true; }
  if (p.subtitles) $("#subtitles").value = p.subtitles;
  if (typeof p.autosave === "boolean") $("#autosave").checked = p.autosave;
}
function storePrefs() {
  local.set("vg_prefs", { quality: prefs().quality, subtitles: prefs().subtitles, autosave: $("#autosave").checked });
}

async function restoreJobs() {
  const ids = session.get("vg_jobs", []);
  for (const id of ids.reverse()) {
    try { addCard(await api(`/api/jobs/${id}`)); } catch { /* expired or server restarted */ }
  }
  saveSessionJobs();
}

function bindEvents() {
  $$(".lang-switch button").forEach((b) => b.addEventListener("click", () => {
    state.lang = b.dataset.lang;
    local.set("vg_lang", state.lang);
    applyI18n();
    // Server-side messages (errors, warnings) are localized: refresh them in the new language.
    state.cards.forEach((card) => {
      if (card.local) return;
      if (TERMINAL.has(card.job.status)) {
        api(`/api/jobs/${card.job.id}`).then((job) => { card.job = job; renderCard(card); }).catch(() => {});
      } else {
        card.es?.close();
        subscribe(card);
      }
    });
  }));

  $("#urls").addEventListener("input", () => {
    clearTimeout(detectTimer);
    detectTimer = setTimeout(detectNow, 300);
  });
  $("#urls").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); $("#download-form").requestSubmit(); }
  });
  $("#paste-btn").addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      const box = $("#urls");
      box.value = box.value.trim() ? `${box.value.trim()}\n${text.trim()}` : text.trim();
      box.dispatchEvent(new Event("input"));
    } catch { toast(t("toast.paste_denied")); }
  });
  $("#clear-btn").addEventListener("click", () => { $("#urls").value = ""; renderChips(); $("#urls").focus(); });

  $("#download-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    storePrefs();
    const ok = await submit(parseUrls(), prefs());
    if (ok) { $("#urls").value = ""; renderChips(); }
  });
  $$("input[name=quality], #subtitles, #autosave").forEach((el) => el.addEventListener("change", storePrefs));

  $("#history-clear").addEventListener("click", () => { local.del("vg_history"); renderHistory(); toast(t("toast.history_cleared")); });
  $("#terms-open").addEventListener("click", () => $("#terms-dialog").showModal());
}

async function init() {
  bindEvents();
  restorePrefs();
  applyI18n();
  try {
    state.config = await api("/api/config");
  } catch {
    toast(t("toast.server"));
    return;
  }
  if (!local.get("vg_lang", null) && !navigator.language) state.lang = state.config.default_lang;
  $("#version").textContent = `v${state.config.version}`;
  if (!state.config.allow_playlists) $("#playlist-toggle").hidden = true;
  applyI18n();
  await ensureTerms();
  await ensureToken();
  await restoreJobs();
  $("#jobs-empty").hidden = state.cards.size > 0;
}

init();
