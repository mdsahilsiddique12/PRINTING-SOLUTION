(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));

  const state = {
    mode: "file", // file | camera
    files: [],
    color: "bw",
    copies: 1,
    duplex: false,
    info: null,
  };

  function esc(s) {
    const d = document.createElement("div");
    d.textContent = s == null ? "" : String(s);
    return d.innerHTML;
  }

  function fmtBytes(b) {
    if (!b) return "0 B";
    if (b < 1024 * 1024) return `${Math.max(1, Math.round(b / 1024))} KB`;
    return `${(b / (1024 * 1024)).toFixed(1)} MB`;
  }

  function updateRateHint() {
    if (!state.info) return;
    const r = state.info.rates;
    const cur = state.info.currency;
    const size = $("#paperSize").value.toLowerCase();
    const key = `${state.color}_${size}`;
    const unit = r[key] ?? r[`${state.color}_a4`] ?? 2;
    const nup = Number($("#nupSel").value) || 1;
    const disc = state.duplex ? ` • ${r.duplex_discount_pct}% 2-sided discount` : "";
    $("#rateSummary").innerHTML = `Rate: <strong>${esc(cur)}${Number(unit).toFixed(2)}</strong> / sheet (${state.color === "color" ? "Color" : "B&W"} ${size.toUpperCase()}, ${nup}-up)${disc}. Exact total shown after page count!`;
  }

  function renderPicked() {
    const wrap = $("#pickedList");
    $("#submitBtn").disabled = state.files.length === 0;
    if (!state.files.length) { wrap.innerHTML = ""; return; }
    wrap.innerHTML = state.files.map((f, i) => `
      <div class="kpick-row">
        <span>${state.mode === "camera" ? "📸" : "📄"} ${esc(f.name)} (${fmtBytes(f.size)})</span>
        <button type="button" data-rm="${i}">✕</button>
      </div>`).join("");
    wrap.querySelectorAll("[data-rm]").forEach((b) => {
      b.addEventListener("click", () => {
        state.files.splice(Number(b.dataset.rm), 1);
        renderPicked();
      });
    });
  }

  function addFiles(list) {
    for (const f of Array.from(list || [])) state.files.push(f);
    renderPicked();
  }

  function renderJobs(jobs) {
    const wrap = $("#myJobsList");
    if (!jobs.length) {
      wrap.innerHTML = `<div class="kempty">Your uploaded print tickets will appear here with live status updates.</div>`;
      return;
    }
    wrap.innerHTML = jobs.map((j) => {
      const cancelBtn = j.status === "awaiting_approval"
        ? `<button type="button" data-cancel="${esc(j.id)}">Cancel</button>` : "";
      const wipedTag = j.wiped ? " • File wiped ✓" : "";
      return `
      <div class="korder">
        <div class="korder-top">
          <span class="kticket">#${j.ticket_no}</span>
          <span class="kstatus st-${esc(j.status)}">${esc(j.status.replace("_", " "))}</span>
        </div>
        <div class="korder-name">${esc(j.filename)}</div>
        <div class="korder-meta">
          ${j.billable_pages} pg × ${j.copies} (${j.color_mode === "color" ? "Color" : "B&W"}, ${esc(j.paper_size)}, ${j.nup}-up) •
          <strong>${esc(j.currency)}${Number(j.price).toFixed(2)}</strong> ${j.paid ? "· PAID" : ""}${wipedTag}
        </div>
        <div class="korder-meta">${esc(j.status_message || "")}</div>
        <div class="korder-actions">
          <a href="/api/kiosk/receipt/${esc(j.id)}" target="_blank">🧾 Receipt</a>
          ${cancelBtn}
        </div>
      </div>`;
    }).join("");
    wrap.querySelectorAll("[data-cancel]").forEach((b) => {
      b.addEventListener("click", async () => {
        const res = await fetch(`/api/kiosk/my-jobs/${b.dataset.cancel}`, { method: "DELETE" });
        if (res.ok) loadMyJobs();
      });
    });
  }

  async function loadInfo() {
    const res = await fetch("/api/kiosk/info");
    if (!res.ok) return;
    state.info = await res.json();
    $("#shopName").textContent = state.info.shop_name;
    $("#pausedBanner").classList.toggle("hidden", state.info.kiosk_enabled);
    updateRateHint();
  }

  async function loadMyJobs() {
    const res = await fetch("/api/kiosk/my-jobs");
    if (!res.ok) return;
    const data = await res.json();
    renderJobs(data.jobs || []);
  }

  function connectWs() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/kiosk`);
    ws.onopen = () => { $("#wsPill").textContent = "● Live"; };
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        loadMyJobs();
        const j = msg.data;
        if (j && Notification && Notification.permission === "granted") {
          if (j.status === "completed") new Notification(`Order #${j.ticket_no} Ready!`, { body: `${j.filename} is printed. Collect at counter.` });
          else if (j.status === "rejected") new Notification(`Order #${j.ticket_no} Rejected`, { body: j.status_message });
        }
      } catch (_) {}
    };
    ws.onclose = () => {
      $("#wsPill").textContent = "○ Offline";
      setTimeout(connectWs, 3000);
    };
  }

  // Bind UI
  $$(".ktab").forEach((t) => {
    t.addEventListener("click", () => {
      state.mode = t.dataset.mode;
      state.files = [];
      renderPicked();
      $$(".ktab").forEach((x) => x.classList.toggle("active", x === t));
      if (state.mode === "camera") {
        $("#dropIcon").textContent = "📸";
        $("#dropTitle").textContent = "Tap to scan document pages with camera";
        $("#dropSub").textContent = "Photos merge automatically into 1 clean printable PDF";
      } else {
        $("#dropIcon").textContent = "↑";
        $("#dropTitle").textContent = "Tap to choose PDF, DOCX, Photos or Text";
        $("#dropSub").textContent = "Multiple files supported • Auto-deleted after printing for privacy";
      }
    });
  });

  const drop = $("#dropArea");
  drop.addEventListener("click", () => {
    if (state.mode === "camera") $("#camInput").click();
    else $("#fileInput").click();
  });
  $("#fileInput").addEventListener("change", (e) => addFiles(e.target.files));
  $("#camInput").addEventListener("change", (e) => addFiles(e.target.files));
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => addFiles(e.dataTransfer?.files));

  $$("#colorSeg button").forEach((b) => b.addEventListener("click", () => {
    state.color = b.dataset.val;
    $$("#colorSeg button").forEach((x) => x.classList.toggle("active", x === b));
    updateRateHint();
  }));
  $$("#duplexSeg button").forEach((b) => b.addEventListener("click", () => {
    state.duplex = b.dataset.val === "1";
    $$("#duplexSeg button").forEach((x) => x.classList.toggle("active", x === b));
    updateRateHint();
  }));
  $("#paperSize").addEventListener("change", updateRateHint);
  $("#nupSel").addEventListener("change", updateRateHint);
  $("#cpMinus").addEventListener("click", () => { state.copies = Math.max(1, state.copies - 1); $("#cpVal").textContent = state.copies; });
  $("#cpPlus").addEventListener("click", () => { state.copies = Math.min(100, state.copies + 1); $("#cpVal").textContent = state.copies; });

  $("#notifBtn").addEventListener("click", async () => {
    if (!("Notification" in window)) return;
    const perm = await Notification.requestPermission();
    $("#notifBtn").textContent = perm === "granted" ? "Alerts ON ✓" : "Alerts Blocked";
  });

  $("#submitBtn").addEventListener("click", async () => {
    if (!state.files.length) return;
    const btn = $("#submitBtn");
    const msg = $("#submitMsg");
    btn.disabled = true;
    msg.className = "kmsg";
    msg.textContent = state.mode === "camera" ? "Converting camera scan to PDF & sending..." : "Uploading securely to counter...";

    const fd = new FormData();
    state.files.forEach((f) => fd.append("files", f));
    fd.append("customer_name", $("#custName").value.trim() || "Walk-in Guest");
    fd.append("copies", String(state.copies));
    fd.append("color_mode", state.color);
    fd.append("paper_size", $("#paperSize").value);
    fd.append("duplex", String(state.duplex));
    fd.append("nup", $("#nupSel").value);
    fd.append("page_range", $("#pageRange").value.trim() || "all");
    fd.append("note", $("#custNote").value.trim());
    fd.append("merge_as_pdf", String(state.mode === "camera"));

    try {
      const res = await fetch("/api/kiosk/upload", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Upload failed");
      const tickets = (data.jobs || []).map((j) => `#${j.ticket_no}`).join(", ");
      msg.className = "kmsg ok";
      msg.textContent = `✓ Sent! Your ticket: ${tickets}. Watch live status below!`;
      state.files = [];
      $("#fileInput").value = "";
      $("#camInput").value = "";
      renderPicked();
      loadMyJobs();
    } catch (e) {
      msg.className = "kmsg err";
      msg.textContent = e.message;
      btn.disabled = false;
    }
  });

  loadInfo().then(() => { loadMyJobs(); connectWs(); });
})();
