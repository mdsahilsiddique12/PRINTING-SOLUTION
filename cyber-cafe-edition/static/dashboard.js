(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));

  const state = {
    role: null,
    filter: "",
    jobs: [],
    printers: [],
    defaults: null,
    selected: new Set(),
    pvJob: null,
    pvPage: 0,
  };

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

  function showLogin() {
    $("#appView").classList.add("hidden");
    $("#loginView").classList.remove("hidden");
    $("#pinInput").focus();
  }

  function showApp(role) {
    state.role = role;
    $("#loginView").classList.add("hidden");
    $("#appView").classList.remove("hidden");
    $("#roleBadge").textContent = role.toUpperCase();
    $$(".owner-only").forEach((el) => el.classList.toggle("hidden", role !== "owner"));
    connectWs();
    loadPrinters();
    loadJobs();
    loadPoster();
  }

  function switchTab(tab) {
    $$(".tab").forEach((t) => t.classList.toggle("active", t.id === `tab-${tab}`));
    $$(".nbtn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    const titles = {
      orders: "Customer Orders & Approval Queue",
      printers: "Printers & Smart Routing",
      poster: "Permanent Counter QR Poster",
      revenue: "Revenue & Daily Reports",
      settings: "Shop Profile, Pricing & Roles",
      audit: "Security & Operations Audit Log",
    };
    $("#pageTitle").textContent = titles[tab] || "LANPulse Cafe";
    if (tab === "orders") loadJobs();
    if (tab === "printers") loadPrinters();
    if (tab === "poster") loadPoster();
    if (tab === "revenue" && state.role === "owner") loadRevenue();
    if (tab === "settings" && state.role === "owner") loadSettings();
    if (tab === "audit" && state.role === "owner") loadAudit();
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
    renderJobs();
  }

  function renderJobs() {
    const wrap = $("#jobsList");
    let list = state.jobs;
    if (state.filter === "unpaid") list = list.filter((j) => !j.paid && j.status !== "rejected" && j.status !== "cancelled");
    else if (state.filter) list = list.filter((j) => j.status === state.filter);

    if (!list.length) {
      wrap.innerHTML = `<div class="empty">No matching orders found.</div>`;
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
      const approveBtn = (j.status === "awaiting_approval" || j.status === "failed") && !j.wiped
        ? `<button class="btn btn-hot btn-sm" data-approve="${esc(j.id)}">✓ Approve &amp; Print</button>` : "";
      const rejectBtn = j.status === "awaiting_approval"
        ? `<button class="btn btn-danger btn-sm" data-reject="${esc(j.id)}">✕ Reject</button>` : "";
      const paidBtn = `<button class="btn ${j.paid ? "btn-ok" : ""} btn-sm" data-paid="${esc(j.id)}" data-next="${j.paid ? 0 : 1}">${j.paid ? "✓ Paid" : "Mark Paid"}</button>`;
      const wipeBtn = !j.wiped
        ? `<button class="btn btn-danger btn-sm" data-wipe="${esc(j.id)}">Shred</button>` : `<span class="badge">Wiped</span>`;
      return `
      <div class="job-card st-${esc(j.status)}">
        ${chk}
        <div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
            <span class="tk">#${j.ticket_no}</span>
            <span class="jname">${esc(j.customer_name)} — ${esc(j.filename)}</span>
            <span class="badge">${esc(j.status.replace("_", " "))}</span>
            <span class="badge ${j.paid ? "b-paid" : "b-unpaid"}">${j.paid ? "PAID" : "UNPAID"}</span>
          </div>
          <div class="jmeta">
            ${j.billable_pages} pg × ${j.copies} · ${j.color_mode.toUpperCase()} · ${esc(j.paper_size)} · ${j.duplex ? "2-Sided" : "Single"} · ${j.nup}-up ·
            <strong>${esc(j.currency)}${Number(j.price).toFixed(2)}</strong>
            ${j.note ? ` · Note: "${esc(j.note)}"` : ""}
          </div>
          <div class="jmeta">${esc(j.status_message || "")}</div>
        </div>
        <div class="jacts">
          ${approveBtn ? `<select class="select" style="width:170px;padding:5px 7px;font-size:0.76rem" data-prn="${esc(j.id)}">${pOpts(j.printer_name)}</select>` : ""}
          <button class="btn btn-sm" data-pv="${esc(j.id)}">Preview</button>
          <a class="btn btn-sm" href="/api/counter/receipt/${esc(j.id)}" target="_blank">Receipt</a>
          ${paidBtn}
          ${approveBtn}
          ${rejectBtn}
          ${wipeBtn}
        </div>
      </div>`;
    }).join("");

    wrap.querySelectorAll(".jchk").forEach((c) => c.addEventListener("change", () => {
      if (c.checked) state.selected.add(c.dataset.id);
      else state.selected.delete(c.dataset.id);
      updateBatchBtn();
    }));
    wrap.querySelectorAll("[data-pv]").forEach((b) => b.addEventListener("click", () => openPreview(b.dataset.pv)));
    wrap.querySelectorAll("[data-approve]").forEach((b) => b.addEventListener("click", async () => {
      const sel = wrap.querySelector(`[data-prn="${b.dataset.approve}"]`);
      await api(`/api/counter/jobs/${b.dataset.approve}/approve`, { method: "POST", body: JSON.stringify({ printer_name: sel ? sel.value : "" }) });
      toast("Approved & sent to printer!");
      loadJobs();
    }));
    wrap.querySelectorAll("[data-reject]").forEach((b) => b.addEventListener("click", async () => {
      const reason = prompt("Reason for rejecting this order?", "File unreadable or counter busy.");
      if (reason === null) return;
      await api(`/api/counter/jobs/${b.dataset.reject}/reject`, { method: "POST", body: JSON.stringify({ reason }) });
      toast("Order rejected & file wiped.");
      loadJobs();
    }));
    wrap.querySelectorAll("[data-paid]").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/counter/jobs/${b.dataset.paid}/paid`, { method: "POST", body: JSON.stringify({ paid: b.dataset.next === "1" }) });
      loadJobs();
    }));
    wrap.querySelectorAll("[data-wipe]").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/counter/jobs/${b.dataset.wipe}/wipe`, { method: "POST" });
      toast("Customer file shredded.");
      loadJobs();
    }));
  }

  function openPreview(jobId) {
    const job = state.jobs.find((j) => j.id === jobId);
    if (!job) return;
    state.pvJob = job;
    state.pvPage = 0;
    $("#pvTitle").textContent = `#${job.ticket_no} — ${job.filename}`;
    $("#previewModal").classList.remove("hidden");
    renderPvPage();
  }

  function renderPvPage() {
    const j = state.pvJob;
    if (!j) return;
    $("#pvImg").src = `/api/counter/jobs/${j.id}/preview?page=${state.pvPage}&t=${Date.now()}`;
    $("#pvPageLbl").textContent = `${state.pvPage + 1} / ${j.total_pages}`;
    $("#pvPrev").disabled = state.pvPage <= 0;
    $("#pvNext").disabled = state.pvPage >= j.total_pages - 1;
  }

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
    const wrap = $("#printersList");
    wrap.innerHTML = state.printers.map((p) => `
      <div class="row-item">
        <div>
          <strong>${esc(p.name)}</strong> ${p.is_virtual ? '<span class="badge">Virtual</span>' : '<span class="badge b-paid">Physical</span>'}
          <div class="jmeta">${esc(p.statuses.join(", "))} • Queue: ${p.jobs} job(s)</div>
        </div>
        ${state.role === "owner" ? `
        <div class="row-btns">
          <select class="select" style="width:120px;padding:5px" data-prole="${esc(p.name)}">
            <option value="both" ${p.role === "both" ? "selected" : ""}>B&amp;W + Color</option>
            <option value="bw" ${p.role === "bw" ? "selected" : ""}>B&amp;W Only</option>
            <option value="color" ${p.role === "color" ? "selected" : ""}>Color Only</option>
          </select>
          <label class="chk" style="margin:0"><input type="checkbox" data-pen="${esc(p.name)}" ${p.enabled ? "checked" : ""} /> Active</label>
          <button class="btn btn-sm btn-hot" data-psave="${esc(p.name)}">Save</button>
        </div>` : `<span class="badge">${esc(p.role)}</span>`}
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

  // ---------- Poster ----------
  async function loadPoster() {
    const info = await api("/api/counter/kiosk-info");
    $("#kioskUrlBox").textContent = info.kiosk_url;
    $("#kioskQrImg").src = `/api/counter/kiosk-qr?t=${Date.now()}`;
  }

  // ---------- Revenue (Owner) ----------
  async function loadRevenue() {
    const { currency: cur, stats } = await api("/api/admin/stats");
    $("#kpiToday").textContent = `${cur}${stats.today.total_revenue.toFixed(2)}`;
    $("#kpiTodayJobs").textContent = `${stats.today.completed_jobs} completed • ${stats.today.pending_jobs} pending`;
    $("#kpiWeek").textContent = `${cur}${stats.week.total_revenue.toFixed(2)}`;
    $("#kpiWeekJobs").textContent = `${stats.week.completed_jobs} completed`;
    $("#kpiMonth").textContent = `${cur}${stats.month.total_revenue.toFixed(2)}`;
    $("#kpiMonthSheets").textContent = `${stats.month.bw_sheets} B&W • ${stats.month.color_sheets} Color sheets`;
    $("#kpiUnpaid").textContent = `${cur}${stats.month.unpaid_revenue.toFixed(2)}`;
    $("#kpiPaid").textContent = `Paid: ${cur}${stats.month.paid_revenue.toFixed(2)}`;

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
    $("#sShopName").value = s.shop_name;
    $("#sCurrency").value = s.currency;
    $("#sWifi").value = s.wifi_name || "";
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

  async function loadAudit() {
    const { logs } = await api("/api/admin/audit");
    $("#auditList").innerHTML = (logs || []).map((l) =>
      `<div class="row-item">
        <div><strong>[${esc(l.actor_role.toUpperCase())}] ${esc(l.action)}</strong><div class="jmeta">${esc(l.details)}</div></div>
        <span class="jmeta">${new Date(l.ts * 1000).toLocaleString()}</span>
      </div>`
    ).join("") || `<div class="empty">No audit events recorded yet.</div>`;
  }

  // ---------- Bindings ----------
  $("#loginBtn").addEventListener("click", async () => {
    try {
      const res = await api("/api/auth/login", { method: "POST", body: JSON.stringify({ pin: $("#pinInput").value }) });
      $("#pinInput").value = "";
      $("#loginErr").textContent = "";
      showApp(res.role);
    } catch (e) {
      $("#loginErr").textContent = e.message;
    }
  });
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

  $("#copyQrUrlBtn").addEventListener("click", async () => {
    await navigator.clipboard.writeText($("#kioskUrlBox").textContent);
    toast("Copied counter QR link!");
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
    dismiss_prompt: true,
  }));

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

  $("#pvClose").addEventListener("click", () => $("#previewModal").classList.add("hidden"));
  $("#pvPrev").addEventListener("click", () => { if (state.pvPage > 0) { state.pvPage--; renderPvPage(); } });
  $("#pvNext").addEventListener("click", () => { if (state.pvJob && state.pvPage < state.pvJob.total_pages - 1) { state.pvPage++; renderPvPage(); } });

  api("/api/auth/me").then((me) => {
    if (me.authenticated) showApp(me.role);
    else showLogin();
  }).catch(() => showLogin());
})();
