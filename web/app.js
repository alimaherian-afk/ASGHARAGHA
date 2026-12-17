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
    btn.classList.add
