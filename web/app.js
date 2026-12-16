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
const barCount = 42;
let barHeights = new Array(barCount).fill(0.06);

function showToast(msg, ms = 4000) {
  const t = el("toast");
  if (!t) return;
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => t.classList.add("hidden"), ms);
}

// ============================================================
// 🎨 سیستم منوی کشویی سه‌بعدی سفارشی (Floating 3D Dropdown)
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
  document.addEventListener("scroll", (e) => {
    if (floatingMenu && floatingMenu.classList.contains("open")) {
      closeFloatingMenu();
    }
  }, true);

  document.addEventListener("mousedown", (e) => {
    if (!floatingMenu || !floatingMenu.classList.contains("open")) return;
    if (floatingMenu.contains(e.target)) return;
    if (activeTrigger && activeTrigger.contains(e.target)) return;
    closeFloatingMenu();
  });

  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && floatingMenu && floatingMenu.classList.contains("open")) {
      closeFloatingMenu();
    }
  });

  return floatingMenu;
}

function closeFloatingMenu() {
  if (floatingMenu) {
    floatingMenu.classList.remove("open");
  }
  if (activeTrigger) {
    activeTrigger.classList.remove("open");
  }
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
    const emptyDiv = document.createElement("div");
    emptyDiv.className = "cselect-option disabled";
    emptyDiv.textContent = "گزینه‌ای موجود نیست";
    menu.appendChild(emptyDiv);
  } else {
    options.forEach((opt, idx) => {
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

  // محاسبه موقعیت دقیق شناور
  const rect = triggerEl.getBoundingClientRect();
  const menuWidth = Math.max(rect.width, 220);
  menu.style.width = `${menuWidth}px`;

  // رندر اولیه برای گرفتن ارتفاع
  menu.style.visibility = "hidden";
  menu.style.display = "flex";
  menu.classList.add("open");
  const menuHeight = Math.min(menu.scrollHeight + 8, 290);

  let top = rect.bottom + 6;
  if (top + menuHeight > window.innerHeight - 10) {
    top = Math.max(10, rect.top - menuHeight - 6);
    menu.classList.add("open-up");
  } else {
    menu.classList.remove("open-up");
  }

  let left = rect.left;
  if (left + menuWidth > window.innerWidth - 10) {
    left = window.innerWidth - menuWidth - 10;
  }
  if (left < 10) left = 10;

  menu.style.top = `${top}px`;
  menu.style.left = `${left}px`;
  menu.style.visibility = "visible";

  triggerEl.classList.add("open");
}

function refreshCustomSelect(selectEl) {
  const wrapper = selectEl._cselectWrapper;
  if (!wrapper) return;
  const trigger = wrapper.querySelector(".cselect-trigger");
  const label = wrapper.querySelector(".cselect-label");
  if (!trigger || !label) return;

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
  arrow.innerHTML = "▾";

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
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    el(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

// Visualizer Canvas
function drawWave() {
  const canvas = el("waveCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const rect = canvas.getBoundingClientRect();
  if (canvas.width !== Math.floor(rect.width)) {
    canvas.width = Math.max(300, Math.floor(rect.width));
  }
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  const norm = liveMode ? Math.max(0.07, Math.min(1, currentLevel / 100)) : 0.05;
  const center = Math.floor(barCount / 2);
  const gap = 4;
  const barW = Math.max(3, (w - gap * (barCount + 1)) / barCount);

  for (let i = 0; i < barCount; i++) {
    const dist = Math.abs(i - center) / Math.max(1, center);
    const jitter = liveMode && currentLevel > 3 ? 0.78 + Math.random() * 0.38 : 1;
    const target = Math.max(0.06, Math.min(1, norm * (1 - 0.55 * dist) * jitter));
    barHeights[i] += (target - barHeights[i]) * 0.35;

    const bh = Math.max(4, (h - 8) * barHeights[i]);
    const x = gap + i * (barW + gap);
    const y = (h - bh) / 2;

    if (!liveMode || barHeights[i] <= 0.08) {
      ctx.fillStyle = "#1e293b";
    } else if (liveMode === "tk_to_fa") {
      ctx.fillStyle = "#38bdf8";
      ctx.shadowColor = "#38bdf8";
      ctx.shadowBlur = 8;
    } else {
      ctx.fillStyle = "#c084fc";
      ctx.shadowColor = "#c084fc";
      ctx.shadowBlur = 8;
    }
    ctx.beginPath();
    ctx.roundRect ? ctx.roundRect(x, y, barW, bh, 3) : ctx.rect(x, y, barW, bh);
    ctx.fill();
    ctx.shadowBlur = 0;
  }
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

  btnTk.classList.remove("btn-red");
  btnFa.classList.remove("btn-red");
  pill.classList.remove("live");

  if (mode === "tk_to_fa") {
    btnTk.textContent = "⏹ توقف شنیدن ترکمنی (F4)";
    btnTk.classList.add("btn-red");
    btnFa.textContent = "🎤 شروع صحبت فارسی (F5)";
    pill.classList.add("live");
    el("statusText").textContent = `زنده F4: ${mic}`;
    el("vizLabel").textContent = `در حال شنیدن ترکمنی روی [${mic}]`;
  } else if (mode === "fa_to_tk") {
    btnFa.textContent = "⏹ توقف صحبت فارسی (F5)";
    btnFa.classList.add("btn-red");
    btnTk.textContent = "🎧 شروع شنیدن (F4)";
    pill.classList.add("live");
    el("statusText").textContent = `زنده F5: ${mic}`;
    el("vizLabel").textContent = `در حال گوش دادن فارسی روی [${mic}]`;
  } else {
    btnTk.textContent = "🎧 شروع شنیدن (F4)";
    btnFa.textContent = "🎤 شروع صحبت فارسی (F5)";
    el("statusText").textContent = "آماده به کار • F4 ترکمنی / F5 فارسی";
    el("vizLabel").textContent = "نوار صدا: خاموش";
    el("vizPercent").textContent = "0%";
    currentLevel = 0;
  }
}

function readConfigFromForm() {
  return {
    provider_mode: el("cfgProviderMode").value,
    groq_api_key: el("cfgGroqKey").value.trim(),
    groq_model: el("cfgGroqModel").value,
    api_key: el("cfgGeminiKey").value.trim(),
    model: el("cfgGeminiModel").value,
    tts_mode: el("cfgTtsMode").value,
    edge_voice: el("cfgEdgeVoice").value,
    tts_voice: el("cfgGeminiVoice").value,
    tts_rate: el("cfgTtsRate").value,
    proxy_url: el("cfgProxy").value.trim(),
    use_env_proxy: el("cfgUseEnvProxy").checked,
    mic_tk_device: el("cfgMicTk").value,
    spk_tk_device: el("cfgSpkTk").value,
    mic_fa_device: el("cfgMicFa").value,
    spk_fa_device: el("cfgSpkFa").value,
    silence_hang: parseFloat(el("cfgSilenceHang").value),
    max_utterance_sec: parseFloat(el("cfgMaxSec").value),
    pause_mic_during_tts: el("cfgPauseDuringTts").checked,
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

    el("cfgProviderMode").value = c.provider_mode || "hybrid_groq_first";
    el("cfgGroqKey").value = c.groq_api_key || "";
    el("cfgGeminiKey").value = c.api_key || "";
    el("cfgTtsMode").value = c.tts_mode || "edge_first";
    el("cfgTtsRate").value = c.tts_rate || "+0%";
    el("cfgProxy").value = c.proxy_url || "";
    el("cfgUseEnvProxy").checked = Boolean(c.use_env_proxy ?? true);

    el("cfgSilenceHang").value = c.silence_hang || 1.35;
    el("hangVal").textContent = el("cfgSilenceHang").value;
    el("cfgMaxSec").value = c.max_utterance_sec || 18;
    el("maxSecVal").textContent = el("cfgMaxSec").value;
    el("cfgPauseDuringTts").checked = Boolean(c.pause_mic_during_tts);

    populateSelect(el("cfgGroqModel"), st.groq_models || ["qwen/qwen3-32b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant"], c.groq_model);
    populateSelect(el("cfgGeminiModel"), st.gemini_models || ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-flash-lite"], c.model);
    populateSelect(el("cfgEdgeVoice"), st.edge_voices || [
      { id: "tr-TR-EmelNeural", label: "Emel (زن - گرم و طبیعی)" },
      { id: "tr-TR-AhmetNeural", label: "Ahmet (مرد - طبیعی و رسا)" },
    ], c.edge_voice, true);
    populateSelect(el("cfgGeminiVoice"), st.gemini_voices || ["Zephyr", "Sulafat", "Vindemiatrix", "Aoede", "Kore"], c.tts_voice);
    populateSelect(el("cfgMicTk"), st.inputs || ["Default (سیستم)"], c.mic_tk_device);
    populateSelect(el("cfgSpkTk"), st.outputs || ["Default (سیستم)"], c.spk_tk_device);
    populateSelect(el("cfgMicFa"), st.inputs || ["Default (سیستم)"], c.mic_fa_device);
    populateSelect(el("cfgSpkFa"), st.outputs || ["Default (سیستم)"], c.spk_fa_device);

    // رفرش ظاهر همه منوهای سه‌بعدی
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
          el("vizPercent").textContent = `${ev.payload}%`;
        } else if (ev.kind === "live_state") {
          updateLiveUI(ev.payload.mode, ev.payload.mic);
        } else if (ev.kind === "tk_sub") {
          addBubble(el("tkFeed"), "tk", ev.payload);
        } else if (ev.kind === "fa_tk_line") {
          addBubble(el("faFeed"), "fa", ev.payload);
        } else if (ev.kind === "status") {
          el("statusText").textContent = ev.payload.text || "";
        } else if (ev.kind === "error") {
          showToast(`⚠️ ${ev.payload}`, 5500);
        }
      }
    }
  } catch (_e) { /* ignore */ }
  setTimeout(pollEvents, 100);
}

// Event Listeners
el("btnLiveTk").addEventListener("click", async () => {
  await saveConfigSilent();
  await apiCall("toggle_live", "/api/toggle", isPyWebView() ? "tk_to_fa" : { mode: "tk_to_fa" });
});

el("btnLiveFa").addEventListener("click", async () => {
  await saveConfigSilent();
  await apiCall("toggle_live", "/api/toggle", isPyWebView() ? "fa_to_tk" : { mode: "fa_to_tk" });
});

el("btnClearTk").addEventListener("click", () => {
  el("tkFeed").innerHTML = '<div class="empty-hint">پاک شد. آماده دریافت مکالمه جدید...</div>';
});
el("btnClearFa").addEventListener("click", () => {
  el("faFeed").innerHTML = '<div class="empty-hint">پاک شد. آماده صحبت شما...</div>';
});

el("quickForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const txt = el("quickInput").value.trim();
  if (!txt) return;
  el("quickInput").value = "";
  await saveConfigSilent();
  await apiCall("send_quick_text", "/api/quick_text", isPyWebView() ? txt : { text: txt });
});

el("cfgSilenceHang").addEventListener("input", (e) => (el("hangVal").textContent = e.target.value));
el("cfgMaxSec").addEventListener("input", (e) => (el("maxSecVal").textContent = e.target.value));
el("btnSave").addEventListener("click", saveConfig);

el("btnRefreshDevices").addEventListener("click", async () => {
  try {
    const devs = await apiCall("refresh_devices", "/api/devices");
    populateSelect(el("cfgMicTk"), devs.inputs || ["Default (سیستم)"], el("cfgMicTk").value);
    populateSelect(el("cfgSpkTk"), devs.outputs || ["Default (سیستم)"], el("cfgSpkTk").value);
    populateSelect(el("cfgMicFa"), devs.inputs || ["Default (سیستم)"], el("cfgMicFa").value);
    populateSelect(el("cfgSpkFa"), devs.outputs || ["Default (سیستم)"], el("cfgSpkFa").value);
    showToast("🔄 لیست دستگاه‌های صدا به‌روزرسانی شد");
  } catch (e) {
    showToast(`❌ خطا در تازه‌سازی: ${e}`, 5000);
  }
});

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
    }, 500);
  }
});