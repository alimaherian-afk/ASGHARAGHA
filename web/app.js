const isPyWebView = () => Boolean(window.pywebview && window.pywebview.api);

async function apiCall(method, httpPath, body = null) {
  if (isPyWebView()) {
    try {
      if (body === null || body === undefined) {
        return await window.pywebview.api[method]();
      }
      return await window.pywebview.api[method](body);
    } catch (err) {
      console.error("PyWebView API error:", method, err);
      throw err;
    }
  }
  const opts = body !== null && body !== undefined
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : { method: "GET" };
  const res = await fetch(httpPath, opts);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return await res.json();
}

const el = (id) => document.getElementById(id);

let currentLevel = 0;
let liveMode = null;
const barCount = 24;
let barHeights = new Array(barCount).fill(0.08);

function showToast(msg, ms = 4000) {
  const t = el("toast");
  if (!t) return;
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => t.classList.add("hidden"), ms);
}

// ============================================================
// Custom Dropdown (absolute + کلیک مطمئن)
// ============================================================
const allMenus = [];

function closeAllMenus(exceptMenu = null) {
  allMenus.forEach((m) => {
    if (m !== exceptMenu) {
      m.menu.classList.remove("open", "open-up");
      m.trigger.classList.remove("open");
    }
  });
}

function refreshCustomSelect(selectEl) {
  const wrapper = selectEl._cselectWrapper;
  if (!wrapper) return;
  const label = wrapper.querySelector(".cselect-label");
  if (!label) return;
  const selectedOpt = selectEl.options[selectEl.selectedIndex];
  label.textContent = selectedOpt ? (selectedOpt.textContent || selectedOpt.value) : "انتخاب کنید...";
}

function rebuildMenuOptions(selectEl, menuEl) {
  menuEl.innerHTML = "";
  const options = [...selectEl.options];
  if (!options.length) {
    const d = document.createElement("div");
    d.className = "cselect-option";
    d.textContent = "گزینه‌ای موجود نیست";
    menuEl.appendChild(d);
    return;
  }

  options.forEach((opt) => {
    const item = document.createElement("div");
    item.className = "cselect-option";
    if (opt.value === selectEl.value) item.classList.add("selected");

    const txt = document.createElement("span");
    txt.textContent = opt.textContent || opt.value || "—";
    item.appendChild(txt);

    if (opt.value === selectEl.value) {
      const chk = document.createElement("span");
      chk.className = "cselect-check";
      chk.textContent = "✓";
      item.appendChild(chk);
    }

    item.addEventListener("click", (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      selectEl.value = opt.value;
      selectEl.dispatchEvent(new Event("change", { bubbles: true }));
      refreshCustomSelect(selectEl);
      rebuildMenuOptions(selectEl, menuEl);
      closeAllMenus();
    });

    menuEl.appendChild(item);
  });
}

function enhanceSelect(selectEl) {
  if (selectEl._cselectEnhanced) return;
  selectEl._cselectEnhanced = true;

  selectEl.classList.add("native-select-hidden");

  const wrapper = document.createElement("div");
  wrapper.className = "cselect-wrapper";
  selectEl.parentNode.insertBefore(wrapper, selectEl);
  wrapper.appendChild(selectEl);

  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.className = "cselect-trigger";

  const label = document.createElement("span");
  label.className = "cselect-label";
  label.textContent = "انتخاب کنید...";

  const arrow = document.createElement("span");
  arrow.className = "cselect-arrow";
  arrow.textContent = "▾";

  trigger.appendChild(label);
  trigger.appendChild(arrow);
  wrapper.appendChild(trigger);

  const menu = document.createElement("div");
  menu.className = "cselect-menu";
  wrapper.appendChild(menu);

  selectEl._cselectWrapper = wrapper;

  trigger.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();

    const willOpen = !menu.classList.contains("open");
    closeAllMenus(menu);

    if (!willOpen) {
      menu.classList.remove("open", "open-up");
      trigger.classList.remove("open");
      return;
    }

    rebuildMenuOptions(selectEl, menu);
    menu.classList.add("open");
    trigger.classList.add("open");

    // اگر فضای پایین کم بود، به بالا باز شود
    const card = wrapper.closest(".settings-card, .help-card");
    const cardRect = card ? card.getBoundingClientRect() : { bottom: window.innerHeight, top: 0 };
    const wRect = wrapper.getBoundingClientRect();
    const menuH = 220;

    if (wRect.bottom + menuH > cardRect.bottom - 10 && wRect.top - cardRect.top > menuH) {
      menu.classList.add("open-up");
    } else {
      menu.classList.remove("open-up");
    }
  });

  allMenus.push({ selectEl, wrapper, trigger, menu });
  refreshCustomSelect(selectEl);
}

function enhanceAllSelects() {
  document.querySelectorAll("select").forEach((s) => enhanceSelect(s));
}

document.addEventListener("mousedown", (e) => {
  if (!e.target.closest(".cselect-wrapper")) {
    closeAllMenus();
  }
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeAllMenus();
});

// ============================================================
// Tabs
// ============================================================
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    closeAllMenus();
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    const target = el(`tab-${btn.dataset.tab}`);
    if (target) target.classList.add("active");
  });
});

// ============================================================
// 3D Equalizer
// ============================================================
function drawWave() {
  const canvas = el("waveCanvas");
  if (!canvas) {
    requestAnimationFrame(drawWave);
    return;
  }
  const ctx = canvas.getContext("2d");
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;

  const targetW = Math.max(300, Math.floor(rect.width));
  const targetH = Math.max(64, Math.floor(rect.height || 64));

  if (canvas.width !== Math.floor(targetW * dpr) || canvas.height !== Math.floor(targetH * dpr)) {
    canvas.width = Math.floor(targetW * dpr);
    canvas.height = Math.floor(targetH * dpr);
  }

  ctx.save();
  ctx.scale(dpr, dpr);
  const w = targetW;
  const h = targetH;
  ctx.clearRect(0, 0, w, h);

  const floorY = h - 10;
  ctx.strokeStyle = "rgba(56, 189, 248, 0.15)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(0, floorY);
  ctx.lineTo(w, floorY);
  ctx.stroke();

  const norm = liveMode ? Math.max(0.08, Math.min(1, currentLevel / 100)) : 0.06;
  const center = Math.floor(barCount / 2);
  const gap = Math.max(6, Math.floor(w / 100));
  const barW = Math.max(8, (w - gap * (barCount + 1)) / barCount);
  const depthX = 5;
  const depthY = 4;

  for (let i = 0; i < barCount; i++) {
    const dist = Math.abs(i - center) / Math.max(1, center);
    const jitter = liveMode && currentLevel > 3 ? 0.78 + Math.random() * 0.38 : 1;
    const target = Math.max(0.08, Math.min(1, norm * (1 - 0.52 * dist) * jitter));
    barHeights[i] += (target - barHeights[i]) * 0.35;

    const bh = Math.max(6, (floorY - 6) * barHeights[i]);
    const x = gap + i * (barW + gap);
    const y = floorY - bh;

    let frontColor = "#1e293b";
    let topColor = "#334155";
    let sideColor = "#0f172a";

    if (liveMode === "tk_to_fa" && barHeights[i] > 0.1) {
      frontColor = "#0284c7";
      topColor = "#7dd3fc";
      sideColor = "#0369a1";
    } else if (liveMode === "fa_to_tk" && barHeights[i] > 0.1) {
      frontColor = "#7c3aed";
      topColor = "#d8b4fe";
      sideColor = "#5b21b6";
    }

    ctx.fillStyle = sideColor;
    ctx.beginPath();
    ctx.moveTo(x + barW, y);
    ctx.lineTo(x + barW + depthX, y - depthY);
    ctx.lineTo(x + barW + depthX, y + bh - depthY);
    ctx.lineTo(x + barW, y + bh);
    ctx.closePath();
    ctx.fill();

    ctx.fillStyle = topColor;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + depthX, y - depthY);
    ctx.lineTo(x + barW + depthX, y - depthY);
    ctx.lineTo(x + barW, y);
    ctx.closePath();
    ctx.fill();

    ctx.fillStyle = frontColor;
    ctx.fillRect(x, y, barW, bh);
  }

  ctx.restore();
  requestAnimationFrame(drawWave);
}
requestAnimationFrame(drawWave);

function populateSelect(selectEl, items, selectedVal = "", isObj = false) {
  if (!selectEl) return;
  selectEl.innerHTML = "";

  const list = Array.isArray(items) && items.length ? items : ["Default (سیستم)"];
  list.forEach((item) => {
    const opt = document.createElement("option");
    if (isObj && typeof item === "object") {
      opt.value = item.id;
      opt.textContent = item.label;
    } else {
      opt.value = item;
      opt.textContent = item;
    }
    selectEl.appendChild(opt);
  });

  if (selectedVal) {
    if (![...selectEl.options].some((o) => o.value === selectedVal)) {
      const opt = document.createElement("option");
      opt.value = selectedVal;
      opt.textContent = selectedVal;
      selectEl.prepend(opt);
    }
    selectEl.value = selectedVal;
  }

  refreshCustomSelect(selectEl);
  if (selectEl._cselectWrapper) {
    const menu = selectEl._cselectWrapper.querySelector(".cselect-menu");
    if (menu) rebuildMenuOptions(selectEl, menu);
  }
}

function addBubble(feedEl, type, { source, translated, engine }) {
  if (!feedEl) return;
  const hint = feedEl.querySelector(".empty-hint");
  if (hint) hint.remove();

  const div = document.createElement("div");
  div.className = `bubble ${type}`;

  if (source) {
    const s = document.createElement("div");
    s.className = "bubble-source";
    s.textContent = source;
    div.appendChild(s);
  }

  const t = document.createElement("div");
  t.className = "bubble-text";
  t.textContent = translated;
  div.appendChild(t);

  const meta = document.createElement("div");
  meta.className = "bubble-meta";
  const timeStr = new Date().toLocaleTimeString("fa-IR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const info = document.createElement("span");
  info.textContent = `${engine || "Free"} • ${timeStr}`;
  meta.appendChild(info);

  if (type === "fa") {
    const replay = document.createElement("button");
    replay.className = "replay-btn";
    replay.textContent = "🔊 پخش مجدد";
    replay.onclick = () => apiCall("replay_turkmen", "/api/replay", isPyWebView() ? translated : { text: translated });
    meta.appendChild(replay);
  }

  div.appendChild(meta);
  feedEl.appendChild(div);
  feedEl.scrollTop = feedEl.scrollHeight;
}

function updateLiveUI(mode, mic) {
  liveMode = mode;
  const pill = el("statusBadge");
  const btnTk = el("btnLiveTk");
  const btnFa = el("btnLiveFa");
  const modeBadge = el("vizModeBadge");

  if (!btnTk || !btnFa) return;

  btnTk.classList.remove("btn-red");
  btnFa.classList.remove("btn-red");
  if (pill) pill.classList.remove("live");

  if (mode === "tk_to_fa") {
    btnTk.textContent = "⏹ توقف شنیدن ترکمنی (F4)";
    btnTk.classList.add("btn-red");
    btnFa.textContent = "🎤 شروع صحبت فارسی (F5)";
    if (pill) pill.classList.add("live");
    if (el("statusText")) el("statusText").textContent = `زنده F4: ${mic || "میکروفون پیش‌فرض"}`;
    if (modeBadge) modeBadge.textContent = `F4 • ترکمنی → فارسی (${mic || "Default"})`;
  } else if (mode === "fa_to_tk") {
    btnFa.textContent = "⏹ توقف صحبت فارسی (F5)";
    btnFa.classList.add("btn-red");
    btnTk.textContent = "🎧 شروع شنیدن (F4)";
    if (pill) pill.classList.add("live");
    if (el("statusText")) el("statusText").textContent = `زنده F5: ${mic || "میکروفون پیش‌فرض"}`;
    if (modeBadge) modeBadge.textContent = `F5 • فارسی → ترکمنی (${mic || "Default"})`;
  } else {
    btnTk.textContent = "🎧 شروع شنیدن (F4)";
    btnFa.textContent = "🎤 شروع صحبت فارسی (F5)";
    if (el("statusText")) el("statusText").textContent = "آماده • F4 ترکمنی / F5 فارسی";
    if (modeBadge) modeBadge.textContent = "حالت آماده";
    if (el("vizPercent")) el("vizPercent").textContent = "0%";
    currentLevel = 0;
  }
}

function readConfigFromForm() {
  return {
    edge_voice: el("cfgEdgeVoice")?.value || "tr-TR-EmelNeural",
    tts_rate: el("cfgTtsRate")?.value || "+0%",
    proxy_url: (el("cfgProxy")?.value || "").trim(),
    use_env_proxy: Boolean(el("cfgUseEnvProxy")?.checked),
    silence_hang: parseFloat(el("cfgSilenceHang")?.value || 1.35),
    max_utterance_sec: parseFloat(el("cfgMaxSec")?.value || 18),
    pause_mic_during_tts: Boolean(el("cfgPauseDuringTts")?.checked),
  };
}

async function saveConfig() {
  const cfg = readConfigFromForm();
  await apiCall("update_config", "/api/config", cfg);
  showToast("✓ تنظیمات با موفقیت ذخیره شد");
}

async function saveConfigSilent() {
  try {
    await apiCall("update_config", "/api/config", readConfigFromForm());
  } catch (_e) { /* silent */ }
}

async function loadState() {
  try {
    const st = await apiCall("get_initial_state", "/api/state");
    const c = st.cfg || {};

    if (el("cfgTtsRate")) el("cfgTtsRate").value = c.tts_rate || "+0%";
    if (el("cfgProxy")) el("cfgProxy").value = c.proxy_url || "";
    if (el("cfgUseEnvProxy")) el("cfgUseEnvProxy").checked = Boolean(c.use_env_proxy ?? true);

    if (el("cfgSilenceHang")) {
      el("cfgSilenceHang").value = c.silence_hang || 1.35;
      if (el("hangVal")) el("hangVal").textContent = el("cfgSilenceHang").value;
    }
    if (el("cfgMaxSec")) {
      el("cfgMaxSec").value = c.max_utterance_sec || 18;
      if (el("maxSecVal")) el("maxSecVal").textContent = el("cfgMaxSec").value;
    }
    if (el("cfgPauseDuringTts")) el("cfgPauseDuringTts").checked = Boolean(c.pause_mic_during_tts);

    populateSelect(
      el("cfgEdgeVoice"),
      st.edge_voices || [
        { id: "tr-TR-EmelNeural", label: "Emel (زن - ترکمنی/ترکی)" },
        { id: "tr-TR-AhmetNeural", label: "Ahmet (مرد - ترکمنی/ترکی)" },
      ],
      c.edge_voice,
      true
    );

    updateLiveUI(st.live_mode, "");
  } catch (e) {
    console.error("loadState failed:", e);
    showToast(`⚠️ خطا در بارگذاری تنظیمات: ${e}`, 5000);
  }
}

async function pollEvents() {
  try {
    const events = await apiCall("poll_events", "/api/events");
    if (Array.isArray(events)) {
      for (const ev of events) {
        if (ev.kind === "level") {
          currentLevel = ev.payload;
          if (el("vizPercent")) el("vizPercent").textContent = `${ev.payload}%`;
        } else if (ev.kind === "live_state") {
          updateLiveUI(ev.payload.mode, ev.payload.mic);
        } else if (ev.kind === "tk_sub") {
          addBubble(el("tkFeed"), "tk", ev.payload);
        } else if (ev.kind === "fa_tk_line") {
          addBubble(el("faFeed"), "fa", ev.payload);
        } else if (ev.kind === "status") {
          if (el("statusText")) el("statusText").textContent = ev.payload.text || "";
        } else if (ev.kind === "error") {
          showToast(`⚠️ ${ev.payload}`, 5500);
        }
      }
    }
  } catch (_e) { /* ignore */ }
  setTimeout(pollEvents, 100);
}

if (el("btnLiveTk")) {
  el("btnLiveTk").addEventListener("click", async () => {
    await saveConfigSilent();
    await apiCall("toggle_live", "/api/toggle", isPyWebView() ? "tk_to_fa" : { mode: "tk_to_fa" });
  });
}

if (el("btnLiveFa")) {
  el("btnLiveFa").addEventListener("click", async () => {
    await saveConfigSilent();
    await apiCall("toggle_live", "/api/toggle", isPyWebView() ? "fa_to_tk" : { mode: "fa_to_tk" });
  });
}

if (el("btnClearTk")) {
  el("btnClearTk").addEventListener("click", () => {
    el("tkFeed").innerHTML = '<div class="empty-hint">پاک شد. آماده دریافت مکالمه جدید...</div>';
  });
}

if (el("btnClearFa")) {
  el("btnClearFa").addEventListener("click", () => {
    el("faFeed").innerHTML = '<div class="empty-hint">پاک شد. آماده صحبت شما...</div>';
  });
}

if (el("quickForm")) {
  el("quickForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const txt = (el("quickInput")?.value || "").trim();
    if (!txt) return;
    el("quickInput").value = "";
    await saveConfigSilent();
    await apiCall("send_quick_text", "/api/quick_text", isPyWebView() ? txt : { text: txt });
  });
}

if (el("cfgSilenceHang")) {
  el("cfgSilenceHang").addEventListener("input", (e) => {
    if (el("hangVal")) el("hangVal").textContent = e.target.value;
  });
}

if (el("cfgMaxSec")) {
  el("cfgMaxSec").addEventListener("input", (e) => {
    if (el("maxSecVal")) el("maxSecVal").textContent = e.target.value;
  });
}

if (el("btnSave")) {
  el("btnSave").addEventListener("click", saveConfig);
}

if (el("btnTestConn")) {
  el("btnTestConn").addEventListener("click", async () => {
    await saveConfigSilent();
    showToast("⏳ در حال بررسی سرویس‌های رایگان...", 30000);
    try {
      const res = await apiCall("test_connection", "/api/test");
      if (res && res.message) {
        showToast(res.message, 8000);
      } else {
        showToast("⚠️ نتیجه‌ای دریافت نشد", 5000);
      }
    } catch (e) {
      showToast(`❌ خطای غیرمنتظره: ${e}`, 8000);
    }
  });
}

window.addEventListener("keydown", async (e) => {
  if (e.key === "F4") {
    e.preventDefault();
    await saveConfigSilent();
    await apiCall("toggle_live", "/api/toggle", isPyWebView() ? "tk_to_fa" : { mode: "tk_to_fa" });
  } else if (e.key === "F5") {
    e.preventDefault();
    await saveConfigSilent();
    await apiCall("toggle_live", "/api/toggle", isPyWebView() ? "fa_to_tk" : { mode: "fa_to_tk" });
  } else if (e.ctrlKey && (e.key === "q" || e.key === "Q")) {
    e.preventDefault();
    if (confirm("برنامه بسته شود؟")) {
      try { await apiCall("quit", "/api/quit"); } catch (_e) { window.close(); }
    }
  }
});

let _booted = false;
async function bootApp() {
  if (_booted) return;
  _booted = true;
  enhanceAllSelects();
  await loadState();
  pollEvents();
}

window.addEventListener("pywebviewready", () => {
  bootApp();
});

document.addEventListener("DOMContentLoaded", () => {
  enhanceAllSelects();
  if (!isPyWebView()) {
    setTimeout(() => {
      if (!isPyWebView()) bootApp();
    }, 250);
  } else {
    setTimeout(() => {
      if (isPyWebView() && !_booted) bootApp();
    }, 400);
  }
});const isPyWebView = () => Boolean(window.pywebview && window.pywebview.api);

async function apiCall(method, httpPath, body = null) {
  if (isPyWebView()) {
    try {
      if (body === null || body === undefined) {
        return await window.pywebview.api[method]();
      }
      return await window.pywebview.api[method](body);
    } catch (err) {
      console.error("PyWebView API error:", method, err);
      throw err;
    }
  }
  const opts = body !== null && body !== undefined
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : { method: "GET" };
  const res = await fetch(httpPath, opts);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return await res.json();
}

const el = (id) => document.getElementById(id);

let currentLevel = 0;
let liveMode = null;
const barCount = 24;
let barHeights = new Array(barCount).fill(0.08);

function showToast(msg, ms = 4000) {
  const t = el("toast");
  if (!t) return;
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => t.classList.add("hidden"), ms);
}

// ============================================================
// Custom 3D Floating Select
// ============================================================
let activeSelect = null;
let activeTrigger = null;
let floatingMenu = null;

function ensureFloatingMenu() {
  if (floatingMenu) return floatingMenu;
  floatingMenu = document.createElement("div");
  floatingMenu.className = "cselect-floating-menu";
  document.body.appendChild(floatingMenu);

  window.addEventListener("resize", () => closeFloatingMenu());
  document.addEventListener("scroll", () => {
    if (floatingMenu && floatingMenu.classList.contains("open")) closeFloatingMenu();
  }, true);
  document.addEventListener("mousedown", (e) => {
    if (!floatingMenu || !floatingMenu.classList.contains("open")) return;
    if (floatingMenu.contains(e.target)) return;
    if (activeTrigger && activeTrigger.contains(e.target)) return;
    closeFloatingMenu();
  });
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeFloatingMenu();
  });

  return floatingMenu;
}

function closeFloatingMenu() {
  if (floatingMenu) floatingMenu.classList.remove("open");
  if (activeTrigger) activeTrigger.classList.remove("open");
  activeSelect = null;
  activeTrigger = null;
}

function openFloatingMenu(selectEl, triggerEl) {
  const menu = ensureFloatingMenu();
  if (activeSelect === selectEl && menu.classList.contains("open")) {
    closeFloatingMenu();
    return;
  }

  activeSelect = selectEl;
  activeTrigger = triggerEl;
  menu.innerHTML = "";

  const options = [...selectEl.options];
  if (!options.length) {
    const d = document.createElement("div");
    d.className = "cselect-option";
    d.textContent = "گزینه‌ای موجود نیست";
    menu.appendChild(d);
  } else {
    options.forEach((opt) => {
      const item = document.createElement("div");
      item.className = "cselect-option";
      if (opt.value === selectEl.value) item.classList.add("selected");

      const txt = document.createElement("span");
      txt.textContent = opt.textContent || opt.value || "—";
      item.appendChild(txt);

      if (opt.value === selectEl.value) {
        const chk = document.createElement("span");
        chk.className = "cselect-check";
        chk.textContent = "✓";
        item.appendChild(chk);
      }

      item.addEventListener("click", (ev) => {
        ev.stopPropagation();
        selectEl.value = opt.value;
        selectEl.dispatchEvent(new Event("change", { bubbles: true }));
        refreshCustomSelect(selectEl);
        closeFloatingMenu();
      });

      menu.appendChild(item);
    });
  }

  const rect = triggerEl.getBoundingClientRect();
  const menuWidth = Math.max(rect.width, 220);
  menu.style.width = `${menuWidth}px`;

  menu.style.visibility = "hidden";
  menu.style.display = "flex";
  menu.classList.add("open");
  const menuHeight = Math.min(menu.scrollHeight + 8, 280);

  let top = rect.bottom + 5;
  if (top + menuHeight > window.innerHeight - 8) {
    top = Math.max(8, rect.top - menuHeight - 5);
  }

  let left = rect.left;
  if (left + menuWidth > window.innerWidth - 8) {
    left = window.innerWidth - menuWidth - 8;
  }
  if (left < 8) left = 8;

  menu.style.top = `${top}px`;
  menu.style.left = `${left}px`;
  menu.style.visibility = "visible";
  triggerEl.classList.add("open");
}

function refreshCustomSelect(selectEl) {
  const wrapper = selectEl._cselectWrapper;
  if (!wrapper) return;
  const label = wrapper.querySelector(".cselect-label");
  if (!label) return;
  const selectedOpt = selectEl.options[selectEl.selectedIndex];
  label.textContent = selectedOpt ? (selectedOpt.textContent || selectedOpt.value) : "انتخاب کنید...";
}

function enhanceSelect(selectEl) {
  if (selectEl._cselectEnhanced) return;
  selectEl._cselectEnhanced = true;

  selectEl.classList.add("native-select-hidden");
  const wrapper = document.createElement("div");
  wrapper.className = "cselect-wrapper";
  selectEl.parentNode.insertBefore(wrapper, selectEl);
  wrapper.appendChild(selectEl);

  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.className = "cselect-trigger";

  const label = document.createElement("span");
  label.className = "cselect-label";
  label.textContent = "انتخاب کنید...";

  const arrow = document.createElement("span");
  arrow.className = "cselect-arrow";
  arrow.textContent = "▾";

  trigger.appendChild(label);
  trigger.appendChild(arrow);
  wrapper.appendChild(trigger);

  selectEl._cselectWrapper = wrapper;
  trigger.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    openFloatingMenu(selectEl, trigger);
  });
  refreshCustomSelect(selectEl);
}

function enhanceAllSelects() {
  document.querySelectorAll("select").forEach((s) => enhanceSelect(s));
}

// ============================================================
// Tabs
// ============================================================
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    closeFloatingMenu();
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    const target = el(`tab-${btn.dataset.tab}`);
    if (target) target.classList.add("active");
  });
});

// ============================================================
// 3D Isometric Equalizer (سبک و بدون کرش گرافیک)
// ============================================================
function drawWave() {
  const canvas = el("waveCanvas");
  if (!canvas) {
    requestAnimationFrame(drawWave);
    return;
  }
  const ctx = canvas.getContext("2d");
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;

  const targetW = Math.max(300, Math.floor(rect.width));
  const targetH = Math.max(64, Math.floor(rect.height || 64));

  if (canvas.width !== Math.floor(targetW * dpr) || canvas.height !== Math.floor(targetH * dpr)) {
    canvas.width = Math.floor(targetW * dpr);
    canvas.height = Math.floor(targetH * dpr);
  }

  ctx.save();
  ctx.scale(dpr, dpr);
  const w = targetW;
  const h = targetH;
  ctx.clearRect(0, 0, w, h);

  // خطوط کف
  const floorY = h - 10;
  ctx.strokeStyle = "rgba(56, 189, 248, 0.15)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(0, floorY);
  ctx.lineTo(w, floorY);
  ctx.stroke();

  const norm = liveMode ? Math.max(0.08, Math.min(1, currentLevel / 100)) : 0.06;
  const center = Math.floor(barCount / 2);
  const gap = Math.max(6, Math.floor(w / 100));
  const barW = Math.max(8, (w - gap * (barCount + 1)) / barCount);
  const depthX = 5;
  const depthY = 4;

  for (let i = 0; i < barCount; i++) {
    const dist = Math.abs(i - center) / Math.max(1, center);
    const jitter = liveMode && currentLevel > 3 ? 0.78 + Math.random() * 0.38 : 1;
    const target = Math.max(0.08, Math.min(1, norm * (1 - 0.52 * dist) * jitter));
    barHeights[i] += (target - barHeights[i]) * 0.35;

    const bh = Math.max(6, (floorY - 6) * barHeights[i]);
    const x = gap + i * (barW + gap);
    const y = floorY - bh;

    let frontColor = "#1e293b";
    let topColor = "#334155";
    let sideColor = "#0f172a";

    if (liveMode === "tk_to_fa" && barHeights[i] > 0.1) {
      frontColor = "#0284c7";
      topColor = "#7dd3fc";
      sideColor = "#0369a1";
    } else if (liveMode === "fa_to_tk" && barHeights[i] > 0.1) {
      frontColor = "#7c3aed";
      topColor = "#d8b4fe";
      sideColor = "#5b21b6";
    }

    // وجه کناری 3D
    ctx.fillStyle = sideColor;
    ctx.beginPath();
    ctx.moveTo(x + barW, y);
    ctx.lineTo(x + barW + depthX, y - depthY);
    ctx.lineTo(x + barW + depthX, y + bh - depthY);
    ctx.lineTo(x + barW, y + bh);
    ctx.closePath();
    ctx.fill();

    // وجه بالایی 3D
    ctx.fillStyle = topColor;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + depthX, y - depthY);
    ctx.lineTo(x + barW + depthX, y - depthY);
    ctx.lineTo(x + barW, y);
    ctx.closePath();
    ctx.fill();

    // وجه جلو
    ctx.fillStyle = frontColor;
    ctx.fillRect(x, y, barW, bh);
  }

  ctx.restore();
  requestAnimationFrame(drawWave);
}
requestAnimationFrame(drawWave);

function populateSelect(selectEl, items, selectedVal = "", isObj = false) {
  if (!selectEl) return;
  selectEl.innerHTML = "";

  const list = Array.isArray(items) && items.length ? items : ["Default (سیستم)"];
  list.forEach((item) => {
    const opt = document.createElement("option");
    if (isObj && typeof item === "object") {
      opt.value = item.id;
      opt.textContent = item.label;
    } else {
      opt.value = item;
      opt.textContent = item;
    }
    selectEl.appendChild(opt);
  });

  if (selectedVal) {
    if (![...selectEl.options].some((o) => o.value === selectedVal)) {
      const opt = document.createElement("option");
      opt.value = selectedVal;
      opt.textContent = selectedVal;
      selectEl.prepend(opt);
    }
    selectEl.value = selectedVal;
  }

  refreshCustomSelect(selectEl);
}

function addBubble(feedEl, type, { source, translated, engine }) {
  if (!feedEl) return;
  const hint = feedEl.querySelector(".empty-hint");
  if (hint) hint.remove();

  const div = document.createElement("div");
  div.className = `bubble ${type}`;

  if (source) {
    const s = document.createElement("div");
    s.className = "bubble-source";
    s.textContent = source;
    div.appendChild(s);
  }

  const t = document.createElement("div");
  t.className = "bubble-text";
  t.textContent = translated;
  div.appendChild(t);

  const meta = document.createElement("div");
  meta.className = "bubble-meta";
  const timeStr = new Date().toLocaleTimeString("fa-IR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const info = document.createElement("span");
  info.textContent = `${engine || "AI"} • ${timeStr}`;
  meta.appendChild(info);

  if (type === "fa") {
    const replay = document.createElement("button");
    replay.className = "replay-btn";
    replay.textContent = "🔊 پخش مجدد";
    replay.onclick = () => apiCall("replay_turkmen", "/api/replay", isPyWebView() ? translated : { text: translated });
    meta.appendChild(replay);
  }

  div.appendChild(meta);
  feedEl.appendChild(div);
  feedEl.scrollTop = feedEl.scrollHeight;
}

function updateLiveUI(mode, mic) {
  liveMode = mode;
  const pill = el("statusBadge");
  const btnTk = el("btnLiveTk");
  const btnFa = el("btnLiveFa");
  const modeBadge = el("vizModeBadge");

  if (!btnTk || !btnFa) return;

  btnTk.classList.remove("btn-red");
  btnFa.classList.remove("btn-red");
  if (pill) pill.classList.remove("live");

  if (mode === "tk_to_fa") {
    btnTk.textContent = "⏹ توقف شنیدن ترکمنی (F4)";
    btnTk.classList.add("btn-red");
    btnFa.textContent = "🎤 شروع صحبت فارسی (F5)";
    if (pill) pill.classList.add("live");
    if (el("statusText")) el("statusText").textContent = `زنده F4: ${mic || "میکروفون پیش‌فرض"}`;
    if (modeBadge) modeBadge.textContent = `F4 • ترکمنی → فارسی (${mic || "Default"})`;
  } else if (mode === "fa_to_tk") {
    btnFa.textContent = "⏹ توقف صحبت فارسی (F5)";
    btnFa.classList.add("btn-red");
    btnTk.textContent = "🎧 شروع شنیدن (F4)";
    if (pill) pill.classList.add("live");
    if (el("statusText")) el("statusText").textContent = `زنده F5: ${mic || "میکروفون پیش‌فرض"}`;
    if (modeBadge) modeBadge.textContent = `F5 • فارسی → ترکمنی (${mic || "Default"})`;
  } else {
    btnTk.textContent = "🎧 شروع شنیدن (F4)";
    btnFa.textContent = "🎤 شروع صحبت فارسی (F5)";
    if (el("statusText")) el("statusText").textContent = "آماده • F4 ترکمنی / F5 فارسی";
    if (modeBadge) modeBadge.textContent = "حالت آماده";
    if (el("vizPercent")) el("vizPercent").textContent = "0%";
    currentLevel = 0;
  }
}

function readConfigFromForm() {
  return {
    provider_mode: el("cfgProviderMode")?.value || "hybrid_groq_first",
    groq_api_key: (el("cfgGroqKey")?.value || "").trim(),
    groq_model: el("cfgGroqModel")?.value || "openai/gpt-oss-120b",
    api_key: (el("cfgGeminiKey")?.value || "").trim(),
    model: el("cfgGeminiModel")?.value || "gemini-2.5-flash",
    tts_mode: el("cfgTtsMode")?.value || "edge_first",
    edge_voice: el("cfgEdgeVoice")?.value || "tr-TR-EmelNeural",
    tts_voice: el("cfgGeminiVoice")?.value || "Zephyr",
    tts_rate: el("cfgTtsRate")?.value || "+0%",
    proxy_url: (el("cfgProxy")?.value || "").trim(),
    use_env_proxy: Boolean(el("cfgUseEnvProxy")?.checked),
    silence_hang: parseFloat(el("cfgSilenceHang")?.value || 1.35),
    max_utterance_sec: parseFloat(el("cfgMaxSec")?.value || 18),
    pause_mic_during_tts: Boolean(el("cfgPauseDuringTts")?.checked),
  };
}

async function saveConfig() {
  const cfg = readConfigFromForm();
  await apiCall("update_config", "/api/config", cfg);
  showToast("✓ تنظیمات با موفقیت ذخیره شد");
}

async function saveConfigSilent() {
  try {
    await apiCall("update_config", "/api/config", readConfigFromForm());
  } catch (_e) { /* silent */ }
}

async function loadState() {
  try {
    const st = await apiCall("get_initial_state", "/api/state");
    const c = st.cfg || {};

    if (el("cfgProviderMode")) el("cfgProviderMode").value = c.provider_mode || "hybrid_groq_first";
    if (el("cfgGroqKey")) el("cfgGroqKey").value = c.groq_api_key || "";
    if (el("cfgGeminiKey")) el("cfgGeminiKey").value = c.api_key || "";
    if (el("cfgTtsMode")) el("cfgTtsMode").value = c.tts_mode || "edge_first";
    if (el("cfgTtsRate")) el("cfgTtsRate").value = c.tts_rate || "+0%";
    if (el("cfgProxy")) el("cfgProxy").value = c.proxy_url || "";
    if (el("cfgUseEnvProxy")) el("cfgUseEnvProxy").checked = Boolean(c.use_env_proxy ?? true);

    if (el("cfgSilenceHang")) {
      el("cfgSilenceHang").value = c.silence_hang || 1.35;
      if (el("hangVal")) el("hangVal").textContent = el("cfgSilenceHang").value;
    }
    if (el("cfgMaxSec")) {
      el("cfgMaxSec").value = c.max_utterance_sec || 18;
      if (el("maxSecVal")) el("maxSecVal").textContent = el("cfgMaxSec").value;
    }
    if (el("cfgPauseDuringTts")) el("cfgPauseDuringTts").checked = Boolean(c.pause_mic_during_tts);

    populateSelect(
      el("cfgGroqModel"),
      st.groq_models || ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
      c.groq_model
    );
    populateSelect(
      el("cfgGeminiModel"),
      st.gemini_models || ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-flash-lite"],
      c.model
    );
    populateSelect(
      el("cfgEdgeVoice"),
      st.edge_voices || [
        { id: "tr-TR-EmelNeural", label: "Emel (زن - ترکمنی/ترکی)" },
        { id: "tr-TR-AhmetNeural", label: "Ahmet (مرد - ترکمنی/ترکی)" },
      ],
      c.edge_voice,
      true
    );
    populateSelect(
      el("cfgGeminiVoice"),
      st.gemini_voices || ["Zephyr", "Sulafat", "Vindemiatrix", "Aoede", "Kore"],
      c.tts_voice
    );

    document.querySelectorAll("select").forEach(refreshCustomSelect);
    updateLiveUI(st.live_mode, "");
  } catch (e) {
    console.error("loadState failed:", e);
    showToast(`⚠️ خطا در بارگذاری تنظیمات: ${e}`, 5000);
  }
}

async function pollEvents() {
  try {
    const events = await apiCall("poll_events", "/api/events");
    if (Array.isArray(events)) {
      for (const ev of events) {
        if (ev.kind === "level") {
          currentLevel = ev.payload;
          if (el("vizPercent")) el("vizPercent").textContent = `${ev.payload}%`;
        } else if (ev.kind === "live_state") {
          updateLiveUI(ev.payload.mode, ev.payload.mic);
        } else if (ev.kind === "tk_sub") {
          addBubble(el("tkFeed"), "tk", ev.payload);
        } else if (ev.kind === "fa_tk_line") {
          addBubble(el("faFeed"), "fa", ev.payload);
        } else if (ev.kind === "status") {
          if (el("statusText")) el("statusText").textContent = ev.payload.text || "";
        } else if (ev.kind === "error") {
          showToast(`⚠️ ${ev.payload}`, 5500);
        }
      }
    }
  } catch (_e) { /* ignore */ }
  setTimeout(pollEvents, 100);
}

// Event Listeners
if (el("btnLiveTk")) {
  el("btnLiveTk").addEventListener("click", async () => {
    await saveConfigSilent();
    await apiCall("toggle_live", "/api/toggle", isPyWebView() ? "tk_to_fa" : { mode: "tk_to_fa" });
  });
}

if (el("btnLiveFa")) {
  el("btnLiveFa").addEventListener("click", async () => {
    await saveConfigSilent();
    await apiCall("toggle_live", "/api/toggle", isPyWebView() ? "fa_to_tk" : { mode: "fa_to_tk" });
  });
}

if (el("btnClearTk")) {
  el("btnClearTk").addEventListener("click", () => {
    el("tkFeed").innerHTML = '<div class="empty-hint">پاک شد. آماده دریافت مکالمه جدید...</div>';
  });
}

if (el("btnClearFa")) {
  el("btnClearFa").addEventListener("click", () => {
    el("faFeed").innerHTML = '<div class="empty-hint">پاک شد. آماده صحبت شما...</div>';
  });
}

if (el("quickForm")) {
  el("quickForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const txt = (el("quickInput")?.value || "").trim();
    if (!txt) return;
    el("quickInput").value = "";
    await saveConfigSilent();
    await apiCall("send_quick_text", "/api/quick_text", isPyWebView() ? txt : { text: txt });
  });
}

if (el("cfgSilenceHang")) {
  el("cfgSilenceHang").addEventListener("input", (e) => {
    if (el("hangVal")) el("hangVal").textContent = e.target.value;
  });
}

if (el("cfgMaxSec")) {
  el("cfgMaxSec").addEventListener("input", (e) => {
    if (el("maxSecVal")) el("maxSecVal").textContent = e.target.value;
  });
}

if (el("btnSave")) {
  el("btnSave").addEventListener("click", saveConfig);
}

if (el("btnTestConn")) {
  el("btnTestConn").addEventListener("click", async () => {
    await saveConfigSilent();
    showToast("⏳ در حال بررسی اتصال... لطفاً صبر کنید (تا ۱۵ ثانیه)", 60000);
    try {
      const res = await apiCall("test_connection", "/api/test");
      if (res && res.message) {
        showToast(res.message, 8000);
      } else {
        showToast("⚠️ نتیجه‌ای دریافت نشد", 5000);
      }
    } catch (e) {
      showToast(`❌ خطای غیرمنتظره در تست: ${e}`, 8000);
    }
  });
}

if (el("btnFetchModels")) {
  el("btnFetchModels").addEventListener("click", async () => {
    await saveConfigSilent();
    showToast("⏳ در حال دریافت مدل‌ها...", 30000);
    try {
      const res = await apiCall("fetch_gemini_models", "/api/gemini_models");
      if (res.ok) {
        populateSelect(el("cfgGeminiModel"), res.models, el("cfgGeminiModel").value);
        showToast(`✓ ${res.models.length} مدل Gemini دریافت شد`);
      } else {
        showToast(`❌ ${res.error}`, 5000);
      }
    } catch (e) {
      showToast(`❌ خطا: ${e}`, 6000);
    }
  });
}

// Hotkeys F4 / F5 / Ctrl+Q
window.addEventListener("keydown", async (e) => {
  if (e.key === "F4") {
    e.preventDefault();
    await saveConfigSilent();
    await apiCall("toggle_live", "/api/toggle", isPyWebView() ? "tk_to_fa" : { mode: "tk_to_fa" });
  } else if (e.key === "F5") {
    e.preventDefault();
    await saveConfigSilent();
    await apiCall("toggle_live", "/api/toggle", isPyWebView() ? "fa_to_tk" : { mode: "fa_to_tk" });
  } else if (e.ctrlKey && (e.key === "q" || e.key === "Q")) {
    e.preventDefault();
    if (confirm("برنامه بسته شود؟")) {
      try { await apiCall("quit", "/api/quit"); } catch (_e) { window.close(); }
    }
  }
});

let _booted = false;
async function bootApp() {
  if (_booted) return;
  _booted = true;
  enhanceAllSelects();
  await loadState();
  pollEvents();
}

window.addEventListener("pywebviewready", () => {
  bootApp();
});

document.addEventListener("DOMContentLoaded", () => {
  enhanceAllSelects();
  if (!isPyWebView()) {
    setTimeout(() => {
      if (!isPyWebView()) bootApp();
    }, 250);
  } else {
    setTimeout(() => {
      if (isPyWebView() && !_booted) bootApp();
    }, 400);
  }
});
