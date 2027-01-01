(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));

  const state = {
    role: null,
    staffId: "",
    staffName: "",
    allowRemote: false,
    isHostPc: false,
    orgId: "",
    appVersion: "3.2.1",
    installMode: "standalone",
    isMsix: false,
    serverUrl: location.origin,
    lastUpdate: null,
    license: null,
    shopName: "TrayBeam Cafe",
    lang: (localStorage.getItem("lp_lang") === "hi") ? "hi" : "en",
    theme: (localStorage.getItem("lp_theme") === "light") ? "light" : "dark",
    isStaffPortal: /^\/(staff|s)(\/|$)/i.test(location.pathname),
    loginMode: /^\/(staff|s)(\/|$)/i.test(location.pathname) ? "staff" : "owner",
    activeTab: "orders",
    filter: "",
    jobs: [],
    printers: [],
    defaults: null,
    selected: new Set(),
    pvJob: null,
    pvPage: 0,
    prep: { sourceType: "job", itemId: "", filename: "", ext: "", pages: 1, page: 0, pdfPassword: "", stampDataUrl: "" },
  };

  const DASH_I18N = {
    en: {
      nav: {
        orders: "01 ORDERS & QUEUE",
        printers: "02 PRINTERS & ROUTE",
        revenue: "03 REVENUE / LEDGER",
        files: "04 FILE DROPZONE",
        tools: "11 COMPRESS & TOOLS",
        clip: "05 CLIPBOARD BEAM",
        remote: "06 REMOTE PC CTRL",
        poster: "07 QR ACCESS LINKS",
        health: "08 SYSTEM TELEMETRY",
        settings: "09 PRICING & STAFF",
        audit: "10 AUDIT LOG",
      },
      titles: {
        orders: "ORDERS & QUEUE",
        printers: "PRINTERS & ROUTING",
        poster: "QR ACCESS LINKS",
        revenue: "REVENUE & LEDGER",
        remote: "REMOTE PC CONTROL",
        health: "SYSTEM TELEMETRY",
        files: "FILE DROPZONE",
        tools: "COMPRESSOR & IMAGE TOOLS",
        clip: "CLIPBOARD & BEAM",
        settings: "PRICING & STAFF",
        audit: "AUDIT LOG",
      },
      tags: {
        orders: "DISPATCH // REAL-TIME CONTROL LEDGER",
        printers: "HARDWARE // SMART ROUTING MATRIX",
        revenue: "FINANCE // DAILY & MONTHLY LEDGER",
        files: "EXCHANGE // TWO-WAY DROPZONE & STORAGE",
        tools: "WORKBENCH // STANDALONE COMPRESS & IMAGE TOOLS",
        clip: "SYNC // CROSS-PC CLIPBOARD BEAM",
        remote: "CONTROL // AUTHORIZED REMOTE SESSIONS",
        poster: "ACCESS // CUSTOMER & STAFF QR LINKS",
        health: "DIAGNOSTICS // LIVE HOST TELEMETRY",
        settings: "CONFIG // SHOP, PRICING & STAFF ROLES",
        audit: "LOGS // OPERATIONS & UPDATE HISTORY",
      },
      filters: {
        "": "All",
        awaiting_approval: "Awaiting",
        printing: "Printing",
        completed: "Printed",
        unpaid: "Unpaid",
        rejected: "Rejected",
      },
      refresh: "↻ SYNC",
      logout: "[ SIGN OUT ]",
    },
    hi: {
      nav: {
        orders: "01 ऑर्डर व कतार",
        printers: "02 प्रिंटर व रूटिंग",
        revenue: "03 कमाई व रिपोर्ट",
        files: "04 फ़ाइल ड्रॉपज़ोन",
        tools: "11 कंप्रेसर व फ़ाइल टूल",
        clip: "05 क्लिपबोर्ड बीम",
        remote: "06 रिमोट PC कंट्रोल",
        poster: "07 ग्राहक व स्टाफ़ QR",
        health: "08 सिस्टम टेलीमेट्री",
        settings: "09 रेट व स्टाफ़",
        audit: "10 ऑडिट लॉग",
      },
      titles: {
        orders: "ऑर्डर और कतार",
        printers: "प्रिंटर व रूटिंग",
        poster: "QR कनेक्ट लिंक",
        revenue: "कमाई और रिपोर्ट",
        remote: "रिमोट PC कंट्रोल",
        health: "सिस्टम टेलीमेट्री",
        files: "फ़ाइल ड्रॉपज़ोन",
        tools: "कंप्रेसर व इमेज फ़ाइल टूल्स",
        clip: "क्लिपबोर्ड बीम",
        settings: "रेट और स्टाफ़",
        audit: "ऑडिट लॉग",
      },
      tags: {
        orders: "डिस्पैच // लाइव कंट्रोल लेजर",
        printers: "हार्डवेयर // स्मार्ट रूटिंग मैट्रिक्स",
        revenue: "वित्त // दैनिक व मासिक लेजर",
        files: "एक्सचेंज // टू-वे ड्रॉपज़ोन व स्टोरेज",
        tools: "वर्कबेंच // स्टैंडअलोन कंप्रेस व इमेज टूल्स",
        clip: "सिंक // क्रॉस-PC क्लिपबोर्ड बीम",
        remote: "कंट्रोल // अधिकृत रिमोट सेशन",
        poster: "एक्सेस // ग्राहक व स्टाफ़ QR लिंक",
        health: "डायग्नोस्टिक्स // लाइव PC टेलीमेट्री",
        settings: "कॉन्फ़िग // शॉप, रेट व स्टाफ़ रोल",
        audit: "लॉग // ऑपरेशन व अपडेट रिकॉर्ड",
      },
      filters: {
        "": "सभी",
        awaiting_approval: "प्रतीक्षारत",
        printing: "प्रिंटिंग",
        completed: "प्रिंटेड",
        unpaid: "बकाया",
        rejected: "अस्वीकृत",
      },
      refresh: "↻ रीफ़्रेश",
      logout: "[ साइन आउट ]",
    },
  };

  function applyTheme() {
    document.documentElement.setAttribute("data-theme", state.theme);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", state.theme === "light" ? "#E7E5DF" : "#252932");
    if ($("#themeBtn")) {
      $("#themeBtn").textContent = state.theme === "light" ? "LIGHT ● | DARK" : "LIGHT | ● DARK";
    }
  }

  function toggleTheme() {
    state.theme = state.theme === "light" ? "dark" : "light";
    localStorage.setItem("lp_theme", state.theme);
  applyTheme();
  }

  function updateTelemetryStrip() {
    const active = state.jobs.filter((j) => j.status === "awaiting_approval" || j.status === "printing").length;
    if ($("#telQueue")) $("#telQueue").textContent = `${String(active).padStart(2, "0")} ACTIVE`;
    // Update live filter badge counts
    const dict = DASH_I18N[state.lang] || DASH_I18N.en;
    const counts = {
      "": state.jobs.length,
      awaiting_approval: state.jobs.filter((j) => j.status === "awaiting_approval").length,
      printing: state.jobs.filter((j) => j.status === "printing").length,
      completed: state.jobs.filter((j) => j.status === "completed").length,
      unpaid: state.jobs.filter((j) => !j.paid && j.status !== "rejected" && j.status !== "cancelled").length,
      rejected: state.jobs.filter((j) => j.status === "rejected").length,
    };
    $$(".chip[data-filter]").forEach((c) => {
      const k = c.dataset.filter;
      if (k in dict.filters) {
        c.textContent = `${dict.filters[k]} [${String(counts[k] ?? 0).padStart(2, "0")}]`;
      }
    });
  }

  async function refreshStripSummary() {
    try {
      const w = await api("/api/counter/watched-folder");
      if ($("#telWatch")) {
        $("#telWatch").textContent = w.watch_enabled ? "ACTIVE" : "OFF";
        $("#telWatch").classList.toggle("tele-ok", Boolean(w.watch_enabled));
      }
    } catch (_) {}
    if (state.role === "owner") {
      try {
        const { currency: cur, stats } = await api("/api/admin/stats");
        if ($("#telToday")) $("#telToday").textContent = `${cur}${stats.today.total_revenue.toFixed(2)}`;
        if ($("#telSheets")) $("#telSheets").textContent = `${stats.month.bw_sheets} BW / ${stats.month.color_sheets} CLR`;
      } catch (_) {}
    }
  }

  function applyDashLang() {
    const dict = DASH_I18N[state.lang] || DASH_I18N.en;
    document.documentElement.lang = state.lang;
    if ($("#langBtn")) $("#langBtn").textContent = state.lang === "hi" ? "हिं | EN" : "EN | हिं";
    $$(".nbtn[data-tab]").forEach((b) => {
      if (dict.nav[b.dataset.tab]) b.textContent = dict.nav[b.dataset.tab];
    });
    $$(".chip[data-filter]").forEach((c) => {
      const k = c.dataset.filter;
      if (k in dict.filters) c.textContent = dict.filters[k];
    });
    if ($("#refreshBtn")) $("#refreshBtn").textContent = dict.refresh;
    if ($("#logoutBtn")) $("#logoutBtn").textContent = dict.logout;
    if ($("#pageTitle")) $("#pageTitle").textContent = dict.titles[state.activeTab] || "TrayBeam Cafe";
    if ($("#moduleTag") && dict.tags[state.activeTab]) $("#moduleTag").textContent = dict.tags[state.activeTab];
  }

  function esc(s) {
    const d = document.createElement("div");
    d.textContent = s == null ? "" : String(s);
    return d.innerHTML;
  }

  let toastTimer = null;
  function toast(msg) {
    const t = $("#toast");
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.add("hidden"), 3000);
  }

  async function copyText(str) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(str);
        return true;
      }
    } catch (_) {}
    try {
      const ta = document.createElement("textarea");
      ta.value = str;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      return ok;
    } catch (_) {
      return false;
    }
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    if (res.status === 401 && !url.includes("/api/auth/")) {
      showLogin();
      throw new Error("Please sign in.");
    }
    const ct = res.headers.get("content-type") || "";
    const data = ct.includes("json") ? await res.json() : await res.text();
    if (!res.ok) throw new Error(data.detail || `Error (${res.status})`);
    return data;
  }

  function chime() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.connect(gain); gain.connect(ctx.destination);
      osc.frequency.value = 880;
      gain.gain.setValueAtTime(0.08, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.25);
      osc.start(); osc.stop(ctx.currentTime + 0.26);
    } catch (_) {}
  }

  function setLoginMode(mode) {
    state.loginMode = state.isStaffPortal ? "staff" : (mode === "staff" ? "staff" : "owner");
    if ($("#loginModeRow")) $("#loginModeRow").classList.toggle("hidden", state.isStaffPortal);
    if ($("#modeOwnerBtn")) $("#modeOwnerBtn").classList.toggle("active", state.loginMode === "owner");
    if ($("#modeStaffBtn")) $("#modeStaffBtn").classList.toggle("active", state.loginMode === "staff");
    $("#staffIdInput").classList.toggle("hidden", state.loginMode !== "staff");
    if (state.loginMode === "staff") {
      $("#loginPortalTag").textContent = "STAFF COUNTER PORTAL";
      $("#loginHeading").textContent = "Staff Sign-In";
      $("#loginSub").innerHTML = "Enter your <strong>Staff ID</strong> and <strong>PIN</strong>.";
      if ($("#loginBtn")) $("#loginBtn").textContent = "Sign In as Staff";
    } else {
      $("#loginPortalTag").textContent = "OWNER ADMINISTRATION PORTAL";
      $("#loginHeading").textContent = "Owner Counter Login";
      $("#loginSub").innerHTML = "Enter your <strong>Owner PIN</strong> for full shop administration.";
      if ($("#loginBtn")) $("#loginBtn").textContent = "Sign In to Counter";
    }
    $("#loginErr").textContent = "";
  }

  function showLogin(me) {
    if (me && typeof me.is_host_pc === "boolean") state.isHostPc = me.is_host_pc;
    // Never show Owner/Host launcher button on /staff URL!
    if ($("#hostLauncherBtn")) $("#hostLauncherBtn").classList.toggle("hidden", state.isStaffPortal || !state.isHostPc);
    $("#appView").classList.add("hidden");
    $("#loginView").classList.remove("hidden");
    setLoginMode(state.isStaffPortal ? "staff" : state.loginMode);
    if (state.loginMode === "staff") $("#staffIdInput").focus();
    else $("#pinInput").focus();
  }

  function showApp(me) {
    state.role = typeof me === "string" ? me : me.role;
    state.staffId = (typeof me === "object" && me.staff_id) || (state.role === "owner" ? "OWNER" : "STAFF");
    state.staffName = (typeof me === "object" && me.staff_name) || (state.role === "owner" ? "Owner" : "Staff");
    state.allowRemote = typeof me === "object" ? Boolean(me.allow_remote) : state.role === "owner";
    state.isHostPc = typeof me === "object" ? Boolean(me.is_host_pc) : false;
    state.orgId = (typeof me === "object" && me.org_id) || state.orgId || "";
    state.appVersion = (typeof me === "object" && me.app_version) || state.appVersion || "3.2.1";
    state.installMode = (typeof me === "object" && me.install_mode) || "standalone";
    state.isMsix = Boolean(typeof me === "object" && me.is_msix);
    state.serverUrl = (typeof me === "object" && me.server_url) || location.origin;
    if (typeof me === "object" && me.license) applyLicenseState(me.license);

    $("#loginView").classList.add("hidden");
    $("#appView").classList.remove("hidden");
    $("#roleBadge").textContent = state.role === "owner"
      ? "OWNER PROFILE"
      : `STAFF · ${state.staffName} (${state.staffId})`;

    $$(".owner-only").forEach((el) => el.classList.toggle("hidden", state.role !== "owner"));
    $$(".remote-perm").forEach((el) => el.classList.toggle("hidden", !(state.role === "owner" || state.allowRemote)));
    if ($("#shareMyScreenBtn")) $("#shareMyScreenBtn").classList.toggle("hidden", state.role !== "staff");
    if ($("#launcherNavBtn")) $("#launcherNavBtn").classList.toggle("hidden", !state.isHostPc);
    if ($("#profOpenLauncherBtn")) $("#profOpenLauncherBtn").classList.toggle("hidden", !state.isHostPc);
    if ($("#updOpenLauncherBtn")) $("#updOpenLauncherBtn").classList.toggle("hidden", !state.isHostPc);
    if ($("#hostSelfNotice")) $("#hostSelfNotice").classList.toggle("hidden", !state.isHostPc);

    connectWs();
    applyTheme();
    applyDashLang();
    loadJobs();
    refreshStripSummary();
    // Defer heavier secondary loads briefly so dashboard renders instantaneously on login!
    setTimeout(() => {
      loadPrinters();
      if (state.role === "owner") {
        loadPoster();
        loadStaffScreens();
        loadUpdateStatus(false);
      }
    }, 120);
  }

  function switchTab(tab) {
    state.activeTab = tab;
    $$(".tab").forEach((t) => t.classList.toggle("active", t.id === `tab-${tab}`));
    $$(".nbtn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    const dict = DASH_I18N[state.lang] || DASH_I18N.en;
    $("#pageTitle").textContent = dict.titles[tab] || "TrayBeam Cafe";
    if ($("#moduleTag") && dict.tags[tab]) $("#moduleTag").textContent = dict.tags[tab];
    if (tab !== "remote") closeOwnerScreen();
    clearInterval(window._hpTimer);
    if (tab === "orders") loadJobs();
    if (tab === "printers") loadPrinters();
    if (tab === "poster" && state.role === "owner") loadPoster();
    if (tab === "revenue") loadRevenue();
    if (tab === "health" && state.role === "owner") {
      loadHealth();
      window._hpTimer = setInterval(loadHealth, 3500);
    }
    if (tab === "files") { loadExchangeCounter(); loadDropzone(); loadStorage(); loadScannerStatus(); }
    if (tab === "tools") loadToolsWorkbench();
    if (tab === "clip") loadClipboard();
    if (tab === "remote" && state.role === "owner") loadStaffScreens();
    if (tab === "settings" && state.role === "owner") { loadSettings(); loadStaffAccounts(); loadLicenseStatus(); }
    if (tab === "audit" && state.role === "owner") { loadAudit(); loadUpdateStatus(false); }
  }

  function connectWs() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/counter`);
    ws.onopen = () => { $("#wsStatus").textContent = "● Counter Live"; };
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.event === "new_job") {
          chime();
          toast(`New Order #${msg.data.ticket_no} from ${msg.data.customer_name}!`);
        } else if (msg.event === "exchange_update") {
          if (msg.data && msg.data.direction === "to_cafe" && !msg.data.wiped) {
            chime();
            toast(`File from ${msg.data.customer_name}: ${msg.data.filename}`);
          }
          loadExchangeCounter();
          return;
        } else if (msg.event === "quick_collect_update") {
          if (msg.data && msg.data.payment_claimed && !msg.data.paid) {
            chime();
            toast(`PAYMENT CLAIMED: QC #${msg.data.receipt_no} (${msg.data.currency}${Number(msg.data.amount).toFixed(2)}) — check Soundbox!`);
          }
          if ($("#quickCollectModal") && !$("#quickCollectModal").classList.contains("hidden")) loadQuickCollects();
          if (state.activeTab === "revenue") loadRevenue();
          return;
        } else if (msg.event === "staff_screens_changed" && state.role === "owner") {
          renderStaffScreens(msg.data || []);
        } else if (msg.event === "job_update" && msg.data && msg.data.payment_claimed && !msg.data.paid) {
          chime();
          toast(`PAYMENT CLAIMED: Order #${msg.data.ticket_no} (${msg.data.currency}${Number(msg.data.price).toFixed(2)}) — check Soundbox!`);
        }
        loadJobs();
      } catch (_) {}
    };
    ws.onclose = () => {
      $("#wsStatus").textContent = "○ Reconnecting...";
      setTimeout(connectWs, 3000);
    };
  }

  // ---------- Orders ----------
  function updateBatchBtn() {
    const n = state.selected.size;
    const btn = $("#batchPrintBtn");
    btn.classList.toggle("hidden", n === 0);
    btn.textContent = `Print Selected (${n})`;
  }

  async function loadJobs() {
    const data = await api("/api/counter/jobs");
    state.jobs = data.jobs || [];
    state.upiConfigured = Boolean(data.upi_configured);
    const rptBtn = $("#repeatLastBtn");
    if (rptBtn) {
      if (data.last_job) {
        rptBtn.classList.remove("hidden");
        rptBtn.textContent = `↻ Repeat #${data.last_job.ticket_no}`;
        rptBtn.title = `Reprint ${data.last_job.filename} on ${data.last_job.printer_name}`;
      } else {
        rptBtn.classList.add("hidden");
      }
    }
    renderJobs();
    updateTelemetryStrip();
    refreshStripSummary();
  }

  function renderJobs() {
    const wrap = $("#jobsList");
    let list = state.jobs;
    if (state.filter === "unpaid") list = list.filter((j) => !j.paid && j.status !== "rejected" && j.status !== "cancelled");
    else if (state.filter) list = list.filter((j) => j.status === state.filter);

    if (!list.length) {
      wrap.innerHTML = `<div class="empty">NO MATCHING ORDERS IN DISPATCH QUEUE.</div>`;
      return;
    }

    const pOpts = (selected) => state.printers.map((p) =>
      `<option value="${esc(p.name)}" ${p.name === selected ? "selected" : ""}>${esc(p.name)}${p.is_virtual ? " [Virtual]" : ""}</option>`
    ).join("");

    wrap.innerHTML = list.map((j) => {
      const canPrint = !j.wiped && j.status !== "printing";
      const chk = canPrint
        ? `<input type="checkbox" class="jchk" data-id="${esc(j.id)}" ${state.selected.has(j.id) ? "checked" : ""} />`
        : `<span></span>`;
      const pChoice = String(j.payment_choice || "").toLowerCase();
      const approveBtn = (j.status === "awaiting_approval" || j.status === "failed") && !j.wiped
        ? `<button class="btn btn-hot btn-sm" data-approve="${esc(j.id)}">APPROVE →</button>`
        : "";
      const pm = String(j.payment_method || "").toUpperCase();
      const paidBtn = j.paid
        ? `<button class="btn btn-ok btn-sm" data-paid="${esc(j.id)}" data-next="0" data-method="" title="Click to mark unpaid">PAID${pm ? ` · ${pm}` : ""} ✓</button>`
        : (pChoice === "upi"
          ? `<button class="btn btn-ok btn-sm" data-paid="${esc(j.id)}" data-next="1" data-method="upi" title="Verify UPI payment in Soundbox/app">VERIFY UPI ✓</button>`
          : `<button class="btn btn-sm" data-paid="${esc(j.id)}" data-next="1" data-method="cash" title="Mark Cash paid">CASH PAID</button>`);
      const statusBadgeCls = j.status === "completed" ? "b-paid" : (j.status === "awaiting_approval" || j.status === "printing" ? "b-unpaid" : "");
      return `
      <div class="job-card st-${esc(j.status)}">
        ${chk}
        <span class="tk">#${j.ticket_no}</span>
        <div style="min-width:0">
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
            <span class="jname">${esc(j.customer_name)}</span>
            <span class="jmeta">/</span>
            <span class="jname" style="font-weight:500">${esc(j.filename)}</span>
            ${j.pdf_locked ? `<span class="badge b-unpaid">LOCKED</span>` : ""}
          </div>
          <div class="jmeta">${esc(j.status_message || "")}${j.note ? ` · "${esc(j.note)}"` : ""}</div>
        </div>
        <div class="jmeta" style="margin-top:0">
          <div>${j.billable_pages > 0 ? `${j.billable_pages}P × ${j.copies}C` : `LOCKED × ${j.copies}`} · ${j.color_mode.toUpperCase()} · ${esc(j.paper_size)}</div>
          <div>${j.duplex ? "2-SIDED" : "1-SIDED"} · ${j.nup}-UP</div>
          ${approveBtn ? `<select class="select" style="margin-top:5px;padding:3px 6px;min-height:28px;font-size:0.7rem" data-prn="${esc(j.id)}">${pOpts(j.printer_name)}</select>` : ""}
        </div>
        <div class="jprice jprice-edit" data-edit-price="${esc(j.id)}" data-cur-price="${Number(j.price || 0)}" title="Click to edit price live (syncs to customer phone & UPI QR)">
          ${j.price > 0 ? `${esc(j.currency)}${Number(j.price).toFixed(2)}` : `${esc(j.currency || "₹")}0.00`} <span style="font-size:0.7rem;opacity:0.7">✎</span>
        </div>
        <div style="display:flex;flex-direction:column;gap:4px;align-items:flex-start">
          <span class="badge ${statusBadgeCls}">${esc(j.status.replace("_", " "))}</span>
          <span class="badge ${j.paid ? "b-paid" : (j.payment_claimed ? "b-claimed" : "b-unpaid")}">${j.paid ? `PAID${j.payment_method ? ` · ${esc(String(j.payment_method).toUpperCase())}` : ""}` : (pChoice === "upi" ? (j.payment_claimed ? "UPI CLAIMED · VERIFY!" : "UPI · UNPAID") : (pChoice === "cash" ? "CASH · UNPAID" : "UNPAID"))}</span>
        </div>
        <div class="jacts" style="flex-wrap:wrap;gap:5px;align-items:center">
          ${approveBtn}
          <button class="btn btn-sm" data-pv="${esc(j.id)}">VIEW</button>
          ${paidBtn}
          ${!j.wiped ? `<button class="btn btn-sm" data-prep-type="job" data-prep-id="${esc(j.id)}" title="Rotate, filter, sign, compress or OCR">EDIT</button>` : ""}
          <button type="button" class="btn btn-sm" data-jmenu-toggle="${esc(j.id)}" title="More actions">⋯</button>
        </div>
      </div>`;
    }).join("");
    closeJobMenu();
    wrap.querySelectorAll("[data-jmenu-toggle]").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const id = btn.dataset.jmenuToggle;
        if (state.openMenuJobId === id) { closeJobMenu(); return; }
        openJobMenu(btn, id);
      });
    });

    wrap.querySelectorAll(".jchk").forEach((c) => c.addEventListener("change", () => {
      if (c.checked) state.selected.add(c.dataset.id);
      else state.selected.delete(c.dataset.id);
      updateBatchBtn();
    }));
    wrap.querySelectorAll("[data-pv]").forEach((b) => b.addEventListener("click", () => openPreview(b.dataset.pv)));
    wrap.querySelectorAll("[data-rcpt]").forEach((b) => b.addEventListener("click", () => openReceiptModal(b.dataset.rcpt, b.dataset.rcptNo)));
    wrap.querySelectorAll("[data-prep-type]").forEach((b) => b.addEventListener("click", () => openPrep(b.dataset.prepType, b.dataset.prepId)));
    wrap.querySelectorAll("[data-view-type]").forEach((b) => b.addEventListener("click", () => openViewer(b.dataset.viewType, b.dataset.viewId, b.dataset.viewName, 1, false, "color")));
    wrap.querySelectorAll("[data-split]").forEach((b) => b.addEventListener("click", async () => {
      const jid = b.dataset.split;
      const job = state.jobs.find((x) => x.id === jid);
      let pw = "";
      if (job && job.pdf_locked) {
        const entered = prompt(`"${job.filename}" is password-protected.\nEnter password to detect Color vs B&W pages in RAM:`);
        if (entered === null) return;
        pw = entered;
      }
      try {
        const info = await api(`/api/counter/jobs/${jid}/analyze-color`, {
          method: "POST",
          body: JSON.stringify({ pdf_password: pw }),
        });
        const msg =
          `Color/B&W Auto-Analysis (${info.total_pages} pages):\n\n` +
          `• B&W Pages (${info.bw_pages.length}): ${info.bw_range || "none"} → ${info.currency}${info.bw_price.toFixed(2)} (${info.default_bw_printer || "auto"})\n` +
          `• Color Pages (${info.color_pages.length}): ${info.color_range || "none"} → ${info.currency}${info.color_price.toFixed(2)} (${info.default_color_printer || "auto"})\n\n` +
          `Split Total: ${info.currency}${info.split_total.toFixed(2)}\n\nSend split jobs to your default printers now?`;
        if (!confirm(msg)) return;
        const res = await api(`/api/counter/jobs/${jid}/split-print`, {
          method: "POST",
          body: JSON.stringify({ pdf_password: pw }),
        });
        toast(`Split printed! Total: ${res.currency}${res.split_total.toFixed(2)}`);
        loadJobs();
      } catch (e) { toast(e.message); }
    }));
    wrap.querySelectorAll("[data-approve]").forEach((b) => b.addEventListener("click", async () => {
      const jid = b.dataset.approve;
      const sel = wrap.querySelector(`[data-prn="${jid}"]`);
      const job = state.jobs.find((x) => x.id === jid);
      let pdfPassword = "";
      if (job && job.pdf_locked) {
        const entered = prompt(`"${job.filename}" is password-protected.\nEnter password to unlock in RAM & print (or click Cancel and use ↓ Download):`);
        if (entered === null) return;
        pdfPassword = entered;
      }
      try {
        await api(`/api/counter/jobs/${jid}/approve`, {
          method: "POST",
          body: JSON.stringify({ printer_name: sel ? sel.value : "", pdf_password: pdfPassword }),
        });
        toast("Approved & sent to printer!");
        loadJobs();
      } catch (e) {
        toast(e.message);
      }
    }));
    wrap.querySelectorAll("[data-reject]").forEach((b) => b.addEventListener("click", async () => {
      const reason = prompt("Reason for rejecting this order?", "File unreadable or counter busy.");
      if (reason === null) return;
      await api(`/api/counter/jobs/${b.dataset.reject}/reject`, { method: "POST", body: JSON.stringify({ reason }) });
      toast("Order rejected & file wiped.");
      loadJobs();
    }));
    wrap.querySelectorAll("[data-paid]").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/counter/jobs/${b.dataset.paid}/paid`, {
        method: "POST",
        body: JSON.stringify({ paid: b.dataset.next === "1", payment_method: b.dataset.method || "" }),
      });
      loadJobs();
    }));
    // Live inline price override (bargaining / bulk discount -> pushes live to customer phone & UPI QR!)
    wrap.querySelectorAll("[data-edit-price]").forEach((el) => el.addEventListener("click", () => {
      if (el.querySelector("input")) return;
      const jid = el.dataset.editPrice;
      const curVal = Number(el.dataset.curPrice || 0).toFixed(2);
      el.innerHTML = `<div style="display:flex;gap:4px;align-items:center">
        <input type="number" step="0.5" min="0" value="${curVal}" class="input" style="width:74px;padding:3px 6px;min-height:28px;font-size:0.85rem" />
        <button type="button" class="btn btn-hot btn-sm" style="padding:2px 6px;min-height:28px">✓</button>
      </div>`;
      const inp = el.querySelector("input");
      const okBtn = el.querySelector("button");
      inp.focus();
      inp.select();
      const save = async () => {
        const val = parseFloat(inp.value);
        if (!Number.isFinite(val) || val < 0) { loadJobs(); return; }
        try {
          await api(`/api/counter/jobs/${jid}/price`, { method: "POST", body: JSON.stringify({ price: val }) });
          toast(`Price updated to ₹${val.toFixed(2)} — pushed to phone UPI QR!`);
        } catch (e) { toast(e.message); }
        loadJobs();
      };
      okBtn.addEventListener("click", (ev) => { ev.stopPropagation(); save(); });
      inp.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") save();
        else if (ev.key === "Escape") loadJobs();
      });
      inp.addEventListener("click", (ev) => ev.stopPropagation());
    }));
    wrap.querySelectorAll("[data-wipe]").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/counter/jobs/${b.dataset.wipe}/wipe`, { method: "POST" });
      toast("Customer file shredded.");
      loadJobs();
    }));
  }

  // ---------- In-App Counter Poster Modal (Zero external-browser 401 cookie loss!) ----------
  async function openPosterModal() {
    closeJobMenu();
    const modal = $("#posterModal");
    const frame = $("#posterFrame");
    if (!modal || !frame) return;
    frame.srcdoc = `<body style="font-family:Segoe UI,sans-serif;padding:28px;color:#333">Generating TrayBeam Counter Poster...</body>`;
    modal.classList.remove("hidden");
    try {
      const res = await fetch("/api/counter/poster", { credentials: "same-origin" });
      if (!res.ok) throw new Error(`Could not load poster (${res.status}). Sign in as Owner first.`);
      frame.srcdoc = await res.text();
    } catch (e) {
      frame.srcdoc = `<body style="font-family:Segoe UI,sans-serif;padding:28px;color:#b91c1c">${esc(e.message)}</body>`;
      toast(e.message);
    }
  }
  if ($("#openPosterBtn")) $("#openPosterBtn").addEventListener("click", openPosterModal);
  if ($("#posterCloseBtn")) $("#posterCloseBtn").addEventListener("click", () => $("#posterModal").classList.add("hidden"));
  if ($("#posterPrintBtn")) $("#posterPrintBtn").addEventListener("click", () => {
    const frame = $("#posterFrame");
    if (frame && frame.contentWindow) { frame.contentWindow.focus(); frame.contentWindow.print(); }
  });

  // ---------- In-App Receipt Modal (Zero external-browser 401 cookie loss!) ----------
  async function openReceiptModal(jobId, ticketNo) {
    closeJobMenu();
    const modal = $("#receiptModal");
    const frame = $("#rcptFrame");
    if (!modal || !frame) return;
    if ($("#rcptTitle")) $("#rcptTitle").textContent = `Receipt #${ticketNo || ""}`;
    frame.srcdoc = `<body style="font-family:Segoe UI,sans-serif;padding:24px;color:#333">Loading receipt...</body>`;
    modal.classList.remove("hidden");
    try {
      const res = await fetch(`/api/counter/receipt/${encodeURIComponent(jobId)}`, { credentials: "same-origin" });
      if (!res.ok) throw new Error(`Could not load receipt (${res.status}).`);
      frame.srcdoc = await res.text();
    } catch (e) {
      frame.srcdoc = `<body style="font-family:Segoe UI,sans-serif;padding:24px;color:#b91c1c">${esc(e.message)}</body>`;
      toast(e.message);
    }
  }
  if ($("#rcptCloseBtn")) $("#rcptCloseBtn").addEventListener("click", () => $("#receiptModal").classList.add("hidden"));
  if ($("#rcptPrintBtn")) $("#rcptPrintBtn").addEventListener("click", () => {
    const frame = $("#rcptFrame");
    if (frame && frame.contentWindow) { frame.contentWindow.focus(); frame.contentWindow.print(); }
  });

  // ---------- Bulletproof Fixed-Position 3-Dot Menu Portal (Zero clipping, zero transparency, never over modals) ----------
  state.openMenuJobId = "";
  function closeJobMenu() {
    state.openMenuJobId = "";
    const portal = $("#jmenuPortal");
    if (portal) { portal.classList.add("hidden"); portal.innerHTML = ""; }
  }
  function openJobMenu(btn, jobId) {
    const portal = $("#jmenuPortal");
    const j = state.jobs.find((x) => x.id === jobId);
    if (!portal || !j) return;
    const pChoice = String(j.payment_choice || "").toLowerCase();
    const items = [
      !j.wiped && !j.paid && pChoice !== "upi" ? `<button type="button" class="jmenu-item" data-jm-paid="${esc(j.id)}" data-jm-method="upi">Mark UPI Paid</button>` : "",
      !j.wiped && !j.paid && pChoice === "upi" ? `<button type="button" class="jmenu-item" data-jm-paid="${esc(j.id)}" data-jm-method="cash">Mark Cash Paid</button>` : "",
      !j.wiped && j.ext === ".pdf" ? `<button type="button" class="jmenu-item" data-jm-split="${esc(j.id)}">Split Color / B&amp;W</button>` : "",
      !j.wiped ? `<a class="jmenu-item" href="/api/counter/jobs/${esc(j.id)}/download" download>Download File</a>` : "",
      `<button type="button" class="jmenu-item" data-jm-rcpt="${esc(j.id)}" data-jm-no="${esc(j.ticket_no)}">View Receipt</button>`,
      j.status === "awaiting_approval" ? `<button type="button" class="jmenu-item danger" data-jm-rej="${esc(j.id)}">Reject Order</button>` : "",
      !j.wiped ? `<button type="button" class="jmenu-item danger" data-jm-wipe="${esc(j.id)}">Shred File</button>` : `<span class="jmenu-item" style="opacity:0.5;cursor:default">File Wiped</span>`,
    ].filter(Boolean).join("");
    portal.innerHTML = items;
    portal.classList.remove("hidden");
    portal.style.visibility = "hidden";
    const rect = btn.getBoundingClientRect();
    const mh = portal.offsetHeight || 180;
    const mw = portal.offsetWidth || 184;
    const rightPx = Math.max(8, window.innerWidth - rect.right);
    const leftPx = Math.max(8, Math.min(window.innerWidth - mw - 8, window.innerWidth - rightPx - mw));
    const showAbove = rect.bottom + mh + 10 > window.innerHeight && rect.top > mh + 10;
    portal.style.left = `${leftPx}px`;
    portal.style.top = showAbove ? `${Math.max(8, rect.top - mh - 6)}px` : `${rect.bottom + 6}px`;
    portal.style.visibility = "visible";
    state.openMenuJobId = jobId;

    portal.querySelectorAll("[data-jm-paid]").forEach((b) => b.addEventListener("click", async () => {
      closeJobMenu();
      await api(`/api/counter/jobs/${b.dataset.jmPaid}/paid`, { method: "POST", body: JSON.stringify({ paid: true, payment_method: b.dataset.jmMethod || "cash" }) });
      loadJobs();
    }));
    portal.querySelectorAll("[data-jm-split]").forEach((b) => b.addEventListener("click", () => {
      const id = b.dataset.jmSplit;
      closeJobMenu();
      const job = state.jobs.find((x) => x.id === id);
      if (!job) return;
      (async () => {
        let pw = "";
        if (job.pdf_locked) {
          const entered = prompt(`"${job.filename}" is password-protected.\nEnter password to detect Color vs B&W pages in RAM:`);
          if (entered === null) return;
          pw = entered;
        }
        try {
          const info = await api(`/api/counter/jobs/${id}/analyze-color`, { method: "POST", body: JSON.stringify({ pdf_password: pw }) });
          const msg = `Color/B&W Auto-Analysis (${info.total_pages} pages):\n\n• B&W Pages (${info.bw_pages.length}): ${info.bw_range || "none"} → ${info.currency}${info.bw_price.toFixed(2)}\n• Color Pages (${info.color_pages.length}): ${info.color_range || "none"} → ${info.currency}${info.color_price.toFixed(2)}\n\nSplit Total: ${info.currency}${info.split_total.toFixed(2)}\n\nSend split jobs to your default printers now?`;
          if (!confirm(msg)) return;
          const res = await api(`/api/counter/jobs/${id}/split-print`, { method: "POST", body: JSON.stringify({ pdf_password: pw }) });
          toast(`Split printed! Total: ${res.currency}${res.split_total.toFixed(2)}`);
          loadJobs();
        } catch (e) { toast(e.message); }
      })();
    }));
    portal.querySelectorAll("a.jmenu-item").forEach((a) => a.addEventListener("click", () => setTimeout(closeJobMenu, 50)));
    portal.querySelectorAll("[data-jm-rcpt]").forEach((b) => b.addEventListener("click", () => { closeJobMenu(); openReceiptModal(b.dataset.jmRcpt, b.dataset.jmNo); }));
    portal.querySelectorAll("[data-jm-rej]").forEach((b) => b.addEventListener("click", async () => {
      const id = b.dataset.jmRej;
      closeJobMenu();
      const reason = prompt("Reason for rejecting this order?", "File unreadable or counter busy.");
      if (reason === null) return;
      await api(`/api/counter/jobs/${id}/reject`, { method: "POST", body: JSON.stringify({ reason }) });
      toast("Order rejected & file wiped.");
      loadJobs();
    }));
    portal.querySelectorAll("[data-jm-wipe]").forEach((b) => b.addEventListener("click", async () => {
      const id = b.dataset.jmWipe;
      closeJobMenu();
      await api(`/api/counter/jobs/${id}/wipe`, { method: "POST" });
      toast("Customer file shredded.");
      loadJobs();
    }));
  }
  const _jmPortal = $("#jmenuPortal");
  if (_jmPortal) _jmPortal.addEventListener("click", (e) => e.stopPropagation());
  document.addEventListener("click", closeJobMenu);
  window.addEventListener("scroll", closeJobMenu, true);
  window.addEventListener("resize", closeJobMenu);
  window.addEventListener("keydown", (e) => { if (e.key === "Escape") closeJobMenu(); });

  // ---------- Large 85vw×85vh Lightbox Viewer + Interactive Crop-to-A4 Placement Canvas ----------
  const PAPER_MM = {
    A4: [210, 297],
    A3: [297, 420],
    LETTER: [215.9, 279.4],
    LEGAL: [215.9, 355.6],
  };

  state.viewer = {
    sourceType: "job",
    itemId: "",
    title: "",
    pages: 1,
    page: 0,
    zoom: 1.0,
    rotate: 0,
    mode: "view", // view | crop | layout
    crop: null, // {x0, y0, x1, y1} normalized 0..1 on current rotated image
    aspect: "free", // free | id | full
    locked: false,
    colorMode: "color",
    paperSize: "A4",
    orientation: "portrait",
    marginMm: 5,
    cutBorder: false,
    cropDataUrl: "",
    cropAspect: 1.586,
    place: { x: 0.05, y: 0.05, w: 0.90, h: 0.50 }, // normalized on virtual sheet
    scalePct: 100,
    basePlace: { w: 0.45, h: 0.30 },
  };

  function _sheetMm() {
    const base = PAPER_MM[state.viewer.paperSize] || PAPER_MM.A4;
    return state.viewer.orientation === "landscape" ? [base[1], base[0]] : [base[0], base[1]];
  }

  function setViewerMode(mode) {
    const v = state.viewer;
    v.mode = mode;
    document.querySelectorAll(".pv-mtab").forEach((b) => b.classList.toggle("active", b.dataset.pvmode === mode));
    const isLayout = mode === "layout";
    $("#pvViewPane").classList.toggle("hidden", isLayout);
    $("#pvLayoutPane").classList.toggle("hidden", !isLayout);
    $("#pvCropBar").classList.toggle("hidden", mode !== "crop");
    $("#pvViewActions").classList.toggle("hidden", mode !== "view");
    const rect = $("#pvCropRect");
    if (rect) rect.style.display = mode === "crop" && v.crop ? "block" : "none";
    if ($("#pvHintText")) {
      $("#pvHintText").innerHTML = mode === "crop"
        ? "Drag to draw a crop box or pull any <strong>orange corner handle</strong> to resize. Then click <strong>Confirm Crop &amp; Arrange →</strong>."
        : "Use Zoom / Rotate to inspect fine ID details, or click <strong>Crop &amp; Arrange</strong> to place any cutout on an A4 sheet.";
    }
    if (mode === "crop") {
      if (!v.crop) v.crop = { x0: 0.08, y0: 0.12, x1: 0.92, y1: 0.80 };
      updateCropOverlay();
    }
    if (mode === "layout") {
      buildCropPreviewAndEnterLayout();
    }
  }

  function updateCropOverlay() {
    const v = state.viewer;
    const rect = $("#pvCropRect");
    const img = $("#pvImg");
    const badge = $("#pvCropBadge");
    if (!rect || !img) return;
    const c = v.crop;
    if (!c) {
      rect.style.display = "none";
      if (badge) badge.classList.add("hidden");
      return;
    }
    const iw = img.clientWidth || 1;
    const ih = img.clientHeight || 1;
    if (v.mode === "crop") rect.style.display = "block";
    else rect.style.display = "none";
    rect.style.left = `${c.x0 * iw}px`;
    rect.style.top = `${c.y0 * ih}px`;
    rect.style.width = `${(c.x1 - c.x0) * iw}px`;
    rect.style.height = `${(c.y1 - c.y0) * ih}px`;
    if (badge) {
      badge.textContent = `Crop: ${Math.round((c.x1 - c.x0) * 100)}% × ${Math.round((c.y1 - c.y0) * 100)}%`;
      badge.classList.remove("hidden");
    }
  }

  function applyPvZoom() {
    const v = state.viewer;
    const img = $("#pvImg");
    if (!img) return;
    if (Math.abs(v.zoom - 1.0) < 0.01) {
      img.style.width = "";
      img.style.maxWidth = "100%";
    } else {
      img.style.maxWidth = "none";
      const baseW = Math.max(420, ($("#pvStage") ? $("#pvStage").clientWidth - 48 : 800));
      img.style.width = `${Math.round(baseW * v.zoom)}px`;
    }
    if ($("#pvZoomLbl")) $("#pvZoomLbl").textContent = `${Math.round(v.zoom * 100)}%`;
    setTimeout(updateCropOverlay, 25);
  }

  function renderPvPage(resetCrop = true) {
    const v = state.viewer;
    if (!v.itemId) return;
    if (resetCrop) {
      v.crop = null;
      if ($("#pvCropBadge")) $("#pvCropBadge").classList.add("hidden");
    }
    const img = $("#pvImg");
    const wrap = $("#pvCanvasWrap");
    const statusBox = $("#pvStatusBox");
    const spinner = $("#pvSpinner");
    const statusTxt = $("#pvStatusText");
    if (statusBox) statusBox.classList.remove("hidden");
    if (spinner) spinner.style.display = "block";
    if (statusTxt) statusTxt.textContent = `Rendering page ${v.page + 1}...`;
    if (wrap) wrap.classList.add("hidden");

    const url = `/api/counter/viewer/page/${encodeURIComponent(v.sourceType)}/${encodeURIComponent(v.itemId)}?page=${v.page}&max_width=2000&rotate=${v.rotate}&format=json&t=${Date.now()}`;
    api(url).then((data) => {
      if (state.viewer.itemId !== v.itemId || state.viewer.page !== v.page || state.viewer.rotate !== v.rotate) return;
      if (!data || !data.data_url) throw new Error("Server returned empty page image.");
      v.currentPageDataUrl = data.data_url;
      img.onload = () => {
        if (statusBox) statusBox.classList.add("hidden");
        if (wrap) wrap.classList.remove("hidden");
        applyPvZoom();
        if (v.mode === "crop" && !v.crop) v.crop = { x0: 0.08, y0: 0.12, x1: 0.92, y1: 0.80 };
        updateCropOverlay();
      };
      img.onerror = () => {
        if (spinner) spinner.style.display = "none";
        if (statusTxt) statusTxt.textContent = "Could not decode page bitmap. Try rotating or reopening the file.";
      };
      img.src = data.data_url;
    }).catch((err) => {
      if (spinner) spinner.style.display = "none";
      if (statusTxt) statusTxt.textContent = err.message || "Preview unavailable (file may be wiped or locked).";
      if (err && /password|locked/i.test(err.message || "") && $("#pvPassRow")) {
        $("#pvPassRow").classList.remove("hidden");
      }
    });

    $("#pvPageLbl").textContent = `Page ${v.page + 1} of ${Math.max(1, v.pages)}`;
    $("#pvPrev").disabled = v.page <= 0;
    $("#pvNext").disabled = v.page >= Math.max(1, v.pages) - 1;
    if ($("#pvPrintFullBtn")) {
      $("#pvPrintFullBtn").textContent = v.sourceType === "job" ? "🖨 Print & Approve" : "🖨 Print Page";
    }
  }

  function renderVirtualSheet() {
    const v = state.viewer;
    const stage = $("#pvSheetStage");
    const sheet = $("#pvSheet");
    const box = $("#pvPlacedBox");
    const mg = $("#pvMarginGuide");
    const dimLbl = $("#pvDimReadout");
    if (!stage || !sheet || !box) return;
    const [swMm, shMm] = _sheetMm();
    const maxW = Math.max(180, stage.clientWidth - 40);
    const maxH = Math.max(220, stage.clientHeight - 66);
    const scale = Math.min(maxW / swMm, maxH / shMm);
    const pxW = Math.round(swMm * scale);
    const pxH = Math.round(shMm * scale);
    sheet.style.width = `${pxW}px`;
    sheet.style.height = `${pxH}px`;

    // Safe margin guide
    const mx = (v.marginMm / swMm) * pxW;
    const my = (v.marginMm / shMm) * pxH;
    if (mg) {
      mg.style.display = v.marginMm > 0 ? "block" : "none";
      mg.style.left = `${mx}px`;
      mg.style.top = `${my}px`;
      mg.style.width = `${Math.max(0, pxW - 2 * mx)}px`;
      mg.style.height = `${Math.max(0, pxH - 2 * my)}px`;
    }

    // Clamp placed rect inside sheet
    v.place.w = Math.max(0.05, Math.min(1.0, v.place.w));
    v.place.h = Math.max(0.05, Math.min(1.0, v.place.h));
    v.place.x = Math.max(0.0, Math.min(1.0 - v.place.w, v.place.x));
    v.place.y = Math.max(0.0, Math.min(1.0 - v.place.h, v.place.y));

    box.style.left = `${v.place.x * pxW}px`;
    box.style.top = `${v.place.y * pxH}px`;
    box.style.width = `${v.place.w * pxW}px`;
    box.style.height = `${v.place.h * pxH}px`;
    box.classList.toggle("cut-border", Boolean(v.cutBorder));

    const curWm = (v.place.w * swMm).toFixed(1);
    const curHm = (v.place.h * shMm).toFixed(1);
    if (dimLbl) {
      dimLbl.textContent = `${v.paperSize} ${v.orientation.toUpperCase()} · ${curWm} × ${curHm} mm (${(curWm / 10).toFixed(2)} × ${(curHm / 10).toFixed(2)} cm)`;
    }
    if ($("#plScalePct")) $("#plScalePct").textContent = `${Math.round(v.scalePct)}%`;
    if ($("#plScaleSlider")) $("#plScaleSlider").value = String(Math.round(Math.max(10, Math.min(250, v.scalePct))));
  }

  function applySnapPreset(preset) {
    const v = state.viewer;
    const [swMm, shMm] = _sheetMm();
    const mx = v.marginMm / swMm;
    const my = v.marginMm / shMm;
    const availW = 1.0 - 2 * mx;
    const availH = 1.0 - 2 * my;
    const asp = Math.max(0.15, v.cropAspect || 1.0);
    const sheetAsp = swMm / shMm;

    const fitBox = (maxW, maxH) => {
      // w_norm / h_norm * sheetAsp = asp  =>  w_norm = h_norm * (asp / sheetAsp)
      const normAsp = asp / sheetAsp;
      let w = maxW;
      let h = w / normAsp;
      if (h > maxH) { h = maxH; w = h * normAsp; }
      return { w, h };
    };

    if (preset === "id_top") {
      // Standard Aadhaar/PAN ISO ID-1 card size: 85.6mm x 54mm placed cleanly at top-center!
      v.place.w = Math.min(availW, 85.6 / swMm);
      v.place.h = Math.min(availH, (v.place.w * swMm / asp) / shMm);
      v.place.x = (1.0 - v.place.w) / 2;
      v.place.y = my + 0.03;
    } else if (preset === "tl") {
      const f = fitBox(availW * 0.55, availH * 0.5);
      v.place = { x: mx, y: my, w: f.w, h: f.h };
    } else if (preset === "tc") {
      const f = fitBox(availW * 0.85, availH * 0.48);
      v.place = { x: (1.0 - f.w) / 2, y: my, w: f.w, h: f.h };
    } else if (preset === "c") {
      const f = fitBox(availW, availH);
      v.place = { x: (1.0 - f.w) / 2, y: (1.0 - f.h) / 2, w: f.w, h: f.h };
    } else if (preset === "th") {
      const f = fitBox(availW, availH * 0.48);
      v.place = { x: (1.0 - f.w) / 2, y: my, w: f.w, h: f.h };
    } else if (preset === "bh") {
      const f = fitBox(availW, availH * 0.48);
      v.place = { x: (1.0 - f.w) / 2, y: 1.0 - my - f.h, w: f.w, h: f.h };
    } else if (preset === "fitw") {
      const normAsp = asp / sheetAsp;
      let w = availW;
      let h = w / normAsp;
      if (h > availH) { h = availH; w = h * normAsp; }
      v.place.w = w; v.place.h = h;
      v.place.x = (1.0 - w) / 2;
      v.place.y = Math.min(v.place.y, 1.0 - my - h);
    } else if (preset === "orig") {
      // Natural proportion fitted softly to 65% of safe width as sensible 100% baseline
      v.place.w = Math.min(availW, v.basePlace.w);
      v.place.h = Math.min(availH, v.basePlace.h);
      v.scalePct = 100;
      v.place.x = Math.min(v.place.x, 1.0 - v.place.w);
      v.place.y = Math.min(v.place.y, 1.0 - v.place.h);
      renderVirtualSheet();
      return;
    }
    v.scalePct = Math.max(10, Math.min(250, (v.place.w / Math.max(0.05, v.basePlace.w)) * 100));
    renderVirtualSheet();
  }

  function buildCropPreviewAndEnterLayout() {
    const v = state.viewer;
    const img = $("#pvImg");
    const placedImg = $("#pvPlacedImg");
    if (!img || !img.naturalWidth || !placedImg) return;
    const c = v.crop || { x0: 0, y0: 0, x1: 1, y1: 1 };
    const sx = Math.floor(c.x0 * img.naturalWidth);
    const sy = Math.floor(c.y0 * img.naturalHeight);
    const sw = Math.max(10, Math.floor((c.x1 - c.x0) * img.naturalWidth));
    const sh = Math.max(10, Math.floor((c.y1 - c.y0) * img.naturalHeight));
    const cv = document.createElement("canvas");
    cv.width = sw;
    cv.height = sh;
    cv.getContext("2d").drawImage(img, sx, sy, sw, sh, 0, 0, sw, sh);
    v.cropDataUrl = cv.toDataURL("image/png");
    v.cropAspect = sw / sh;
    placedImg.src = v.cropDataUrl;

    // Populate printers dropdown cleanly
    const pSel = $("#plPrinterSel");
    if (pSel) {
      pSel.innerHTML = state.printers.map((p) =>
        `<option value="${esc(p.name)}">${esc(p.name)}${p.is_virtual ? " [Virtual]" : ""}</option>`
      ).join("") || `<option value="">Default Windows Printer</option>`;
      const defP = v.colorMode === "color"
        ? (state.defaults && state.defaults.default_printer_color)
        : (state.defaults && state.defaults.default_printer_bw);
      if (defP && state.printers.some((p) => p.name === defP)) pSel.value = defP;
    }
    if ($("#plColorSel")) $("#plColorSel").value = v.colorMode === "bw" ? "bw" : "color";
    if ($("#plPaperSel")) $("#plPaperSel").value = v.paperSize;
    if ($("#plOrientSel")) $("#plOrientSel").value = v.orientation;
    if ($("#plMarginSel")) $("#plMarginSel").value = String(v.marginMm);
    if ($("#plCutBorder")) $("#plCutBorder").checked = Boolean(v.cutBorder);

    const [swMm, shMm] = _sheetMm();
    const mx = v.marginMm / swMm;
    const my = v.marginMm / shMm;
    const sheetAsp = swMm / shMm;
    const normAsp = v.cropAspect / sheetAsp;
    let bw = 1.0 - 2 * mx;
    let bh = bw / normAsp;
    if (bh > 1.0 - 2 * my) { bh = 1.0 - 2 * my; bw = bh * normAsp; }
    v.basePlace = { w: bw, h: bh };
    v.scalePct = 100;
    v.place = { x: (1.0 - bw) / 2, y: (1.0 - bh) / 2, w: bw, h: bh };
    setTimeout(renderVirtualSheet, 20);
  }

  async function openViewer(sourceType, itemId, title, totalPages = 1, locked = false, colorMode = "color") {
    closeJobMenu();
    state.viewer = {
      sourceType, itemId, title,
      pages: Math.max(1, totalPages || 1),
      page: 0, zoom: 1.0, rotate: 0, mode: "view",
      crop: null, aspect: "free", locked: Boolean(locked),
      colorMode: colorMode || "color",
      paperSize: "A4", orientation: "portrait", marginMm: 5, cutBorder: false,
      cropDataUrl: "", cropAspect: 1.586,
      place: { x: 0.05, y: 0.05, w: 0.90, h: 0.50 },
      scalePct: 100, basePlace: { w: 0.90, h: 0.50 },
    };
    $("#pvTitle").textContent = title || itemId;
    if ($("#pvPassRow")) $("#pvPassRow").classList.toggle("hidden", !locked);
    if ($("#pvPdfPass")) $("#pvPdfPass").value = "";
    $("#previewModal").classList.remove("hidden");
    setViewerMode("view");
    renderPvPage(true);
    try {
      const info = await api("/api/counter/prep/info", {
        method: "POST",
        body: JSON.stringify({ source_type: sourceType, item_id: itemId }),
      });
      if (state.viewer.itemId === itemId) {
        const isLocked = info.ext === ".pdf" && (info.pages || 0) <= 0;
        state.viewer.locked = isLocked;
        state.viewer.pages = Math.max(1, info.pages || 1);
        if ($("#pvPassRow")) $("#pvPassRow").classList.toggle("hidden", !isLocked);
        $("#pvPageLbl").textContent = `Page ${state.viewer.page + 1} of ${state.viewer.pages}`;
        $("#pvPrev").disabled = state.viewer.page <= 0;
        $("#pvNext").disabled = state.viewer.page >= state.viewer.pages - 1;
      }
    } catch (_) {}
  }

  function openPreview(jobId) {
    const job = state.jobs.find((j) => j.id === jobId);
    if (!job) return;
    state.pvJob = job;
    openViewer("job", job.id, `#${job.ticket_no} — ${job.filename}`, job.total_pages || 1, Boolean(job.pdf_locked), job.color_mode || "color");
  }

  // Bind all 3-mode viewer, crop-resize & virtual A4 drag/resize handlers once
  (function initViewerControls() {
    document.querySelectorAll(".pv-mtab").forEach((b) => b.addEventListener("click", () => setViewerMode(b.dataset.pvmode)));
    if ($("#pvGoCropBtn")) $("#pvGoCropBtn").addEventListener("click", () => setViewerMode("crop"));
    if ($("#pvConfirmCropBtn")) $("#pvConfirmCropBtn").addEventListener("click", () => setViewerMode("layout"));
    if ($("#plBackCropBtn")) $("#plBackCropBtn").addEventListener("click", () => setViewerMode("crop"));

    // Page & Zoom & Rotate
    if ($("#pvPrev")) $("#pvPrev").addEventListener("click", () => { if (state.viewer.page > 0) { state.viewer.page--; renderPvPage(true); } });
    if ($("#pvNext")) $("#pvNext").addEventListener("click", () => { if (state.viewer.page < state.viewer.pages - 1) { state.viewer.page++; renderPvPage(true); } });
    if ($("#pvZoomIn")) $("#pvZoomIn").addEventListener("click", () => { state.viewer.zoom = Math.min(2.5, state.viewer.zoom + 0.25); applyPvZoom(); });
    if ($("#pvZoomOut")) $("#pvZoomOut").addEventListener("click", () => { state.viewer.zoom = Math.max(0.5, state.viewer.zoom - 0.25); applyPvZoom(); });
    if ($("#pvZoomFit")) $("#pvZoomFit").addEventListener("click", () => { state.viewer.zoom = 1.0; applyPvZoom(); });
    if ($("#pvRotL")) $("#pvRotL").addEventListener("click", () => { state.viewer.rotate = (state.viewer.rotate + 270) % 360; renderPvPage(true); });
    if ($("#pvRotR")) $("#pvRotR").addEventListener("click", () => { state.viewer.rotate = (state.viewer.rotate + 90) % 360; renderPvPage(true); });
    if ($("#pvOpenEdit")) $("#pvOpenEdit").addEventListener("click", () => {
      const v = state.viewer;
      $("#previewModal").classList.add("hidden");
      openPrep(v.sourceType, v.itemId);
    });
    if ($("#pvUnlockBtn")) $("#pvUnlockBtn").addEventListener("click", async () => {
      const v = state.viewer;
      const pw = ($("#pvPdfPass") && $("#pvPdfPass").value) || "";
      if (!pw) return toast("Enter the PDF password first.");
      try {
        const res = await api("/api/counter/viewer/unlock", { method: "POST", body: JSON.stringify({ source_type: v.sourceType, item_id: v.itemId, password: pw }) });
        v.pages = Math.max(1, res.pages || 1);
        v.locked = false;
        if ($("#pvPassRow")) $("#pvPassRow").classList.add("hidden");
        toast("Unlocked in RAM (file stays locked on download!).");
        renderPvPage(true);
      } catch (e) { toast(e.message); }
    });

    // Crop aspect presets
    if ($("#pvAspectSel")) $("#pvAspectSel").addEventListener("change", () => {
      const val = $("#pvAspectSel").value;
      state.viewer.aspect = val;
      if (val === "full") {
        state.viewer.crop = { x0: 0, y0: 0, x1: 1, y1: 1 };
      } else if (val === "id") {
        const img = $("#pvImg");
        const iAsp = img && img.naturalHeight ? img.naturalWidth / img.naturalHeight : 0.707;
        const targetNormH = Math.min(0.6, (0.72 * iAsp) / 1.586);
        const w = 0.72;
        state.viewer.crop = { x0: (1 - w) / 2, y0: (1 - targetNormH) / 2, x1: (1 + w) / 2, y1: (1 + targetNormH) / 2 };
      }
      updateCropOverlay();
    });
    if ($("#pvClearCrop")) $("#pvClearCrop").addEventListener("click", () => {
      state.viewer.crop = { x0: 0.08, y0: 0.12, x1: 0.92, y1: 0.80 };
      updateCropOverlay();
    });

    // Crop box drag + draw + 4 corner resize handles
    const wrap = $("#pvCanvasWrap");
    const img = $("#pvImg");
    const rect = $("#pvCropRect");
    if (wrap && img && rect) {
      let mode = "", sx = 0, sy = 0, orig = null;
      const clamp01 = (n) => Math.max(0, Math.min(1, n));
      wrap.addEventListener("pointerdown", (e) => {
        if (state.viewer.mode !== "crop" || e.button !== 0) return;
        const r = img.getBoundingClientRect();
        if (!r.width || !r.height) return;
        const px = clamp01((e.clientX - r.left) / r.width);
        const py = clamp01((e.clientY - r.top) / r.height);
        const hEl = e.target.closest(".pv-handle");
        if (hEl && state.viewer.crop) {
          mode = hEl.dataset.h;
          orig = { ...state.viewer.crop };
        } else if (e.target === rect && state.viewer.crop) {
          mode = "move";
          orig = { ...state.viewer.crop };
        } else {
          mode = "draw";
          state.viewer.crop = { x0: px, y0: py, x1: px, y1: py };
        }
        sx = px; sy = py;
        wrap.setPointerCapture(e.pointerId);
        e.preventDefault();
      });
      wrap.addEventListener("pointermove", (e) => {
        if (!mode) return;
        const r = img.getBoundingClientRect();
        const ex = clamp01((e.clientX - r.left) / r.width);
        const ey = clamp01((e.clientY - r.top) / r.height);
        if (mode === "draw") {
          state.viewer.crop = { x0: Math.min(sx, ex), y0: Math.min(sy, ey), x1: Math.max(sx, ex), y1: Math.max(sy, ey) };
        } else if (mode === "move" && orig) {
          const w = orig.x1 - orig.x0, h = orig.y1 - orig.y0;
          const nx = Math.max(0, Math.min(1 - w, orig.x0 + (ex - sx)));
          const ny = Math.max(0, Math.min(1 - h, orig.y0 + (ey - sy)));
          state.viewer.crop = { x0: nx, y0: ny, x1: nx + w, y1: ny + h };
        } else if (orig) {
          let { x0, y0, x1, y1 } = orig;
          if (mode.includes("w")) x0 = Math.min(x1 - 0.04, ex);
          if (mode.includes("e")) x1 = Math.max(x0 + 0.04, ex);
          if (mode.includes("n")) y0 = Math.min(y1 - 0.04, ey);
          if (mode.includes("s")) y1 = Math.max(y0 + 0.04, ey);
          state.viewer.crop = { x0: clamp01(x0), y0: clamp01(y0), x1: clamp01(x1), y1: clamp01(y1) };
        }
        updateCropOverlay();
      });
      wrap.addEventListener("pointerup", () => {
        if (!mode) return;
        mode = "";
        const c = state.viewer.crop;
        if (!c || (c.x1 - c.x0) < 0.03 || (c.y1 - c.y0) < 0.03) {
          state.viewer.crop = { x0: 0, y0: 0, x1: 1, y1: 1 };
        }
        updateCropOverlay();
      });
    }

    // Virtual A4 Sheet drag + corner resize
    const pBox = $("#pvPlacedBox");
    const pRes = $("#pvPlaceResize");
    const sheet = $("#pvSheet");
    if (pBox && pRes && sheet) {
      let pm = "", sx = 0, sy = 0, oPlace = null;
      pBox.addEventListener("pointerdown", (e) => {
        if (e.button !== 0) return;
        pm = e.target === pRes ? "resize" : "move";
        sx = e.clientX; sy = e.clientY;
        oPlace = { ...state.viewer.place };
        pBox.setPointerCapture(e.pointerId);
        e.preventDefault();
      });
      pBox.addEventListener("pointermove", (e) => {
        if (!pm || !oPlace) return;
        const sr = sheet.getBoundingClientRect();
        if (!sr.width || !sr.height) return;
        const dx = (e.clientX - sx) / sr.width;
        const dy = (e.clientY - sy) / sr.height;
        if (pm === "move") {
          state.viewer.place.x = Math.max(0, Math.min(1 - oPlace.w, oPlace.x + dx));
          state.viewer.place.y = Math.max(0, Math.min(1 - oPlace.h, oPlace.y + dy));
        } else {
          // Keep true crop aspect ratio while resizing!
          const [swMm, shMm] = _sheetMm();
          const sheetAsp = swMm / shMm;
          const nw = Math.max(0.06, Math.min(1 - oPlace.x, oPlace.w + dx));
          const nh = (nw * sheetAsp) / Math.max(0.15, state.viewer.cropAspect || 1.0);
          if (oPlace.y + nh <= 1.0) {
            state.viewer.place.w = nw;
            state.viewer.place.h = nh;
            state.viewer.scalePct = Math.max(10, Math.min(250, (nw / Math.max(0.05, state.viewer.basePlace.w)) * 100));
          }
        }
        renderVirtualSheet();
      });
      pBox.addEventListener("pointerup", () => { pm = ""; oPlace = null; });
    }

    // Sheet option bindings
    ["#plPaperSel", "#plOrientSel", "#plMarginSel", "#plCutBorder"].forEach((sel) => {
      const el = $(sel);
      if (!el) return;
      el.addEventListener("change", () => {
        state.viewer.paperSize = ($("#plPaperSel") && $("#plPaperSel").value) || "A4";
        state.viewer.orientation = ($("#plOrientSel") && $("#plOrientSel").value) || "portrait";
        state.viewer.marginMm = parseFloat(($("#plMarginSel") && $("#plMarginSel").value) || "5");
        state.viewer.cutBorder = Boolean($("#plCutBorder") && $("#plCutBorder").checked);
        // Recompute baseline fit when orientation/paper changes
        const [swMm, shMm] = _sheetMm();
        const mx = state.viewer.marginMm / swMm, my = state.viewer.marginMm / shMm;
        const normAsp = (state.viewer.cropAspect || 1) / (swMm / shMm);
        let bw = 1 - 2 * mx, bh = bw / normAsp;
        if (bh > 1 - 2 * my) { bh = 1 - 2 * my; bw = bh * normAsp; }
        state.viewer.basePlace = { w: bw, h: bh };
        applySnapPreset("c");
      });
    });
    document.querySelectorAll("[data-snap]").forEach((b) => b.addEventListener("click", () => applySnapPreset(b.dataset.snap)));
    document.querySelectorAll("[data-plscale]").forEach((b) => b.addEventListener("click", () => {
      const m = b.dataset.plscale;
      if (m === "fitp") applySnapPreset("c");
      else if (m === "fitw") applySnapPreset("fitw");
      else applySnapPreset("orig");
    }));
    if ($("#plScaleSlider")) $("#plScaleSlider").addEventListener("input", () => {
      const pct = Math.max(10, Math.min(250, Number($("#plScaleSlider").value || 100)));
      state.viewer.scalePct = pct;
      const [swMm, shMm] = _sheetMm();
      const nw = Math.min(1.0, state.viewer.basePlace.w * (pct / 100));
      const nh = Math.min(1.0, (nw * (swMm / shMm)) / Math.max(0.15, state.viewer.cropAspect || 1));
      const cx = state.viewer.place.x + state.viewer.place.w / 2;
      const cy = state.viewer.place.y + state.viewer.place.h / 2;
      state.viewer.place.w = nw;
      state.viewer.place.h = nh;
      state.viewer.place.x = Math.max(0, Math.min(1 - nw, cx - nw / 2));
      state.viewer.place.y = Math.max(0, Math.min(1 - nh, cy - nh / 2));
      renderVirtualSheet();
    });

    window.addEventListener("resize", () => {
      if (!$("#previewModal").classList.contains("hidden")) {
        if (state.viewer.mode === "layout") renderVirtualSheet();
        else updateCropOverlay();
      }
    });

    // Quick Print Full Page (View mode)
    if ($("#pvPrintFullBtn")) $("#pvPrintFullBtn").addEventListener("click", async () => {
      const v = state.viewer;
      try {
        const res = await api("/api/counter/viewer/print-area", {
          method: "POST",
          body: JSON.stringify({
            source_type: v.sourceType,
            item_id: v.itemId,
            page: v.page,
            crop: null,
            rotate_deg: v.rotate,
            color_mode: v.colorMode || "color",
            copies: 1,
          }),
        });
        toast(res.message || "Sent to printer!");
        if (v.sourceType === "job") loadJobs();
      } catch (e) { toast(e.message); }
    });

    // Exact WYSIWYG Approve & Print Sheet (Place on Sheet mode)
    if ($("#plPrintBtn")) $("#plPrintBtn").addEventListener("click", async () => {
      const v = state.viewer;
      const btn = $("#plPrintBtn");
      btn.disabled = true;
      try {
        const res = await api("/api/counter/viewer/print-area", {
          method: "POST",
          body: JSON.stringify({
            source_type: v.sourceType,
            item_id: v.itemId,
            page: v.page,
            crop: v.crop,
            rotate_deg: v.rotate,
            printer_name: ($("#plPrinterSel") && $("#plPrinterSel").value) || "",
            color_mode: ($("#plColorSel") && $("#plColorSel").value) || v.colorMode || "color",
            copies: Math.max(1, Math.min(50, Number(($("#plCopies") && $("#plCopies").value) || 1))),
            layout: {
              paper_size: v.paperSize,
              orientation: v.orientation,
              x_norm: v.place.x,
              y_norm: v.place.y,
              w_norm: v.place.w,
              h_norm: v.place.h,
              cut_border: Boolean(v.cutBorder),
              rotate_deg: v.rotate,
            },
          }),
        });
        toast(res.message || `Printed ${v.paperSize} layout!`);
        if (v.sourceType === "job") loadJobs();
      } catch (e) {
        toast(e.message);
      } finally {
        btn.disabled = false;
      }
    });
  })();

  function fillPrinterSelect(el, selected) {
    if (!el) return;
    const opts = [`<option value="">Auto (Smart Routing)</option>`].concat(
      state.printers.map((p) => `<option value="${esc(p.name)}">${esc(p.name)}${p.is_virtual ? " [Virtual]" : ""}</option>`)
    );
    el.innerHTML = opts.join("");
    if (selected && state.printers.some((p) => p.name === selected)) el.value = selected;
  }

  function renderDefaultPrintersUI() {
    const d = state.defaults || {};
    $("#dpToggle").checked = Boolean(d.use_default_printers ?? true);
    fillPrinterSelect($("#dpBw"), d.default_printer_bw || "");
    fillPrinterSelect($("#dpColor"), d.default_printer_color || "");
    fillPrinterSelect($("#dpOther"), d.default_printer_other || "");
    if ($("#dpScaleMode")) $("#dpScaleMode").value = d.print_scale_mode === "actual" ? "actual" : "fit";
    if ($("#pvScaleSel")) $("#pvScaleSel").value = d.print_scale_mode === "actual" ? "actual" : "fit";

    // Show the ONE-TIME prompt modal ONLY if never answered/dismissed before!
    if (d.prompt_dismissed === false) {
      $("#mDpToggle").checked = Boolean(d.use_default_printers ?? true);
      fillPrinterSelect($("#mDpBw"), d.default_printer_bw || "");
      fillPrinterSelect($("#mDpColor"), d.default_printer_color || "");
      fillPrinterSelect($("#mDpOther"), d.default_printer_other || "");
      $("#defaultPrinterModal").classList.remove("hidden");
    }
  }

  // ---------- Printers ----------
  async function loadPrinters() {
    const data = await api("/api/counter/printers");
    state.printers = data.printers || [];
    state.defaults = data.defaults || null;
    renderDefaultPrintersUI();
    const eng = data.engine || {};
    if ($("#sumatraStatusBadge")) {
      $("#sumatraStatusBadge").textContent = eng.sumatra_installed
        ? "Print Engine: A4 300 DPI + SumatraPDF CLI ✓"
        : "Print Engine: A4 300 DPI Windows GDI";
      $("#sumatraStatusBadge").className = `badge ${eng.sumatra_installed ? "b-paid" : ""}`;
    }
    if ($("#installSumatraBtn")) {
      $("#installSumatraBtn").classList.toggle("hidden", Boolean(eng.sumatra_installed));
    }
    const wrap = $("#printersList");
    wrap.innerHTML = state.printers.map((p) => `
      <div class="row-item">
        <div>
          <strong>${esc(p.name)}</strong> ${p.is_virtual ? '<span class="badge">Virtual</span>' : '<span class="badge b-paid">Physical</span>'}
          <div class="jmeta">${esc(p.statuses.join(", "))} • Queue: ${p.jobs} job(s)</div>
        </div>
        <div class="row-btns">
          <select class="select" style="width:120px;padding:5px" data-prole="${esc(p.name)}">
            <option value="both" ${p.role === "both" ? "selected" : ""}>B&amp;W + Color</option>
            <option value="bw" ${p.role === "bw" ? "selected" : ""}>B&amp;W Only</option>
            <option value="color" ${p.role === "color" ? "selected" : ""}>Color Only</option>
          </select>
          <label class="chk" style="margin:0"><input type="checkbox" data-pen="${esc(p.name)}" ${p.enabled ? "checked" : ""} /> Active</label>
          <button class="btn btn-sm btn-hot" data-psave="${esc(p.name)}">Save</button>
        </div>
      </div>`).join("") || `<div class="empty">No printers detected.</div>`;

    wrap.querySelectorAll("[data-psave]").forEach((b) => b.addEventListener("click", async () => {
      const name = b.dataset.psave;
      const role = wrap.querySelector(`[data-prole="${name}"]`).value;
      const enabled = wrap.querySelector(`[data-pen="${name}"]`).checked;
      await api("/api/admin/printers", { method: "PUT", body: JSON.stringify({ name, role, enabled, paper_sizes: ["A4", "A3", "Letter", "Legal"] }) });
      toast(`Saved routing for ${name}`);
      loadPrinters();
    }));

    const sw = $("#spoolerList");
    const spooler = data.spooler || [];
    sw.innerHTML = spooler.map((j) => `
      <div class="row-item">
        <div><strong>${esc(j.document)}</strong><div class="jmeta">${esc(j.printer)} • ${esc(j.status)} • #${j.job_id}</div></div>
        <button class="btn btn-danger btn-sm" data-sc="${j.job_id}" data-sp="${esc(j.printer)}">Cancel</button>
      </div>`).join("") || `<div class="empty">Windows Spooler is empty.</div>`;
    sw.querySelectorAll("[data-sc]").forEach((b) => b.addEventListener("click", async () => {
      await api("/api/counter/spooler/cancel", { method: "POST", body: JSON.stringify({ printer: b.dataset.sp, job_id: Number(b.dataset.sc) }) });
      toast("Spooler job cancelled.");
      loadPrinters();
    }));
  }

  // ---------- Poster & Staff Quick-Connect QR (Dual Mode: 5G Drop + Wi-Fi LAN) ----------
  async function loadPoster() {
    const info = await api("/api/counter/kiosk-info");
    $("#kioskUrlBox").textContent = info.kiosk_url;
    $("#kioskQrImg").src = `/api/counter/kiosk-qr?t=${Date.now()}`;
    if ($("#orgIdBadge")) $("#orgIdBadge").textContent = info.org_id || "—";
    if ($("#cafePinBox")) $("#cafePinBox").textContent = info.cafe_pin || "—";
    state.cafePin = info.cafe_pin || "";
    state.pwaAppUrl = info.pwa_app_url || "";
    if ($("#mode5gBadge")) {
      $("#mode5gBadge").textContent = info.tunnel_live ? "⚡ 5G Drop: LIVE" : "⚡ 5G Drop: Standby (Launch in GUI)";
      $("#mode5gBadge").className = `badge ${info.tunnel_live ? "b-paid" : "b-unpaid"}`;
    }
    if ($("#tunnelUrlBox")) {
      $("#tunnelUrlBox").textContent = info.tunnel_live ? info.tunnel_url : "Open desktop launcher → click 5G Drop (auto-starts by default)";
    }
    if ($("#tunnelQrImg")) {
      $("#tunnelQrImg").src = `/api/counter/tunnel-qr?t=${Date.now()}`;
    }
    if ($("#staffUrlBox")) $("#staffUrlBox").textContent = info.staff_url || "";
    if ($("#staffQrImg")) $("#staffQrImg").src = `/api/counter/staff-qr?t=${Date.now()}`;
  }

  // ---------- Revenue (Owner) ----------
  async function loadRevenue() {
    const { currency: cur, stats } = await api("/api/admin/stats");
    const tToday = Number(stats.today.grand_paid_revenue ?? stats.today.total_revenue ?? 0);
    const tWeek = Number(stats.week.grand_paid_revenue ?? stats.week.total_revenue ?? 0);
    const tMonth = Number(stats.month.grand_paid_revenue ?? stats.month.total_revenue ?? 0);
    $("#kpiToday").textContent = `${cur}${tToday.toFixed(2)}`;
    $("#kpiTodayJobs").textContent = `Print ${cur}${Number(stats.today.paid_revenue || 0).toFixed(0)} · QC ${cur}${Number(stats.today.qc_paid_revenue || 0).toFixed(0)} · ${stats.today.pending_jobs} pending`;
    $("#kpiWeek").textContent = `${cur}${tWeek.toFixed(2)}`;
    $("#kpiWeekJobs").textContent = `${stats.week.completed_jobs} prints • ${stats.week.qc_count || 0} QC`;
    $("#kpiMonth").textContent = `${cur}${tMonth.toFixed(2)}`;
    $("#kpiMonthSheets").textContent = `${stats.month.bw_sheets} B&W • ${stats.month.color_sheets} Color sheets`;
    const gUnpaid = Number(stats.month.grand_unpaid_revenue ?? stats.month.unpaid_revenue ?? 0);
    const gCash = Number(stats.month.grand_paid_cash ?? stats.month.paid_cash ?? 0).toFixed(2);
    const gUpi = Number(stats.month.grand_paid_upi ?? stats.month.paid_upi ?? 0).toFixed(2);
    $("#kpiUnpaid").textContent = `${cur}${gUnpaid.toFixed(2)}`;
    $("#kpiPaid").textContent = `Paid: ${cur}${tMonth.toFixed(2)} (UPI ${cur}${gUpi} · Cash ${cur}${gCash})`;

    const sWrap = $("#serviceStatsList");
    if (sWrap) {
      const printRow = `<div class="row-item"><strong>Print Orders</strong><span>${stats.month.completed_jobs} printed • <strong>${cur}${Number(stats.month.paid_revenue || 0).toFixed(2)}</strong> (UPI ${cur}${Number(stats.month.paid_upi || 0).toFixed(2)} · Cash ${cur}${Number(stats.month.paid_cash || 0).toFixed(2)})</span></div>`;
      const qcRows = (stats.by_service_month || []).map((t) =>
        `<div class="row-item"><strong>${esc(t.tag)}</strong><span>${t.count} collect(s) • <strong>${cur}${t.revenue.toFixed(2)}</strong></span></div>`
      ).join("");
      sWrap.innerHTML = printRow + (qcRows || `<div class="jmeta" style="padding:8px 0">Use <strong>₹ QUICK COLLECT [C]</strong> for CSC Forms, Photo Sheets &amp; Lamination.</div>`);
    }

    const maxRev = Math.max(1, ...stats.daily_7d.map((d) => d.revenue));
    $("#revChart").innerHTML = stats.daily_7d.map((d) => {
      const h = Math.round((d.revenue / maxRev) * 100);
      return `<div class="bar-col">
        <span class="bar-val">${cur}${d.revenue.toFixed(0)}</span>
        <div class="bar" style="height:${Math.max(3, h)}%"></div>
        <span class="bar-lbl">${esc(d.date)}</span>
      </div>`;
    }).join("");

    $("#printerStatsList").innerHTML = (stats.by_printer_month || []).map((p) =>
      `<div class="row-item"><strong>${esc(p.printer)}</strong><span>${p.jobs} jobs • <strong>${cur}${p.revenue.toFixed(2)}</strong></span></div>`
    ).join("") || `<div class="empty">No completed prints yet this month.</div>`;
  }

  // ---------- Settings (Owner) ----------
  async function loadSettings() {
    const { settings: s } = await api("/api/admin/settings");
    if ($("#sOrgId")) $("#sOrgId").value = s.org_id || "";
    $("#sShopName").value = s.shop_name;
    $("#sCurrency").value = s.currency;
    $("#sWifi").value = s.wifi_name || "";
    if ($("#sStoreSlug")) $("#sStoreSlug").value = s.store_slug || "";
    if ($("#sPermBase")) $("#sPermBase").value = s.permanent_base_url || "";
    if ($("#sCfToken")) $("#sCfToken").value = s.cf_tunnel_token || "";
    if ($("#sUpiId")) $("#sUpiId").value = s.upi_id || "";
    if ($("#sUpiName")) $("#sUpiName").value = s.upi_payee_name || "";
    if ($("#sUpiMcc")) $("#sUpiMcc").value = s.upi_mcc || "";
    if ($("#sUpiQrUri")) $("#sUpiQrUri").value = s.upi_merchant_qr_uri || "";
    if ($("#sUpiIsMerchant")) $("#sUpiIsMerchant").checked = Boolean(s.upi_is_merchant);
    if ($("#sPayBeforePrint")) $("#sPayBeforePrint").checked = Boolean(s.pay_before_print);
    $("#sBwA4").value = s.rate_bw_a4;
    $("#sColA4").value = s.rate_color_a4;
    $("#sBwA3").value = s.rate_bw_a3;
    $("#sColA3").value = s.rate_color_a3;
    $("#sBwLet").value = s.rate_bw_letter;
    $("#sColLet").value = s.rate_color_letter;
    $("#sBwLeg").value = s.rate_bw_legal;
    $("#sColLeg").value = s.rate_color_legal;
    $("#sDuplexDisc").value = s.duplex_discount_pct;
    $("#sRetention").value = s.retention_hours;
    $("#sAutoDel").checked = Boolean(s.auto_delete_after_print);
    $("#sSmartRoute").checked = Boolean(s.smart_routing_enabled);
    $("#sKioskOn").checked = Boolean(s.kiosk_enabled);
  }

  async function loadScannerStatus() {
    try {
      const st = await api("/api/security/scanner-status");
      if ($("#dzShieldText") && st.label) {
        $("#dzShieldText").textContent = `${st.label} ACTIVE · Blocks disguised EXEs, script PDFs & ZIP bombs`;
      }
    } catch (_) {}
  }

  async function loadAudit() {
    const { logs } = await api("/api/admin/audit");
    $("#auditList").innerHTML = (logs || []).map((l) =>
      `<div class="row-item">
        <div><strong>[${esc(l.actor_role.toUpperCase())}] ${esc(l.action)}</strong><div class="jmeta">${esc(l.details)}</div></div>
        <span class="jmeta">${new Date(l.ts * 1000).toLocaleString()}</span>
      </div>`
    ).join("") || `<div class="empty">No audit events recorded yet.</div>`;
  }

  // ---------- Profile Details Modal ----------
  function openProfileModal() {
    closeJobMenu();
    const m = $("#profileModal");
    if (!m) return;
    $("#profHeading").textContent = state.role === "owner" ? "Owner Profile" : `Staff Profile · ${state.staffName}`;
    $("#profRole").textContent = (state.role || "—").toUpperCase();
    $("#profName").textContent = state.staffName || (state.role === "owner" ? "Owner" : "Staff");
    $("#profStaffId").textContent = state.staffId || "—";
    $("#profOrgId").textContent = state.orgId || "—";
    $("#profRemote").textContent = (state.role === "owner" || state.allowRemote) ? "ALLOWED" : "RESTRICTED";
    $("#profHost").textContent = state.isHostPc ? "HOST PC (LOCAL)" : "REMOTE CLIENT";
    $("#profVersion").textContent = `v${state.appVersion || "3.2.1"}${state.isMsix ? " · Store" : ""}`;
    $("#profServerUrl").textContent = state.serverUrl || location.origin;
    if ($("#profLicense")) {
      const l = state.license;
      $("#profLicense").textContent = l
        ? `${l.plan_name || l.plan} · ${l.soft_locked ? "EXPIRED (SOFT-LOCK)" : `${l.days_left}d left`}`
        : "—";
    }
    if ($("#profUpdateStatus")) {
      const u = state.lastUpdate;
      if (u && u.update_available) {
        $("#profUpdateStatus").textContent = u.dismissed
          ? `v${u.latest_version} available (dismissed)`
          : `v${u.latest_version} ready`;
      } else {
        $("#profUpdateStatus").textContent = `v${state.appVersion || "3.2.1"} · Up to date`;
      }
    }
    m.classList.remove("hidden");
  }

  // ---------- Licensing, 14-Day Trial, Compare Plans & Upgrade Email ----------
  function applyLicenseState(l) {
    if (!l) return;
    state.license = l;
    if (l.org_id && !state.orgId) state.orgId = l.org_id;

    // Update top trial / expired soft-lock banner
    const ban = $("#licenseBanner");
    if (ban && state.role === "owner") {
      if (l.soft_locked) {
        ban.classList.remove("hidden");
        ban.classList.add("lic-locked");
        $("#licBannerText").textContent = l.message || "Trial/License expired — new uploads & printing paused until activated.";
      } else if (l.mode === "trial" && Number(l.days_left) <= 14) {
        ban.classList.remove("hidden", "lic-locked");
        $("#licBannerText").textContent = `FREE TRIAL · ${l.days_left} day(s) left · Org ID: ${l.org_id || "—"}`;
      } else if (l.mode === "licensed" && Number(l.days_left) <= 30) {
        ban.classList.remove("hidden", "lic-locked");
        $("#licBannerText").textContent = `${l.plan_name} expiring in ${l.days_left} day(s) — renew to avoid interruption.`;
      } else {
        ban.classList.add("hidden");
      }
    }

    // Enforce SOLO_1PC feature visibility (hide Staff IDs & Remote Staff features cleanly!)
    const allowStaff = l.allow_staff !== false;
    $$(".staff-plan-only").forEach((el) => el.classList.toggle("hidden", !allowStaff));

    // Populate Settings -> License & Plans pane
    if ($("#licPlanVal")) $("#licPlanVal").textContent = l.plan_name || l.plan || "—";
    if ($("#licDaysVal")) $("#licDaysVal").textContent = l.soft_locked ? "0 (EXPIRED)" : `${l.days_left} day(s)`;
    if ($("#licOrgVal")) $("#licOrgVal").textContent = l.org_id || state.orgId || "—";
    if ($("#licHwVal")) $("#licHwVal").textContent = l.machine_id || "—";
    if ($("#licMsgText")) $("#licMsgText").textContent = l.message || "";
    if ($("#licSummarySub")) {
      const expStr = l.expires_at ? new Date(l.expires_at * 1000).toLocaleDateString() : "—";
      $("#licSummarySub").textContent = `${l.mode === "licensed" ? "Licensed" : "Trial"} · Expires: ${expStr}`;
    }
    if ($("#licStatusBadge")) {
      const b = $("#licStatusBadge");
      if (l.soft_locked) { b.textContent = "EXPIRED"; b.className = "badge"; }
      else if (l.mode === "licensed") { b.textContent = "ACTIVE 1-YR"; b.className = "badge b-paid"; }
      else { b.textContent = `TRIAL · ${l.days_left}D`; b.className = "badge b-unpaid"; }
    }
    if ($("#profLicense")) {
      $("#profLicense").textContent = `${l.plan_name || l.plan} · ${l.soft_locked ? "EXPIRED" : `${l.days_left}d left`}`;
    }
    if ($("#licReqPlan") && l.plans && l.plans.length) {
      const curVal = $("#licReqPlan").value;
      $("#licReqPlan").innerHTML = l.plans.map((p) =>
        `<option value="${esc(p.code)}">${esc(p.name)} — ₹${Number(p.price_inr).toLocaleString("en-IN")}/${esc(p.billing || "year")}</option>`
      ).join("");
      if (curVal) $("#licReqPlan").value = curVal;
    }
  }

  async function loadLicenseStatus() {
    try {
      const l = await api("/api/license/status");
      applyLicenseState(l);
      return l;
    } catch (_) {
      return null;
    }
  }

  function openLicenseTab() {
    switchTab("settings");
    const btn = document.querySelector('.subtab[data-settab="license"]');
    if (btn) btn.click();
    loadLicenseStatus();
  }

  function sendUpgradeEmail(planCodeOverride) {
    const l = state.license || {};
    const plans = l.plans || [];
    const reqCode = planCodeOverride || ($("#licReqPlan")?.value || "CAFE_3PC");
    const chosen = plans.find((p) => p.code === reqCode) || { name: reqCode, price_inr: "" };
    const shop = ($("#sShopName")?.value || state.shopName || "My Cyber Cafe").trim();
    const notes = ($("#licReqNotes")?.value || "").trim() || "(Please send 1-year activation key)";
    const subject = `TrayBeam Cafe License Request — ${chosen.name} (${l.org_id || state.orgId || "NEW"})`;
    const body = [
      "Hello TrayBeam Team,",
      "",
      "I would like to purchase / upgrade my TrayBeam Cyber Café 1-year license.",
      "",
      `Shop Name: ${shop}`,
      `Owner / Account: ${state.staffName || "Owner"}`,
      `Organisation ID: ${l.org_id || state.orgId || "-"}`,
      `Machine ID: ${l.machine_id || "-"}`,
      `Current Plan: ${l.plan_name || l.plan || "TRIAL"} (${l.days_left ?? 0} day(s) left)`,
      `Requested Plan: ${chosen.name} (${chosen.code})${chosen.price_inr ? ` — Rs.${chosen.price_inr}/year` : ""}`,
      `Notes: ${notes}`,
      "",
      "Thank you!",
    ].join("\n");
    const href = `mailto:${encodeURIComponent(l.support_email || "mdsahilsiddique12@gmail.com")}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
    window.location.href = href;
    toast("Opened pre-filled upgrade email!");
  }

  async function openPlansModal() {
    closeJobMenu();
    const l = state.license || (await loadLicenseStatus());
    if (!l || !$("#plansModal")) return;
    const grid = $("#plansGrid");
    grid.innerHTML = (l.plans || []).map((p) => {
      const isCur = l.mode === "licensed" && l.plan === p.code;
      const cls = isCur ? "plan-card plan-cur" : (p.code === "CAFE_3PC" ? "plan-card plan-pop" : "plan-card");
      const feats = (p.features || []).map((f) => `<li>${esc(f)}</li>`).join("");
      return `
        <div class="${cls}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
            <span class="badge ${isCur ? "b-paid" : (p.code === "CAFE_3PC" ? "b-unpaid" : "")}">${esc(isCur ? "CURRENT PLAN" : (p.badge || p.code))}</span>
            <span class="jmeta">${p.max_pcs} PC</span>
          </div>
          <strong style="font-size:1.05rem">${esc(p.name)}</strong>
          <div class="plan-price">₹${Number(p.price_inr).toLocaleString("en-IN")} <small>/ ${esc(p.billing || "year")}</small></div>
          <p class="muted" style="margin:0">${esc(p.summary || "")}</p>
          <ul class="plan-feats">${feats}</ul>
          <button type="button" class="btn ${p.code === "CAFE_3PC" ? "btn-hot" : ""} btn-block" data-pickplan="${esc(p.code)}">${isCur ? "Renew This Plan →" : "Request Upgrade →"}</button>
        </div>`;
    }).join("");
    grid.querySelectorAll("[data-pickplan]").forEach((b) => {
      b.addEventListener("click", () => {
        const code = b.dataset.pickplan;
        if ($("#licReqPlan")) $("#licReqPlan").value = code;
        $("#plansModal").classList.add("hidden");
        sendUpgradeEmail(code);
      });
    });
    $("#plansModal").classList.remove("hidden");
  }

  async function activateLicenseKey() {
    const raw = ($("#licKeyInput")?.value || "").trim();
    const msgEl = $("#licActMsg");
    if (!raw) { if (msgEl) msgEl.textContent = "Paste your TBC1... key first."; return; }
    const btn = $("#licActivateBtn");
    if (btn) { btn.disabled = true; btn.textContent = "Verifying..."; }
    try {
      const res = await api("/api/admin/license/activate", {
        method: "POST",
        body: JSON.stringify({ license_key: raw }),
      });
      applyLicenseState(res.license);
      if ($("#licKeyInput")) $("#licKeyInput").value = "";
      if (msgEl) msgEl.textContent = res.message || "Activated!";
      toast(res.message || "License activated!");
    } catch (e) {
      if (msgEl) msgEl.textContent = e.message || "Invalid key.";
      toast(e.message || "Invalid key.");
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "Activate License Key"; }
    }
  }

  // ---------- Software & Website Updates (Owner Only, Anti-Nag notice_id) ----------
  function renderUpdateState(u) {
    state.lastUpdate = u;
    if (!u) return;
    if ($("#updSubMeta")) {
      const checked = u.last_check ? ` · Checked ${new Date(u.last_check * 1000).toLocaleString()}` : "";
      $("#updSubMeta").textContent = `Installed: v${u.current_version}${checked}`;
    }
    if ($("#updFeedInput") && u.feed_url && document.activeElement !== $("#updFeedInput")) {
      $("#updFeedInput").value = u.feed_url;
    }
    const badge = $("#updBadge");
    const statusText = $("#updStatusText");
    const notesBox = $("#updNotesBox");
    const applyBtn = $("#updApplyWebBtn");
    const dlLink = $("#updDownloadLink");
    const dismissBtn = $("#updDismissBtn");
    const banner = $("#updateBanner");
    const storeBtn = $("#updOpenStoreBtn");
    const feedDetails = $("#updFeedDetails");
    const vtLink = $("#updVtLink");
    const channelNote = $("#updChannelNote");

    const msixMode = Boolean(u.is_msix || u.install_mode === "msix");
    if ($("#updSubMeta")) {
      $("#updSubMeta").textContent = `Installed: v${u.current_version || state.appVersion}${msixMode ? " · Microsoft Store Edition" : " · Direct Installer Edition"}`;
    }
    if (channelNote) {
      channelNote.textContent = msixMode ? "Channel: Microsoft Store (auto-updated)" : "Channel: Direct EXE (traybeam.in / GitHub)";
    }
    if (storeBtn) storeBtn.classList.toggle("hidden", !msixMode);
    if (feedDetails) feedDetails.classList.toggle("hidden", msixMode);
    if (vtLink) vtLink.classList.toggle("hidden", msixMode);

    if (msixMode) {
      if (badge) { badge.textContent = "MICROSOFT STORE"; badge.className = "badge b-paid"; }
      if (statusText) {
        statusText.textContent = u.store_product_id
          ? `Installed from the Microsoft Store (v${u.current_version}). Windows updates TrayBeam automatically in the background.`
          : `Running Microsoft Store package (v${u.current_version}). Updates are delivered automatically by the Microsoft Store.`;
      }
      if (notesBox) {
        if (u.notes) {
          notesBox.textContent = `${u.released_at ? `[${u.released_at}] ` : ""}${u.notes}`;
          notesBox.classList.remove("hidden");
        } else {
          notesBox.classList.add("hidden");
        }
      }
      if (applyBtn) applyBtn.classList.add("hidden");
      if (dlLink) dlLink.classList.add("hidden");
      if (dismissBtn) dismissBtn.classList.add("hidden");
      if (banner) banner.classList.add("hidden");
      if ($("#profUpdateStatus")) {
        $("#profUpdateStatus").textContent = `v${u.current_version} · Microsoft Store`;
      }
      return;
    }

    const appUpd = Boolean(u.app_update_available);
    const webUpd = Boolean(u.web_update_available);
    if (u.error && !u.update_available) {
      if (badge) { badge.textContent = "OFFLINE"; badge.className = "badge"; }
      if (statusText) statusText.textContent = u.error;
    } else if (appUpd) {
      if (badge) {
        badge.textContent = u.dismissed ? `DISMISSED (${u.latest_version})` : `UPDATE v${u.latest_version}`;
        badge.className = u.dismissed ? "badge" : "badge b-unpaid";
      }
      if (statusText) {
        statusText.textContent = u.dismissed
          ? `New app version v${u.latest_version} is available whenever you're ready. You won't be prompted again until the next push.`
          : `New app version v${u.latest_version} is available to download.`;
      }
    } else if (webUpd) {
      if (badge) {
        badge.textContent = u.dismissed ? `UI PATCH (${u.notice_id})` : `UI UPDATE (${u.notice_id})`;
        badge.className = u.dismissed ? "badge" : "badge b-unpaid";
      }
      if (statusText) {
        statusText.textContent = `App EXE v${u.current_version} is up to date. A quick Web UI patch (${u.notice_id}) is ready — no EXE reinstall needed.`;
      }
    } else {
      if (badge) { badge.textContent = "UP TO DATE"; badge.className = "badge b-paid"; }
      if (statusText) statusText.textContent = `You are running the latest version (v${u.current_version}).`;
    }

    if (notesBox) {
      if (u.notes && (appUpd || webUpd)) {
        notesBox.textContent = `${u.released_at ? `[${u.released_at}] ` : ""}${u.notes}`;
        notesBox.classList.remove("hidden");
      } else {
        notesBox.classList.add("hidden");
      }
    }
    // Only show "Update Web UI Now" when an actual update exists; only show "Download App (.EXE)" when a NEWER EXE version exists!
    if (applyBtn) applyBtn.classList.toggle("hidden", !((appUpd || webUpd) && u.web_base_url && (u.web_files || []).length));
    if (dlLink) {
      if (appUpd && u.download_url) { dlLink.href = u.download_url; dlLink.classList.remove("hidden"); }
      else dlLink.classList.add("hidden");
    }
    if ($("#updVtLink") && u.virustotal_url) {
      $("#updVtLink").href = u.virustotal_url;
    }
    if (dismissBtn) dismissBtn.classList.toggle("hidden", !((appUpd || webUpd) && u.notice_id && !u.dismissed));

    if (banner) {
      if (state.role === "owner" && u.should_notify) {
        $("#updBannerTitle").textContent = appUpd ? `UPDATE v${u.latest_version}` : `UI PATCH ${u.notice_id}`;
        $("#updBannerNotes").textContent = u.notes || "New release available under Audit Log.";
        banner.classList.remove("hidden");
      } else {
        banner.classList.add("hidden");
      }
    }
    if ($("#profUpdateStatus")) {
      $("#profUpdateStatus").textContent = appUpd
        ? (u.dismissed ? `v${u.latest_version} available (dismissed)` : `v${u.latest_version} available`)
        : (webUpd ? `v${u.current_version} · UI patch ready` : `v${u.current_version} · Up to date`);
    }
  }

  async function loadUpdateStatus(forceCheck = false) {
    if (state.role !== "owner") return;
    if (forceCheck && $("#updCheckBtn")) {
      $("#updCheckBtn").disabled = true;
      $("#updCheckBtn").textContent = "Checking...";
    }
    try {
      const u = await api(`/api/admin/updates/status?check=${forceCheck ? 1 : 0}`);
      renderUpdateState(u);
      if (forceCheck) {
        if (u.is_msix || u.install_mode === "msix") toast("Microsoft Store manages updates automatically.");
        else if (u.error && !u.update_available) toast("Could not reach update server.");
        else if (u.update_available) toast(`Update v${u.latest_version} available!`);
        else toast(`Up to date (v${u.current_version}).`);
      }
    } catch (e) {
      if (forceCheck) toast(e.message || "Update check failed.");
    } finally {
      if (forceCheck && $("#updCheckBtn")) {
        $("#updCheckBtn").disabled = false;
        $("#updCheckBtn").textContent = "↻ Check for Updates";
      }
    }
  }

  async function dismissCurrentUpdate() {
    const nid = state.lastUpdate && state.lastUpdate.notice_id;
    if (!nid) return;
    try {
      await api("/api/admin/updates/dismiss", {
        method: "POST",
        body: JSON.stringify({ notice_id: nid }),
      });
      if (state.lastUpdate) {
        state.lastUpdate.dismissed = true;
        state.lastUpdate.should_notify = false;
        renderUpdateState(state.lastUpdate);
      }
      toast("Dismissed. You won't be asked again until the next update push.");
    } catch (e) {
      toast(e.message || "Could not dismiss update.");
    }
  }

  async function applyWebUpdate() {
    if (!confirm("Update dashboard & kiosk web UI files from the configured HTTPS update server?")) return;
    const btn = $("#updApplyWebBtn");
    if (btn) { btn.disabled = true; btn.textContent = "Updating Web UI..."; }
    try {
      const res = await api("/api/admin/updates/apply-web", { method: "POST" });
      toast(`Updated ${(res.updated || []).length} web UI file(s) to v${res.version}! Reloading...`);
      setTimeout(() => location.reload(), 1200);
    } catch (e) {
      toast(e.message || "Web UI update failed.");
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "Update Web UI Now"; }
    }
  }

  async function saveUpdateFeed() {
    const raw = ($("#updFeedInput")?.value || "").trim();
    try {
      const res = await api("/api/admin/updates/feed", {
        method: "PUT",
        body: JSON.stringify({ feed_url: raw }),
      });
      if ($("#updFeedInput")) $("#updFeedInput").value = res.feed_url;
      toast("Update feed saved!");
      await loadUpdateStatus(true);
    } catch (e) {
      toast(e.message || "Invalid feed URL.");
    }
  }

  // ---------- Multi-Staff Accounts (Owner Only) ----------
  async function loadStaffAccounts() {
    if (state.role !== "owner") return;
    const { staff } = await api("/api/admin/staff");
    const wrap = $("#staffAccountsList");
    wrap.innerHTML = (staff || []).map((st) => `
      <div class="row-item">
        <div>
          <strong>${esc(st.display_name)}</strong> <span class="badge">${esc(st.staff_id)}</span>
          ${st.active ? `<span class="badge b-paid">ACTIVE</span>` : `<span class="badge b-unpaid">DISABLED</span>`}
          <div class="jmeta">Remote PC: ${st.allow_remote ? "Allowed ✓" : "Blocked"}</div>
        </div>
        <div class="row-btns">
          <button class="btn btn-sm ${st.allow_remote ? "btn-ok" : ""}" data-st-rem="${esc(st.staff_id)}" data-val="${st.allow_remote ? 0 : 1}">${st.allow_remote ? "Remote ON" : "Remote OFF"}</button>
          <button class="btn btn-sm" data-st-act="${esc(st.staff_id)}" data-val="${st.active ? 0 : 1}">${st.active ? "Disable" : "Enable"}</button>
          <button class="btn btn-danger btn-sm" data-st-del="${esc(st.staff_id)}">Delete</button>
        </div>
      </div>`).join("") || `<div class="empty">No individual Staff IDs created yet.</div>`;

    wrap.querySelectorAll("[data-st-rem]").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/admin/staff/${encodeURIComponent(b.dataset.stRem)}`, { method: "PATCH", body: JSON.stringify({ allow_remote: b.dataset.val === "1" }) });
      toast("Updated Remote PC permission!"); loadStaffAccounts();
    }));
    wrap.querySelectorAll("[data-st-act]").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/admin/staff/${encodeURIComponent(b.dataset.stAct)}`, { method: "PATCH", body: JSON.stringify({ active: b.dataset.val === "1" }) });
      toast("Updated Staff status!"); loadStaffAccounts();
    }));
    wrap.querySelectorAll("[data-st-del]").forEach((b) => b.addEventListener("click", async () => {
      if (!confirm(`Delete Staff ID ${b.dataset.stDel}?`)) return;
      await api(`/api/admin/staff/${encodeURIComponent(b.dataset.stDel)}`, { method: "DELETE" });
      toast("Staff account deleted."); loadStaffAccounts();
    }));
  }

  // ---------- Bindings ----------
  $("#modeOwnerBtn").addEventListener("click", () => setLoginMode("owner"));
  $("#modeStaffBtn").addEventListener("click", () => setLoginMode("staff"));
  $("#stAddBtn").addEventListener("click", async () => {
    try {
      await api("/api/admin/staff", {
        method: "POST",
        body: JSON.stringify({
          staff_id: $("#stNewId").value.trim(),
          display_name: $("#stNewName").value.trim(),
          pin: $("#stNewPin").value.trim(),
          allow_remote: $("#stNewRemote").checked,
        }),
      });
      $("#stNewId").value = ""; $("#stNewName").value = ""; $("#stNewPin").value = ""; $("#stNewRemote").checked = false;
      toast("Staff account saved!"); loadStaffAccounts();
    } catch (e) { toast(e.message); }
  });
  $("#remForceSelfBtn").addEventListener("click", () => startOwnerScreen("host", "Host Server PC"));
  $("#refreshScreensBtn").addEventListener("click", loadStaffScreens);
  $("#shareMyScreenBtn").addEventListener("click", toggleShareMyScreen);
  $("#remOpenPeerBtn").addEventListener("click", () => {
    const u = $("#remPeerTargetUrl").value.trim();
    if (u.startsWith("http")) window.open(u, "_blank");
    else toast("Enter a valid peer PC URL.");
  });

  $("#loginBtn").addEventListener("click", async () => {
    const btn = $("#loginBtn");
    const origTxt = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Signing in...";
    $("#loginErr").textContent = "";
    try {
      const res = await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({
          pin: $("#pinInput").value,
          mode: state.isStaffPortal ? "staff" : state.loginMode,
          staff_id: (state.isStaffPortal || state.loginMode === "staff") ? $("#staffIdInput").value.trim() : "",
        }),
      });
      $("#pinInput").value = "";
      showApp(res);
    } catch (e) {
      $("#loginErr").textContent = e.message;
    } finally {
      btn.disabled = false;
      btn.textContent = origTxt;
    }
  });
  $("#staffIdInput").addEventListener("keydown", (e) => { if (e.key === "Enter") $("#pinInput").focus(); });
  $("#pinInput").addEventListener("keydown", (e) => { if (e.key === "Enter") $("#loginBtn").click(); });
  $("#logoutBtn").addEventListener("click", async () => { await api("/api/auth/logout", { method: "POST" }); showLogin(); });

  $$(".nbtn").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  $$(".chip[data-filter]").forEach((c) => c.addEventListener("click", () => {
    state.filter = c.dataset.filter;
    $$(".chip[data-filter]").forEach((x) => x.classList.toggle("active", x === c));
    renderJobs();
  }));
  $("#refreshBtn").addEventListener("click", () => { loadJobs(); loadPrinters(); });

  $("#batchPrintBtn").addEventListener("click", async () => {
    const ids = Array.from(state.selected);
    const res = await api("/api/counter/batch-print", { method: "POST", body: JSON.stringify({ job_ids: ids }) });
    state.selected.clear();
    updateBatchBtn();
    toast(`Batch started ${res.started} job(s)!`);
    loadJobs();
  });

  if ($("#copyCafePinBtn")) $("#copyCafePinBtn").addEventListener("click", async () => {
    const ok = await copyText(state.cafePin || ($("#cafePinBox")?.textContent || "").trim());
    toast(ok ? `Copied Café PIN: ${state.cafePin}` : "Could not copy PIN.");
  });
  if ($("#copyPwaUrlBtn")) $("#copyPwaUrlBtn").addEventListener("click", async () => {
    const url = state.pwaAppUrl || (state.cafePin ? `https://traybeam.in/app/?pin=${state.cafePin}` : "https://traybeam.in/app/");
    const ok = await copyText(url);
    toast(ok ? "Copied WhatsApp Share App link!" : "Could not copy link.");
  });
  $("#copyQrUrlBtn").addEventListener("click", async () => {
    const ok = await copyText($("#kioskUrlBox").textContent);
    toast(ok ? "Copied counter QR link!" : "Select & copy the link manually.");
  });
  $("#rotateQrBtn").addEventListener("click", async () => {
    if (!confirm("Rotate the Counter QR? Print a new poster afterward.")) return;
    await api("/api/admin/rotate-kiosk-qr", { method: "POST" });
    loadPoster();
    toast("Counter QR rotated!");
  });

  $("#saveSettingsBtn").addEventListener("click", async () => {
    await api("/api/admin/settings", {
      method: "PATCH",
      body: JSON.stringify({
        shop_name: $("#sShopName").value,
        currency: $("#sCurrency").value,
        wifi_name: $("#sWifi").value,
        store_slug: $("#sStoreSlug") ? $("#sStoreSlug").value.trim() : "",
        permanent_base_url: $("#sPermBase") ? $("#sPermBase").value.trim() : "",
        cf_tunnel_token: $("#sCfToken") ? $("#sCfToken").value.trim() : "",
        upi_id: $("#sUpiId") ? $("#sUpiId").value.trim() : "",
        upi_payee_name: $("#sUpiName") ? $("#sUpiName").value.trim() : "",
        upi_mcc: $("#sUpiMcc") ? $("#sUpiMcc").value.replace(/\D+/g, "").slice(0, 4) : "",
        upi_merchant_qr_uri: $("#sUpiQrUri") ? $("#sUpiQrUri").value.trim() : "",
        upi_is_merchant: Boolean($("#sUpiIsMerchant") && $("#sUpiIsMerchant").checked),
        pay_before_print: $("#sPayBeforePrint") ? $("#sPayBeforePrint").checked : false,
        rate_bw_a4: Number($("#sBwA4").value),
        rate_color_a4: Number($("#sColA4").value),
        rate_bw_a3: Number($("#sBwA3").value),
        rate_color_a3: Number($("#sColA3").value),
        rate_bw_letter: Number($("#sBwLet").value),
        rate_color_letter: Number($("#sColLet").value),
        rate_bw_legal: Number($("#sBwLeg").value),
        rate_color_legal: Number($("#sColLeg").value),
        duplex_discount_pct: Number($("#sDuplexDisc").value),
        retention_hours: Number($("#sRetention").value),
        auto_delete_after_print: $("#sAutoDel").checked,
        smart_routing_enabled: $("#sSmartRoute").checked,
        kiosk_enabled: $("#sKioskOn").checked,
      }),
    });
    toast("Shop settings & pricing saved!");
  });

  $("#saveOwnerPinBtn").addEventListener("click", async () => {
    const res = await api("/api/admin/pin", { method: "POST", body: JSON.stringify({ role: "owner", new_pin: $("#newOwnerPin").value }) });
    $("#newOwnerPin").value = ""; toast(res.message);
  });
  $("#saveStaffPinBtn").addEventListener("click", async () => {
    const res = await api("/api/admin/pin", { method: "POST", body: JSON.stringify({ role: "staff", new_pin: $("#newStaffPin").value }) });
    $("#newStaffPin").value = ""; toast(res.message);
  });
  $("#wipeExpiredBtn").addEventListener("click", async () => {
    const res = await api("/api/admin/wipe-expired", { method: "POST" });
    toast(`Shredded ${res.wiped} file(s)!`);
    loadJobs();
  });

  async function saveDefaultPrinters(payload, closeModal = false) {
    const res = await api("/api/counter/default-printers", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    state.defaults = res.defaults;
    if (closeModal) $("#defaultPrinterModal").classList.add("hidden");
    renderDefaultPrintersUI();
    toast(payload.use_default_printers ? "Default printers saved!" : "Manual printer selection enabled (won't ask again).");
  }

  $("#dpSaveBtn").addEventListener("click", () => saveDefaultPrinters({
    use_default_printers: $("#dpToggle").checked,
    default_printer_bw: $("#dpBw").value,
    default_printer_color: $("#dpColor").value,
    default_printer_other: $("#dpOther").value,
    print_scale_mode: ($("#dpScaleMode") && $("#dpScaleMode").value) || "fit",
    dismiss_prompt: true,
  }));
  if ($("#installSumatraBtn")) {
    $("#installSumatraBtn").addEventListener("click", async () => {
      const btn = $("#installSumatraBtn");
      const orig = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Downloading SumatraPDF...";
      try {
        const res = await api("/api/admin/print-engine/install-sumatra", { method: "POST" });
        toast(`SumatraPDF CLI installed (${res.size_mb} MB)! Silent printing upgraded.`);
        loadPrinters();
      } catch (e) {
        toast(e.message);
      } finally {
        btn.disabled = false;
        btn.textContent = orig;
      }
    });
  }

  $("#mDpSaveBtn").addEventListener("click", () => saveDefaultPrinters({
    use_default_printers: $("#mDpToggle").checked,
    default_printer_bw: $("#mDpBw").value,
    default_printer_color: $("#mDpColor").value,
    default_printer_other: $("#mDpOther").value,
    dismiss_prompt: true,
  }, true));

  $("#mDpSkipBtn").addEventListener("click", () => saveDefaultPrinters({
    use_default_printers: false,
    default_printer_bw: "",
    default_printer_color: "",
    default_printer_other: "",
    dismiss_prompt: true,
  }, true));

  // ---------- Owner Core Features: Remote PC (Staff Screen Switcher!), Health, Dropzone, Clipboard ----------
  let remWs = null, remRight = false, remKb = false, remDrag = false, remUrl = null, activeWatchTarget = null;
  let shareStream = null, shareWs = null, shareTimer = null;

  async function loadStaffScreens() {
    if (state.role !== "owner") return;
    try {
      const { screens } = await api("/api/owner/staff-screens");
      renderStaffScreens(screens || []);
    } catch (_) {}
  }

  function renderStaffScreens(screens) {
    const wrap = $("#staffScreensList");
    if (!wrap) return;
    const items = screens.map((sc) => {
      const active = activeWatchTarget === sc.id;
      const modeLbl = sc.can_control ? "Full Control" : "View Only";
      return `<button class="btn btn-sm ${active ? "btn-hot" : "btn-ok"}" data-watch="${esc(sc.id)}" data-wlabel="${esc(sc.staff_name)} (${esc(modeLbl)})">
        💻 ${esc(sc.staff_id)} · ${esc(sc.staff_name)} <span style="opacity:.85">[${modeLbl}]</span>
      </button>`;
    });
    if (!screens.length) {
      items.push(`<span class="muted">No staff screens are sharing right now. Ask staff to click <strong>Share My Screen</strong> on their laptop (or run <code>start_staff_agent.bat</code>).</span>`);
    }
    items.push(`<button class="btn btn-sm ${activeWatchTarget === "host" ? "btn-hot" : ""}" data-watch="host" data-wlabel="Host Server PC">Host Server PC</button>`);
    wrap.innerHTML = items.join("");
    wrap.querySelectorAll("[data-watch]").forEach((b) => {
      b.addEventListener("click", () => {
        const tid = b.dataset.watch;
        if (tid === "host" && state.isHostPc && !confirm("This opens the Host PC inside itself (mirror effect). Continue?")) return;
        startOwnerScreen(tid, b.dataset.wlabel);
        renderStaffScreens(screens);
      });
    });
  }

  // Staff browser screen broadcast using native HTTPS getDisplayMedia()
  async function stopSharingMyScreen() {
    clearInterval(shareTimer); shareTimer = null;
    if (shareStream) { shareStream.getTracks().forEach((t) => t.stop()); shareStream = null; }
    if (shareWs) { try { shareWs.close(); } catch (_) {} shareWs = null; }
    const btn = $("#shareMyScreenBtn");
    if (btn) { btn.textContent = "🖥 Share My Screen"; btn.classList.remove("btn-danger"); }
  }

  async function toggleShareMyScreen() {
    if (shareStream) { stopSharingMyScreen(); toast("Stopped sharing your screen."); return; }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
      toast("Your browser (e.g. mobile Chrome) does not support screen broadcasting. Use a laptop Chrome/Edge or run start_staff_agent.bat on a Windows staff PC.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 6 }, audio: false });
      shareStream = stream;
      const proto = location.protocol === "https:" ? "wss" : "ws";
      shareWs = new WebSocket(`${proto}://${location.host}/ws/staff-share`);
      const video = document.createElement("video");
      video.srcObject = stream; video.muted = true; await video.play();
      const canvas = document.createElement("canvas");
      const ctx = canvas.getContext("2d");

      const btn = $("#shareMyScreenBtn");
      btn.textContent = "● Sharing Screen (Stop)";
      btn.classList.add("btn-danger");
      toast("Now sharing your screen live with the Owner!");

      stream.getVideoTracks()[0].addEventListener("ended", () => stopSharingMyScreen());
      shareTimer = setInterval(() => {
        if (!shareWs || shareWs.readyState !== 1 || !video.videoWidth) return;
        const maxW = 1024;
        const scale = Math.min(1, maxW / video.videoWidth);
        canvas.width = Math.round(video.videoWidth * scale);
        canvas.height = Math.round(video.videoHeight * scale);
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
        canvas.toBlob((blob) => {
          if (blob && shareWs && shareWs.readyState === 1) shareWs.send(blob);
        }, "image/jpeg", 0.58);
      }, 220);
    } catch (e) {
      toast(`Screen share cancelled: ${e.message || e}`);
    }
  }

  function closeOwnerScreen() {
    if (remWs) { try { remWs.close(); } catch (_) {} remWs = null; }
    activeWatchTarget = null;
    if ($("#remBadge")) $("#remBadge").textContent = "Paused";
    if ($("#remPauseBtn")) $("#remPauseBtn").textContent = "Resume";
  }

  function sendOwnerRemote(payload) {
    if (remWs && remWs.readyState === 1) { remWs.send(JSON.stringify(payload)); return; }
    if (activeWatchTarget === "host" || state.role !== "owner") {
      api("/api/owner/remote/action", { method: "POST", body: JSON.stringify(payload) }).catch((e) => toast(e.message));
    }
  }

  function startOwnerScreen(targetId = null, label = "") {
    if (targetId === null) targetId = activeWatchTarget || (state.role === "owner" ? null : "host");
    if (!targetId) {
      toast("Select a staff screen from the list above first!");
      return;
    }
    if (remWs) { try { remWs.close(); } catch (_) {} remWs = null; }
    activeWatchTarget = targetId;
    const proto = location.protocol === "https:" ? "wss" : "ws";
    remWs = new WebSocket(`${proto}://${location.host}/ws/owner/watch/${encodeURIComponent(targetId)}`);
    remWs.binaryType = "blob";
    $("#remBadge").textContent = label ? `Connecting: ${label}` : "Connecting";
    $("#remPauseBtn").textContent = "Stop";
    $("#remOverlay").classList.remove("hidden");
    $("#remOverlay").textContent = `Connecting to ${label || targetId}...`;
    const REM_PRESETS = {
      fast: { fps: 18, width: 920, quality: 46 },
      balanced: { fps: 15, width: 1120, quality: 54 },
      sharp: { fps: 10, width: 1366, quality: 68 },
    };
    const _sendRemPreset = () => {
      if (!remWs || remWs.readyState !== 1) return;
      const key = ($("#remPresetSel") && $("#remPresetSel").value) || "balanced";
      const cfg = REM_PRESETS[key] || REM_PRESETS.balanced;
      try { remWs.send(JSON.stringify({ type: "config", ...cfg })); } catch (_) {}
    };
    remWs.onopen = () => { $("#remBadge").textContent = label ? `Live · ${label}` : "Live"; _sendRemPreset(); };
    if ($("#remPresetSel")) $("#remPresetSel").onchange = _sendRemPreset;
    remWs.onmessage = (ev) => {
      if (typeof ev.data === "string") {
        try {
          const m = JSON.parse(ev.data);
          if (m.event === "screen_error") { $("#remOverlay").classList.remove("hidden"); $("#remOverlay").textContent = m.detail; }
          else if (m.event === "view_only") { toast(m.detail); }
        } catch (_) {}
        return;
      }
      const u = URL.createObjectURL(ev.data);
      const old = remUrl; remUrl = u;
      $("#remScreenImg").src = u;
      $("#remOverlay").classList.add("hidden");
      if (old) URL.revokeObjectURL(old);
    };
    remWs.onclose = () => {
      $("#remBadge").textContent = "Disconnected";
      $("#remPauseBtn").textContent = "Resume";
      $("#remOverlay").classList.remove("hidden");
      $("#remOverlay").textContent = "Stream ended. Pick a staff screen above to view.";
      remWs = null;
    };
  }

  async function loadHealth() {
    if (state.role !== "owner") return;
    const [t, p] = await Promise.all([api("/api/owner/telemetry"), api("/api/owner/processes")]);
    $("#hpScore").textContent = `${t.health_score}/100`;
    $("#hpAlerts").textContent = t.alerts.length ? t.alerts.join(" · ") : "All systems healthy";
    $("#hpCpu").textContent = `${t.cpu_percent}%`;
    const coreLabel = t.cpu_cores_physical && t.cpu_cores_logical && t.cpu_cores_physical !== t.cpu_cores_logical
      ? `${t.cpu_cores_physical} cores / ${t.cpu_cores_logical} threads`
      : `${t.cpu_cores} cores`;
    $("#hpCpuSub").textContent = `${coreLabel}${t.cpu_mhz ? ` · ${t.cpu_mhz} MHz` : ""}`;
    $("#hpRam").textContent = `${t.ram_percent}%`;
    const instNote = t.ram_installed_gb && Math.abs(t.ram_installed_gb - t.ram_total_gb) >= 0.3
      ? ` (${t.ram_installed_gb} GB installed)`
      : "";
    $("#hpRamSub").textContent = `${t.ram_used_gb} / ${t.ram_total_gb} GB usable${instNote}`;
    if ($("#hpHost")) $("#hpHost").textContent = t.hostname ? `Server Host: ${t.hostname}` : "Server Host PC";
    $("#hpNet").textContent = `↓${t.net_down_kbps} ↑${t.net_up_kbps} KB/s`;
    $("#hpDiskSub").textContent = `Disk ${t.disk_percent}% (${t.disk_free_gb} GB free)`;
    const hrs = Math.floor(t.uptime_seconds / 3600), mins = Math.floor((t.uptime_seconds % 3600) / 60);
    $("#hpUp").textContent = `Up ${hrs}h ${mins}m${t.battery ? ` · Bat ${t.battery.percent}%` : ""}`;

    const hist = t.history || [];
    $("#cpuChart").innerHTML = hist.slice(-14).map((h) =>
      `<div class="bar-col"><span class="bar-val">${Math.round(h.cpu)}%</span><div class="bar" style="height:${Math.max(4, Math.round(h.cpu))}%"></div><span class="bar-lbl">•</span></div>`
    ).join("");

    $("#procList").innerHTML = (p.processes || []).map((pr) =>
      `<div class="row-item"><div><strong>${esc(pr.name)}</strong><div class="jmeta">PID ${pr.pid} · RAM ${pr.ram_percent}% · CPU ${pr.cpu_percent}%</div></div><button class="btn btn-danger btn-sm" data-kill="${pr.pid}">End Task</button></div>`
    ).join("");
    $("#procList").querySelectorAll("[data-kill]").forEach((b) => b.addEventListener("click", async () => {
      if (!confirm(`Terminate process PID ${b.dataset.kill}?`)) return;
      try {
        const res = await api("/api/owner/processes/kill", { method: "POST", body: JSON.stringify({ pid: Number(b.dataset.kill) }) });
        toast(res.message); loadHealth();
      } catch (e) { toast(e.message); }
    }));
  }

  const IMG_EXTS = new Set([".png", ".jpg", ".jpeg", ".jfif", ".bmp", ".webp", ".gif", ".tif", ".tiff"]);
  let exItems = [];
  let exSelectedOrder = []; // Ordered array of selected exchange file IDs (supports drag/arrow reorder!)

  function updateExContextBar() {
    const bar = $("#exActionBar");
    if (!bar) return;
    const picked = exSelectedOrder.map((id) => exItems.find((x) => x.id === id)).filter(Boolean);
    exSelectedOrder = picked.map((x) => x.id);
    if (!picked.length) {
      bar.classList.add("hidden");
      return;
    }
    bar.classList.remove("hidden");
    $("#exSelLabel").textContent = `${picked.length} selected`;
    const allImgs = picked.every((x) => IMG_EXTS.has((x.ext || "").toLowerCase()));
    const allPdfs = picked.every((x) => (x.ext || "").toLowerCase() === ".pdf");
    const hasCompressable = picked.length === 1 && (IMG_EXTS.has((picked[0].ext || "").toLowerCase()) || (picked[0].ext || "").toLowerCase() === ".pdf");

    $("#exActCombine").classList.toggle("hidden", !(allImgs && picked.length >= 2));
    $("#exActMerge").classList.toggle("hidden", !(allPdfs && picked.length >= 2));
    $("#exActSplit").classList.toggle("hidden", !(allPdfs && picked.length === 1));
    $("#exActPrintAll").classList.toggle("hidden", picked.length < 1);
    $("#exCompressWrap").classList.toggle("hidden", !hasCompressable);
  }

  function renderExCounterRows() {
    const wrap = $("#exCounterList");
    if (!wrap) return;
    // Show selected items first in chosen order, then unselected
    const ordered = [
      ...exSelectedOrder.map((id) => exItems.find((x) => x.id === id)).filter(Boolean),
      ...exItems.filter((x) => !exSelectedOrder.includes(x.id)),
    ];
    wrap.innerHTML = ordered.map((f) => {
      const selIdx = exSelectedOrder.indexOf(f.id);
      const checked = selIdx >= 0;
      const dirBadge = f.direction === "to_cafe"
        ? `<span class="badge b-unpaid">FROM CUSTOMER</span>`
        : `<span class="badge b-paid">SENT TO CUSTOMER</span>`;
      const printBtn = f.direction === "to_cafe"
        ? `<button class="btn btn-sm" data-exprint="${esc(f.id)}">→ Print</button>` : "";
      const ordBtns = checked && exSelectedOrder.length > 1
        ? `<span class="ex-ord"><button type="button" class="btn btn-sm" data-exup="${esc(f.id)}" ${selIdx === 0 ? "disabled" : ""}>↑</button><button type="button" class="btn btn-sm" data-exdn="${esc(f.id)}" ${selIdx === exSelectedOrder.length - 1 ? "disabled" : ""}>↓</button></span>`
        : "";
      return `<div class="row-item" style="${checked ? "outline:2px solid rgba(255,77,28,0.45);border-radius:10px" : ""}">
        <div style="display:flex;align-items:center;gap:10px;min-width:0">
          <input type="checkbox" class="exchk" data-exid="${esc(f.id)}" ${checked ? "checked" : ""} />
          <div>
            <strong>${checked ? `<span style="color:var(--accent)">#${selIdx + 1}</span> ` : ""}${esc(f.customer_name)} — ${esc(f.filename)}</strong> ${dirBadge}
            <div class="jmeta">${Math.max(1, Math.round(f.file_size / 1024))} KB${f.note ? ` · ${esc(f.note)}` : ""} · ${new Date(f.created_at * 1000).toLocaleTimeString()}</div>
          </div>
        </div>
        <div class="row-btns">
          ${ordBtns}
          <button class="btn btn-sm" data-view-type="exchange" data-view-id="${esc(f.id)}" data-view-name="${esc(f.filename)}" title="Open fullscreen viewer & crop-to-print">👁 View</button>
          <button class="btn btn-sm" data-prep-type="exchange" data-prep-id="${esc(f.id)}" title="Rotate, filter, sign, compress or OCR">✎ Edit / Sign</button>
          <a class="btn btn-sm" href="/api/counter/exchange/download/${esc(f.id)}" download>↓ Download</a>
          ${printBtn}
          <button class="btn btn-danger btn-sm" data-excdel="${esc(f.id)}">Shred</button>
        </div>
      </div>`;
    }).join("") || `<div class="empty">No customer exchange files yet.</div>`;

    wrap.querySelectorAll(".exchk").forEach((c) => c.addEventListener("change", () => {
      const id = c.dataset.exid;
      if (c.checked) { if (!exSelectedOrder.includes(id)) exSelectedOrder.push(id); }
      else exSelectedOrder = exSelectedOrder.filter((x) => x !== id);
      renderExCounterRows();
      updateExContextBar();
    }));
    wrap.querySelectorAll("[data-exup]").forEach((b) => b.addEventListener("click", () => {
      const i = exSelectedOrder.indexOf(b.dataset.exup);
      if (i > 0) { [exSelectedOrder[i - 1], exSelectedOrder[i]] = [exSelectedOrder[i], exSelectedOrder[i - 1]]; renderExCounterRows(); }
    }));
    wrap.querySelectorAll("[data-exdn]").forEach((b) => b.addEventListener("click", () => {
      const i = exSelectedOrder.indexOf(b.dataset.exdn);
      if (i >= 0 && i < exSelectedOrder.length - 1) { [exSelectedOrder[i + 1], exSelectedOrder[i]] = [exSelectedOrder[i], exSelectedOrder[i + 1]]; renderExCounterRows(); }
    }));
    wrap.querySelectorAll("[data-excdel]").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/counter/exchange/${encodeURIComponent(b.dataset.excdel)}`, { method: "DELETE" });
      exSelectedOrder = exSelectedOrder.filter((x) => x !== b.dataset.excdel);
      toast("Exchange file shredded."); loadExchangeCounter();
    }));
    wrap.querySelectorAll("[data-exprint]").forEach((b) => b.addEventListener("click", async () => {
      try {
        const res = await api(`/api/counter/exchange/${encodeURIComponent(b.dataset.exprint)}/to-print`, { method: "POST" });
        toast(`Moved to Print Queue as Ticket #${res.job.ticket_no}!`);
        loadJobs();
      } catch (e) { toast(e.message); }
    }));
    wrap.querySelectorAll("[data-prep-type]").forEach((b) => b.addEventListener("click", () => openPrep(b.dataset.prepType, b.dataset.prepId)));
    wrap.querySelectorAll("[data-view-type]").forEach((b) => b.addEventListener("click", () => openViewer(b.dataset.viewType, b.dataset.viewId, b.dataset.viewName, 1, false, "color")));
  }

  async function loadExchangeCounter() {
    try {
      const { files, customers } = await api("/api/counter/exchange");
      exItems = files || [];
      const sel = $("#exCustSel");
      if (sel) {
        const prev = sel.value;
        sel.innerHTML = (customers || []).length
          ? customers.map((c) => {
            const label = (c.customer_name && c.customer_name.trim() && c.customer_name.toLowerCase() !== "walk-in guest")
              ? c.customer_name
              : "Customer (No Name Yet)";
            return `<option value="${esc(c.customer_token)}">${esc(label)} · ${new Date(c.last_seen * 1000).toLocaleTimeString()}</option>`;
          }).join("")
          : `<option value="">No active customers yet (ask customer to scan QR)</option>`;
        if (prev && Array.from(sel.options).some((o) => o.value === prev)) sel.value = prev;
      }
      renderExCounterRows();
      updateExContextBar();
    } catch (_) {}
  }

  // Contextual Dropzone Tool Buttons
  if ($("#exActClear")) $("#exActClear").addEventListener("click", () => { exSelectedOrder = []; renderExCounterRows(); updateExContextBar(); });
  if ($("#exActCombine")) $("#exActCombine").addEventListener("click", async () => {
    try {
      const res = await api("/api/counter/exchange/combine-pdf", { method: "POST", body: JSON.stringify({ file_ids: exSelectedOrder }) });
      toast(`Combined into ${res.file.filename}!`); exSelectedOrder = []; loadExchangeCounter();
    } catch (e) { toast(e.message); }
  });
  if ($("#exActMerge")) $("#exActMerge").addEventListener("click", async () => {
    try {
      const res = await api("/api/counter/exchange/merge-pdfs", { method: "POST", body: JSON.stringify({ file_ids: exSelectedOrder }) });
      toast(`Merged into ${res.file.filename}!`); exSelectedOrder = []; loadExchangeCounter();
    } catch (e) { toast(e.message); }
  });
  if ($("#exActSplit")) $("#exActSplit").addEventListener("click", async () => {
    const rng = prompt("Enter pages to extract (e.g. 1-3, 5):", "1");
    if (!rng) return;
    try {
      const res = await api("/api/counter/exchange/split-pdf", { method: "POST", body: JSON.stringify({ file_id: exSelectedOrder[0], page_range: rng }) });
      toast(`Extracted ${res.pages} page(s) → ${res.file.filename}!`); exSelectedOrder = []; loadExchangeCounter();
    } catch (e) { toast(e.message); }
  });
  if ($("#exActCompress")) $("#exActCompress").addEventListener("click", async () => {
    const val = $("#exCmpPreset").value;
    let preset = "balanced", targetKb = null;
    if (val.startsWith("preset:")) preset = val.split(":")[1];
    else if (val === "kb:custom") {
      const raw = prompt("Enter target max size in KB (e.g. 50, 100, 200):", "100");
      if (!raw) return;
      targetKb = Math.max(5, parseInt(raw, 10) || 100);
    } else if (val.startsWith("kb:")) targetKb = parseInt(val.split(":")[1], 10);
    try {
      const res = await api("/api/counter/exchange/compress", { method: "POST", body: JSON.stringify({ file_id: exSelectedOrder[0], preset, target_kb: targetKb }) });
      toast(`Compressed → ${res.file.filename} (${Math.round(res.file.file_size / 1024)} KB)!`);
      exSelectedOrder = []; loadExchangeCounter();
    } catch (e) { toast(e.message); }
  });
  if ($("#exActPrintAll")) $("#exActPrintAll").addEventListener("click", async () => {
    try {
      const res = await api("/api/counter/exchange/print-all", { method: "POST", body: JSON.stringify({ file_ids: exSelectedOrder }) });
      toast(`Queued ${res.count} file(s) for Print Approval!`);
      exSelectedOrder = []; updateExContextBar(); renderExCounterRows(); loadJobs();
    } catch (e) { toast(e.message); }
  });

  // One-Click Repeat Last Job
  if ($("#repeatLastBtn")) $("#repeatLastBtn").addEventListener("click", async () => {
    try {
      const res = await api("/api/counter/jobs/repeat-last", { method: "POST" });
      toast(`Repeating ${res.filename} as Ticket #${res.ticket_no}!`);
      loadJobs();
    } catch (e) { toast(e.message); }
  });

  // Encrypted One-Click Backup Export / Restore
  if ($("#bkExportBtn")) $("#bkExportBtn").addEventListener("click", async () => {
    const pw = $("#bkExportPass").value;
    if (!pw || pw.length < 6) { toast("Backup password must be at least 6 characters."); return; }
    try {
      const resp = await fetch("/api/admin/backup/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: pw }),
        credentials: "same-origin",
      });
      if (!resp.ok) { const d = await resp.json().catch(() => ({})); throw new Error(d.detail || "Export failed"); }
      const blob = await resp.blob();
      const cd = resp.headers.get("Content-Disposition") || "";
      const m = cd.match(/filename="([^"]+)"/);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = m ? m[1] : "traybeam_cafe_backup.lpbackup";
      document.body.appendChild(a); a.click(); a.remove();
      URL.revokeObjectURL(url);
      $("#bkExportPass").value = "";
      toast("Encrypted backup downloaded!");
    } catch (e) { toast(e.message); }
  });
  if ($("#bkRestoreBtn")) $("#bkRestoreBtn").addEventListener("click", async () => {
    const f = $("#bkFileInput").files[0];
    const pw = $("#bkRestorePass").value;
    if (!f) { toast("Choose a .lpbackup file first."); return; }
    if (!pw) { toast("Enter the backup password."); return; }
    const fd = new FormData();
    fd.append("file", f);
    fd.append("password", pw);
    try {
      const resp = await fetch("/api/admin/backup/restore", { method: "POST", body: fd, credentials: "same-origin" });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "Restore failed");
      $("#bkRestorePass").value = ""; $("#bkFileInput").value = "";
      toast(`Restored! ${data.restored.settings} settings, ${data.restored.printers} printers, ${data.restored.staff} staff.`);
      loadSettings(); loadStaffAccounts();
    } catch (e) { toast(e.message); }
  });

  async function loadStorage() {
    try {
      const s = await api("/api/counter/storage");
      if ($("#pathUploads")) {
        $("#pathUploads").value = s.uploads_custom || "";
        $("#pathUploads").placeholder = `Default: ${s.uploads_default}`;
      }
      if ($("#pathExchange")) {
        $("#pathExchange").value = s.exchange_custom || "";
        $("#pathExchange").placeholder = `Default: ${s.exchange_default}`;
      }
      if ($("#pathDropzone")) {
        $("#pathDropzone").value = s.dropzone_custom || "";
        $("#pathDropzone").placeholder = `Default: ${s.dropzone_default}`;
      }
    } catch (_) {}
    try {
      const w = await api("/api/counter/watched-folder");
      if ($("#wfEnabled")) $("#wfEnabled").checked = Boolean(w.watch_enabled);
      if ($("#wfFolder")) $("#wfFolder").value = w.watch_folder || "";
      if ($("#wfAutoPrint")) $("#wfAutoPrint").checked = Boolean(w.watch_auto_print);
      if ($("#wfColorMode")) $("#wfColorMode").value = w.watch_color_mode || "bw";
    } catch (_) {}
  }

  $$(".subtab[data-settab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.settab;
      $$(".subtab[data-settab]").forEach((b) => b.classList.toggle("active", b === btn));
      ["shop", "pins", "staff", "privacy", "backup"].forEach((p) => {
        const el = $(`#setpane-${p}`);
        if (el) el.classList.toggle("hidden", p !== key);
      });
      if (key === "staff") loadStaffAccounts();
      if (key === "shop") loadSettings();
    });
  });

  $$(".subtab[data-dztab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.dztab;
      $$(".subtab[data-dztab]").forEach((b) => b.classList.toggle("active", b === btn));
      ["exchange", "pc", "storage"].forEach((p) => {
        const el = $(`#dzpane-${p}`);
        if (el) el.classList.toggle("hidden", p !== key);
      });
      if (key === "storage") loadStorage();
      if (key === "pc") loadDropzone();
      if (key === "exchange") loadExchangeCounter();
    });
  });
  $$("[data-openfolder]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try { await api("/api/counter/storage/open", { method: "POST", body: JSON.stringify({ folder: btn.dataset.openfolder }) }); }
      catch (e) { toast(e.message); }
    });
  });
  if ($("#stOpenDataBtn")) {
    $("#stOpenDataBtn").addEventListener("click", async () => {
      try { await api("/api/counter/storage/open", { method: "POST", body: JSON.stringify({ folder: "data" }) }); }
      catch (e) { toast(e.message); }
    });
  }
  if ($("#stSaveBtn")) {
    $("#stSaveBtn").addEventListener("click", async () => {
      try {
        await api("/api/counter/storage", {
          method: "PUT",
          body: JSON.stringify({
            uploads_dir: $("#pathUploads").value.trim(),
            exchange_dir: $("#pathExchange").value.trim(),
            dropzone_dir: $("#pathDropzone").value.trim(),
          }),
        });
        toast("Folder locations saved!");
        loadStorage();
      } catch (e) { toast(e.message); }
    });
  }
  if ($("#stResetBtn")) {
    $("#stResetBtn").addEventListener("click", async () => {
      try {
        await api("/api/counter/storage", { method: "PUT", body: JSON.stringify({ uploads_dir: "", exchange_dir: "", dropzone_dir: "" }) });
        toast("Reset all folders to default!");
        loadStorage();
      } catch (e) { toast(e.message); }
    });
  }
  if ($("#copyTunnelUrlBtn")) {
    $("#copyTunnelUrlBtn").addEventListener("click", async () => {
      const txt = ($("#tunnelUrlBox").textContent || "").trim();
      if (txt.startsWith("http")) {
        const ok = await copyText(txt);
        toast(ok ? "Copied 5G Drop HTTPS link!" : "Select & copy the link manually.");
      } else toast("Start 5G Drop from the desktop launcher first.");
    });
  }

  async function loadDropzone() {
    const { files } = await api("/api/owner/dropzone");
    $("#dzList").innerHTML = (files || []).map((f) =>
      `<div class="row-item"><div><strong>${esc(f.name)}</strong><div class="jmeta">${Math.max(1, Math.round(f.size / 1024))} KB</div></div><div class="row-btns"><button class="btn btn-sm" data-dzview="${esc(f.name)}">👁 View</button><button class="btn btn-hot btn-sm" data-dzedit="${esc(f.name)}">✎ Edit / Sign</button><a class="btn btn-sm" href="/api/owner/dropzone/download/${encodeURIComponent(f.name)}" download>↓ Download</a><button class="btn btn-danger btn-sm" data-dzdel="${esc(f.name)}">Shred</button></div></div>`
    ).join("") || `<div class="empty">No files in Owner Dropzone yet.</div>`;
    $("#dzList").querySelectorAll("[data-dzview]").forEach((b) => b.addEventListener("click", () => {
      openViewer("dropzone", b.dataset.dzview, b.dataset.dzview, 1, false, "color");
    }));
    $("#dzList").querySelectorAll("[data-dzedit]").forEach((b) => b.addEventListener("click", () => {
      openPrep("dropzone", b.dataset.dzedit);
    }));
    $("#dzList").querySelectorAll("[data-dzdel]").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/owner/dropzone/${encodeURIComponent(b.dataset.dzdel)}`, { method: "DELETE" });
      toast("File shredded."); loadDropzone(); if (state.activeTab === "tools") loadToolsWorkbench();
    }));
  }

  async function loadToolsWorkbench() {
    const sel = $("#tlSelectFile");
    const list = $("#tlFileList");
    if (!sel || !list) return;
    const prev = sel.value;
    const { files } = await api("/api/owner/dropzone");
    const arr = files || [];
    if ($("#tlCountBadge")) $("#tlCountBadge").textContent = `${arr.length} file${arr.length === 1 ? "" : "s"}`;
    sel.innerHTML = arr.length
      ? arr.map((f) => `<option value="${esc(f.name)}">${esc(f.name)} (${Math.max(1, Math.round(f.size / 1024))} KB)</option>`).join("")
      : `<option value="">— Upload an image or PDF above first —</option>`;
    if (prev && arr.some((f) => f.name === prev)) sel.value = prev;
    list.innerHTML = arr.map((f) =>
      `<div class="row-item"><div><strong>${esc(f.name)}</strong><div class="jmeta">${Math.max(1, Math.round(f.size / 1024))} KB</div></div><div class="row-btns"><button class="btn btn-sm" data-tlview="${esc(f.name)}">👁 View</button><button class="btn btn-hot btn-sm" data-tledit="${esc(f.name)}">✎ Edit Studio</button><a class="btn btn-sm" href="/api/owner/dropzone/download/${encodeURIComponent(f.name)}" download>↓ Download</a><button class="btn btn-danger btn-sm" data-tldel="${esc(f.name)}">Shred</button></div></div>`
    ).join("") || `<div class="empty">Upload any image or PDF above to compress, convert, or edit — zero customer needed.</div>`;
    list.querySelectorAll("[data-tlview]").forEach((b) => b.addEventListener("click", () => {
      openViewer("dropzone", b.dataset.tlview, b.dataset.tlview, 1, false, "color");
    }));
    list.querySelectorAll("[data-tledit]").forEach((b) => b.addEventListener("click", () => {
      openPrep("dropzone", b.dataset.tledit);
    }));
    list.querySelectorAll("[data-tldel]").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/owner/dropzone/${encodeURIComponent(b.dataset.tldel)}`, { method: "DELETE" });
      toast("File shredded."); loadToolsWorkbench(); loadDropzone();
    }));
  }

  async function loadClipboard() {
    const data = await api("/api/owner/clipboard");
    $("#clBox").value = data.current || "";
    const peers = data.peers || [];
    $("#clPeerSel").innerHTML = `<option value="">— Choose nearby TrayBeam PC (${peers.length}) —</option>` +
      peers.map((p) => `<option value="${esc(p.ip)}">${esc(p.name)} (${esc(p.ip)})</option>`).join("");
    $("#clHistList").innerHTML = (data.history || []).map((h) =>
      `<div class="row-item"><div><strong>${esc(h.preview)}</strong><div class="jmeta">${esc(h.source)} · ${new Date(h.ts * 1000).toLocaleTimeString()}</div></div><button class="btn btn-sm" data-cluse="${esc(h.text)}">Load</button></div>`
    ).join("") || `<div class="empty">No clipboard entries yet.</div>`;
    $("#clHistList").querySelectorAll("[data-cluse]").forEach((b) => b.addEventListener("click", () => { $("#clBox").value = b.dataset.cluse; }));
  }

  $("#copyStaffUrlBtn").addEventListener("click", async () => {
    const ok = await copyText($("#staffUrlBox").textContent);
    toast(ok ? "Staff login URL copied!" : "Select & copy the link manually.");
  });
  $("#remPauseBtn").addEventListener("click", () => { if (remWs) closeOwnerScreen(); else startOwnerScreen(); });
  $("#remRightBtn").addEventListener("click", () => { remRight = !remRight; $("#remRightBtn").textContent = remRight ? "Click: Right" : "Click: Left"; });
  $("#remKbBtn").addEventListener("click", () => { remKb = !remKb; $("#remKbBtn").textContent = remKb ? "⌨ Keys: Live" : "⌨ Keys: Off"; });
  $("#remShotBtn").addEventListener("click", () => window.open(`/api/owner/remote/screenshot?t=${Date.now()}`, "_blank"));
  $("#remTypeBtn").addEventListener("click", () => { sendOwnerRemote({ type: "text", text: $("#remTypeInput").value, press_enter: false }); $("#remTypeInput").value = ""; });
  $("#remEnterBtn").addEventListener("click", () => { sendOwnerRemote({ type: "text", text: $("#remTypeInput").value, press_enter: true }); $("#remTypeInput").value = ""; });
  $$("[data-rkey]").forEach((b) => b.addEventListener("click", () => sendOwnerRemote({ type: "key", key: b.dataset.rkey })));
  $$("[data-rhot]").forEach((b) => b.addEventListener("click", () => sendOwnerRemote({ type: "hotkey", hotkey: b.dataset.rhot })));
  $$("[data-rmed]").forEach((b) => b.addEventListener("click", () => sendOwnerRemote({ type: "media", action: b.dataset.rmed })));
  $$("[data-rapp]").forEach((b) => b.addEventListener("click", () => sendOwnerRemote({ type: "launch", app: b.dataset.rapp })));
  $$("[data-rpow]").forEach((b) => b.addEventListener("click", () => {
    const a = b.dataset.rpow;
    if ((a === "restart" || a === "shutdown") && !confirm(`Confirm PC ${a}?`)) return;
    sendOwnerRemote({ type: "power", action: a, confirm: true });
  }));
  window.addEventListener("keydown", (e) => {
    if (!remKb || !$("#tab-remote").classList.contains("active")) return;
    const tag = (e.target?.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return;
    if (["Control", "Shift", "Alt", "Meta"].includes(e.key)) return;
    e.preventDefault();
    sendOwnerRemote({ type: "raw_key", key: e.key, ctrl: e.ctrlKey, shift: e.shiftKey, alt: e.altKey, meta: e.metaKey });
  });
  const remImg = $("#remScreenImg");
  remImg.addEventListener("pointerdown", (e) => {
    const r = remImg.getBoundingClientRect();
    if (!r.width) return;
    sendOwnerRemote({ type: "click", button: remRight || e.button === 2 ? "right" : "left", nx: (e.clientX - r.left) / r.width, ny: (e.clientY - r.top) / r.height });
  });
  remImg.addEventListener("wheel", (e) => { e.preventDefault(); sendOwnerRemote({ type: "scroll", dy: e.deltaY > 0 ? -1.5 : 1.5 }); }, { passive: false });
  remImg.addEventListener("contextmenu", (e) => e.preventDefault());

  const pad = $("#remPad");
  let px = null, py = null;
  pad.addEventListener("pointerdown", (e) => { pad.setPointerCapture(e.pointerId); px = e.clientX; py = e.clientY; });
  pad.addEventListener("pointermove", (e) => {
    if (px === null) return;
    sendOwnerRemote({ type: "move_rel", dx: (e.clientX - px) * 1.9, dy: (e.clientY - py) * 1.9 });
    px = e.clientX; py = e.clientY;
  });
  pad.addEventListener("pointerup", () => { px = null; py = null; });
  $("#remPadL").addEventListener("click", () => sendOwnerRemote({ type: "click", button: "left" }));
  $("#remPadR").addEventListener("click", () => sendOwnerRemote({ type: "click", button: "right" }));
  $("#remPadD").addEventListener("click", () => { remDrag = !remDrag; $("#remPadD").textContent = remDrag ? "Drop" : "Drag"; sendOwnerRemote({ type: "mouse_state", button: "left", down: remDrag }); });

  $("#hpRefreshBtn").addEventListener("click", loadHealth);
  $("#exCounterRefreshBtn").addEventListener("click", loadExchangeCounter);
  $("#exCounterSendBtn").addEventListener("click", async () => {
    const ctok = $("#exCustSel").value;
    const inp = $("#exCounterInput");
    if (!ctok) { toast("Select an active customer first!"); return; }
    if (!inp.files.length) { toast("Choose at least one file to send."); return; }
    const fd = new FormData();
    fd.append("customer_token", ctok);
    fd.append("note", $("#exCounterNote").value.trim());
    Array.from(inp.files).forEach((f) => fd.append("files", f));
    const res = await fetch("/api/counter/exchange/send", { method: "POST", body: fd, credentials: "same-origin" });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      inp.value = "";
      $("#exCounterNote").value = "";
      toast(`Sent ${(data.files || []).length} file(s) to customer (manual download)!`);
      loadExchangeCounter();
    } else {
      toast(data.detail || "Could not send file.");
    }
  });
  const TOOL_ALLOWED_EXTS = new Set([".pdf", ".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".tif", ".tiff"]);

  async function _uploadDropzoneFiles(fileList, opts = {}) {
    const all = Array.from(fileList || []);
    if (!all.length) return [];
    const filterExt = Boolean(opts.toolsOnly);
    const chosen = filterExt
      ? all.filter((f) => {
          const m = (f.name || "").toLowerCase().match(/\.[^.]+$/);
          return m && TOOL_ALLOWED_EXTS.has(m[0]);
        })
      : all;
    const skipped = all.length - chosen.length;
    if (!chosen.length) {
      toast(filterExt ? "No supported PDF/image files found in selection." : "No files selected.");
      return [];
    }
    const statusEl = opts.statusEl || null;
    const uploadedAll = [];
    const errorsAll = [];
    const BATCH = 10;
    for (let i = 0; i < chosen.length; i += BATCH) {
      const slice = chosen.slice(i, i + BATCH);
      if (statusEl) statusEl.textContent = `Uploading ${Math.min(i + slice.length, chosen.length)} / ${chosen.length}...`;
      const fd = new FormData();
      slice.forEach((f) => fd.append("files", f, f.name));
      const res = await fetch("/api/owner/dropzone/upload", { method: "POST", body: fd, credentials: "same-origin" });
      const data = await res.json().catch(() => ({}));
      if (data.uploaded && data.uploaded.length) uploadedAll.push(...data.uploaded);
      if (data.errors && data.errors.length) errorsAll.push(...data.errors);
      else if (!res.ok) errorsAll.push(data.detail || `Batch failed (${res.status})`);
    }
    const skipNote = skipped ? ` · ${skipped} skipped (unsupported)` : "";
    const errNote = errorsAll.length ? ` · ${errorsAll.length} rejected` : "";
    if (statusEl) statusEl.textContent = `Uploaded ${uploadedAll.length} file(s)${skipNote}${errNote}`;
    if (uploadedAll.length) {
      toast(`Uploaded ${uploadedAll.length} file(s)${skipNote}${errNote}`);
    } else {
      toast(errorsAll[0] || "Upload failed.");
    }
    return uploadedAll;
  }

  async function _uploadFolderAsZip(fileList, statusEl = null) {
    const all = Array.from(fileList || []);
    if (!all.length) return null;
    const firstRel = (all[0].webkitRelativePath || all[0].name || "Folder").replace(/\\/g, "/");
    const folderName = firstRel.includes("/") ? firstRel.split("/")[0] : "Folder";
    if (statusEl) statusEl.textContent = `Zipping & uploading folder '${folderName}' (${all.length} files)...`;
    const fd = new FormData();
    fd.append("folder_name", folderName);
    all.forEach((f) => {
      fd.append("files", f, f.name);
      fd.append("rel_paths", f.webkitRelativePath || f.name);
    });
    const res = await fetch("/api/owner/dropzone/upload-folder", { method: "POST", body: fd, credentials: "same-origin" });
    const data = await res.json().catch(() => ({}));
    if (res.ok && data.ok) {
      const mb = Math.max(0.1, (data.size_bytes || 0) / (1024 * 1024)).toFixed(1);
      const blk = (data.blocked || []).length ? ` · ${data.blocked.length} blocked` : "";
      if (statusEl) statusEl.textContent = `Ready: ${data.zip_name} (${data.file_count} files · ${mb} MB${blk})`;
      toast(`Folder zipped & uploaded: ${data.zip_name} (${data.file_count} files)`);
      return data.zip_name;
    }
    const errMsg = data.detail || "Folder upload failed.";
    if (statusEl) statusEl.textContent = errMsg;
    toast(errMsg);
    return null;
  }

  $("#dzRefreshBtn").addEventListener("click", loadDropzone);
  if ($("#dzPickFilesBtn")) $("#dzPickFilesBtn").addEventListener("click", () => $("#dzInput") && $("#dzInput").click());
  if ($("#dzPickFolderBtn")) $("#dzPickFolderBtn").addEventListener("click", () => $("#dzFolderInput") && $("#dzFolderInput").click());
  if ($("#dzInput")) $("#dzInput").addEventListener("change", async (e) => {
    const inp = e.target;
    if (!inp.files || !inp.files.length) return;
    await _uploadDropzoneFiles(inp.files, { toolsOnly: false, statusEl: $("#dzSelStatus") });
    inp.value = "";
    loadDropzone();
    if (state.activeTab === "tools") loadToolsWorkbench();
  });
  if ($("#dzFolderInput")) $("#dzFolderInput").addEventListener("change", async (e) => {
    const inp = e.target;
    if (!inp.files || !inp.files.length) return;
    await _uploadFolderAsZip(inp.files, $("#dzSelStatus"));
    inp.value = "";
    loadDropzone();
    if (state.activeTab === "tools") loadToolsWorkbench();
  });
  $("#clPullBtn").addEventListener("click", loadClipboard);
  $("#clPushBtn").addEventListener("click", async () => {
    await api("/api/owner/clipboard", { method: "POST", body: JSON.stringify({ text: $("#clBox").value }) });
    toast("Copied to host PC clipboard!"); loadClipboard();
  });
  $("#clClearBtn").addEventListener("click", async () => {
    await api("/api/owner/clipboard", { method: "DELETE" });
    $("#clBox").value = ""; toast("Clipboard wiped."); loadClipboard();
  });
  $("#clPeerSel").addEventListener("change", () => { if ($("#clPeerSel").value) $("#clPeerIp").value = $("#clPeerSel").value; });
  $("#clBeamBtn").addEventListener("click", async () => {
    const ip = $("#clPeerIp").value.trim() || $("#clPeerSel").value;
    if (!ip) { toast("Select a peer PC or enter its IP!"); return; }
    try {
      const res = await api("/api/owner/clipboard/send-peer", { method: "POST", body: JSON.stringify({ target_ip: ip, text: $("#clBox").value }) });
      toast(res.message);
    } catch (e) { toast(e.message); }
  });

  if ($("#wfSaveBtn")) {
    $("#wfSaveBtn").addEventListener("click", async () => {
      try {
        await api("/api/counter/watched-folder", {
          method: "PUT",
          body: JSON.stringify({
            watch_folder: $("#wfFolder").value.trim(),
            watch_enabled: $("#wfEnabled").checked,
            watch_auto_print: $("#wfAutoPrint").checked,
            watch_color_mode: $("#wfColorMode").value,
          }),
        });
        toast("Watched Folder settings saved!");
        loadStorage();
      } catch (e) { toast(e.message); }
    });
  }

  // ---------- Unified Edit / Prep File Drawer ----------
  const sigCanvas = $("#prepSigCanvas");
  let sigDrawing = false, sigHasInk = false;
  if (sigCanvas) {
    const ctx = sigCanvas.getContext("2d");
    ctx.strokeStyle = "#111827";
    ctx.lineWidth = 2.6;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    const pt = (e) => {
      const r = sigCanvas.getBoundingClientRect();
      return { x: ((e.clientX - r.left) / r.width) * sigCanvas.width, y: ((e.clientY - r.top) / r.height) * sigCanvas.height };
    };
    sigCanvas.addEventListener("pointerdown", (e) => {
      sigDrawing = true; sigHasInk = true;
      state.prep.stampDataUrl = "";
      sigCanvas.setPointerCapture(e.pointerId);
      const p = pt(e); ctx.beginPath(); ctx.moveTo(p.x, p.y);
    });
    sigCanvas.addEventListener("pointermove", (e) => {
      if (!sigDrawing) return;
      const p = pt(e); ctx.lineTo(p.x, p.y); ctx.stroke();
    });
    sigCanvas.addEventListener("pointerup", () => { sigDrawing = false; });
    sigCanvas.addEventListener("pointercancel", () => { sigDrawing = false; });
  }
  if ($("#prepSigClear")) {
    $("#prepSigClear").addEventListener("click", () => {
      if (sigCanvas) sigCanvas.getContext("2d").clearRect(0, 0, sigCanvas.width, sigCanvas.height);
      sigHasInk = false;
      state.prep.stampDataUrl = "";
      if ($("#prepSigFile")) $("#prepSigFile").value = "";
    });
  }
  if ($("#prepSigFile")) {
    $("#prepSigFile").addEventListener("change", (e) => {
      const f = e.target.files && e.target.files[0];
      if (!f) return;
      const reader = new FileReader();
      reader.onload = () => { state.prep.stampDataUrl = String(reader.result || ""); toast("Stamp image loaded — click Stamp Page."); };
      reader.readAsDataURL(f);
    });
  }

  function prepPreviewUrl() {
    const p = state.prep;
    const base = p.sourceType === "exchange"
      ? `/api/counter/exchange/${encodeURIComponent(p.itemId)}/preview`
      : (p.sourceType === "dropzone"
        ? `/api/owner/dropzone/preview/${encodeURIComponent(p.itemId)}`
        : `/api/counter/jobs/${encodeURIComponent(p.itemId)}/preview`);
    return `${base}?page=${p.page}&t=${Date.now()}`;
  }

  function renderPrepView() {
    const p = state.prep;
    const isPdf = p.ext === ".pdf";
    $("#prepTitle").textContent = `Edit / Prep — ${p.filename}`;
    $("#prepMeta").textContent = `${p.ext.toUpperCase().replace(".", "") || "FILE"} · ${Math.max(1, Math.round((p.sizeBytes || 0) / 1024))} KB · ${p.pages} page(s)`;
    $("#prepImg").src = prepPreviewUrl();
    $("#prepPageLbl").textContent = `${p.page + 1} / ${Math.max(1, p.pages)}`;
    $("#prepPrev").disabled = p.page <= 0;
    $("#prepNext").disabled = p.page >= p.pages - 1;
    $("#prepDelPageBtn").classList.toggle("hidden", !isPdf || p.pages <= 1);
    $("#prepSignDetails").classList.toggle("hidden", !isPdf);
    if ($("#prepFltOrig")) $("#prepFltOrig").classList.toggle("hidden", !p.hasOriginal);
    if ($("#prepSearchPdfBtn")) $("#prepSearchPdfBtn").textContent = isPdf ? "Make Searchable" : "Save Searchable PDF ↓";
    if ($("#prepPdfTools")) $("#prepPdfTools").classList.toggle("hidden", !isPdf);
    if ($("#prepImgTools")) $("#prepImgTools").classList.toggle("hidden", isPdf);
    const ost = p.ocrStatus || {};
    $("#prepOcrNote").textContent = ost.rapidocr
      ? `Offline AI OCR (RapidOCR${ost.opencv ? " + OpenCV Deskew" : ""}) + Searchable PDF ready.`
      : (ost.windows_ocr
        ? "Windows built-in offline OCR + Searchable PDF ready (zero download)."
        : (p.ocrAvailable
          ? "Native PDF text + local OCR ready (100% offline)."
          : "Extracts digital PDF text offline."));
  }

  async function refreshPrepInfo() {
    const p = state.prep;
    const info = await api("/api/counter/prep/info", {
      method: "POST",
      body: JSON.stringify({ source_type: p.sourceType, item_id: p.itemId, pdf_password: p.pdfPassword }),
    });
    p.filename = info.filename;
    p.ext = info.ext;
    p.sizeBytes = info.size_bytes;
    p.pages = Math.max(1, info.pages || 1);
    p.hasOriginal = Boolean(info.has_original);
    p.ocrAvailable = Boolean(info.ocr_available);
    p.ocrStatus = info.ocr_status || null;
    if (p.page >= p.pages) p.page = p.pages - 1;
    $("#prepPassRow").classList.toggle("hidden", info.pages > 0 || info.ext !== ".pdf");
    renderPrepView();
  }

  async function openPrep(sourceType, itemId) {
    closeJobMenu();
    state.prep = { sourceType, itemId, filename: "...", ext: "", sizeBytes: 0, pages: 1, page: 0, pdfPassword: "", stampDataUrl: "", ocrAvailable: false };
    $("#prepOcrOut").classList.add("hidden");
    $("#prepOcrCopyBtn").classList.add("hidden");
    $("#prepOcrOut").value = "";
    $("#prepPdfPass").value = "";
    $("#prepModal").classList.remove("hidden");
    try { await refreshPrepInfo(); } catch (e) { toast(e.message); }
  }

  async function afterPrepEdit(msg) {
    toast(msg);
    await refreshPrepInfo();
    if (state.prep.sourceType === "job") loadJobs();
    else if (state.prep.sourceType === "dropzone") { loadDropzone(); loadToolsWorkbench(); }
    else loadExchangeCounter();
  }

  if ($("#prepClose")) $("#prepClose").addEventListener("click", () => $("#prepModal").classList.add("hidden"));
  if ($("#prepPrev")) $("#prepPrev").addEventListener("click", () => { if (state.prep.page > 0) { state.prep.page--; renderPrepView(); } });
  if ($("#prepNext")) $("#prepNext").addEventListener("click", () => { if (state.prep.page < state.prep.pages - 1) { state.prep.page++; renderPrepView(); } });
  if ($("#prepUnlockBtn")) $("#prepUnlockBtn").addEventListener("click", async () => {
    state.prep.pdfPassword = $("#prepPdfPass").value;
    try { await refreshPrepInfo(); toast("Unlocked in RAM for editing."); } catch (e) { toast(e.message); }
  });
  if ($("#prepRotBtn")) $("#prepRotBtn").addEventListener("click", async () => {
    try {
      await api("/api/counter/prep/rotate", {
        method: "POST",
        body: JSON.stringify({ source_type: state.prep.sourceType, item_id: state.prep.itemId, page_index: state.prep.page, degrees: 90, pdf_password: state.prep.pdfPassword }),
      });
      await afterPrepEdit("Rotated 90°!");
    } catch (e) { toast(e.message); }
  });
  if ($("#prepDelPageBtn")) $("#prepDelPageBtn").addEventListener("click", async () => {
    if (!confirm(`Delete page ${state.prep.page + 1} permanently?`)) return;
    try {
      await api("/api/counter/prep/delete-page", {
        method: "POST",
        body: JSON.stringify({ source_type: state.prep.sourceType, item_id: state.prep.itemId, page_index: state.prep.page, pdf_password: state.prep.pdfPassword }),
      });
      await afterPrepEdit("Page deleted!");
    } catch (e) { toast(e.message); }
  });
  async function runPrepBusy(label, btn, fn) {
    const bar = $("#prepBusyBar");
    const txt = $("#prepBusyText");
    const prevTxt = btn ? btn.textContent : "";
    if (bar) bar.classList.remove("hidden");
    if (txt) txt.textContent = label;
    if (btn) { btn.disabled = true; btn.textContent = "Processing..."; }
    try {
      return await fn();
    } finally {
      if (bar) bar.classList.add("hidden");
      if (btn) { btn.disabled = false; btn.textContent = prevTxt; }
    }
  }

  if ($("#prepFltOrig")) $("#prepFltOrig").addEventListener("click", () => runPrepBusy("RESTORING ORIGINAL FILE...", $("#prepFltOrig"), async () => {
    try {
      await api("/api/counter/prep/restore-original", {
        method: "POST",
        body: JSON.stringify({ source_type: state.prep.sourceType, item_id: state.prep.itemId, pdf_password: state.prep.pdfPassword }),
      });
      await afterPrepEdit("Restored untouched original file!");
    } catch (e) { toast(e.message); }
  }));
  if ($("#prepFltColor")) $("#prepFltColor").addEventListener("click", () => runPrepBusy("APPLYING MAGIC COLOR...", $("#prepFltColor"), async () => {
    try {
      await api("/api/counter/prep/filter", {
        method: "POST",
        body: JSON.stringify({ source_type: state.prep.sourceType, item_id: state.prep.itemId, scan_filter: "magic_color", pdf_password: state.prep.pdfPassword }),
      });
      await afterPrepEdit("Applied Magic Color from original!");
    } catch (e) { toast(e.message); }
  }));
  if ($("#prepFltBw")) $("#prepFltBw").addEventListener("click", () => runPrepBusy("APPLYING CRISP B&W...", $("#prepFltBw"), async () => {
    try {
      await api("/api/counter/prep/filter", {
        method: "POST",
        body: JSON.stringify({ source_type: state.prep.sourceType, item_id: state.prep.itemId, scan_filter: "crisp_bw", pdf_password: state.prep.pdfPassword }),
      });
      await afterPrepEdit("Applied print-grade B&W (Original saved for undo)!");
    } catch (e) { toast(e.message); }
  }));
  if ($("#prepCmpBtn")) $("#prepCmpBtn").addEventListener("click", async () => {
    const val = $("#prepCmpSel").value;
    let preset = "balanced", targetKb = null;
    if (val.startsWith("preset:")) preset = val.split(":")[1];
    else if (val === "kb:custom") {
      const raw = prompt("Enter target max size in KB (e.g. 50, 100, 200):", "100");
      if (!raw) return;
      targetKb = Math.max(5, parseInt(raw, 10) || 100);
    } else if (val.startsWith("kb:")) targetKb = parseInt(val.split(":")[1], 10);
    try {
      const res = await api("/api/counter/prep/compress", {
        method: "POST",
        body: JSON.stringify({ source_type: state.prep.sourceType, item_id: state.prep.itemId, preset, target_kb: targetKb, pdf_password: state.prep.pdfPassword }),
      });
      await afterPrepEdit(`Compressed to ${res.size_kb} KB!`);
    } catch (e) { toast(e.message); }
  });
  if ($("#prepStampBtn")) $("#prepStampBtn").addEventListener("click", async () => {
    const dataUrl = state.prep.stampDataUrl || (sigHasInk && sigCanvas ? sigCanvas.toDataURL("image/png") : "");
    if (!dataUrl) { toast("Draw a signature or pick a PNG stamp first."); return; }
    try {
      await api("/api/counter/prep/stamp", {
        method: "POST",
        body: JSON.stringify({
          source_type: state.prep.sourceType,
          item_id: state.prep.itemId,
          page_index: state.prep.page,
          sig_data_url: dataUrl,
          position: $("#prepSigPos").value,
          width_ratio: 0.28,
          pdf_password: state.prep.pdfPassword,
        }),
      });
      await afterPrepEdit("Signature stamped onto page!");
    } catch (e) { toast(e.message); }
  });
  if ($("#prepOcrBtn")) $("#prepOcrBtn").addEventListener("click", () => runPrepBusy("RUNNING OFFLINE AI OCR (FIRST RUN LOADS MODEL)...", $("#prepOcrBtn"), async () => {
    try {
      const res = await api("/api/counter/prep/ocr", {
        method: "POST",
        body: JSON.stringify({ source_type: state.prep.sourceType, item_id: state.prep.itemId, pdf_password: state.prep.pdfPassword }),
      });
      const outEl = $("#prepOcrOut");
      const text = (res.text || "").trim();
      outEl.value = text || (res.message || "No readable text detected on this document.");
      outEl.classList.remove("hidden");
      $("#prepOcrCopyBtn").classList.toggle("hidden", !text);
      const eng = res.engine || "local";
      const detail = res.message || `${text.length} chars extracted`;
      $("#prepOcrNote").textContent = `${eng} · ${detail}`;
      outEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
      toast(text ? `Extracted ${text.length} chars!` : "No readable text found.");
    } catch (e) { toast(e.message); }
  }));
  async function prepDownload(url, payload, fallbackName) {
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      credentials: "same-origin",
    });
    if (!resp.ok) {
      const d = await resp.json().catch(() => ({}));
      throw new Error(d.detail || `Error (${resp.status})`);
    }
    const blob = await resp.blob();
    const cd = resp.headers.get("Content-Disposition") || "";
    const m = cd.match(/filename="([^"]+)"/);
    const a = document.createElement("a");
    const u = URL.createObjectURL(blob);
    a.href = u;
    a.download = m ? m[1] : fallbackName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(u);
    return resp;
  }

  if ($("#prepSearchPdfBtn")) $("#prepSearchPdfBtn").addEventListener("click", () => runPrepBusy("MAKING ORIGINAL PDF SEARCHABLE (OCR)...", $("#prepSearchPdfBtn"), async () => {
    try {
      if (state.prep.ext === ".pdf") {
        const res = await api("/api/counter/prep/searchable-pdf", {
          method: "POST",
          body: JSON.stringify({ source_type: state.prep.sourceType, item_id: state.prep.itemId, pdf_password: state.prep.pdfPassword }),
        });
        $("#prepOcrNote").textContent = `${res.engine} · Original PDF is now Ctrl+F searchable (${res.lines} line(s), ${res.size_kb} KB)!`;
        await afterPrepEdit(`Original PDF is now searchable (${res.lines} lines)!`);
      } else {
        const resp = await prepDownload("/api/counter/prep/searchable-pdf", {
          source_type: state.prep.sourceType, item_id: state.prep.itemId, pdf_password: state.prep.pdfPassword,
        }, "searchable.pdf");
        toast(`Searchable PDF saved (${resp.headers.get("X-OCR-Lines") || 0} text lines)!`);
      }
    } catch (e) { toast(e.message); }
  }));
  if ($("#prepPageNumBtn")) $("#prepPageNumBtn").addEventListener("click", async () => {
    try {
      await api("/api/counter/prep/page-numbers", { method: "POST", body: JSON.stringify({ source_type: state.prep.sourceType, item_id: state.prep.itemId, position: "bottom_center", pdf_password: state.prep.pdfPassword }) });
      await afterPrepEdit("Page numbers added!");
    } catch (e) { toast(e.message); }
  });
  if ($("#prepReverseBtn")) $("#prepReverseBtn").addEventListener("click", async () => {
    try {
      await api("/api/counter/prep/reverse", { method: "POST", body: JSON.stringify({ source_type: state.prep.sourceType, item_id: state.prep.itemId, pdf_password: state.prep.pdfPassword }) });
      await afterPrepEdit("Page order reversed!");
    } catch (e) { toast(e.message); }
  });
  if ($("#prepRepairBtn")) $("#prepRepairBtn").addEventListener("click", async () => {
    try {
      const res = await api("/api/counter/prep/repair", { method: "POST", body: JSON.stringify({ source_type: state.prep.sourceType, item_id: state.prep.itemId, pdf_password: state.prep.pdfPassword }) });
      await afterPrepEdit(`Repaired & flattened (${res.size_kb} KB)!`);
    } catch (e) { toast(e.message); }
  });
  if ($("#prepWmBtn")) $("#prepWmBtn").addEventListener("click", async () => {
    const txt = ($("#prepWmInput").value || "").trim() || "CONFIDENTIAL";
    try {
      await api("/api/counter/prep/watermark", { method: "POST", body: JSON.stringify({ source_type: state.prep.sourceType, item_id: state.prep.itemId, text: txt, opacity: 0.22, pdf_password: state.prep.pdfPassword }) });
      await afterPrepEdit(`Watermarked "${txt}"!`);
    } catch (e) { toast(e.message); }
  });
  if ($("#prepToPngBtn")) $("#prepToPngBtn").addEventListener("click", async () => {
    try { await prepDownload("/api/counter/prep/pdf-to-images", { source_type: state.prep.sourceType, item_id: state.prep.itemId, fmt: "png", dpi: 180, pdf_password: state.prep.pdfPassword }, "pages_png.zip"); toast("Exported PNG ZIP!"); }
    catch (e) { toast(e.message); }
  });
  if ($("#prepToJpgBtn")) $("#prepToJpgBtn").addEventListener("click", async () => {
    try { await prepDownload("/api/counter/prep/pdf-to-images", { source_type: state.prep.sourceType, item_id: state.prep.itemId, fmt: "jpg", dpi: 180, pdf_password: state.prep.pdfPassword }, "pages_jpg.zip"); toast("Exported JPG ZIP!"); }
    catch (e) { toast(e.message); }
  });
  if ($("#prepLockBtn")) $("#prepLockBtn").addEventListener("click", async () => {
    const np = ($("#prepLockPass").value || "").trim();
    if (np.length < 3) { toast("Enter at least 3 characters for lock password."); return; }
    try {
      await prepDownload("/api/counter/prep/encrypt", { source_type: state.prep.sourceType, item_id: state.prep.itemId, new_password: np, pdf_password: state.prep.pdfPassword }, "locked.pdf");
      $("#prepLockPass").value = "";
      toast("Downloaded AES-256 locked PDF copy!");
    } catch (e) { toast(e.message); }
  });
  if ($("#prepUnlockDlBtn")) $("#prepUnlockDlBtn").addEventListener("click", async () => {
    const pw = state.prep.pdfPassword || prompt("Enter PDF password to stream unlocked copy in RAM:");
    if (pw === null) return;
    try {
      await prepDownload("/api/counter/prep/unlock-download", { source_type: state.prep.sourceType, item_id: state.prep.itemId, pdf_password: pw }, "unlocked.pdf");
      toast("Streamed unlocked PDF copy (zero disk copy saved)!");
    } catch (e) { toast(e.message); }
  });
  if ($("#prepImgConvBtn")) $("#prepImgConvBtn").addEventListener("click", async () => {
    const w = parseInt($("#prepImgW").value, 10) || null;
    const h = parseInt($("#prepImgH").value, 10) || null;
    const fmt = $("#prepImgFmt").value;
    try {
      await prepDownload("/api/counter/prep/img-convert", { source_type: state.prep.sourceType, item_id: state.prep.itemId, out_fmt: fmt, width: w, height: h, quality: 92 }, `converted.${fmt}`);
      toast(`Downloaded converted ${fmt.toUpperCase()}!`);
    } catch (e) { toast(e.message); }
  });

  if ($("#prepOcrCopyBtn")) $("#prepOcrCopyBtn").addEventListener("click", async () => {
    const ok = await copyText($("#prepOcrOut").value || "");
    toast(ok ? "Extracted text copied!" : "Select & copy text manually.");
  });

  if ($("#themeBtn")) {
    $("#themeBtn").addEventListener("click", toggleTheme);
  }
  if ($("#langBtn")) {
    $("#langBtn").addEventListener("click", () => {
      state.lang = state.lang === "en" ? "hi" : "en";
      localStorage.setItem("lp_lang", state.lang);
      applyDashLang();
      updateTelemetryStrip();
    });
  }
  window.addEventListener("keydown", (e) => {
    const tag = (e.target?.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "d" || e.key === "D") toggleTheme();
    else if (e.key === "c" || e.key === "C") openQuickCollect();
    else if ((e.key === "r" || e.key === "R") && $("#repeatLastBtn") && !$("#repeatLastBtn").classList.contains("hidden")) {
      $("#repeatLastBtn").click();
    } else if ((e.key === "a" || e.key === "A") && state.activeTab === "orders") {
      const first = document.querySelector("[data-approve]");
      if (first) first.click();
    }
  });

  $("#pvClose").addEventListener("click", () => $("#previewModal").classList.add("hidden"));

  // ---------- Quick Collect Terminal (Zero-Fee Local UPI Gateway) ----------
  state.qcTag = "CSC Form";
  state.qcActiveId = "";

  async function loadQuickCollects() {
    try {
      const data = await api("/api/counter/quick-collect");
      const sel = $("#qcCustomerSel");
      if (sel) {
        const cur = sel.value;
        sel.innerHTML = `<option value="">Walk-In Counter QR (Show on PC Screen)</option>` +
          (data.customers || []).map((c) => `<option value="${esc(c.customer_token)}">Send to Phone: ${esc(c.customer_name || "Customer")}</option>`).join("");
        if (cur) sel.value = cur;
      }
      const list = $("#qcHistoryList");
      if (list) {
        list.innerHTML = (data.items || []).map((x) => {
          const stBadge = x.paid
            ? `<span class="badge b-paid">PAID · ${esc(String(x.payment_method || "UPI").toUpperCase())}</span>`
            : (x.payment_claimed ? `<span class="badge b-claimed">PAYMENT CLAIMED</span>` : `<span class="badge b-unpaid">PENDING</span>`);
          const btns = x.paid
            ? `<button type="button" class="btn btn-sm" data-qc-unpay="${esc(x.id)}">Undo</button>`
            : `<button type="button" class="btn btn-ok btn-sm" data-qc-pay="${esc(x.id)}" data-qcm="upi">UPI ✓</button>
               <button type="button" class="btn btn-sm" data-qc-pay="${esc(x.id)}" data-qcm="cash">CASH ✓</button>
               <button type="button" class="btn btn-danger btn-sm" data-qc-del="${esc(x.id)}">✕</button>`;
          return `<div class="row-item">
            <div><strong>#${x.receipt_no} · ${esc(x.service_tag)} · ${esc(x.currency)}${Number(x.amount).toFixed(2)}</strong>
              <div class="jmeta">${esc(x.customer_name)}${x.note ? ` · ${esc(x.note)}` : ""}</div></div>
            <div class="row-btns">${stBadge}${btns}</div>
          </div>`;
        }).join("") || `<div class="empty">No Quick Collect bills yet.</div>`;
        list.querySelectorAll("[data-qc-pay]").forEach((b) => b.addEventListener("click", async () => {
          await api(`/api/counter/quick-collect/${b.dataset.qcPay}/paid`, { method: "POST", body: JSON.stringify({ paid: true, payment_method: b.dataset.qcm }) });
          toast(`Marked ${b.dataset.qcm.toUpperCase()} paid!`);
          loadQuickCollects();
          if (state.activeTab === "revenue") loadRevenue();
        }));
        list.querySelectorAll("[data-qc-unpay]").forEach((b) => b.addEventListener("click", async () => {
          await api(`/api/counter/quick-collect/${b.dataset.qcUnpay}/paid`, { method: "POST", body: JSON.stringify({ paid: false, payment_method: "" }) });
          loadQuickCollects();
        }));
        list.querySelectorAll("[data-qc-del]").forEach((b) => b.addEventListener("click", async () => {
          await api(`/api/counter/quick-collect/${b.dataset.qcDel}`, { method: "DELETE" });
          loadQuickCollects();
        }));
      }
      if (!data.upi_id && $("#qcMsg")) {
        $("#qcMsg").textContent = "Note: Add your Merchant UPI ID in 09 Pricing & Staff to enable QR codes.";
      } else if ($("#qcMsg")) {
        $("#qcMsg").textContent = `Merchant UPI: ${data.upi_id}`;
      }
    } catch (_) {}
  }

  function openQuickCollect() {
    closeJobMenu();
    const m = $("#quickCollectModal");
    if (!m) return;
    m.classList.remove("hidden");
    loadQuickCollects();
    setTimeout(() => { if ($("#qcAmount")) $("#qcAmount").focus(); }, 60);
  }

  if ($("#quickCollectNavBtn")) $("#quickCollectNavBtn").addEventListener("click", openQuickCollect);
  if ($("#qcCloseBtn")) $("#qcCloseBtn").addEventListener("click", () => $("#quickCollectModal").classList.add("hidden"));
  if ($("#qcTagChips")) {
    $("#qcTagChips").querySelectorAll("[data-qctag]").forEach((b) => b.addEventListener("click", () => {
      $("#qcTagChips").querySelectorAll("[data-qctag]").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      state.qcTag = b.dataset.qctag;
    }));
  }
  if ($("#qcGenerateBtn")) $("#qcGenerateBtn").addEventListener("click", async () => {
    const amt = parseFloat(($("#qcAmount") && $("#qcAmount").value) || "0");
    if (!Number.isFinite(amt) || amt <= 0) return toast("Enter a valid amount (₹).");
    const ctok = ($("#qcCustomerSel") && $("#qcCustomerSel").value) || "";
    const note = ($("#qcNote") && $("#qcNote").value) || "";
    try {
      const res = await api("/api/counter/quick-collect", {
        method: "POST",
        body: JSON.stringify({ amount: amt, service_tag: state.qcTag || "CSC Form", note, customer_token: ctok }),
      });
      const it = res.item;
      state.qcActiveId = it.id;
      if ($("#qcQrEmpty")) $("#qcQrEmpty").classList.add("hidden");
      if ($("#qcQrLive")) $("#qcQrLive").classList.remove("hidden");
      if ($("#qcQrRef")) $("#qcQrRef").textContent = `${it.service_tag.toUpperCase()} // #${it.receipt_no}${ctok ? " (SENT TO PHONE)" : " (WALK-IN QR)"}`;
      if ($("#qcQrAmt")) $("#qcQrAmt").textContent = `${it.currency}${Number(it.amount).toFixed(2)}`;
      if (res.upi && res.upi.upi_id) {
        if ($("#qcQrImg")) {
          $("#qcQrImg").src = `/api/counter/upi-qr?amount=${encodeURIComponent(it.amount)}&ref=QC${it.receipt_no}&tag=${encodeURIComponent(it.service_tag)}&t=${Date.now()}`;
          $("#qcQrImg").style.display = "block";
        }
        if ($("#qcQrUpi")) $("#qcQrUpi").textContent = `UPI: ${res.upi.upi_id} · Amount locked`;
      } else {
        if ($("#qcQrImg")) $("#qcQrImg").style.display = "none";
        if ($("#qcQrUpi")) $("#qcQrUpi").textContent = "Add Merchant UPI ID in 09 Pricing & Staff to show QR.";
      }
      toast(ctok ? `Pushed ₹${Number(it.amount).toFixed(2)} payment request to phone!` : `Counter QR ready for ₹${Number(it.amount).toFixed(2)}!`);
      loadQuickCollects();
    } catch (e) { toast(e.message); }
  });
  async function _qcSetActivePaid(paid, method) {
    if (!state.qcActiveId) return;
    await api(`/api/counter/quick-collect/${state.qcActiveId}/paid`, { method: "POST", body: JSON.stringify({ paid, payment_method: method }) });
    toast(paid ? `Quick Collect marked ${method.toUpperCase()} PAID!` : "Cancelled.");
    state.qcActiveId = "";
    if ($("#qcQrLive")) $("#qcQrLive").classList.add("hidden");
    if ($("#qcQrEmpty")) $("#qcQrEmpty").classList.remove("hidden");
    if ($("#qcAmount")) $("#qcAmount").value = "";
    if ($("#qcNote")) $("#qcNote").value = "";
    loadQuickCollects();
    if (state.activeTab === "revenue") loadRevenue();
  }
  if ($("#qcMarkUpiBtn")) $("#qcMarkUpiBtn").addEventListener("click", () => _qcSetActivePaid(true, "upi"));
  if ($("#qcMarkCashBtn")) $("#qcMarkCashBtn").addEventListener("click", () => _qcSetActivePaid(true, "cash"));
  if ($("#qcCancelBtn")) $("#qcCancelBtn").addEventListener("click", async () => {
    if (!state.qcActiveId) return;
    await api(`/api/counter/quick-collect/${state.qcActiveId}`, { method: "DELETE" });
    state.qcActiveId = "";
    if ($("#qcQrLive")) $("#qcQrLive").classList.add("hidden");
    if ($("#qcQrEmpty")) $("#qcQrEmpty").classList.remove("hidden");
    loadQuickCollects();
  });

  async function openLauncherWindow() {
    try {
      const res = await fetch("/api/launcher/show-window", { method: "POST", credentials: "same-origin" });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.mode === "desktop") {
        toast("Server & QR Window opened.");
        return;
      }
      if (data.url) {
        window.open(data.url, "traybeam_launcher", "width=980,height=700");
        return;
      }
      toast(data.detail || "Launcher is only available on the host counter PC.");
    } catch (_) {
      window.location.href = "/launcher";
    }
  }

  if ($("#profileOpenBtn")) $("#profileOpenBtn").addEventListener("click", openProfileModal);
  if ($("#launcherNavBtn")) $("#launcherNavBtn").addEventListener("click", openLauncherWindow);
  if ($("#hostLauncherBtn")) $("#hostLauncherBtn").addEventListener("click", openLauncherWindow);
  if ($("#profLicenseBtn")) $("#profLicenseBtn").addEventListener("click", () => {
    $("#profileModal").classList.add("hidden");
    openLicenseTab();
  });
  if ($("#licBannerCompareBtn")) $("#licBannerCompareBtn").addEventListener("click", openPlansModal);
  if ($("#licBannerActBtn")) $("#licBannerActBtn").addEventListener("click", openLicenseTab);
  if ($("#licCompareBtn")) $("#licCompareBtn").addEventListener("click", openPlansModal);
  if ($("#plansCloseBtn")) $("#plansCloseBtn").addEventListener("click", () => $("#plansModal").classList.add("hidden"));
  if ($("#plansModal")) $("#plansModal").addEventListener("click", (e) => {
    if (e.target === $("#plansModal")) $("#plansModal").classList.add("hidden");
  });
  if ($("#licActivateBtn")) $("#licActivateBtn").addEventListener("click", activateLicenseKey);
  if ($("#licEmailBtn")) $("#licEmailBtn").addEventListener("click", () => sendUpgradeEmail());

  if ($("#profOpenLauncherBtn")) $("#profOpenLauncherBtn").addEventListener("click", () => {
    $("#profileModal").classList.add("hidden");
    openLauncherWindow();
  });
  if ($("#updOpenLauncherBtn")) $("#updOpenLauncherBtn").addEventListener("click", openLauncherWindow);
  if ($("#profileCloseBtn")) $("#profileCloseBtn").addEventListener("click", () => $("#profileModal").classList.add("hidden"));
  if ($("#profileModal")) $("#profileModal").addEventListener("click", (e) => {
    if (e.target === $("#profileModal")) $("#profileModal").classList.add("hidden");
  });
  if ($("#profCheckUpdBtn")) $("#profCheckUpdBtn").addEventListener("click", async () => {
    await loadUpdateStatus(true);
  });
  if ($("#profOpenUpdBtn")) $("#profOpenUpdBtn").addEventListener("click", () => {
    $("#profileModal").classList.add("hidden");
    switchTab("audit");
    setTimeout(() => $("#updatesCard")?.scrollIntoView({ behavior: "smooth", block: "start" }), 80);
  });
  if ($("#updCheckBtn")) $("#updCheckBtn").addEventListener("click", () => loadUpdateStatus(true));
  if ($("#updOpenStoreBtn")) $("#updOpenStoreBtn").addEventListener("click", async () => {
    try {
      const res = await api("/api/admin/updates/open-store", { method: "POST" });
      toast(res.message || (res.ok ? "Opened Microsoft Store!" : "Store ID not configured yet."));
    } catch (e) { toast(e.message || "Could not open Microsoft Store."); }
  });
  if ($("#openNoticesBtn")) $("#openNoticesBtn").addEventListener("click", async () => {
    closeJobMenu();
    const m = $("#noticesModal");
    if (!m) return;
    $("#noticesText").textContent = "Loading third-party notices...";
    m.classList.remove("hidden");
    try {
      const res = await api("/api/admin/third-party-notices");
      $("#noticesText").textContent = res.text || "No notices file found.";
    } catch (e) {
      $("#noticesText").textContent = e.message || "Could not load notices.";
    }
  });
  if ($("#noticesCloseBtn")) $("#noticesCloseBtn").addEventListener("click", () => $("#noticesModal").classList.add("hidden"));
  if ($("#noticesModal")) $("#noticesModal").addEventListener("click", (e) => {
    if (e.target === $("#noticesModal")) $("#noticesModal").classList.add("hidden");
  });
  if ($("#updApplyWebBtn")) $("#updApplyWebBtn").addEventListener("click", applyWebUpdate);
  if ($("#updDismissBtn")) $("#updDismissBtn").addEventListener("click", dismissCurrentUpdate);
  if ($("#updSaveFeedBtn")) $("#updSaveFeedBtn").addEventListener("click", saveUpdateFeed);
  if ($("#updBannerDismissBtn")) $("#updBannerDismissBtn").addEventListener("click", dismissCurrentUpdate);
  if ($("#updBannerOpenBtn")) $("#updBannerOpenBtn").addEventListener("click", () => {
    switchTab("audit");
    setTimeout(() => $("#updatesCard")?.scrollIntoView({ behavior: "smooth", block: "start" }), 80);
  });

  // Standalone Compressor & Image File Tools (Section 11 — No customer required)
  if ($("#tlRefreshBtn")) $("#tlRefreshBtn").addEventListener("click", loadToolsWorkbench);
  if ($("#tlPickFilesBtn")) $("#tlPickFilesBtn").addEventListener("click", () => $("#tlFileInput") && $("#tlFileInput").click());
  if ($("#tlPickFolderBtn")) $("#tlPickFolderBtn").addEventListener("click", () => $("#tlFolderInput") && $("#tlFolderInput").click());
  if ($("#tlFileInput")) $("#tlFileInput").addEventListener("change", async (e) => {
    const inp = e.target;
    if (!inp.files || !inp.files.length) return;
    const uploaded = await _uploadDropzoneFiles(inp.files, { toolsOnly: true, statusEl: $("#tlSelStatus") });
    inp.value = "";
    await loadToolsWorkbench();
    if (uploaded.length && $("#tlSelectFile")) $("#tlSelectFile").value = uploaded[0];
    loadDropzone();
  });
  if ($("#tlFolderInput")) $("#tlFolderInput").addEventListener("change", async (e) => {
    const inp = e.target;
    if (!inp.files || !inp.files.length) return;
    const zipName = await _uploadFolderAsZip(inp.files, $("#tlSelStatus"));
    inp.value = "";
    await loadToolsWorkbench();
    if (zipName && $("#tlSelectFile")) $("#tlSelectFile").value = zipName;
    loadDropzone();
  });
  function _tlSelected() {
    const v = ($("#tlSelectFile") && $("#tlSelectFile").value) || "";
    if (!v) toast("Upload & select a file first.");
    return v;
  }
  if ($("#tlOpenStudioBtn")) $("#tlOpenStudioBtn").addEventListener("click", () => {
    const fn = _tlSelected();
    if (fn) openPrep("dropzone", fn);
  });
  if ($("#tlDownloadBtn")) $("#tlDownloadBtn").addEventListener("click", () => {
    const fn = _tlSelected();
    if (!fn) return;
    const a = document.createElement("a");
    a.href = `/api/owner/dropzone/download/${encodeURIComponent(fn)}`;
    a.download = fn;
    a.click();
  });
  if ($("#tlCompressBtn")) $("#tlCompressBtn").addEventListener("click", async () => {
    const fn = _tlSelected();
    if (!fn) return;
    const preset = ($("#tlPreset") && $("#tlPreset").value) || "balanced";
    const tkbRaw = ($("#tlTargetKb") && $("#tlTargetKb").value || "").trim();
    const target_kb = tkbRaw ? Math.max(5, parseInt(tkbRaw, 10)) : null;
    try {
      const r = await api("/api/counter/prep/compress", {
        method: "POST",
        body: JSON.stringify({ source_type: "dropzone", item_id: fn, preset, target_kb }),
      });
      toast(`Compressed ${fn} → ${r.size_kb} KB`);
      await loadToolsWorkbench();
      loadDropzone();
    } catch (e) { toast(e.message); }
  });
  if ($("#tlConvertBtn")) $("#tlConvertBtn").addEventListener("click", async () => {
    const fn = _tlSelected();
    if (!fn) return;
    const out_fmt = ($("#tlConvFmt") && $("#tlConvFmt").value) || "jpg";
    const quality = Math.min(100, Math.max(10, parseInt(($("#tlConvQual") && $("#tlConvQual").value) || "88", 10)));
    const wRaw = ($("#tlConvW") && $("#tlConvW").value || "").trim();
    const hRaw = ($("#tlConvH") && $("#tlConvH").value || "").trim();
    try {
      const res = await fetch("/api/counter/prep/img-convert", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({
          source_type: "dropzone",
          item_id: fn,
          out_fmt,
          width: wRaw ? parseInt(wRaw, 10) : null,
          height: hRaw ? parseInt(hRaw, 10) : null,
          quality,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Conversion failed (select an image file).");
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${fn.replace(/\.[^.]+$/, "")}_converted.${out_fmt}`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
      toast(`Converted & downloaded ${a.download}`);
    } catch (e) { toast(e.message); }
  });
  async function _tlApplyFilter(scan_filter, label) {
    const fn = _tlSelected();
    if (!fn) return;
    try {
      await api("/api/counter/prep/filter", {
        method: "POST",
        body: JSON.stringify({ source_type: "dropzone", item_id: fn, scan_filter }),
      });
      toast(`${label} applied to ${fn}`);
      await loadToolsWorkbench();
      loadDropzone();
    } catch (e) { toast(e.message); }
  }
  if ($("#tlBwBtn")) $("#tlBwBtn").addEventListener("click", () => _tlApplyFilter("crisp_bw", "Crisp B&W"));
  if ($("#tlColorBtn")) $("#tlColorBtn").addEventListener("click", () => _tlApplyFilter("magic_color", "Magic Color"));

  applyTheme();
  applyDashLang();

  api("/api/auth/me").then((me) => {
    if (me.authenticated) showApp(me);
    else showLogin(me);
  }).catch(() => showLogin());
})();
