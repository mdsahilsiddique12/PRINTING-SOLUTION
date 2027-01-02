/* ============================================================================
   TrayBeam Global Edition (v1.0.0) — Interactive Browser Sandbox Engine
   100% Client-Side ES6+ Vanilla JS. Zero uploads. Zero external dependencies.
   ============================================================================ */

(() => {
  "use strict";

  const TRIAL_DOWNLOAD_URL =
    "https://github.com/mdsahilsiddique12/PRINTING-SOLUTION/raw/main/releases/TrayBeamCafe-Setup.exe";

  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));
  const esc = (s) =>
    String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function toast(msg) {
    const el = $("#toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add("hidden"), 2600);
  }

  // Wire all Download Trial links & embed mode
  $$("[data-download-trial]").forEach((a) => a.setAttribute("href", TRIAL_DOWNLOAD_URL));
  if (new URLSearchParams(location.search).get("embed") === "1") {
    document.body.classList.add("embed-mode");
    $("#sbOpenFullLink")?.classList.remove("hidden");
  }

  // Real App Theme Switch (Dark Graphite <-> Stone Light)
  $("#sbThemeBtn")?.addEventListener("click", () => {
    const html = document.documentElement;
    const next = html.getAttribute("data-theme") === "light" ? "dark" : "light";
    html.setAttribute("data-theme", next);
    renderRevenue();
    toast(`Switched theme to ${next === "light" ? "Stone Light" : "Graphite Dark"}`);
  });

  // Inactivity Lock Preview
  $("#sbLockBtn")?.addEventListener("click", () => $("#sbLockOverlay")?.classList.remove("hidden"));
  $("#sbUnlockBtn")?.addEventListener("click", () => {
    $("#sbLockOverlay")?.classList.add("hidden");
    toast("Demo Desk Studio unlocked!");
  });
  $("#sbNodeBtn")?.addEventListener("click", () => switchTab("routing"));

  // ---------- Desktop-Only Feature Gate Modal ----------
  const gateModal = $("#sbAppModal");
  function openAppGate(featureName) {
    if ($("#sbGateFeature")) $("#sbGateFeature").textContent = featureName || "This ultimate feature";
    gateModal?.classList.remove("hidden");
  }
  $$("[data-app-gate]").forEach((btn) =>
    btn.addEventListener("click", () => openAppGate(btn.dataset.appGate))
  );
  $("#sbGateClose")?.addEventListener("click", () => gateModal?.classList.add("hidden"));
  gateModal?.addEventListener("click", (e) => {
    if (e.target === gateModal) gateModal.classList.add("hidden");
  });
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") gateModal?.classList.add("hidden");
  });

  // ---------- Sidebar Navigation ----------
  function switchTab(name) {
    $$(".nbtn").forEach((b) => b.classList.toggle("active", b.dataset.sbTab === name));
    $$(".pane").forEach((p) => p.classList.toggle("active", p.id === `pane-${name}`));
    if (name === "sheet") drawSheet();
    if (name === "revenue") renderRevenue();
    if (name === "routing") renderRouting();
  }
  $$(".nbtn").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.sbTab)));

  // ---------- 01. ORDERS & PRINT QUEUE ----------
  const DEFAULT_JOBS = () => [
    {
      id: 109,
      file: "Flight_Boarding_Pass.pdf",
      guest: "Maya Chen",
      pages: 2,
      mode: "color",
      copies: 1,
      printer: "Epson EcoTank L3250",
      price: 0.65,
      status: "awaiting",
      desk: "",
      sizeKb: 420,
    },
    {
      id: 110,
      file: "DHL_Shipping_Label.pdf",
      guest: "Lucas Meyer",
      pages: 1,
      mode: "bw",
      copies: 2,
      printer: "HP LaserJet Pro M404",
      price: 0.30,
      status: "awaiting",
      desk: "",
      sizeKb: 185,
    },
    {
      id: 111,
      file: "Signed_NDA_Contract.pdf",
      guest: "Nadia Brooks",
      pages: 6,
      mode: "color",
      copies: 1,
      printer: "Auto-Split (Color + Mono)",
      price: 1.60,
      status: "awaiting",
      desk: "S101",
      sizeKb: 960,
    },
  ];

  let nextTicket = 112;
  let jobs = DEFAULT_JOBS();
  let staffSim = [
    { id: "OWNER", name: "Owner (Host PC)", qrOn: true, role: "owner" },
    { id: "S101", name: "Alex — Counter A", qrOn: true, role: "staff" },
    { id: "S102", name: "Priya — Counter B", qrOn: true, role: "staff" },
    { id: "S103", name: "Jordan — Backoffice", qrOn: false, role: "staff" },
  ];

  function calcPrice(j) {
    const unit = j.mode === "color" ? 0.50 : 0.15;
    return Number((Math.max(1, j.pages) * unit * Math.max(1, j.copies)).toFixed(2));
  }

  function updateTopBar() {
    const pending = jobs.filter((j) => j.status === "awaiting").length;
    const rev = jobs.filter((j) => j.status === "printed").reduce((s, j) => s + Number(j.price || 0), 0);
    if ($("#sbTopPending")) $("#sbTopPending").textContent = `${String(pending).padStart(2, "0")} ACTIVE`;
    if ($("#sbTopRev")) $("#sbTopRev").textContent = `$${rev.toFixed(2)}`;
  }

  function randomHex(lines = 2) {
    const chars = "0123456789ABCDEF";
    const out = [];
    for (let l = 0; l < lines; l++) {
      const pairs = [];
      for (let i = 0; i < 16; i++) pairs.push(chars[(Math.random() * 16) | 0] + chars[(Math.random() * 16) | 0]);
      out.push(pairs.slice(0, 8).join(" ") + "  " + pairs.slice(8).join(" "));
    }
    return out.join("\n");
  }

  function renderQueue() {
    const tbody = $("#sbQueueBody");
    if (!tbody) return;
    tbody.innerHTML = jobs
      .map((j) => {
        const isDone = j.status === "printed";
        const deskTag = j.desk ? ` <span class="badge b-desk">${esc(j.desk)}</span>` : "";
        return `
        <tr>
          <td><strong style="font-family:'JetBrains Mono',monospace">#${j.id}</strong></td>
          <td>
            <strong style="display:block">${esc(j.file)}</strong>
            <span style="font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted)">${esc(j.guest)} · ${j.pages}p · ${j.sizeKb} KB</span>${deskTag}
          </td>
          <td>
            <div style="display:flex;gap:5px;align-items:center">
              <select class="select" style="height:28px;font-size:11px" data-jmode="${j.id}" ${isDone ? "disabled" : ""}>
                <option value="bw" ${j.mode === "bw" ? "selected" : ""}>B&amp;W</option>
                <option value="color" ${j.mode === "color" ? "selected" : ""}>Color</option>
              </select>
              <input type="number" min="1" max="50" class="input" style="width:48px;height:28px;font-size:11px" value="${j.copies}" data-jcopy="${j.id}" ${isDone ? "disabled" : ""} />
            </div>
          </td>
          <td>
            <select class="select" style="height:28px;font-size:11px;max-width:165px" data-jprt="${j.id}" ${isDone ? "disabled" : ""}>
              <option ${j.printer === "Auto-Split (Color + Mono)" ? "selected" : ""}>Auto-Split (Color + Mono)</option>
              <option ${j.printer === "Epson EcoTank L3250" ? "selected" : ""}>Epson EcoTank L3250</option>
              <option ${j.printer === "HP LaserJet Pro M404" ? "selected" : ""}>HP LaserJet Pro M404</option>
            </select>
          </td>
          <td>
            <input type="number" step="0.05" min="0" class="price-inp" value="${Number(j.price).toFixed(2)}" data-jprice="${j.id}" ${isDone ? "disabled" : ""} />
          </td>
          <td>
            <span class="badge ${isDone ? "b-paid" : "b-wait"}">${isDone ? "PRINTED · SHREDDED" : "AWAITING"}</span>
          </td>
          <td>
            ${
              isDone
                ? `<span style="font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--green)">0 BYTES</span>`
                : `<button type="button" class="btn btn-hot btn-sm" data-japprove="${j.id}">Approve &amp; Shred</button>`
            }
          </td>
        </tr>`;
      })
      .join("");

    tbody.querySelectorAll("[data-jmode]").forEach((sel) =>
      sel.addEventListener("change", () => {
        const j = jobs.find((x) => x.id === Number(sel.dataset.jmode));
        if (!j) return;
        j.mode = sel.value;
        j.printer = j.mode === "color" ? "Epson EcoTank L3250" : "HP LaserJet Pro M404";
        j.price = calcPrice(j);
        renderQueue();
      })
    );
    tbody.querySelectorAll("[data-jcopy]").forEach((inp) =>
      inp.addEventListener("change", () => {
        const j = jobs.find((x) => x.id === Number(inp.dataset.jcopy));
        if (!j) return;
        j.copies = Math.max(1, Math.min(50, Number(inp.value) || 1));
        j.price = calcPrice(j);
        renderQueue();
      })
    );
    tbody.querySelectorAll("[data-jprt]").forEach((sel) =>
      sel.addEventListener("change", () => {
        const j = jobs.find((x) => x.id === Number(sel.dataset.jprt));
        if (j) j.printer = sel.value;
      })
    );
    tbody.querySelectorAll("[data-jprice]").forEach((inp) =>
      inp.addEventListener("change", () => {
        const j = jobs.find((x) => x.id === Number(inp.dataset.jprice));
        if (!j) return;
        j.price = Math.max(0, Number(inp.value) || 0);
        updateTopBar();
        toast(`Updated Ticket #${j.id} price to $${j.price.toFixed(2)}`);
      })
    );
    tbody.querySelectorAll("[data-japprove]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const j = jobs.find((x) => x.id === Number(btn.dataset.japprove));
        if (!j) return;
        btn.disabled = true;
        btn.textContent = "Shredding...";
        const hex = $("#sbHexView");
        const hb = $("#sbHexBadge");
        if (hb) hb.textContent = "ZERO-FILLING";
        if (hex) {
          hex.classList.remove("zero");
          hex.textContent = randomHex(2) + `\n// Overwriting temp buffer for #${j.id} (${j.file})...`;
        }
        setTimeout(() => {
          j.status = "printed";
          if (hex) {
            hex.classList.add("zero");
            hex.textContent =
              "00 00 00 00 00 00 00 00  00 00 00 00 00 00 00 00\n00 00 00 00 00 00 00 00  00 00 00 00 00 00 00 00\n" +
              `// Ticket #${j.id} spooled to ${j.printer} & ZERO-FILLED (0 bytes retained)`;
          }
          if (hb) hb.textContent = "0 BYTES RETAINED";
          renderQueue();
          renderRevenue();
          toast(`Printed #${j.id} & simulated 0x00 zero-fill wipe`);
        }, 460);
      })
    );
    updateTopBar();
    renderRouting();
  }

  $("#sbAddSampleBtn")?.addEventListener("click", () => {
    const pool = [
      { file: "Invoice_March_2027.pdf", guest: "Daniel Kim", pages: 3, mode: "bw", sizeKb: 240, desk: "" },
      { file: "Event_Poster_A4.png", guest: "Sara Ortiz", pages: 1, mode: "color", sizeKb: 1420, desk: "S101" },
      { file: "Hotel_Itinerary.pdf", guest: "Omar Hassan", pages: 2, mode: "color", sizeKb: 310, desk: "" },
    ];
    const pick = pool[(nextTicket - 112) % pool.length];
    const item = {
      id: nextTicket++,
      file: pick.file,
      guest: pick.guest,
      pages: pick.pages,
      mode: pick.mode,
      copies: 1,
      printer: pick.mode === "color" ? "Epson EcoTank L3250" : "HP LaserJet Pro M404",
      price: 0,
      status: "awaiting",
      desk: $("#sbDedicatedToggle")?.checked ? "S101" : pick.desk,
      sizeKb: pick.sizeKb,
    };
    item.price = calcPrice(item);
    jobs.unshift(item);
    renderQueue();
    toast(`Simulated guest drop #${item.id}: ${item.file}`);
  });

  $("#sbUploadTriggerBtn")?.addEventListener("click", () => $("#sbFileInput")?.click());
  $("#sbFileInput")?.addEventListener("change", (e) => {
    const f = e.target.files && e.target.files[0];
    if (!f) return;
    const isImg = /^image\//i.test(f.type);
    const estPages = isImg ? 1 : Math.max(1, Math.min(20, Math.ceil(f.size / 180000)));
    const item = {
      id: nextTicket++,
      file: f.name.slice(0, 42),
      guest: "You (Browser Test)",
      pages: estPages,
      mode: isImg ? "color" : "bw",
      copies: 1,
      printer: isImg ? "Epson EcoTank L3250" : "HP LaserJet Pro M404",
      price: 0,
      status: "awaiting",
      desk: $("#sbDedicatedToggle")?.checked ? "S101" : "",
      sizeKb: Math.max(1, Math.round(f.size / 1024)),
    };
    item.price = calcPrice(item);
    jobs.unshift(item);
    e.target.value = "";
    renderQueue();
    toast(`Added "${item.file}" locally in browser RAM (0 bytes uploaded)`);
  });

  $("#sbResetBtn")?.addEventListener("click", () => {
    jobs = DEFAULT_JOBS();
    nextTicket = 112;
    if ($("#sbHexView")) {
      $("#sbHexView").classList.remove("zero");
      $("#sbHexView").textContent = randomHex(2) + '\n// Click "Approve & Shred" on any pending order to wipe its temp buffer.';
    }
    if ($("#sbHexBadge")) $("#sbHexBadge").textContent = "READY";
    renderQueue();
    renderRevenue();
    toast("Sandbox reset to default sample orders");
  });

  // ---------- 02. INTERACTIVE 300 DPI SHEET PLACEMENT STUDIO ----------
  const sheetCanvas = $("#sbSheetCanvas");
  const sCtx = sheetCanvas ? sheetCanvas.getContext("2d") : null;
  let sheetState = {
    orient: "portrait",
    scale: 1,
    cutBorder: true,
    userImg: null,
    dragging: null,
    dragOff: { x: 0, y: 0 },
    cards: [
      { id: "front", label: "ID FRONT", sub: "ISO ID-1 · 85.6×54mm", x: 124, y: 92, w: 171, h: 108, visible: true, fill: "#FFF7ED", accent: "#EA580C" },
      { id: "back", label: "ID BACK", sub: "ISO ID-1 · 85.6×54mm", x: 124, y: 224, w: 171, h: 108, visible: true, fill: "#F1F5F9", accent: "#111214" },
    ],
  };

  function sheetMmSize() {
    return sheetState.orient === "portrait" ? { mw: 210, mh: 297, cw: 420, ch: 594 } : { mw: 297, mh: 210, cw: 594, ch: 420 };
  }

  function applySnap(mode) {
    const { cw, ch } = sheetMmSize();
    const sc = sheetState.scale;
    const baseW = 171 * sc;
    const baseH = 108 * sc;
    const c0 = sheetState.cards[0];
    const c1 = sheetState.cards[1];
    if (mode === "stacked") {
      c0.w = baseW; c0.h = baseH; c0.x = (cw - baseW) / 2; c0.y = Math.max(20, ch * 0.16); c0.visible = true;
      c1.w = baseW; c1.h = baseH; c1.x = (cw - baseW) / 2; c1.y = c0.y + baseH + 22; c1.visible = true;
    } else if (mode === "side") {
      c0.w = baseW; c0.h = baseH; c0.x = Math.max(14, (cw - baseW * 2 - 20) / 2); c0.y = Math.max(24, ch * 0.18); c0.visible = true;
      c1.w = baseW; c1.h = baseH; c1.x = c0.x + baseW + 20; c1.y = c0.y; c1.visible = true;
    } else if (mode === "top") {
      c0.w = Math.min(cw - 40, baseW * 1.65); c0.h = Math.min(ch * 0.44, baseH * 1.65);
      c0.x = (cw - c0.w) / 2; c0.y = 28; c0.visible = true;
      c1.visible = false;
    } else {
      c0.w = Math.min(cw - 40, baseW * 1.4); c0.h = Math.min(ch - 40, baseH * 1.4);
      c0.x = (cw - c0.w) / 2; c0.y = (ch - c0.h) / 2; c0.visible = true;
      c1.visible = false;
    }
    drawSheet();
  }

  function drawSheet() {
    if (!sCtx || !sheetCanvas) return;
    const { mw, mh, cw, ch } = sheetMmSize();
    if (sheetCanvas.width !== cw || sheetCanvas.height !== ch) {
      sheetCanvas.width = cw;
      sheetCanvas.height = ch;
    }
    sCtx.fillStyle = "#FFFFFF";
    sCtx.fillRect(0, 0, cw, ch);

    // Subtle 10mm safe margin guide
    sCtx.save();
    sCtx.strokeStyle = "#E5E7EB";
    sCtx.lineWidth = 1;
    sCtx.setLineDash([4, 4]);
    sCtx.strokeRect(20, 20, cw - 40, ch - 40);
    sCtx.restore();

    sheetState.cards.forEach((c) => {
      if (!c.visible) return;
      sCtx.save();
      if (c.id === "front" && sheetState.userImg) {
        sCtx.drawImage(sheetState.userImg, c.x, c.y, c.w, c.h);
      } else {
        sCtx.fillStyle = c.fill;
        sCtx.fillRect(c.x, c.y, c.w, c.h);
        sCtx.fillStyle = c.accent;
        sCtx.fillRect(c.x, c.y, c.w, 6);
        sCtx.fillStyle = "#111214";
        sCtx.font = "700 13px 'Plus Jakarta Sans', sans-serif";
        sCtx.textAlign = "center";
        sCtx.fillText(c.label, c.x + c.w / 2, c.y + c.h / 2 - 2);
        sCtx.fillStyle = "#52555E";
        sCtx.font = "500 10px 'JetBrains Mono', monospace";
        sCtx.fillText(c.sub, c.x + c.w / 2, c.y + c.h / 2 + 16);
      }
      if (sheetState.cutBorder) {
        sCtx.strokeStyle = "#9CA3AF";
        sCtx.lineWidth = 1.2;
        sCtx.setLineDash([5, 4]);
        sCtx.strokeRect(c.x, c.y, c.w, c.h);
      }
      sCtx.restore();
    });

    const primary = sheetState.cards[0];
    const pxToMm = mw / cw;
    const dim = $("#sbDimReadout");
    if (dim) {
      dim.textContent = `Sheet: ${mw} × ${mh} mm · Card: ${(primary.w * pxToMm).toFixed(1)} × ${(primary.h * pxToMm).toFixed(1)} mm`;
    }
  }

  function canvasPoint(ev) {
    const r = sheetCanvas.getBoundingClientRect();
    const sx = sheetCanvas.width / r.width;
    const sy = sheetCanvas.height / r.height;
    return { x: (ev.clientX - r.left) * sx, y: (ev.clientY - r.top) * sy };
  }

  if (sheetCanvas) {
    sheetCanvas.addEventListener("pointerdown", (ev) => {
      const p = canvasPoint(ev);
      for (let i = sheetState.cards.length - 1; i >= 0; i--) {
        const c = sheetState.cards[i];
        if (!c.visible) continue;
        if (p.x >= c.x && p.x <= c.x + c.w && p.y >= c.y && p.y <= c.y + c.h) {
          sheetState.dragging = c;
          sheetState.dragOff = { x: p.x - c.x, y: p.y - c.y };
          sheetCanvas.setPointerCapture(ev.pointerId);
          return;
        }
      }
    });
    sheetCanvas.addEventListener("pointermove", (ev) => {
      if (!sheetState.dragging) return;
      const p = canvasPoint(ev);
      const c = sheetState.dragging;
      c.x = Math.max(0, Math.min(sheetCanvas.width - c.w, p.x - sheetState.dragOff.x));
      c.y = Math.max(0, Math.min(sheetCanvas.height - c.h, p.y - sheetState.dragOff.y));
      drawSheet();
    });
    sheetCanvas.addEventListener("pointerup", () => {
      sheetState.dragging = null;
    });
  }

  $$("[data-snap]").forEach((b) => b.addEventListener("click", () => applySnap(b.dataset.snap)));
  $$("[data-orient]").forEach((b) =>
    b.addEventListener("click", () => {
      $$("[data-orient]").forEach((x) => x.classList.toggle("active", x === b));
      sheetState.orient = b.dataset.orient;
      applySnap("stacked");
    })
  );
  $("#sbScaleSlider")?.addEventListener("input", (e) => {
    const pct = Number(e.target.value) || 100;
    sheetState.scale = pct / 100;
    if ($("#sbScaleVal")) $("#sbScaleVal").textContent = `${pct}%`;
    const c0 = sheetState.cards[0];
    const c1 = sheetState.cards[1];
    c0.w = 171 * sheetState.scale; c0.h = 108 * sheetState.scale;
    c1.w = 171 * sheetState.scale; c1.h = 108 * sheetState.scale;
    drawSheet();
  });
  $("#sbCutBorderChk")?.addEventListener("change", (e) => {
    sheetState.cutBorder = e.target.checked;
    drawSheet();
  });
  $("#sbSheetImgBtn")?.addEventListener("click", () => $("#sbSheetImgInput")?.click());
  $("#sbSheetImgInput")?.addEventListener("change", (e) => {
    const f = e.target.files && e.target.files[0];
    if (!f) return;
    const img = new Image();
    img.onload = () => {
      sheetState.userImg = img;
      drawSheet();
      toast("Placed your image on virtual A4 sheet — drag anywhere!");
    };
    img.src = URL.createObjectURL(f);
  });
  $("#sbSheetExportBtn")?.addEventListener("click", () => {
    if (!sheetCanvas) return;
    const a = document.createElement("a");
    a.download = `TrayBeam_A4_${sheetState.orient}.png`;
    a.href = sheetCanvas.toDataURL("image/png");
    a.click();
    toast("Exported ready-to-print A4 layout PNG!");
  });

  // ---------- 03. REAL IMAGE COMPRESSOR & SCAN FILTER LAB ----------
  const compCanvas = $("#sbCompOrigCanvas");
  const cCtx = compCanvas ? compCanvas.getContext("2d") : null;
  let compFilter = "original";
  let compSourceBlobSize = 0;
  let lastCompressedUrl = "";

  function drawSampleReceipt() {
    if (!compCanvas || !cCtx) return;
    compCanvas.width = 520;
    compCanvas.height = 340;
    // Slight warm gray paper shadow background to demonstrate Magic Color & Crisp B&W!
    const grad = cCtx.createLinearGradient(0, 0, 520, 340);
    grad.addColorStop(0, "#E7E2D8");
    grad.addColorStop(1, "#CBC3B4");
    cCtx.fillStyle = grad;
    cCtx.fillRect(0, 0, 520, 340);
    cCtx.fillStyle = "#111214";
    cCtx.fillRect(36, 30, 448, 8);
    cCtx.font = "800 26px 'Plus Jakarta Sans', sans-serif";
    cCtx.fillText("TRAYBEAM SAMPLE RECEIPT", 36, 78);
    cCtx.font = "600 14px 'JetBrains Mono', monospace";
    cCtx.fillStyle = "#EA580C";
    cCtx.fillText("ORDER #109 · DEMO SCAN DOCUMENT", 36, 108);
    cCtx.fillStyle = "#22242A";
    cCtx.font = "500 15px 'Inter', sans-serif";
    ["Item: Boarding Pass (Color) .......... $0.50", "Item: Shipping Label (Mono) .......... $0.15", "Subtotal ............................. $0.65", "Status: READY FOR MAGIC COLOR / B&W CLEANUP"].forEach(
      (line, idx) => cCtx.fillText(line, 36, 152 + idx * 32)
    );
    cCtx.strokeStyle = "#EA580C";
    cCtx.lineWidth = 3;
    cCtx.strokeRect(320, 240, 150, 52);
    cCtx.fillStyle = "#EA580C";
    cCtx.font = "800 18px 'JetBrains Mono', monospace";
    cCtx.fillText("VERIFIED", 350, 272);
    compCanvas.toBlob((b) => {
      compSourceBlobSize = b ? b.size : 0;
      if ($("#sbOrigSize")) $("#sbOrigSize").textContent = `${Math.round(compSourceBlobSize / 1024)} KB (PNG)`;
    }, "image/png");
  }

  function applyCanvasFilter(srcCanvas, filterMode) {
    const out = document.createElement("canvas");
    out.width = srcCanvas.width;
    out.height = srcCanvas.height;
    const octx = out.getContext("2d");
    octx.drawImage(srcCanvas, 0, 0);
    if (filterMode === "original") return out;
    const imgData = octx.getImageData(0, 0, out.width, out.height);
    const d = imgData.data;
    for (let i = 0; i < d.length; i += 4) {
      const r = d[i], g = d[i + 1], b = d[i + 2];
      if (filterMode === "bw") {
        const lum = 0.299 * r + 0.587 * g + 0.114 * b;
        const v = lum > 158 ? 255 : Math.max(0, (lum - 35) * 1.15);
        d[i] = d[i + 1] = d[i + 2] = v;
      } else if (filterMode === "magic") {
        // Gentle white-point lift & contrast boost for scanned paper shadows
        d[i] = Math.min(255, Math.max(0, (r - 18) * 1.24));
        d[i + 1] = Math.min(255, Math.max(0, (g - 18) * 1.24));
        d[i + 2] = Math.min(255, Math.max(0, (b - 18) * 1.24));
      }
    }
    octx.putImageData(imgData, 0, 0);
    return out;
  }

  function runCompress() {
    if (!compCanvas || !compCanvas.width) return;
    const targetBytes = Number($("#sbTargetKb")?.value || 50) * 1024;
    const filtered = applyCanvasFilter(compCanvas, compFilter);
    let q = 0.92;
    let bestBlob = null;
    const step = () => {
      filtered.toBlob(
        (blob) => {
          bestBlob = blob;
          if (blob && blob.size > targetBytes && q > 0.16) {
            q -= 0.1;
            step();
            return;
          }
          if (!bestBlob) return;
          if (lastCompressedUrl) URL.revokeObjectURL(lastCompressedUrl);
          lastCompressedUrl = URL.createObjectURL(bestBlob);
          const outImg = $("#sbCompOutImg");
          if (outImg) {
            outImg.src = lastCompressedUrl;
            outImg.classList.remove("hidden");
          }
          $("#sbCompPlaceholder")?.classList.add("hidden");
          const savedPct = compSourceBlobSize ? Math.max(0, Math.round((1 - bestBlob.size / compSourceBlobSize) * 100)) : 0;
          if ($("#sbOutSize")) $("#sbOutSize").textContent = `${(bestBlob.size / 1024).toFixed(1)} KB (JPG · q=${Math.round(q * 100)}% · -${savedPct}%)`;
          if ($("#sbCompDlBtn")) $("#sbCompDlBtn").disabled = false;
          toast(`Compressed to ${(bestBlob.size / 1024).toFixed(1)} KB locally!`);
        },
        "image/jpeg",
        q
      );
    };
    step();
  }

  $$("#sbFilterSeg button").forEach((b) =>
    b.addEventListener("click", () => {
      $$("#sbFilterSeg button").forEach((x) => x.classList.toggle("active", x === b));
      compFilter = b.dataset.flt;
      runCompress();
    })
  );
  $("#sbCompSampleBtn")?.addEventListener("click", () => { drawSampleReceipt(); setTimeout(runCompress, 120); });
  $("#sbCompRunBtn")?.addEventListener("click", runCompress);
  $("#sbCompUploadBtn")?.addEventListener("click", () => $("#sbCompFileInput")?.click());
  $("#sbCompFileInput")?.addEventListener("change", (e) => {
    const f = e.target.files && e.target.files[0];
    if (!f || !compCanvas || !cCtx) return;
    compSourceBlobSize = f.size;
    const img = new Image();
    img.onload = () => {
      const scale = Math.min(1, 900 / Math.max(img.width, img.height));
      compCanvas.width = Math.max(1, Math.round(img.width * scale));
      compCanvas.height = Math.max(1, Math.round(img.height * scale));
      cCtx.drawImage(img, 0, 0, compCanvas.width, compCanvas.height);
      if ($("#sbOrigSize")) $("#sbOrigSize").textContent = `${(f.size / 1024).toFixed(1)} KB`;
      runCompress();
    };
    img.src = URL.createObjectURL(f);
  });
  $("#sbCompDlBtn")?.addEventListener("click", () => {
    if (!lastCompressedUrl) return;
    const a = document.createElement("a");
    a.download = `TrayBeam_${compFilter}_${$("#sbTargetKb")?.value || 50}KB.jpg`;
    a.href = lastCompressedUrl;
    a.click();
  });

  // ---------- 04. LIVE REVENUE CHART & CSV ----------
  function renderRevenue() {
    const printed = jobs.filter((j) => j.status === "printed");
    const pending = jobs.filter((j) => j.status === "awaiting");
    const todaySum = printed.reduce((s, j) => s + Number(j.price || 0), 0);
    const days = [
      { d: "MON", v: 18.4 },
      { d: "TUE", v: 24.8 },
      { d: "WED", v: 15.2 },
      { d: "THU", v: 31.6 },
      { d: "FRI", v: 28.9 },
      { d: "SAT", v: 19.5 },
      { d: "TODAY", v: todaySum },
    ];
    const week = days.reduce((s, x) => s + x.v, 0);
    if ($("#sbRevToday")) $("#sbRevToday").textContent = `$${todaySum.toFixed(2)}`;
    if ($("#sbRevWeek")) $("#sbRevWeek").textContent = `$${week.toFixed(2)}`;
    if ($("#sbRevMonth")) $("#sbRevMonth").textContent = `$${(week * 4.1).toFixed(2)}`;
    if ($("#sbRevCount")) $("#sbRevCount").textContent = `${printed.length} / ${pending.length}`;

    const wrap = $("#sbChartWrap");
    if (!wrap) return;
    const W = 720, H = 210, padL = 46, padR = 20, padT = 18, padB = 30;
    const pw = W - padL - padR, ph = H - padT - padB;
    const maxV = Math.max(10, ...days.map((x) => x.v));
    const stepX = pw / (days.length - 1);
    const pts = days.map((x, i) => ({ x: padL + i * stepX, y: padT + ph - (x.v / maxV) * ph, d: x.d, v: x.v }));
    const line = pts.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
    const area = `${line} L${pts[pts.length - 1].x.toFixed(1)},${padT + ph} L${pts[0].x.toFixed(1)},${padT + ph} Z`;
    const isDark = document.documentElement.getAttribute("data-theme") !== "light";
    const inkCol = isDark ? "#eef0f4" : "#121316";
    const mutCol = isDark ? "#939cab" : "#5d6168";
    const gridCol = isDark ? "#3e4554" : "#c9c5bc";
    const accCol = isDark ? "#ff4a1c" : "#ff3d00";
    wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;max-width:760px;height:auto;display:block">
      <defs><linearGradient id="sbAreaGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${accCol}" stop-opacity="0.32"/><stop offset="100%" stop-color="${accCol}" stop-opacity="0.02"/></linearGradient></defs>
      ${[0, 0.5, 1].map((t) => {
        const y = padT + ph - t * ph;
        return `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="${gridCol}" stroke-dasharray="${t === 0 ? "" : "3,4"}"/><text x="${padL - 8}" y="${y + 4}" text-anchor="end" font-size="10" fill="${mutCol}" font-family="JetBrains Mono, monospace">$${(maxV * t).toFixed(0)}</text>`;
      }).join("")}
      <path d="${area}" fill="url(#sbAreaGrad)"/>
      <path d="${line}" fill="none" stroke="${accCol}" stroke-width="2.5" stroke-linejoin="round"/>
      ${pts.map((p) => `<circle cx="${p.x}" cy="${p.y}" r="4.5" fill="${inkCol}" stroke="${accCol}" stroke-width="1.5"/><text x="${p.x}" y="${H - 8}" text-anchor="middle" font-size="10" fill="${mutCol}" font-family="JetBrains Mono, monospace">${p.d}</text><text x="${p.x}" y="${Math.max(12, p.y - 9)}" text-anchor="middle" font-size="10" fill="${inkCol}" font-family="JetBrains Mono, monospace">$${p.v.toFixed(0)}</text>`).join("")}
    </svg>`;
  }

  $("#sbCsvBtn")?.addEventListener("click", () => {
    const rows = [["Ticket", "File", "Guest", "Mode", "Copies", "Printer", "Desk", "Price_USD", "Status"]];
    jobs.forEach((j) => rows.push([j.id, j.file, j.guest, j.mode, j.copies, j.printer, j.desk || "CENTRAL", j.price.toFixed(2), j.status]));
    const csv = rows.map((r) => r.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(",")).join("\n");
    const a = document.createElement("a");
    a.download = "traybeam_sandbox_ledger.csv";
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.click();
    toast("Exported sandbox billing CSV!");
  });

  // ---------- 05. TEAM QR ROUTING & WORKSPACE PROFILES ----------
  function renderRouting() {
    const ded = Boolean($("#sbDedicatedToggle")?.checked);
    const badge = $("#sbDeskBadge");
    const urlBox = $("#sbQrUrlPreview");
    if (badge) {
      badge.textContent = ded ? "DEDICATED TO S101 + OWNER" : "CENTRAL ORG QR · ALL ENABLED STAFF";
      badge.className = `badge ${ded ? "b-wait" : "b-paid"}`;
    }
    if (urlBox) {
      urlBox.textContent = ded ? "https://desk.traybeam.in/k/DEMO-9F42?desk=S101" : "https://desk.traybeam.in/k/DEMO-9F42";
    }
    const list = $("#sbStaffSimList");
    if (!list) return;
    list.innerHTML = staffSim
      .map((st) => {
        const visible = jobs.filter((j) => {
          if (st.role === "owner") return true;
          if (!st.qrOn) return false;
          if (j.desk && j.desk !== st.id) return false;
          return true;
        });
        return `<div style="padding:9px 11px;border:1px solid var(--line);background:var(--surface);border-radius:3px;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
          <div>
            <strong>${esc(st.name)}</strong> <span class="badge b-desk">${esc(st.id)}</span>
            <div style="font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted);margin-top:3px">Sees ${visible.length} / ${jobs.length} order(s)${visible.length ? `: ${visible.map((v) => "#" + v.id).join(", ")}` : ""}</div>
          </div>
          ${
            st.role === "owner"
              ? `<span class="badge b-paid">ALWAYS ALL</span>`
              : `<label class="chk" style="font-size:11px"><input type="checkbox" data-sim-qr="${esc(st.id)}" ${st.qrOn ? "checked" : ""} /> Receive QR Queue</label>`
          }
        </div>`;
      })
      .join("");
    list.querySelectorAll("[data-sim-qr]").forEach((chk) =>
      chk.addEventListener("change", () => {
        const st = staffSim.find((x) => x.id === chk.dataset.simQr);
        if (st) st.qrOn = chk.checked;
        renderRouting();
      })
    );
  }

  $("#sbDedicatedToggle")?.addEventListener("change", renderRouting);
  $$("[data-mode-pick]").forEach((b) =>
    b.addEventListener("click", () => {
      $$("[data-mode-pick]").forEach((x) => x.classList.toggle("btn-hot", x === b));
      if ($("#sbTopMode")) $("#sbTopMode").textContent = b.dataset.modePick;
      toast(`Switched sandbox workspace to ${b.dataset.modePick}`);
    })
  );

  // Initial boot
  renderQueue();
  drawSheet();
  drawSampleReceipt();
  renderRevenue();
  renderRouting();
})();
