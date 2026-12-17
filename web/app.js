const isPyWebView = () => Boolean(window.pywebview && window.pywebview.api);
const el = (id) => document.getElementById(id);
const on = (id, ev, fn) => { const n = el(id); if (n) n.addEventListener(ev, fn); };

const DEFAULT_DEVICES = ["Default (سیستم)"];
const DEFAULT_AI_VOICES = [
  { id: "nova", label: "نوا (زن - آهنگین، گرم و احساسی)" },
  { id: "shimmer", label: "شیمر (زن - نرم و موزیکال)" },
  { id: "onyx", label: "اونیکس (مرد - بم و سینمایی)" },
  { id: "echo", label: "اکو (مرد - گرم و طبیعی)" },
  { id: "fable", label: "فیبل (راوی - داستانی و آهنگین)" }
];
const DEFAULT_EDGE_VOICES = [
  { id: "tr-TR-EmelNeural", label: "Emel (زن - پشتیبان عصبی)" },
  { id: "tr-TR-AhmetNeural", label: "Ahmet (مرد - پشتیبان عصبی)" },
  { id: "fa-IR-DilaraNeural", label: "دلارا (زن فارسی - پشتیبان)" },
  { id: "fa-IR-FaridNeural", label: "فرید (مرد فارسی - پشتیبان)" }
];

async function apiCall(method, httpPath, body = null) {
  if (isPyWebView()) {
    if (body === null || body === undefined) return await window.pywebview.api[method]();
    return await window.pywebview.api[method](body);
  }
  throw new Error("PyWebView API not ready");
}

let currentLevel = 0, liveMode = null;
const barCount = 26;
let barHeights = new Array(barCount).fill(0.08);

function showToast(msg, ms = 4000) {
  const t = el("toast"); if (!t) return;
  t.textContent = msg; t.classList.remove("hidden");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => t.classList.add("hidden"), ms);
}

// ===== Custom 3D Select =====
let activeSelect = null, activeTrigger = null, floatingMenu = null;
function ensureFloatingMenu() {
  if (floatingMenu) return floatingMenu;
  floatingMenu = document.createElement("div");
  floatingMenu.className = "cselect-floating-menu";
  document.body.appendChild(floatingMenu);
  window.addEventListener("resize", closeFloatingMenu);
  document.addEventListener("mousedown", (e) => {
    if (floatingMenu && floatingMenu.classList.contains("open") && !floatingMenu.contains(e.target) && !(activeTrigger && activeTrigger.contains(e.target))) closeFloatingMenu();
  });
  return floatingMenu;
}
function closeFloatingMenu() {
  if (floatingMenu) floatingMenu.classList.remove("open");
  if (activeTrigger) activeTrigger.classList.remove("open");
  activeSelect = null; activeTrigger = null;
}
function openFloatingMenu(selectEl, triggerEl) {
  const menu = ensureFloatingMenu();
  if (activeSelect === selectEl && menu.classList.contains("open")) { closeFloatingMenu(); return; }
  activeSelect = selectEl; activeTrigger = triggerEl;
  menu.innerHTML = "";
  Array.from(selectEl.options || []).forEach((opt) => {
    const item = document.createElement("div");
    item.className = "cselect-option" + (opt.value === selectEl.value ? " selected" : "");
    item.textContent = opt.textContent || opt.value || "—";
    item.addEventListener("click", (ev) => {
      ev.stopPropagation();
      selectEl.value = opt.value;
      selectEl.dispatchEvent(new Event("change", { bubbles: true }));
      refreshCustomSelect(selectEl);
      closeFloatingMenu();
    });
    menu.appendChild(item);
  });
  const rect = triggerEl.getBoundingClientRect();
  const w = Math.max(rect.width, 220);
  menu.style.width = `${w}px`;
  menu.classList.add("open");
  const h = Math.min(menu.scrollHeight + 8, 300);
  let top = rect.bottom + 6;
  if (top + h > window.innerHeight - 10) top = Math.max(10, rect.top - h - 6);
  let left = Math.min(rect.left, window.innerWidth - w - 10);
  menu.style.top = `${top}px`; menu.style.left = `${Math.max(10, left)}px`;
  triggerEl.classList.add("open");
}
function refreshCustomSelect(selectEl) {
  if (!selectEl || !selectEl._cselectWrapper) return;
  const label = selectEl._cselectWrapper.querySelector(".cselect-label");
  const opt = selectEl.options[selectEl.selectedIndex];
  if (label) label.textContent = opt ? (opt.textContent || opt.value) : "انتخاب کنید...";
}
function enhanceSelect(selectEl) {
  if (!selectEl || selectEl._cselectEnhanced) return;
  selectEl._cselectEnhanced = true;
  selectEl.classList.add("native-select-hidden");
  selectEl.style.display = "none";
  const wrapper = document.createElement("div");
  wrapper.className = "cselect-wrapper";
  selectEl.parentNode.insertBefore(wrapper, selectEl);
  wrapper.appendChild(selectEl);
  const trigger = document.createElement("button");
  trigger.type = "button"; trigger.className = "cselect-trigger";
  const label = document.createElement("span");
  label.className = "cselect-label"; label.textContent = "انتخاب کنید...";
  const arrow = document.createElement("span");
  arrow.className = "cselect-arrow"; arrow.textContent = "▾";
  trigger.appendChild(label); trigger.appendChild(arrow);
  wrapper.appendChild(trigger);
  selectEl._cselectWrapper = wrapper;
  trigger.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); openFloatingMenu(selectEl, trigger); });
  refreshCustomSelect(selectEl);
}
function enhanceAllSelects() {
  document.querySelectorAll("select").forEach(enhanceSelect);
  document.querySelectorAll("select").forEach(refreshCustomSelect);
}
function populateSelect(selectEl, items, selectedVal = "", isObj = false) {
  if (!selectEl) return;
  const list = Array.isArray(items) && items.length ? items : DEFAULT_DEVICES;
  selectEl.innerHTML = "";
  list.forEach((item) => {
    const opt = document.createElement("option");
    if (isObj && typeof item === "object") { opt.value = item.id; opt.textContent = item.label; }
    else { opt.value = item; opt.textContent = item; }
    selectEl.appendChild(opt);
  });
  if (selectedVal && [...selectEl.options].some((o) => o.value === selectedVal)) {
    selectEl.value = selectedVal;
  }
  refreshCustomSelect(selectEl);
}

function fillFallbackOptions() {
  populateSelect(el("cfgAiVoice"), DEFAULT_AI_VOICES, "nova", true);
  populateSelect(el("cfgEdgeVoice"), DEFAULT_EDGE_VOICES, "tr-TR-EmelNeural", true);
  populateSelect(el("cfgMicTk"), DEFAULT_DEVICES);
  populateSelect(el("cfgSpkTk"), DEFAULT_DEVICES);
  populateSelect(el("cfgMicFa"), DEFAULT_DEVICES);
  populateSelect(el("cfgSpkFa"), DEFAULT_DEVICES);
}

// ===== 3D Visualizer =====
function drawWave() {
  const canvas = el("waveCanvas");
  if (!canvas) { requestAnimationFrame(drawWave); return; }
  const ctx = canvas.getContext("2d");
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const W = Math.max(300, Math.floor(rect.width || 300));
  const H = Math.max(72, Math.floor(rect.height || 72));
  if (canvas.width !== Math.floor(W * dpr) || canvas.height !== Math.floor(H * dpr)) {
    canvas.width = Math.floor(W * dpr);
    canvas.height = Math.floor(H * dpr);
  }
  ctx.save(); ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, W, H);
  const floorY = H - 14;
  const norm = liveMode ? Math.max(0.08, Math.min(1, currentLevel / 100)) : 0.06;
  const center = Math.floor(barCount / 2);
  const gap = Math.max(6, Math.floor(W / 110));
  const barW = Math.max(8, (W - gap * (barCount + 1)) / barCount);
  for (let i = 0; i < barCount; i++) {
    const dist = Math.abs(i - center) / Math.max(1, center);
    const target = Math.max(0.08, Math.min(1, norm * (1 - 0.52 * dist)));
    barHeights[i] += (target - barHeights[i]) * 0.35;
    const bh = Math.max(6, (floorY - 8) * barHeights[i]);
    const x = gap + i * (barW + gap);
    const y = floorY - bh;
    ctx.fillStyle = liveMode === "tk_to_fa" ? "#0284c7" : liveMode === "fa_to_tk" ? "#7c3aed" : "#1e293b";
    ctx.beginPath();
    ctx.roundRect ? ctx.roundRect(x, y, barW, bh, 2) : ctx.rect(x, y, barW, bh);
    ctx.fill();
  }
  ctx.restore();
  requestAnimationFrame(drawWave);
}
requestAnimationFrame(drawWave);

function addBubble(feedEl, type, { source, translated, engine }) {
  if (!feedEl) return;
  const hint = feedEl.querySelector(".empty-hint"); if (hint) hint.remove();
  const div = document.createElement("div");
  div.className = `bubble ${type}`;
  if (source) {
    const s = document.createElement("div");
    s.className = "bubble-source"; s.textContent = source; div.appendChild(s);
  }
  const t = document.createElement("div");
  t.className = "bubble-text"; t.textContent = translated; div.appendChild(t);
  const meta = document.createElement("div");
  meta.className = "bubble-meta";
  meta.innerHTML = `<span>${engine || "AI رایگان"}</span>`;
  if (type === "fa") {
    const b = document.createElement("button");
    b.type = "button"; b.className = "replay-btn"; b.textContent = "🔊 پخش مجدد";
    b.onclick = () => apiCall("replay_turkmen", translated);
    meta.appendChild(b);
  }
  div.appendChild(meta);
  feedEl.appendChild(div);
  feedEl.scrollTop = feedEl.scrollHeight;
}

function updateLiveUI(mode, mic) {
  liveMode = mode;
  const pill = el("statusBadge"), btnTk = el("btnLiveTk"), btnFa = el("btnLiveFa"), modeBadge = el("vizModeBadge");
  if (btnTk) btnTk.classList.remove("btn-red");
  if (btnFa) btnFa.classList.remove("btn-red");
  if (pill) pill.classList.remove("live");
  if (mode === "tk_to_fa") {
    if (btnTk) { btnTk.textContent = "⏹ توقف شنیدن ترکمنی (F4)"; btnTk.classList.add("btn-red"); }
    if (btnFa) btnFa.textContent = "🎤 شروع صحبت فارسی (F5)";
    if (pill) pill.classList.add("live");
    if (el("statusText")) el("statusText").textContent = `زنده F4: ${mic || "میکروفون"}`;
    if (modeBadge) modeBadge.textContent = `F4 • ترکمنی → فارسی (${mic || "پیش‌فرض"})`;
  } else if (mode === "fa_to_tk") {
    if (btnFa) { btnFa.textContent = "⏹ توقف صحبت فارسی (F5)"; btnFa.classList.add("btn-red"); }
    if (btnTk) btnTk.textContent = "🎧 شروع شنیدن (F4)";
    if (pill) pill.classList.add("live");
    if (el("statusText")) el("statusText").textContent = `زنده F5: ${mic || "میکروفون"}`;
    if (modeBadge) modeBadge.textContent = `F5 • فارسی → ترکمنی (${mic || "پیش‌فرض"})`;
  } else {
    if (btnTk) btnTk.textContent = "🎧 شروع شنیدن (F4)";
    if (btnFa) btnFa.textContent = "🎤 شروع صحبت فارسی (F5)";
    if (el("statusText")) el("statusText").textContent = "آماده به کار • F4 ترکمنی / F5 فارسی";
    if (modeBadge) modeBadge.textContent = "—";
    if (el("vizPercent")) el("vizPercent").textContent = "0%";
    currentLevel = 0;
  }
}

function readConfigFromForm() {
  return {
    ai_voice: el("cfgAiVoice") ? el("cfgAiVoice").value : "nova",
    edge_voice: el("cfgEdgeVoice") ? el("cfgEdgeVoice").value : "tr-TR-EmelNeural",
    tts_rate: el("cfgTtsRate") ? el("cfgTtsRate").value : "+0%",
    proxy_url: el("cfgProxy") ? el("cfgProxy").value.trim() : "",
    use_env_proxy: el("cfgUseEnvProxy") ? el("cfgUseEnvProxy").checked : true,
    mic_tk_device: el("cfgMicTk") ? el("cfgMicTk").value : "",
    spk_tk_device: el("cfgSpkTk") ? el("cfgSpkTk").value : "",
    mic_fa_device: el("cfgMicFa") ? el("cfgMicFa").value : "",
    spk_fa_device: el("cfgSpkFa") ? el("cfgSpkFa").value : "",
    silence_hang: el("cfgSilenceHang") ? parseFloat(el("cfgSilenceHang").value) : 1.35,
    max_utterance_sec: el("cfgMaxSec") ? parseFloat(el("cfgMaxSec").value) : 18,
    pause_mic_during_tts: el("cfgPauseDuringTts") ? el("cfgPauseDuringTts").checked : false
  };
}
async function saveConfig() {
  await apiCall("update_config", readConfigFromForm());
  showToast("✓ تنظیمات ذخیره شد");
}
async function saveConfigSilent() {
  try { await apiCall("update_config", readConfigFromForm()); } catch (_e) {}
}

async function loadState() {
  const st = await apiCall("get_initial_state");
  const c = st.cfg || {};
  populateSelect(el("cfgAiVoice"), st.ai_voices || DEFAULT_AI_VOICES, c.ai_voice || "nova", true);
  populateSelect(el("cfgEdgeVoice"), st.edge_voices || DEFAULT_EDGE_VOICES, c.edge_voice || "tr-TR-EmelNeural", true);
  populateSelect(el("cfgMicTk"), st.inputs || DEFAULT_DEVICES, c.mic_tk_device || "");
  populateSelect(el("cfgSpkTk"), st.outputs || DEFAULT_DEVICES, c.spk_tk_device || "");
  populateSelect(el("cfgMicFa"), st.inputs || DEFAULT_DEVICES, c.mic_fa_device || "");
  populateSelect(el("cfgSpkFa"), st.outputs || DEFAULT_DEVICES, c.spk_fa_device || "");
  if (el("cfgTtsRate")) el("cfgTtsRate").value = c.tts_rate || "+0%";
  if (el("cfgProxy")) el("cfgProxy").value = c.proxy_url || "";
  if (el("cfgUseEnvProxy")) el("cfgUseEnvProxy").checked = Boolean(c.use_env_proxy ?? true);
  if (el("cfgSilenceHang")) el("cfgSilenceHang").value = c.silence_hang || 1.35;
  if (el("hangVal")) el("hangVal").textContent = el("cfgSilenceHang") ? el("cfgSilenceHang").value : "1.35";
  if (el("cfgMaxSec")) el("cfgMaxSec").value = c.max_utterance_sec || 18;
  if (el("maxSecVal")) el("maxSecVal").textContent = el("cfgMaxSec") ? el("cfgMaxSec").value : "18";
  if (el("cfgPauseDuringTts")) el("cfgPauseDuringTts").checked = Boolean(c.pause_mic_during_tts);
  updateLiveUI(st.live_mode, "");
}

async function pollEvents() {
  try {
    const events = await apiCall("poll_events");
    if (Array.isArray(events)) {
      for (const ev of events) {
        if (ev.kind === "level") {
          currentLevel = ev.payload;
          if (el("vizPercent")) el("vizPercent").textContent = `${ev.payload}%`;
        } else if (ev.kind === "live_state") updateLiveUI(ev.payload.mode, ev.payload.mic);
        else if (ev.kind === "tk_sub") addBubble(el("tkFeed"), "tk", ev.payload);
        else if (ev.kind === "fa_tk_line") addBubble(el("faFeed"), "fa", ev.payload);
        else if (ev.kind === "status") { if (el("statusText")) el("statusText").textContent = ev.payload.text || ""; }
        else if (ev.kind === "error") showToast(`⚠️ ${ev.payload}`, 5500);
      }
    }
  } catch (_e) {}
  setTimeout(pollEvents, 120);
}

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    closeFloatingMenu();
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    const target = document.getElementById("tab-" + btn.dataset.tab);
    if (target) target.classList.add("active");
  });
});

on("btnLiveTk", "click", async () => { await saveConfigSilent(); await apiCall("toggle_live", "tk_to_fa"); });
on("btnLiveFa", "click", async () => { await saveConfigSilent(); await apiCall("toggle_live", "fa_to_tk"); });
on("btnClearTk", "click", () => { if (el("tkFeed")) el("tkFeed").innerHTML = '<div class="empty-hint">پاک شد.</div>'; });
on("btnClearFa", "click", () => { if (el("faFeed")) el("faFeed").innerHTML = '<div class="empty-hint">پاک شد.</div>'; });
on("quickForm", "submit", async (e) => {
  e.preventDefault();
  const input = el("quickInput"), txt = input ? input.value.trim() : "";
  if (!txt) return;
  if (input) input.value = "";
  await saveConfigSilent();
  await apiCall("send_quick_text", txt);
});
on("cfgSilenceHang", "input", (e) => { if (el("hangVal")) el("hangVal").textContent = e.target.value; });
on("cfgMaxSec", "input", (e) => { if (el("maxSecVal")) el("maxSecVal").textContent = e.target.value; });
on("btnSave", "click", saveConfig);
on("btnRefreshDevices", "click", async () => {
  try {
    const devs = await apiCall("refresh_devices");
    populateSelect(el("cfgMicTk"), devs.inputs || DEFAULT_DEVICES, el("cfgMicTk").value);
    populateSelect(el("cfgSpkTk"), devs.outputs || DEFAULT_DEVICES, el("cfgSpkTk").value);
    populateSelect(el("cfgMicFa"), devs.inputs || DEFAULT_DEVICES, el("cfgMicFa").value);
    populateSelect(el("cfgSpkFa"), devs.outputs || DEFAULT_DEVICES, el("cfgSpkFa").value);
    showToast("🔄 دستگاه‌های صدا به‌روزرسانی شد");
  } catch (e) { showToast(`❌ ${e}`, 5000); }
});
on("btnTestConn", "click", async () => {
  await saveConfigSilent();
  showToast("⏳ در حال تست هوش مصنوعی و صدا...", 60000);
  try {
    const res = await apiCall("test_connection");
    showToast(res.message || "تست انجام شد", 8000);
  } catch (e) { showToast(`❌ ${e}`, 8000); }
});

window.addEventListener("keydown", async (e) => {
  if (!isPyWebView()) return;
  if (e.key === "F4") { e.preventDefault(); await saveConfigSilent(); await apiCall("toggle_live", "tk_to_fa"); }
  else if (e.key === "F5") { e.preventDefault(); await saveConfigSilent(); await apiCall("toggle_live", "fa_to_tk"); }
});

// ===== Boot Fix: اول گزینه‌ها پر می‌شوند، بعد منتظر pywebview =====
enhanceAllSelects();
fillFallbackOptions();

let _started = false;
async function startAppWhenReady() {
  if (_started || !isPyWebView()) return;
  _started = true;
  try {
    await loadState();
    pollEvents();
  } catch (e) {
    _started = false;
    showToast(`⚠️ خطا در بارگذاری: ${e}`, 5000);
  }
}

window.addEventListener("pywebviewready", startAppWhenReady);
document.addEventListener("DOMContentLoaded", () => {
  enhanceAllSelects();
  fillFallbackOptions();
  const timer = setInterval(() => {
    if (isPyWebView()) {
      clearInterval(timer);
      startAppWhenReady();
    }
  }, 120);
});