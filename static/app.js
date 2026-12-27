/* ============================================================
   LANPulse — Ultra-Fast Local PWA Frontend Controller
   Zero external dependencies • WebSocket real-time sync
   ============================================================ */

(() => {
  "use strict";

  // ---------- Helpers ----------
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  const state = {
    pin: "",
    pinLength: 6,
    tab: "home",
    remoteSub: "screen",
    clientIp: "",
    lanUrls: [],
    https: false,
    printers: [],
    defaultPrinter: "",
    staged: null,
    stagedPage: 0,
    dropzoneSourceName: null, // When printing directly from Dropzone
    colorMode: "color",
    orientation: "auto",
    copies: 1,
    wsEvents: null,
    wsScreen: null,
    screenPaused: false,
    screenRightClick: false,
    kbCapture: false,
    screenObjectUrl: null,
    dragLocked: false,
    confirmCallback: null,
    settingsLoaded: false,
  };

  function haptic(ms = 14) {
    if (navigator.vibrate) {
      try { navigator.vibrate(ms); } catch (_) {}
    }
  }

  function toast(msg, type = "info", duration = 2800) {
    const el = document.createElement("div");
    el.className = `toast ${type === "ok" ? "ok" : type === "err" ? "err" : ""}`;
    el.textContent = msg;
    $("#toastContainer").appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateY(8px)";
      setTimeout(() => el.remove(), 220);
    }, duration);
  }

  function formatBytes(bytes) {
    if (!bytes) return "0 B";
    const units = ["B", "KB", "MB", "GB"];
    let i = 0;
    let v = bytes;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return `${v < 10 && i > 0 ? v.toFixed(1) : Math.round(v)} ${units[i]}`;
  }

  function formatUptime(sec) {
    const d = Math.floor(sec / 86400);
    const h = Math.floor((sec % 86400) / 3600);
    const m = Math.floor((sec % 3600) / 60);
    if (d > 0) return `${d}d ${h}h`;
    if (h > 0) return `${h}h ${m}m`;
    return `${Math.max(1, m)}m`;
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str == null ? "" : String(str);
    return div.innerHTML;
  }

  function timeAgo(ts) {
    const diff = Math.max(0, Math.floor(Date.now() / 1000 - ts));
    if (diff < 10) return "just now";
    if (diff < 60) return `${diff}s ago`;
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
    if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
    return new Date(ts * 1000).toLocaleDateString();
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      credentials: "same-origin",
      headers: opts.body instanceof FormData ? {} : { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    if (res.status === 401 && !url.includes("/api/auth/")) {
      showLockScreen();
      throw new Error("Session expired. Please enter your PIN.");
    }
    const ct = res.headers.get("content-type") || "";
    const data = ct.includes("application/json") ? await res.json() : await res.text();
    if (!res.ok) {
      const msg = typeof data === "object" && data && data.detail ? data.detail : `Request failed (${res.status})`;
      throw new Error(msg);
    }
    return data;
  }

  async function copyTextSafe(text) {
    if (!text) return false;
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (_) {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      return ok;
    }
  }

  function openConfirm(title, body, onOk) {
    $("#modalTitle").textContent = title;
    $("#modalBody").textContent = body;
    state.confirmCallback = onOk;
    $("#confirmModal").classList.remove("hidden");
  }

  function closeConfirm() {
    $("#confirmModal").classList.add("hidden");
    state.confirmCallback = null;
  }

  // ---------- Theme ----------
  function initTheme() {
    const saved = localStorage.getItem("lanpulse_theme") || "dark";
    document.documentElement.setAttribute("data-theme", saved);
    $("#themeToggle").addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      const next = cur === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("lanpulse_theme", next);
    });
  }

  // ---------- Auth & PIN Lock Screen ----------
  function renderPinDots() {
    const wrap = $("#pinDots");
    const count = Math.max(4, state.pinLength || 6);
    wrap.innerHTML = "";
    for (let i = 0; i < Math.max(count, state.pin.length); i++) {
      const dot = document.createElement("span");
      dot.className = "pin-dot" + (i < state.pin.length ? " filled" : "");
      wrap.appendChild(dot);
    }
  }

  function showLockScreen() {
    closeEventSocket();
    closeScreenSocket();
    $("#appShell").classList.add("hidden");
    $("#bottomNav").classList.add("hidden");
    $("#lockScreen").classList.remove("hidden");
    state.pin = "";
    $("#pinError").textContent = "";
    renderPinDots();
  }

  function showAppShell() {
    $("#lockScreen").classList.add("hidden");
    $("#appShell").classList.remove("hidden");
    $("#bottomNav").classList.remove("hidden");
    connectEventSocket();
    loadAllInitialData();
  }

  async function submitPin() {
    if (state.pin.length < 4) {
      $("#pinError").textContent = "Enter your 4–8 digit PIN";
      return;
    }
    $("#pinSubmitBtn").disabled = true;
    try {
      await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ pin: state.pin }),
      });
      haptic(25);
      showAppShell();
    } catch (e) {
      haptic(60);
      $("#pinError").textContent = e.message;
      const card = $("#lockCard");
      card.classList.remove("shake");
      void card.offsetWidth;
      card.classList.add("shake");
      state.pin = "";
      renderPinDots();
    } finally {
      $("#pinSubmitBtn").disabled = false;
    }
  }

  function bindAuth() {
    $("#keypad").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-key]");
      if (!btn) return;
      haptic(10);
      const k = btn.dataset.key;
      if (k === "clear") {
        state.pin = "";
      } else if (k === "back") {
        state.pin = state.pin.slice(0, -1);
      } else if (state.pin.length < 8) {
        state.pin += k;
      }
      $("#pinError").textContent = "";
      renderPinDots();
      if (state.pin.length === state.pinLength && k !== "clear" && k !== "back") {
        submitPin();
      }
    });

    $("#pinSubmitBtn").addEventListener("click", submitPin);

    window.addEventListener("keydown", (e) => {
      if ($("#lockScreen").classList.contains("hidden")) return;
      if (e.key >= "0" && e.key <= "9" && state.pin.length < 8) {
        state.pin += e.key;
        $("#pinError").textContent = "";
        renderPinDots();
      } else if (e.key === "Backspace") {
        state.pin = state.pin.slice(0, -1);
        renderPinDots();
      } else if (e.key === "Enter") {
        submitPin();
      }
    });

    $("#logoutBtnSide").addEventListener("click", async () => {
      try { await api("/api/auth/logout", { method: "POST" }); } catch (_) {}
      showLockScreen();
    });
  }

  // ---------- Navigation ----------
  const TAB_TITLES = {
    home: "Quick Hub",
    print: "Silent Print Studio",
    remote: "Remote PC Control",
    files: "File Dropzone",
    clip: "Clipboard Sync",
    settings: "Security & Settings",
  };

  function switchTab(tab, remoteSub = null) {
    state.tab = tab;
    $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${tab}`));
    $$(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    $$(".bnav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    $("#pageHeading").textContent = TAB_TITLES[tab] || "LANPulse";

    if (tab === "remote") {
      if (remoteSub === "trackpad") {
        switchRemoteSub("screen");
        setSplitMode("pad");
      } else if (remoteSub) {
        switchRemoteSub(remoteSub);
      } else if (state.remoteSub === "screen") {
        ensureScreenSocket();
      }
    } else {
      closeScreenSocket();
    }

    if (tab === "print") loadPrinters();
    if (tab === "files") loadDropzone();
    if (tab === "clip") loadClipboard();
    if (tab === "settings") { loadSettings(); loadDiagnostics(); }
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  function setSplitMode(mode) {
    const grid = $("#remoteSplitGrid");
    if (!grid) return;
    grid.classList.remove("mode-split", "mode-screen", "mode-pad");
    grid.classList.add(`mode-${mode}`);
    $$("#splitModeToggle .seg-btn").forEach((b) => b.classList.toggle("active", b.dataset.smode === mode));
  }

  function switchRemoteSub(sub) {
    state.remoteSub = sub;
    $$("#remoteSubNav .seg-btn").forEach((b) => b.classList.toggle("active", b.dataset.rsub === sub));
    ["screen", "power", "peers"].forEach((s) => {
      const el = $(`#rsub-${s}`);
      if (el) el.classList.toggle("hidden", s !== sub);
    });
    if (sub === "screen" && state.tab === "remote") {
      ensureScreenSocket();
    } else {
      closeScreenSocket();
    }
    if (sub === "peers") loadPeers();
  }

  function bindNav() {
    $$(".nav-btn, .bnav-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        haptic(8);
        switchTab(btn.dataset.tab);
      });
    });
    $$("[data-goto]").forEach((btn) => {
      btn.addEventListener("click", () => {
        haptic(10);
        switchTab(btn.dataset.goto, btn.dataset.sub || null);
      });
    });
    $("#settingsIconBtn").addEventListener("click", () => switchTab("settings"));
    $$("#remoteSubNav .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchRemoteSub(btn.dataset.rsub));
    });
  }

  // ---------- WebSocket Events (Live Sync) ----------
  let wsReconnectTimer = null;

  function setWsState(connected, label = "") {
    $("#wsDotSide").classList.toggle("offline", !connected);
    $("#wsDotTop").classList.toggle("offline", !connected);
    $("#wsLabelSide").textContent = connected ? (label || "LAN Live") : "Reconnecting...";
    $("#wsTextTop").textContent = connected ? "Live" : "Offline";
  }

  function connectEventSocket() {
    if (state.wsEvents && state.wsEvents.readyState <= 1) return;
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/events`);
    state.wsEvents = ws;

    ws.onopen = () => {
      setWsState(true, state.lanUrls[0] ? state.lanUrls[0].replace(/^https?:\/\//, "") : "LAN Live");
    };

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.event === "telemetry") renderTelemetry(msg.data);
        else if (msg.event === "hello") {
          renderTelemetry(msg.data.telemetry);
          if (msg.data.printers) renderPrinters(msg.data.printers);
        } else if (msg.event === "print_job") {
          loadPrinters();
          const j = msg.data;
          if (j.status === "completed") toast(`Printed: ${j.filename}${j.wiped ? " (temp wiped)" : ""}`, "ok");
          else if (j.status === "failed") toast(`Print failed: ${j.message}`, "err", 4200);
        } else if (msg.event === "dropzone") {
          renderDropzoneFiles(msg.data);
          $("#homeDropCount").textContent = `${msg.data.length} shared file(s) ready`;
        } else if (msg.event === "clipboard") {
          $("#clipCurrentBox").textContent = msg.data.text;
          if (state.tab === "clip") loadClipboard();
        } else if (msg.event === "clipboard_cleared") {
          $("#clipCurrentBox").textContent = "(Empty)";
          $("#clipHistoryList").innerHTML = `<div class="empty-state">Clipboard cleared.</div>`;
        } else if (msg.event === "reverse_offer") {
          const offer = msg.data;
          if (offer?.url) {
            openConfirm(
              `Reverse Control from ${offer.sender_name || offer.sender_ip}`,
              `${offer.sender_name || offer.sender_ip} invited you to control their laptop directly. Switch now?`,
              () => { window.location.href = offer.url; }
            );
          }
        }
      } catch (_) {}
    };

    ws.onclose = () => {
      setWsState(false);
      clearTimeout(wsReconnectTimer);
      if (!$("#appShell").classList.contains("hidden")) {
        wsReconnectTimer = setTimeout(connectEventSocket, 2200);
      }
    };
  }

  function closeEventSocket() {
    clearTimeout(wsReconnectTimer);
    if (state.wsEvents) {
      try { state.wsEvents.close(); } catch (_) {}
      state.wsEvents = null;
    }
  }

  // ---------- Overview & Telemetry ----------
  async function loadAllInitialData() {
    try {
      const ov = await api("/api/overview");
      state.clientIp = ov.client_ip;
      state.lanUrls = ov.urls || [];
      state.https = ov.https;
      state.defaultPrinter = ov.settings?.default_printer || "";

      $("#heroTitle").textContent = `Connected to ${ov.device_name}`;
      const primaryUrl = state.lanUrls[0] || location.origin;
      $("#heroUrlText").textContent = primaryUrl.replace(/^https?:\/\//, "");
      $("#wsLabelSide").textContent = primaryUrl.replace(/^https?:\/\//, "");
      $("#engineBadge").textContent = ov.engine?.has_sumatra ? "SumatraPDF" : "Native GDI";
      $("#homeDropCount").textContent = `${ov.dropzone_count} shared file(s) ready`;
      $("#autoDeleteChk").checked = Boolean(ov.settings?.auto_delete_printed ?? true);

      renderTelemetry(ov.telemetry);
      renderPrinters(ov.printers);
      renderPrintHistory(ov.print_jobs || [], "#homeRecentPrints");

      if (ov.clipboard_latest) {
        $("#clipCurrentBox").textContent = ov.clipboard_latest.text;
      }
    } catch (e) {
      toast(e.message, "err");
    }
  }

  function setMeter(valId, barId, pct, label = null) {
    const clamped = Math.max(0, Math.min(100, pct));
    $(valId).textContent = label || `${clamped}%`;
    const bar = $(barId);
    bar.style.width = `${clamped}%`;
    bar.classList.remove("ok", "warn", "err");
    if (valId === "#telBat") bar.classList.add(clamped < 20 ? "err" : clamped < 45 ? "warn" : "ok");
    else bar.classList.add(clamped > 85 ? "err" : clamped > 65 ? "warn" : "ok");
  }

  function renderTelemetry(t) {
    if (!t) return;
    setMeter("#telCpu", "#telCpuBar", t.cpu_percent);
    setMeter("#telRam", "#telRamBar", t.ram_percent, `${t.ram_percent}% (${t.ram_used_gb}G)`);
    setMeter("#telDisk", "#telDiskBar", t.disk_percent, `${t.disk_percent}% (${t.disk_free_gb}G free)`);
    if (t.battery) {
      $("#telBatLabel").textContent = t.battery.plugged ? "Battery ⚡" : "Battery";
      setMeter("#telBat", "#telBatBar", t.battery.percent);
    } else {
      $("#telBatLabel").textContent = "Power";
      $("#telBat").textContent = "AC Desktop";
      $("#telBatBar").style.width = "100%";
    }
    $("#uptimeBadge").textContent = `Up ${formatUptime(t.uptime_seconds)}`;
  }

  // ---------- Printers & Silent Print Studio ----------
  async function loadPrinters() {
    try {
      const data = await api("/api/printers");
      state.defaultPrinter = data.default_printer || "";
      $("#engineBadge").textContent = data.engine?.has_sumatra ? "SumatraPDF" : "Native GDI";
      renderPrinters(data.printers);
      renderSpoolerJobs(data.spooler_jobs || []);
      renderPrintHistory(data.history || [], "#printHistoryList");
      renderPrintHistory((data.history || []).slice(0, 5), "#homeRecentPrints");
    } catch (e) {
      toast(e.message, "err");
    }
  }

  function renderPrinters(printers) {
    state.printers = printers || [];
    const sel = $("#printerSelect");
    const defSel = $("#setDefaultPrinter");
    const prev = sel.value || state.defaultPrinter;

    const optsHtml = state.printers.length
      ? state.printers
          .map((p) => {
            const tag = p.is_virtual ? " [Virtual]" : p.is_default ? " [Default]" : "";
            const status = p.statuses?.[0] || "Ready";
            return `<option value="${escapeHtml(p.name)}">${escapeHtml(p.name)}${tag} — ${escapeHtml(status)}</option>`;
          })
          .join("")
      : `<option value="">No printers detected</option>`;

    sel.innerHTML = optsHtml;
    defSel.innerHTML = `<option value="">Auto (System Default)</option>` + state.printers
      .map((p) => `<option value="${escapeHtml(p.name)}">${escapeHtml(p.name)}</option>`)
      .join("");

    if (prev && state.printers.some((p) => p.name === prev)) sel.value = prev;
    if (state.defaultPrinter) defSel.value = state.defaultPrinter;

    updatePrinterHint();

    // Update Home printer summary card
    const physical = state.printers.find((p) => !p.is_virtual) || state.printers[0];
    if (physical) {
      const healthBadge = $("#homePrinterHealth");
      healthBadge.textContent = physical.statuses?.[0] || "Ready";
      healthBadge.className = `badge ${physical.health === "error" ? "badge-err" : physical.health === "warning" ? "badge-warn" : "badge-ok"}`;
      $("#homePrinterSummary").innerHTML = `
        <div class="list-info">
          <div class="list-name">${escapeHtml(physical.name)}</div>
          <div class="list-meta">${physical.is_virtual ? "Virtual printer (saves file)" : "Physical printer"} • ${physical.jobs} job(s) queued</div>
        </div>
        <button class="btn btn-sm" id="homeOpenPrintBtn">Print</button>
      `;
      $("#homeOpenPrintBtn").addEventListener("click", () => switchTab("print"));
    }
  }

  function updatePrinterHint() {
    const name = $("#printerSelect").value;
    const meta = state.printers.find((p) => p.name === name);
    const hint = $("#printerHint");
    if (!meta) { hint.textContent = ""; return; }
    if (meta.is_virtual) {
      hint.innerHTML = `<span style="color:#fbbf24">⚠ Virtual printer: a Save dialog may appear on the laptop screen. Connect a USB/Wi-Fi printer for 100% silent printing.</span>`;
    } else if (meta.health === "error") {
      hint.innerHTML = `<span style="color:#fb7185">Status: ${escapeHtml(meta.statuses.join(", "))}</span>`;
    } else {
      hint.innerHTML = `<span style="color:#34d399">● Ready for silent print • ${meta.jobs} queued</span>`;
    }
  }

  function renderSpoolerJobs(jobs) {
    const wrap = $("#spoolerList");
    if (!jobs.length) {
      wrap.innerHTML = `<div class="empty-state">Spooler queue is empty.</div>`;
      return;
    }
    wrap.innerHTML = jobs
      .map(
        (j) => `
      <div class="list-item">
        <div class="list-info">
          <div class="list-name">${escapeHtml(j.document)}</div>
          <div class="list-meta">${escapeHtml(j.printer)} • ${escapeHtml(j.status)} • #${j.job_id}</div>
        </div>
        <button class="btn btn-sm btn-danger" data-cancel-printer="${escapeHtml(j.printer)}" data-cancel-id="${j.job_id}">Cancel</button>
      </div>`
      )
      .join("");
    wrap.querySelectorAll("[data-cancel-id]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await api("/api/print/cancel", {
            method: "POST",
            body: JSON.stringify({ printer: btn.dataset.cancelPrinter, job_id: Number(btn.dataset.cancelId) }),
          });
          toast("Job cancelled", "ok");
          loadPrinters();
        } catch (e) {
          toast(e.message, "err");
        }
      });
    });
  }

  function renderPrintHistory(items, selector) {
    const wrap = $(selector);
    if (!items.length) {
      wrap.innerHTML = `<div class="empty-state">No print jobs yet.</div>`;
      return;
    }
    wrap.innerHTML = items
      .map((j) => {
        const cls = j.status === "completed" ? "badge-ok" : j.status === "failed" ? "badge-err" : "badge-info";
        return `
      <div class="list-item">
        <div class="list-info">
          <div class="list-name">${escapeHtml(j.filename)}</div>
          <div class="list-meta">${escapeHtml(j.printer)} • ${j.copies}× ${j.color_mode === "bw" ? "B&W" : "Color"} • ${escapeHtml(j.message || j.status)}${j.wiped ? " • Wiped" : ""}</div>
        </div>
        <span class="badge ${cls}">${escapeHtml(j.status)}</span>
      </div>`;
      })
      .join("");
  }

  function setPrintBanner(msg, type = "ok") {
    const b = $("#printStatusBanner");
    if (!b) return;
    if (!msg) {
      b.classList.add("hidden");
      b.textContent = "";
      return;
    }
    b.className = `print-status-banner ${type}`;
    b.textContent = msg;
  }

  async function stageFile(file) {
    if (!file) return;
    state.dropzoneSourceName = null;
    const fd = new FormData();
    fd.append("file", file);
    setPrintBanner(`Uploading "${file.name}" (${formatBytes(file.size)})...`, "ok");
    $("#printPreviewBox").innerHTML = `<div class="empty-state">Uploading & generating preview...</div>`;
    $("#printNowBtn").disabled = true;
    try {
      const meta = await api("/api/print/stage", { method: "POST", body: fd });
      state.staged = meta;
      state.stagedPage = 0;
      if (meta.status === "password_required" || meta.password_required) {
        setPrintBanner(`🔒 "${meta.filename}" is password-protected — enter password to unlock in RAM.`, "ok");
        $("#printPreviewBox").innerHTML = `<div class="empty-state">🔒 Protected PDF — waiting for password unlock...</div>`;
        openPdfUnlockModal(meta);
        return;
      }
      showStagedPreview();
      setPrintBanner(`✓ "${meta.filename}" is ready (${meta.pages} page(s)) — Tap PRINT NOW!`, "ok");
      toast(`Ready to print: ${meta.filename}`, "ok");
    } catch (e) {
      state.staged = null;
      $("#printNowBtn").disabled = true;
      $("#stagedMeta").classList.add("hidden");
      $("#clearStagedBtn").classList.add("hidden");
      $("#previewPager").classList.add("hidden");
      setPrintBanner(`⚠ Could not prepare file: ${e.message}`, "err");
      $("#printPreviewBox").innerHTML = `<div class="empty-state" style="color:#fda4af">${escapeHtml(e.message)}</div>`;
      toast(e.message, "err", 4800);
    }
  }

  function showStagedPreview() {
    if (!state.staged) return;
    const meta = state.staged;
    $("#stagedMeta").classList.remove("hidden");
    $("#clearStagedBtn").classList.remove("hidden");
    $("#stagedFileName").textContent = meta.filename;
    $("#stagedFileInfo").textContent = `${meta.pages} page(s) • ${formatBytes(meta.size)} • Ready for silent print`;
    // ALWAYS enable & light up Print button immediately once staged!
    $("#printNowBtn").disabled = false;

    const imgUrl = `/api/print/preview/${meta.id}?page=${state.stagedPage}&t=${Date.now()}`;
    const box = $("#printPreviewBox");
    box.innerHTML = `<img id="stagedPreviewImg" src="${imgUrl}" alt="Document preview" />`;
    const pImg = $("#stagedPreviewImg");
    pImg.onerror = () => {
      box.innerHTML = `<div class="empty-state" style="color:#38bdf8">
        <div style="font-size:1.3rem;font-weight:800;margin-bottom:6px">${escapeHtml((meta.ext || "DOC").toUpperCase().replace(".", ""))}</div>
        <div>${escapeHtml(meta.filename)}</div>
        <div style="font-size:0.78rem;color:var(--text-dim);margin-top:6px">Thumbnail unavailable, but file is verified and READY to print!</div>
      </div>`;
    };

    if (meta.pages > 1) {
      $("#previewPager").classList.remove("hidden");
      $("#pageIndicator").textContent = `${state.stagedPage + 1} / ${meta.pages}`;
      $("#prevPageBtn").disabled = state.stagedPage <= 0;
      $("#nextPageBtn").disabled = state.stagedPage >= meta.pages - 1;
    } else {
      $("#previewPager").classList.add("hidden");
    }
  }

  async function clearStagedPrint(deleteRemote = true) {
    if (deleteRemote && state.staged) {
      try { await api(`/api/print/stage/${state.staged.id}`, { method: "DELETE" }); } catch (_) {}
    }
    state.staged = null;
    state.dropzoneSourceName = null;
    state.stagedPage = 0;
    $("#stagedMeta").classList.add("hidden");
    $("#clearStagedBtn").classList.add("hidden");
    $("#previewPager").classList.add("hidden");
    $("#printNowBtn").disabled = true;
    $("#printFileInput").value = "";
    setPrintBanner("");
    $("#printPreviewBox").innerHTML = `<div class="empty-state">Select a document above to preview before printing</div>`;
  }

  // ---------- Protected PDF In-RAM Unlock Modal ----------
  function openPdfUnlockModal(meta) {
    $("#pdfUnlockFile").textContent = `"${meta.filename}" requires a password. It will be unlocked in RAM on your host PC without saving an unlocked copy to disk.`;
    $("#pdfPassInput").value = "";
    $("#pdfPassInput").type = "password";
    $("#pdfPassToggle").textContent = "Show";
    $("#pdfUnlockErr").textContent = "";
    $("#pdfUnlockModal").classList.remove("hidden");
    setTimeout(() => $("#pdfPassInput").focus(), 80);
  }

  function closePdfUnlockModal() {
    $("#pdfUnlockModal").classList.add("hidden");
    $("#pdfPassInput").value = "";
    $("#pdfUnlockErr").textContent = "";
  }

  async function submitPdfUnlock() {
    if (!state.staged) return;
    const pwd = $("#pdfPassInput").value;
    if (!pwd) { $("#pdfUnlockErr").textContent = "Please enter the PDF password."; return; }
    $("#pdfUnlockSubmitBtn").disabled = true;
    $("#pdfUnlockErr").textContent = "";
    try {
      const unlocked = await api("/api/print/unlock", {
        method: "POST",
        body: JSON.stringify({ staged_id: state.staged.id, password: pwd }),
      });
      state.staged = unlocked;
      state.stagedPage = 0;
      closePdfUnlockModal();
      showStagedPreview();
      setPrintBanner(`✓ Unlocked "${unlocked.filename}" in RAM (${unlocked.pages} page(s)) — Tap PRINT NOW!`, "ok");
      toast("PDF unlocked in RAM!", "ok");
    } catch (e) {
      $("#pdfUnlockErr").textContent = e.message;
    } finally {
      $("#pdfUnlockSubmitBtn").disabled = false;
    }
  }

  function bindPrintStudio() {
    $("#pdfPassToggle").addEventListener("click", () => {
      const inp = $("#pdfPassInput");
      const show = inp.type === "password";
      inp.type = show ? "text" : "password";
      $("#pdfPassToggle").textContent = show ? "Hide" : "Show";
    });
    $("#pdfUnlockSubmitBtn").addEventListener("click", submitPdfUnlock);
    $("#pdfPassInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); submitPdfUnlock(); }
    });
    $("#pdfUnlockCancelBtn").addEventListener("click", () => {
      closePdfUnlockModal();
      clearStagedPrint(true);
    });
    const dz = $("#printDropzone");
    const inp = $("#printFileInput");
    dz.addEventListener("click", () => inp.click());
    inp.addEventListener("change", () => stageFile(inp.files[0]));

    ["dragenter", "dragover"].forEach((evt) => {
      dz.addEventListener(evt, (e) => { e.preventDefault(); dz.classList.add("dragover"); });
    });
    ["dragleave", "drop"].forEach((evt) => {
      dz.addEventListener(evt, (e) => { e.preventDefault(); dz.classList.remove("dragover"); });
    });
    dz.addEventListener("drop", (e) => {
      const f = e.dataTransfer?.files?.[0];
      if (f) stageFile(f);
    });

    $("#printerSelect").addEventListener("change", updatePrinterHint);
    $("#refreshPrintersBtn").addEventListener("click", loadPrinters);
    $("#clearStagedBtn").addEventListener("click", () => clearStagedPrint(true));

    $("#prevPageBtn").addEventListener("click", () => {
      if (state.staged && state.stagedPage > 0) { state.stagedPage--; showStagedPreview(); }
    });
    $("#nextPageBtn").addEventListener("click", () => {
      if (state.staged && state.stagedPage < state.staged.pages - 1) { state.stagedPage++; showStagedPreview(); }
    });

    $$("#colorToggle .seg-btn").forEach((b) => {
      b.addEventListener("click", () => {
        state.colorMode = b.dataset.val;
        $$("#colorToggle .seg-btn").forEach((x) => x.classList.toggle("active", x === b));
      });
    });

    $$("#orientToggle .seg-btn").forEach((b) => {
      b.addEventListener("click", () => {
        state.orientation = b.dataset.val;
        $$("#orientToggle .seg-btn").forEach((x) => x.classList.toggle("active", x === b));
      });
    });

    $("#copiesMinus").addEventListener("click", () => {
      state.copies = Math.max(1, state.copies - 1);
      $("#copiesVal").textContent = state.copies;
    });
    $("#copiesPlus").addEventListener("click", () => {
      state.copies = Math.min(50, state.copies + 1);
      $("#copiesVal").textContent = state.copies;
    });

    $$("[data-range]").forEach((chip) => {
      chip.addEventListener("click", () => { $("#pageRangeInput").value = chip.dataset.range; });
    });

    $("#printNowBtn").addEventListener("click", async () => {
      if (!state.staged && !state.dropzoneSourceName) return;
      haptic(28);
      $("#printNowBtn").disabled = true;
      try {
        const payload = {
          staged_id: state.staged ? state.staged.id : null,
          dropzone_name: state.dropzoneSourceName,
          printer: $("#printerSelect").value,
          copies: state.copies,
          color_mode: state.colorMode,
          page_range: $("#pageRangeInput").value.trim(),
          orientation: state.orientation,
          fit_to_page: $("#fitToPageChk").checked,
          auto_delete: $("#autoDeleteChk").checked,
        };
        await api("/api/print/submit", { method: "POST", body: JSON.stringify(payload) });
        toast("Print job sent silently!", "ok");
        clearStagedPrint(false);
        setTimeout(loadPrinters, 600);
      } catch (e) {
        toast(e.message, "err", 4200);
        $("#printNowBtn").disabled = false;
      }
    });

    $("#wipeTempBtn").addEventListener("click", async () => {
      const res = await api("/api/print/wipe-temp", { method: "POST" });
      clearStagedPrint(false);
      toast(`Shredded ${res.wiped} temporary file(s)`, "ok");
    });

    $("#clearHistoryBtn").addEventListener("click", async () => {
      await api("/api/print/history", { method: "DELETE" });
      loadPrinters();
      toast("Print log cleared", "ok");
    });
  }

  // ---------- Bidirectional File Dropzone ----------
  async function loadDropzone() {
    try {
      const data = await api("/api/dropzone");
      renderDropzoneFiles(data.files || []);
    } catch (e) {
      toast(e.message, "err");
    }
  }

  function renderDropzoneFiles(files) {
    $("#dropzoneCountBadge").textContent = files.length;
    const wrap = $("#dropzoneList");
    if (!files.length) {
      wrap.innerHTML = `<div class="empty-state">No shared files yet. Drop files above or into <code>data/dropzone</code> on your PC!</div>`;
      return;
    }
    wrap.innerHTML = files
      .map((f) => {
        const thumb = f.is_image
          ? `<img class="list-thumb" src="/api/dropzone/preview/${encodeURIComponent(f.name)}" alt="" loading="lazy" />`
          : `<div class="list-thumb">${escapeHtml((f.ext || "FILE").replace(".", "").toUpperCase().slice(0, 4))}</div>`;
        const printBtn = f.is_printable
          ? `<button class="btn btn-sm" data-dz-print="${escapeHtml(f.name)}" title="Send to Printer">🖨</button>`
          : "";
        return `
      <div class="list-item">
        ${thumb}
        <div class="list-info">
          <div class="list-name">${escapeHtml(f.name)}</div>
          <div class="list-meta">${formatBytes(f.size)} • ${timeAgo(f.modified)}</div>
        </div>
        <div class="list-actions">
          ${printBtn}
          <a class="btn btn-sm btn-primary" href="/api/dropzone/download/${encodeURIComponent(f.name)}" download>↓</a>
          <button class="btn btn-sm btn-danger" data-dz-del="${escapeHtml(f.name)}" title="Delete">✕</button>
        </div>
      </div>`;
      })
      .join("");

    wrap.querySelectorAll("[data-dz-del]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await api(`/api/dropzone/${encodeURIComponent(btn.dataset.dzDel)}`, { method: "DELETE" });
          toast("File deleted", "ok");
        } catch (e) {
          toast(e.message, "err");
        }
      });
    });

    wrap.querySelectorAll("[data-dz-print]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const name = btn.dataset.dzPrint;
        await clearStagedPrint(true);
        state.dropzoneSourceName = name;
        switchTab("print");
        $("#stagedMeta").classList.remove("hidden");
        $("#clearStagedBtn").classList.remove("hidden");
        $("#stagedFileName").textContent = name;
        $("#stagedFileInfo").textContent = "From File Dropzone (kept safely after printing)";
        $("#printPreviewBox").innerHTML = `<img src="/api/dropzone/preview/${encodeURIComponent(name)}?t=${Date.now()}" alt="Preview" />`;
        $("#printNowBtn").disabled = false;
        setPrintBanner(`✓ "${name}" loaded from Dropzone — Tap PRINT NOW!`, "ok");
      });
    });
  }

  function uploadDropzoneFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));

    const wrap = $("#uploadProgressWrap");
    const bar = $("#uploadProgressBar");
    const txt = $("#uploadProgressText");
    wrap.classList.remove("hidden");
    txt.classList.remove("hidden");
    bar.style.width = "0%";
    txt.textContent = `Sending ${files.length} file(s) over local Wi-Fi...`;

    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/dropzone/upload", true);
    xhr.withCredentials = true;
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable) {
        const pct = Math.round((ev.loaded / ev.total) * 100);
        bar.style.width = `${pct}%`;
        txt.textContent = `Uploading... ${pct}% (${formatBytes(ev.loaded)} / ${formatBytes(ev.total)})`;
      }
    };
    xhr.onload = () => {
      setTimeout(() => {
        wrap.classList.add("hidden");
        txt.classList.add("hidden");
      }, 900);
      try {
        const data = JSON.parse(xhr.responseText);
        if (data.uploaded?.length) toast(`Uploaded ${data.uploaded.length} file(s)!`, "ok");
        if (data.errors?.length) toast(data.errors[0], "err", 4200);
        if (data.files) renderDropzoneFiles(data.files);
      } catch (_) {
        toast("Upload finished", "ok");
        loadDropzone();
      }
      $("#fileDropInput").value = "";
    };
    xhr.onerror = () => {
      wrap.classList.add("hidden");
      txt.classList.add("hidden");
      toast("Upload failed — check Wi-Fi connection.", "err");
    };
    xhr.send(fd);
  }

  function bindDropzone() {
    const dz = $("#fileDropzone");
    const inp = $("#fileDropInput");
    dz.addEventListener("click", () => inp.click());
    inp.addEventListener("change", () => uploadDropzoneFiles(inp.files));
    ["dragenter", "dragover"].forEach((evt) => {
      dz.addEventListener(evt, (e) => { e.preventDefault(); dz.classList.add("dragover"); });
    });
    ["dragleave", "drop"].forEach((evt) => {
      dz.addEventListener(evt, (e) => { e.preventDefault(); dz.classList.remove("dragover"); });
    });
    dz.addEventListener("drop", (e) => uploadDropzoneFiles(e.dataTransfer?.files));
    $("#refreshFilesBtn").addEventListener("click", loadDropzone);
  }

  // ---------- Two-Way Clipboard Sync ----------
  async function loadClipboard() {
    try {
      const data = await api("/api/clipboard");
      $("#clipCurrentBox").textContent = data.current || "(Empty)";
      const hist = data.history || [];
      const wrap = $("#clipHistoryList");
      if (!hist.length) {
        wrap.innerHTML = `<div class="empty-state">Copied snippets appear here temporarily (RAM only).</div>`;
        return;
      }
      wrap.innerHTML = hist
        .map(
          (item) => `
        <div class="list-item">
          <div class="list-info">
            <div class="list-name">${escapeHtml(item.preview)}</div>
            <div class="list-meta">${item.source === "phone" ? "📱 Phone" : "💻 PC"} • ${item.length} chars • ${timeAgo(item.ts)}</div>
          </div>
          <div class="list-actions">
            <button class="btn btn-sm" data-copy-idx="${hist.indexOf(item)}">Copy</button>
          </div>
        </div>`
        )
        .join("");
      wrap.querySelectorAll("[data-copy-idx]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const text = hist[Number(btn.dataset.copyIdx)].text;
          await copyTextSafe(text);
          toast("Copied to phone clipboard!", "ok");
        });
      });
    } catch (e) {
      toast(e.message, "err");
    }
  }

  function bindClipboard() {
    $("#clipPullBtn").addEventListener("click", loadClipboard);
    $("#clipPushBtn").addEventListener("click", async () => {
      const text = $("#clipSendText").value;
      if (!text.trim()) { toast("Enter some text first", "err"); return; }
      try {
        await api("/api/clipboard", { method: "POST", body: JSON.stringify({ text }) });
        haptic(18);
        toast("Copied straight to PC clipboard!", "ok");
        loadClipboard();
      } catch (e) {
        toast(e.message, "err");
      }
    });
    $("#clipPasteLocalBtn").addEventListener("click", async () => {
      try {
        const text = await navigator.clipboard.readText();
        $("#clipSendText").value = text;
      } catch (_) {
        toast("Tap inside the box & paste manually", "info");
      }
    });
    $("#clipCopyPhoneBtn").addEventListener("click", async () => {
      const txt = $("#clipCurrentBox").textContent;
      if (!txt || txt === "(Empty)") return;
      const ok = await copyTextSafe(txt);
      toast(ok ? "Copied PC clipboard to your device!" : "Select & copy manually", ok ? "ok" : "err");
    });
    $("#clipClearBtn").addEventListener("click", async () => {
      await api("/api/clipboard", { method: "DELETE" });
      $("#clipSendText").value = "";
      toast("Clipboard wiped on PC & history cleared", "ok");
      loadClipboard();
    });
  }

  // ---------- Remote PC Control (Live Screen + Trackpad + Keys + Power) ----------
  async function sendRemote(payload) {
    // Use low-latency screen socket if connected!
    if (state.wsScreen && state.wsScreen.readyState === WebSocket.OPEN) {
      state.wsScreen.send(JSON.stringify(payload));
      return { ok: true };
    }
    return api("/api/remote/action", { method: "POST", body: JSON.stringify(payload) });
  }

  const QUALITY_PRESETS = {
    smooth: { fps: 8, width: 800, quality: 50 },
    balanced: { fps: 6, width: 1024, quality: 58 },
    sharp: { fps: 4, width: 1440, quality: 72 },
  };

  function ensureScreenSocket() {
    if (state.wsScreen && state.wsScreen.readyState <= 1) return;
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/screen`);
    ws.binaryType = "blob";
    state.wsScreen = ws;
    $("#screenOverlay").classList.remove("hidden");
    $("#screenOverlay").innerHTML = `<div>Connecting live display...</div>`;
    $("#streamStatusBadge").textContent = "Connecting";

    ws.onopen = () => {
      const preset = QUALITY_PRESETS[$("#streamQualitySelect").value] || QUALITY_PRESETS.balanced;
      ws.send(JSON.stringify({ type: "config", ...preset, paused: state.screenPaused }));
      $("#streamStatusBadge").textContent = state.screenPaused ? "Paused" : "Live";
      $("#streamStatusBadge").className = `badge ${state.screenPaused ? "badge-warn" : "badge-ok"}`;
    };

    ws.onmessage = (ev) => {
      if (typeof ev.data === "string") {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.event === "screen_error") {
            $("#screenOverlay").classList.remove("hidden");
            $("#screenOverlay").innerHTML = `<div>${escapeHtml(msg.detail || "PC display unavailable")}</div>`;
            $("#streamStatusBadge").textContent = "Locked";
            $("#streamStatusBadge").className = "badge badge-warn";
          }
        } catch (_) {}
        return;
      }
      if (!(ev.data instanceof Blob)) return;
      const url = URL.createObjectURL(ev.data);
      const old = state.screenObjectUrl;
      state.screenObjectUrl = url;
      $("#screenImg").src = url;
      $("#screenOverlay").classList.add("hidden");
      $("#streamStatusBadge").textContent = "Live";
      $("#streamStatusBadge").className = "badge badge-ok";
      if (old) URL.revokeObjectURL(old);
    };

    ws.onclose = () => {
      $("#streamStatusBadge").textContent = "Stopped";
      $("#streamStatusBadge").className = "badge";
      if (state.tab === "remote" && state.remoteSub === "screen") {
        $("#screenOverlay").classList.remove("hidden");
        $("#screenOverlay").innerHTML = `<div>Stream disconnected. Tap Pause/Resume to reconnect.</div>`;
      }
    };
  }

  function closeScreenSocket() {
    if (state.wsScreen) {
      try { state.wsScreen.close(); } catch (_) {}
      state.wsScreen = null;
    }
  }

  function bindRemoteControls() {
    // Stream controls
    $("#streamQualitySelect").addEventListener("change", () => {
      const preset = QUALITY_PRESETS[$("#streamQualitySelect").value];
      if (state.wsScreen && state.wsScreen.readyState === 1) {
        state.wsScreen.send(JSON.stringify({ type: "config", ...preset }));
      }
    });

    $("#streamPauseBtn").addEventListener("click", () => {
      if (!state.wsScreen || state.wsScreen.readyState > 1) {
        state.screenPaused = false;
        ensureScreenSocket();
        $("#streamPauseBtn").textContent = "Pause";
        return;
      }
      state.screenPaused = !state.screenPaused;
      state.wsScreen.send(JSON.stringify({ type: "config", paused: state.screenPaused }));
      $("#streamPauseBtn").textContent = state.screenPaused ? "Resume" : "Pause";
      $("#streamStatusBadge").textContent = state.screenPaused ? "Paused" : "Live";
      $("#streamStatusBadge").className = `badge ${state.screenPaused ? "badge-warn" : "badge-ok"}`;
    });

    $("#toggleRightClickBtn").addEventListener("click", () => {
      state.screenRightClick = !state.screenRightClick;
      $("#toggleRightClickBtn").textContent = state.screenRightClick ? "Click: Right" : "Click: Left";
      $("#toggleRightClickBtn").classList.toggle("btn-danger", state.screenRightClick);
    });

    $("#toggleKbCaptureBtn").addEventListener("click", () => {
      state.kbCapture = !state.kbCapture;
      $("#toggleKbCaptureBtn").textContent = state.kbCapture ? "⌨ Keys: Live" : "⌨ Keys: Off";
      $("#toggleKbCaptureBtn").classList.toggle("btn-emerald", state.kbCapture);
      toast(
        state.kbCapture
          ? "Laptop keyboard capture ON — typing goes straight to the remote PC!"
          : "Laptop keyboard capture OFF",
        state.kbCapture ? "ok" : "info"
      );
    });

    // Full Laptop-to-Laptop physical keyboard forwarding when Live Keys is ON
    window.addEventListener("keydown", (e) => {
      if (!state.kbCapture || state.tab !== "remote" || state.remoteSub !== "screen") return;
      const tag = (e.target?.tagName || "").toLowerCase();
      if (tag === "input" || tag === "textarea" || tag === "select") return;
      if (["Control", "Shift", "Alt", "Meta"].includes(e.key)) return;
      e.preventDefault();
      sendRemote({
        type: "raw_key",
        key: e.key,
        ctrl: e.ctrlKey,
        shift: e.shiftKey,
        alt: e.altKey,
        meta: e.metaKey,
      });
    });

    $("#streamSnapBtn").addEventListener("click", () => {
      window.open(`/api/remote/screenshot?width=1920&quality=90&download=true&t=${Date.now()}`, "_blank");
    });

    // Split mode buttons (Split / Screen / Pad)
    $$("#splitModeToggle .seg-btn").forEach((b) => {
      b.addEventListener("click", () => setSplitMode(b.dataset.smode));
    });

    // Dedicated Landscape Side-by-Side Fullscreen Mode!
    $("#landscapeModeBtn").addEventListener("click", async () => {
      const shell = $("#remoteSplitShell");
      const active = shell.classList.contains("force-landscape") || document.fullscreenElement === shell;
      if (active) {
        shell.classList.remove("force-landscape");
        if (document.fullscreenElement) { try { await document.exitFullscreen(); } catch (_) {} }
        if (screen.orientation && screen.orientation.unlock) { try { screen.orientation.unlock(); } catch (_) {} }
        $("#landscapeModeBtn").textContent = "⛶ Landscape";
      } else {
        setSplitMode("split");
        shell.classList.add("force-landscape");
        if (shell.requestFullscreen) { try { await shell.requestFullscreen(); } catch (_) {} }
        if (screen.orientation && screen.orientation.lock) {
          try { await screen.orientation.lock("landscape"); } catch (_) {}
        }
        $("#landscapeModeBtn").textContent = "✕ Exit Landscape";
        toast("Landscape Split ON — Screen left, Trackpad right!", "ok");
      }
    });

    document.addEventListener("fullscreenchange", () => {
      const shell = $("#remoteSplitShell");
      if (!document.fullscreenElement && shell && !shell.classList.contains("force-landscape")) {
        $("#landscapeModeBtn").textContent = "⛶ Landscape";
      }
    });

    // Reverse / Cross-Connection bindings
    $("#refreshPeersBtn").addEventListener("click", loadPeers);
    $("#connectPeerBtn").addEventListener("click", () => {
      const url = $("#manualPeerUrl").value.trim();
      if (!url.startsWith("http://") && !url.startsWith("https://")) {
        toast("Enter a full URL like https://192.168.1.12:8443", "err");
        return;
      }
      window.location.href = url;
    });
    $("#sendReverseBtn").addEventListener("click", async () => {
      const target_ip = $("#reverseIpInput").value.trim();
      if (!target_ip) { toast("Enter the other laptop's IP address", "err"); return; }
      try {
        const res = await api("/api/peers/reverse-request", {
          method: "POST",
          body: JSON.stringify({ target_ip }),
        });
        toast(res.message, "ok");
      } catch (e) { toast(e.message, "err"); }
    });

    // Full Laptop-to-Laptop & Mobile-to-Laptop mouse/touch control on Live Screen
    const screenImg = $("#screenImg");
    let lastMoveSent = 0;
    let lastWheelSent = 0;
    let isPointerDown = false;
    let activeBtn = "left";
    let pointerDownAt = 0;
    let lastTapTime = 0;

    function normCoords(e) {
      const rect = screenImg.getBoundingClientRect();
      if (!rect.width || !rect.height) return null;
      return {
        nx: Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width)),
        ny: Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height)),
      };
    }

    screenImg.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      const pos = normCoords(e);
      if (!pos) return;
      screenImg.setPointerCapture(e.pointerId);
      isPointerDown = true;
      pointerDownAt = Date.now();
      activeBtn = e.button === 2 || state.screenRightClick ? "right" : e.button === 1 ? "middle" : "left";
      haptic(10);
      sendRemote({ type: "move_abs", nx: pos.nx, ny: pos.ny });
      sendRemote({ type: "mouse_state", button: activeBtn, down: true });
    });

    screenImg.addEventListener("pointermove", (e) => {
      // Forward smooth cursor drag & laptop hover tracking at ~28 FPS
      if (!isPointerDown && e.pointerType !== "mouse") return;
      const now = performance.now();
      if (now - lastMoveSent < 36) return;
      lastMoveSent = now;
      const pos = normCoords(e);
      if (pos) sendRemote({ type: "move_abs", nx: pos.nx, ny: pos.ny });
    });

    function releaseScreenPointer(e) {
      if (!isPointerDown) return;
      isPointerDown = false;
      sendRemote({ type: "mouse_state", button: activeBtn, down: false });
      const now = Date.now();
      if (activeBtn === "left" && now - pointerDownAt < 320 && now - lastTapTime < 300) {
        sendRemote({ type: "click", button: "left", double: true });
        lastTapTime = 0;
      } else {
        lastTapTime = now;
      }
    }
    screenImg.addEventListener("pointerup", releaseScreenPointer);
    screenImg.addEventListener("pointercancel", releaseScreenPointer);

    screenImg.addEventListener("wheel", (e) => {
      e.preventDefault();
      const now = performance.now();
      if (now - lastWheelSent < 35) return;
      lastWheelSent = now;
      const dy = e.deltaY > 0 ? -1.5 : e.deltaY < 0 ? 1.5 : 0;
      const dx = e.deltaX > 0 ? 1.5 : e.deltaX < 0 ? -1.5 : 0;
      if (dy || dx) sendRemote({ type: "scroll", dy, dx });
    }, { passive: false });

    screenImg.addEventListener("contextmenu", (e) => e.preventDefault());

    // Keyboard bars
    const sendTextFrom = async (inputSel, enter) => {
      const el = $(inputSel);
      const text = el.value;
      if (!text && !enter) return;
      try {
        await sendRemote({ type: "text", text, press_enter: enter });
        el.value = "";
        haptic(12);
      } catch (e) { toast(e.message, "err"); }
    };
    $("#screenTypeSendBtn").addEventListener("click", () => sendTextFrom("#screenTypeInput", false));
    $("#screenTypeEnterBtn").addEventListener("click", () => sendTextFrom("#screenTypeInput", true));
    $("#screenTypeInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); sendTextFrom("#screenTypeInput", true); }
    });

    // Keys & Hotkeys
    $$("[data-key]").forEach((btn) => {
      if (btn.closest("#keypad")) return;
      btn.addEventListener("click", async () => {
        haptic(10);
        try { await sendRemote({ type: "key", key: btn.dataset.key }); } catch (e) { toast(e.message, "err"); }
      });
    });
    $$("[data-hotkey]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        haptic(12);
        try { await sendRemote({ type: "hotkey", hotkey: btn.dataset.hotkey }); } catch (e) { toast(e.message, "err"); }
      });
    });

    // Precision Trackpad (supports mouse + touch + 2-finger scroll!)
    const pad = $("#touchpadSurface");
    let activeTouches = new Map();
    let movedDist = 0;
    let downTime = 0;
    let lastSend = 0;
    let pendingDx = 0;
    let pendingDy = 0;

    function flushMove() {
      const speed = parseFloat($("#tpSpeed").value) || 1.8;
      if (Math.abs(pendingDx) > 0.2 || Math.abs(pendingDy) > 0.2) {
        sendRemote({ type: "move_rel", dx: pendingDx * speed, dy: pendingDy * speed });
        pendingDx = 0;
        pendingDy = 0;
      }
    }

    pad.addEventListener("pointerdown", (e) => {
      pad.setPointerCapture(e.pointerId);
      pad.classList.add("active-touch");
      activeTouches.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (activeTouches.size === 1) { movedDist = 0; downTime = Date.now(); }
    });

    pad.addEventListener("pointermove", (e) => {
      const prev = activeTouches.get(e.pointerId);
      if (!prev) return;
      const dx = e.clientX - prev.x;
      const dy = e.clientY - prev.y;
      activeTouches.set(e.pointerId, { x: e.clientX, y: e.clientY });
      movedDist += Math.hypot(dx, dy);

      const now = performance.now();
      if (activeTouches.size >= 2) {
        if (now - lastSend > 35) {
          sendRemote({ type: "scroll", dy: -dy * 0.12 });
          lastSend = now;
        }
      } else {
        pendingDx += dx;
        pendingDy += dy;
        if (now - lastSend > 20) {
          flushMove();
          lastSend = now;
        }
      }
    });

    function endPadPointer(e) {
      if (!activeTouches.has(e.pointerId)) return;
      flushMove();
      const wasSingle = activeTouches.size === 1;
      activeTouches.delete(e.pointerId);
      if (activeTouches.size === 0) pad.classList.remove("active-touch");
      if (wasSingle && movedDist < 8 && Date.now() - downTime < 260) {
        haptic(10);
        sendRemote({ type: "click", button: "left" });
      }
    }
    pad.addEventListener("pointerup", endPadPointer);
    pad.addEventListener("pointercancel", endPadPointer);

    // Side scroll strip
    const strip = $("#scrollStrip");
    let stripY = null;
    strip.addEventListener("pointerdown", (e) => {
      strip.setPointerCapture(e.pointerId);
      stripY = e.clientY;
    });
    strip.addEventListener("pointermove", (e) => {
      if (stripY === null) return;
      const dy = e.clientY - stripY;
      if (Math.abs(dy) >= 6) {
        sendRemote({ type: "scroll", dy: -dy * 0.18 });
        stripY = e.clientY;
      }
    });
    strip.addEventListener("pointerup", () => { stripY = null; });
    strip.addEventListener("pointercancel", () => { stripY = null; });

    // Mouse buttons
    $("#tpLeftBtn").addEventListener("click", () => { haptic(12); sendRemote({ type: "click", button: "left" }); });
    $("#tpRightBtn").addEventListener("click", () => { haptic(12); sendRemote({ type: "click", button: "right" }); });
    $("#tpDragBtn").addEventListener("click", () => {
      state.dragLocked = !state.dragLocked;
      $("#tpDragBtn").classList.toggle("drag-on", state.dragLocked);
      $("#tpDragBtn").textContent = state.dragLocked ? "Drop" : "Drag";
      sendRemote({ type: "mouse_state", button: "left", down: state.dragLocked });
    });

    // Media buttons
    $$("[data-media]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        haptic(12);
        try {
          await api("/api/remote/action", {
            method: "POST",
            body: JSON.stringify({ type: "media", action: btn.dataset.media }),
          });
        } catch (e) { toast(e.message, "err"); }
      });
    });

    let volTimer = null;
    $("#volumeSlider").addEventListener("input", () => {
      const val = Number($("#volumeSlider").value);
      $("#volumeVal").textContent = `${val}%`;
      clearTimeout(volTimer);
      volTimer = setTimeout(async () => {
        try {
          await api("/api/remote/action", { method: "POST", body: JSON.stringify({ type: "volume", volume: val }) });
        } catch (e) { toast(e.message, "err"); }
      }, 120);
    });

    // Power buttons
    const doPower = async (action, confirm = false) => {
      try {
        const res = await api("/api/remote/action", {
          method: "POST",
          body: JSON.stringify({ type: "power", action, confirm }),
        });
        haptic(25);
        toast(res.message, "ok");
      } catch (e) { toast(e.message, "err"); }
    };

    $("#quickLockPcBtn").addEventListener("click", () => doPower("lock", true));
    $$("[data-power]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const act = btn.dataset.power;
        if (btn.dataset.confirm === "true") {
          openConfirm(
            `Confirm PC ${act.charAt(0).toUpperCase() + act.slice(1)}`,
            `Are you sure you want to ${act} your PC right now?`,
            () => doPower(act, true)
          );
        } else {
          doPower(act, true);
        }
      });
    });

    // App launchers
    $$("[data-launch]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        haptic(12);
        try {
          const res = await api("/api/remote/action", {
            method: "POST",
            body: JSON.stringify({ type: "launch", app: btn.dataset.launch }),
          });
          toast(res.message, "ok");
        } catch (e) { toast(e.message, "err"); }
      });
    });
  }

  // ---------- Reverse / Cross-Connection Peers ----------
  async function loadPeers() {
    const wrap = $("#peersList");
    if (!wrap) return;
    try {
      const data = await api("/api/peers");
      const peers = data.peers || [];
      if (!peers.length) {
        wrap.innerHTML = `<div class="empty-state">No other LANPulse laptops detected on this Wi-Fi yet.<br/>Open LANPulse on a 2nd laptop to see it here automatically!</div>`;
        return;
      }
      wrap.innerHTML = peers
        .map(
          (p) => `
        <div class="peer-card">
          <div>
            <div class="list-name">💻 ${escapeHtml(p.name)}</div>
            <div class="list-meta">${escapeHtml(p.url)}</div>
          </div>
          <div class="row-wrap">
            <a class="btn btn-sm btn-primary" href="${escapeHtml(p.url)}">Control →</a>
            <button class="btn btn-sm btn-emerald" data-rev-ip="${escapeHtml(p.ip)}">⇄ Swap</button>
          </div>
        </div>`
        )
        .join("");
      wrap.querySelectorAll("[data-rev-ip]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            const res = await api("/api/peers/reverse-request", {
              method: "POST",
              body: JSON.stringify({ target_ip: btn.dataset.revIp }),
            });
            toast(res.message, "ok");
          } catch (e) { toast(e.message, "err"); }
        });
      });
    } catch (e) {
      wrap.innerHTML = `<div class="empty-state">${escapeHtml(e.message)}</div>`;
    }
  }

  // ---------- System Diagnostics & Direct Fix Links ----------
  async function loadDiagnostics() {
    const wrap = $("#diagList");
    if (!wrap) return;
    try {
      const data = await api("/api/diagnostics");
      wrap.innerHTML = (data.checks || [])
        .map((c) => {
          const btn = c.fix_action
            ? `<button class="btn btn-sm ${c.status === "error" ? "btn-primary" : ""}" data-diag-fix="${escapeHtml(c.fix_action)}">${escapeHtml(c.fix_label || "Fix")}</button>`
            : c.open_target
            ? `<button class="btn btn-sm" data-diag-fix="open_${escapeHtml(c.open_target)}">Open</button>`
            : "";
          return `
        <div class="diag-row">
          <div style="display:flex;align-items:flex-start;gap:10px;flex:1;min-width:0">
            <span class="diag-dot ${escapeHtml(c.status)}" style="margin-top:5px"></span>
            <div style="min-width:0">
              <div class="list-name">${escapeHtml(c.title)}</div>
              <div class="list-meta">${escapeHtml(c.detail)}</div>
            </div>
          </div>
          ${btn}
        </div>`;
        })
        .join("");
      wrap.querySelectorAll("[data-diag-fix]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            const res = await api("/api/diagnostics/fix", {
              method: "POST",
              body: JSON.stringify({ action: btn.dataset.diagFix }),
            });
            toast(res.message, "ok");
            setTimeout(loadDiagnostics, 1500);
          } catch (e) { toast(e.message, "err", 4000); }
        });
      });
    } catch (e) {
      wrap.innerHTML = `<div class="empty-state">${escapeHtml(e.message)}</div>`;
    }
  }

  // ---------- Settings & Security ----------
  async function loadSettings() {
    try {
      const data = await api("/api/settings");
      const s = data.settings;
      state.clientIp = data.client_ip;
      $("#setAuthEnabled").checked = Boolean(s.auth_enabled);
      $("#setIpFilter").checked = Boolean(s.ip_filter_enabled);
      $("#setAllowedIps").value = (s.allowed_ips || []).join("\n");
      $("#setAllowRemote").checked = Boolean(s.allow_remote_control);
      $("#setAutoDelete").checked = Boolean(s.auto_delete_printed);
      $("#setClipAuto").checked = Boolean(s.clipboard_auto_push);
      $("#setDeviceName").value = s.device_name || "";
      $("#setDefaultPrinter").value = s.default_printer || "";
      $("#yourIpNote").textContent = `Your device IP: ${data.client_ip || "unknown"} • Server: ${data.https ? "HTTPS" : "HTTP"} :${data.port}`;
      $("#httpsStatusBadge").textContent = data.https ? "🔒 HTTPS Encrypted" : "HTTP LAN Mode";
      $("#httpsStatusBadge").className = `badge ${data.https ? "badge-ok" : "badge-warn"}`;

      const sessWrap = $("#sessionsList");
      const sessions = data.sessions || [];
      sessWrap.innerHTML = sessions.length
        ? sessions
            .map(
              (sess) => `
          <div class="list-item">
            <div class="list-info">
              <div class="list-name">${escapeHtml(sess.device)}</div>
              <div class="list-meta">${escapeHtml(sess.ip)} • Active ${timeAgo(sess.last_seen)}</div>
            </div>
            <span class="badge badge-ok">Authorized</span>
          </div>`
            )
            .join("")
        : `<div class="empty-state">No active sessions.</div>`;
    } catch (e) {
      toast(e.message, "err");
    }
  }

  function bindSettings() {
    $("#addMyIpBtn").addEventListener("click", () => {
      if (!state.clientIp) return;
      const lines = $("#setAllowedIps").value.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
      if (!lines.includes(state.clientIp)) lines.push(state.clientIp);
      $("#setAllowedIps").value = lines.join("\n");
      toast(`Added ${state.clientIp} to allowlist — hit Save!`, "ok");
    });

    $("#saveSettingsBtn").addEventListener("click", async () => {
      const ips = $("#setAllowedIps").value.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
      try {
        await api("/api/settings", {
          method: "PATCH",
          body: JSON.stringify({
            auth_enabled: $("#setAuthEnabled").checked,
            ip_filter_enabled: $("#setIpFilter").checked,
            allowed_ips: ips,
            allow_remote_control: $("#setAllowRemote").checked,
            auto_delete_printed: $("#setAutoDelete").checked,
            clipboard_auto_push: $("#setClipAuto").checked,
            device_name: $("#setDeviceName").value.trim(),
            default_printer: $("#setDefaultPrinter").value,
          }),
        });
        $("#autoDeleteChk").checked = $("#setAutoDelete").checked;
        toast("Security settings saved!", "ok");
        loadSettings();
      } catch (e) {
        toast(e.message, "err");
      }
    });

    $("#changePinBtn").addEventListener("click", async () => {
      const current_pin = $("#curPinInput").value.trim();
      const new_pin = $("#newPinInput").value.trim();
      try {
        const res = await api("/api/settings/pin", {
          method: "POST",
          body: JSON.stringify({ current_pin, new_pin }),
        });
        state.pinLength = res.pin_length || new_pin.length;
        $("#curPinInput").value = "";
        $("#newPinInput").value = "";
        toast("PIN updated successfully!", "ok");
      } catch (e) {
        toast(e.message, "err");
      }
    });

    $("#refreshDiagBtn").addEventListener("click", loadDiagnostics);

    $("#revokeSessionsBtn").addEventListener("click", async () => {
      const res = await api("/api/sessions/revoke-all", { method: "POST" });
      toast(`Signed out ${res.removed} other device(s)`, "ok");
      loadSettings();
    });
  }

  // ---------- Misc Bindings & Init ----------
  function bindMisc() {
    $("#copyUrlChip").addEventListener("click", async () => {
      const url = state.lanUrls[0] || location.origin;
      const ok = await copyTextSafe(url);
      toast(ok ? `Copied ${url}` : url, ok ? "ok" : "info");
    });

    $("#modalCancelBtn").addEventListener("click", closeConfirm);
    $("#modalOkBtn").addEventListener("click", () => {
      const cb = state.confirmCallback;
      closeConfirm();
      if (cb) cb();
    });
    $("#confirmModal").addEventListener("click", (e) => {
      if (e.target === $("#confirmModal")) closeConfirm();
    });

    document.addEventListener("visibilitychange", () => {
      if (!state.wsScreen || state.wsScreen.readyState !== 1) return;
      state.wsScreen.send(JSON.stringify({
        type: "config",
        paused: document.hidden || state.screenPaused,
      }));
    });
  }

  async function registerServiceWorker() {
    if ("serviceWorker" in navigator) {
      try { await navigator.serviceWorker.register("/sw.js"); } catch (_) {}
    }
  }

  async function boot() {
    initTheme();
    bindAuth();
    bindNav();
    bindPrintStudio();
    bindDropzone();
    bindClipboard();
    bindRemoteControls();
    bindSettings();
    bindMisc();
    registerServiceWorker();

    // Instant QR pairing auto-login (?pair=<ONE_TIME_TOKEN>)
    const params = new URLSearchParams(location.search);
    const pairToken = params.get("pair");
    if (pairToken) {
      try {
        await api("/api/auth/pair", {
          method: "POST",
          body: JSON.stringify({ token: pairToken }),
        });
        // Strip token from URL bar cleanly
        history.replaceState({}, document.title, location.pathname);
        toast("Paired securely via QR code!", "ok");
      } catch (e) {
        history.replaceState({}, document.title, location.pathname);
        toast(e.message, "err", 4500);
      }
    }

    try {
      const st = await api("/api/auth/status");
      state.pinLength = st.pin_length || 6;
      state.clientIp = st.client_ip || "";
      state.lanUrls = st.urls || [];
      $("#lockSubtitle").textContent = `Enter your ${state.pinLength}-digit PIN for ${st.device_name}`;
      if (st.https) $("#lockFooterText").textContent = "Encrypted Local HTTPS • Zero Cloud";

      if (st.authenticated || !st.auth_enabled) {
        showAppShell();
      } else {
        showLockScreen();
      }
    } catch (e) {
      showLockScreen();
      $("#pinError").textContent = "Could not reach local server.";
    }
  }

  boot();
})();
