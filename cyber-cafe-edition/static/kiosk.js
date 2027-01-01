(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));

  const state = {
    mode: "file", // file | camera
    files: [],
    rotations: [],
    scanFilter: "original", // original | magic_color | crisp_bw
    lang: (localStorage.getItem("lp_lang") === "hi") ? "hi" : "en",
    exFiles: [],
    customerName: "",
    color: "bw",
    copies: 1,
    duplex: false,
    info: null,
    pendingEncrypted: [],
    unlockedTickets: [],
    pendingTotal: 0,
    installPrompt: null,
  };

  const I18N = {
    en: {
      navPrint: "Print",
      navDz: "Drop Zone",
      navPay: "Pay",
      setName: "👤 Set your name",
      modeFile: "Upload Documents",
      modeCam: "Camera Scan → PDF",
      dropTitleFile: "Drop or Share<br />from WhatsApp",
      dropBtnFile: "Select File from Recent",
      dropSubFile: "💡 Long-press in WhatsApp → Tap Share → select TrayBeam",
      dropTitleCam: "Scan Document<br />Pages to PDF",
      dropBtnCam: "Open Phone Camera",
      dropSubCam: "Snap pages or choose from Gallery — merged into 1 clean PDF",
      galPick: "🖼 Choose from Gallery",
      scanLbl: "SCAN FILTER",
      sfOrig: "Original",
      sfColor: "Magic Color",
      sfBw: "Crisp B&W",
      activeOrders: "ACTIVE ORDERS",
      notifBtn: "Enable Alerts",
      moreOpts: "More print options (Name, Size, 2-Sided, Range)",
      bw: "B&W",
      color: "COLOR",
      copies: "COPIES",
      sendBtn: "SEND TO COUNTER PRINTER",
      dockFoot: "ZERO STORAGE · SHREDDED INSTANTLY AFTER PRINT · NO DISK TRACE",
      dzTitle: "Counter Drop Zone",
      dzPick: "Attach Files to Send",
      dzTip: "Send without printing or manually download files from the counter. Never auto-saved.",
      dzSend: "SEND TO COUNTER",
      dzFrom: "FILES FROM COUNTER (TAP TO DOWNLOAD)",
      dzMine: "SENT BY ME",
      dzRefresh: "↻ Refresh",
      nameBadge: "QUICK CHECK-IN",
      nameTitle: "What's your name?",
      nameDesc: "We ask for your name only as a <strong>reference at the counter</strong> — so staff can call out your print ticket and send the right files back to your phone instead of showing &ldquo;Walk-in Guest&rdquo;. It is never shared publicly and clears automatically.",
      nameLabel: "Your Name (e.g. Rahul, Priya)",
      nameSave: "CONTINUE TO PRINT",
    },
    hi: {
      navPrint: "प्रिंट",
      navDz: "ड्रॉप ज़ोन",
      navPay: "भुगतान",
      setName: "👤 अपना नाम लिखें",
      modeFile: "फ़ाइल अपलोड करें",
      modeCam: "कैमरा स्कैन → PDF",
      dropTitleFile: "WhatsApp से फ़ाइल<br />चुनें या शेयर करें",
      dropBtnFile: "फ़ाइल चुनें (Recent)",
      dropSubFile: "💡 WhatsApp में फ़ाइल दबाए रखें → Share → TrayBeam चुनें",
      dropTitleCam: "डॉक्यूमेंट स्कैन<br />करके PDF बनाएं",
      dropBtnCam: "कैमरा खोलें",
      dropSubCam: "फ़ोटो खींचें या गैलरी से चुनें — एक साफ़ PDF में जुड़ेंगी",
      galPick: "🖼 गैलरी से चुनें",
      scanLbl: "स्कैन फ़िल्टर",
      sfOrig: "ओरिजिनल",
      sfColor: "मैजिक कलर",
      sfBw: "साफ़ B&W",
      activeOrders: "आपके ऑर्डर",
      notifBtn: "अलर्ट चालू करें",
      moreOpts: "अतिरिक्त विकल्प (नाम, साइज़, 2-साइड, पेज रेंज)",
      bw: "B&W",
      color: "कलर",
      copies: "कॉपी",
      sendBtn: "काउंटर प्रिंटर पर भेजें",
      dockFoot: "ज़िरो स्टोरेज · प्रिंट होते ही फ़ाइल डिलीट · कोई निशान नहीं",
      dzTitle: "काउंटर ड्रॉप ज़ोन",
      dzPick: "भेजने के लिए फ़ाइल चुनें",
      dzTip: "बिना प्रिंट के फ़ाइल भेजें या काउंटर से भेजी गई फ़ाइल मैन्युअल डाउनलोड करें।",
      dzSend: "काउंटर पर भेजें",
      dzFrom: "काउंटर से आई फ़ाइलें (डाउनलोड करें)",
      dzMine: "मेरे द्वारा भेजी गई फ़ाइलें",
      dzRefresh: "↻ रीफ़्रेश",
      nameBadge: "त्वरित चेक-इन",
      nameTitle: "आपका नाम क्या है?",
      nameDesc: "आपका नाम केवल <strong>काउंटर पर पहचान</strong> के लिए लिया जाता है ताकि स्टाफ़ आपका टिकट पुकार सके और सही फ़ाइल आपके फ़ोन पर भेज सके। यह स्वतः हट जाता है।",
      nameLabel: "आपका नाम (जैसे: राहुल, प्रिया)",
      nameSave: "प्रिंट के लिए आगे बढ़ें",
    },
  };

  function tr(key) {
    return (I18N[state.lang] && I18N[state.lang][key]) || I18N.en[key] || key;
  }

  function applyLang() {
    document.documentElement.lang = state.lang;
    const lb = $("#kLangBtn");
    if (lb) lb.textContent = state.lang === "hi" ? "हिं | EN" : "EN | हिं";
    const setTxt = (sel, txt) => { const el = $(sel); if (el) el.textContent = txt; };
    const setHtml = (sel, html) => { const el = $(sel); if (el) el.innerHTML = html; };
    const badge = $("#dzBadge");
    if ($("#kNavPrint")) $("#kNavPrint").textContent = tr("navPrint");
    if ($("#kNavDz")) {
      const bHtml = badge ? badge.outerHTML : "";
      $("#kNavDz").innerHTML = `${tr("navDz")} ${bHtml}`;
    }
    if ($("#kNavPay")) {
      const pb = $("#payBadge");
      const pbHtml = pb ? pb.outerHTML : "";
      $("#kNavPay").innerHTML = `${tr("navPay")} ${pbHtml}`;
    }
    setTxt("#kModeFile", tr("modeFile"));
    setTxt("#kModeCam", tr("modeCam"));
    setTxt("#galPickBtn", tr("galPick"));
    setTxt("#scanBarLbl", tr("scanLbl"));
    setTxt("#sfOrig", tr("sfOrig"));
    setTxt("#sfColor", tr("sfColor"));
    setTxt("#sfBw", tr("sfBw"));
    setTxt("#activeOrdersLbl", tr("activeOrders"));
    if ($("#notifBtn") && !/ON|Blocked/.test($("#notifBtn").textContent)) setTxt("#notifBtn", tr("notifBtn"));
    setTxt("#moreOptsLbl", tr("moreOpts"));
    setTxt("#kColBw", tr("bw"));
    setTxt("#kColColor", tr("color"));
    setTxt("#kCopiesLbl", tr("copies"));
    setTxt("#submitBtnText", tr("sendBtn"));
    setTxt("#kDockFoot", tr("dockFoot"));
    setTxt("#dzTitle", tr("dzTitle"));
    setTxt("#dzPickText", tr("dzPick"));
    setTxt("#dzTip", tr("dzTip"));
    setTxt("#exSendText", tr("dzSend"));
    setTxt("#dzFromLbl", tr("dzFrom"));
    setTxt("#dzMineLbl", tr("dzMine"));
    setTxt("#exRefreshBtn", tr("dzRefresh"));
    setTxt("#kNameBadge", tr("nameBadge"));
    setTxt("#kNameTitle", tr("nameTitle"));
    setHtml("#kNameDesc", tr("nameDesc"));
    setTxt("#kNameLabel", tr("nameLabel"));
    setTxt("#kNameSaveText", tr("nameSave"));
    if (state.mode === "camera") {
      setHtml("#dropTitle", tr("dropTitleCam"));
      setTxt("#dropBtnText", tr("dropBtnCam"));
      setTxt("#dropSub", tr("dropSubCam"));
    } else {
      setHtml("#dropTitle", tr("dropTitleFile"));
      setTxt("#dropBtnText", tr("dropBtnFile"));
      setTxt("#dropSub", tr("dropSubFile"));
    }
    updateNameChip();
    updateScanBar();
  }

  function updateScanBar() {
    const bar = $("#scanBar");
    if (bar) bar.classList.toggle("hidden", !(state.mode === "camera" && state.files.length > 0));
    const gal = $("#galPickBtn");
    if (gal) gal.classList.toggle("hidden", state.mode !== "camera");
  }

  function updateNameChip() {
    const chip = $("#kNameChip");
    if (chip) {
      chip.textContent = state.customerName ? `👤 ${state.customerName}` : tr("setName");
    }
    const nm = $("#custName");
    if (nm && state.customerName && !nm.value) nm.value = state.customerName;
  }

  function openNameModal(force = false) {
    const modal = $("#kNameModal");
    if (!modal) return;
    $("#kNameInput").value = state.customerName || "";
    $("#kNameErr").classList.add("hidden");
    modal.dataset.force = force ? "1" : "0";
    modal.classList.remove("hidden");
    setTimeout(() => $("#kNameInput").focus(), 60);
  }

  async function saveCustomerName() {
    const val = ($("#kNameInput").value || "").trim();
    if (val.length < 2) {
      $("#kNameErr").textContent = "Please enter your name (at least 2 letters) so the counter can identify your order.";
      $("#kNameErr").classList.remove("hidden");
      $("#kNameInput").focus();
      return;
    }
    const btn = $("#kNameSaveBtn");
    btn.disabled = true;
    try {
      const res = await fetch("/api/kiosk/name", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: val }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not save name.");
      state.customerName = data.customer_name;
      $("#custName").value = state.customerName;
      updateNameChip();
      $("#kNameModal").classList.add("hidden");
    } catch (e) {
      $("#kNameErr").textContent = e.message;
      $("#kNameErr").classList.remove("hidden");
    } finally {
      btn.disabled = false;
    }
  }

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

  const TRASH_SVG = `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/></svg>`;

  function pad2(n) { return String(Math.max(1, Number(n) || 1)).padStart(2, "0"); }

  function renderPicked() {
    const wrap = $("#pickedList");
    $("#submitBtn").disabled = state.files.length === 0;
    updateScanBar();
    if (!state.files.length) { wrap.innerHTML = ""; return; }
    const isCam = state.mode === "camera";
    wrap.innerHTML = state.files.map((f, i) => {
      const rot = Number(state.rotations[i] || 0) % 360;
      const scanTools = isCam
        ? `<div class="kscan-acts">
            <button type="button" class="ktool-btn" data-rot="${i}" title="Rotate 90°">↻${rot ? ` ${rot}°` : ""}</button>
            <button type="button" class="ktool-btn" data-up="${i}" ${i === 0 ? "disabled" : ""} title="Move up">↑</button>
            <button type="button" class="ktool-btn" data-dn="${i}" ${i === state.files.length - 1 ? "disabled" : ""} title="Move down">↓</button>
          </div>`
        : "";
      return `
      <div class="kdoc-card">
        <div class="kdoc-main">
          <div class="kdoc-name">${isCam ? `#${i + 1} · ` : ""}${esc(f.name)}</div>
          <div class="kdoc-pills">
            <span class="kbadge-amber">${isCam ? `📸 SCAN PAGE${rot ? ` · ${rot}°` : ""} · READY` : "READY TO SEND TO COUNTER"}</span>
          </div>
          <div class="kdoc-meta">${fmtBytes(f.size)} · Tap ${esc(tr("sendBtn"))} below</div>
          ${scanTools}
        </div>
        <button type="button" class="ktrash-btn" data-rm="${i}" aria-label="Remove file">${TRASH_SVG}</button>
      </div>`;
    }).join("");
    wrap.querySelectorAll("[data-rm]").forEach((b) => {
      b.addEventListener("click", () => {
        const idx = Number(b.dataset.rm);
        state.files.splice(idx, 1);
        state.rotations.splice(idx, 1);
        renderPicked();
      });
    });
    wrap.querySelectorAll("[data-rot]").forEach((b) => {
      b.addEventListener("click", () => {
        const idx = Number(b.dataset.rot);
        state.rotations[idx] = (Number(state.rotations[idx] || 0) + 90) % 360;
        renderPicked();
      });
    });
    wrap.querySelectorAll("[data-up]").forEach((b) => {
      b.addEventListener("click", () => {
        const i = Number(b.dataset.up);
        if (i > 0) {
          [state.files[i - 1], state.files[i]] = [state.files[i], state.files[i - 1]];
          [state.rotations[i - 1], state.rotations[i]] = [state.rotations[i], state.rotations[i - 1]];
          renderPicked();
        }
      });
    });
    wrap.querySelectorAll("[data-dn]").forEach((b) => {
      b.addEventListener("click", () => {
        const i = Number(b.dataset.dn);
        if (i >= 0 && i < state.files.length - 1) {
          [state.files[i + 1], state.files[i]] = [state.files[i], state.files[i + 1]];
          [state.rotations[i + 1], state.rotations[i]] = [state.rotations[i], state.rotations[i + 1]];
          renderPicked();
        }
      });
    });
  }

  function addFiles(list) {
    for (const f of Array.from(list || [])) {
      state.files.push(f);
      state.rotations.push(0);
    }
    renderPicked();
  }

  function renderJobs(jobs) {
    const wrap = $("#myJobsList");
    if (!jobs.length) {
      wrap.innerHTML = `<div class="kempty">Your uploaded print tickets will appear here with live status updates.</div>`;
      return;
    }
    wrap.innerHTML = jobs.map((j) => {
      const canDelete = !j.wiped && j.status !== "printing";
      const trashBtn = canDelete
        ? `<button type="button" class="ktrash-btn" data-cancel="${esc(j.id)}" aria-label="Delete file">${TRASH_SVG}</button>` : "";
      const isLocked = Boolean(j.pdf_locked);
      const isUnlockedRam = /unlocked in ram/i.test(j.status_message || "");
      let pills = "";
      if (j.wiped) {
        pills += `<span class="kbadge-neutral">SHREDDED · ZERO TRACE</span>`;
      } else if (isLocked) {
        pills += `<span class="kbadge-amber">🔒 PROTECTED PDF · SENT TO COUNTER PC</span>`;
      } else if (isUnlockedRam) {
        pills += `<span class="kbadge-amber">🔒 PROTECTED PDF · SENT TO COUNTER PC</span>`;
        pills += `<span class="kbadge-mint">🔓 UNLOCKED FOR PC DOWNLOAD &amp; PRINT ✓</span>`;
      } else if (j.status === "completed") {
        pills += `<span class="kbadge-mint">✓ PRINTED · READY AT COUNTER</span>`;
      } else if (j.status === "printing") {
        pills += `<span class="kbadge-amber">● PRINTING NOW</span>`;
      } else if (j.status === "rejected" || j.status === "cancelled" || j.status === "failed") {
        pills += `<span class="kbadge-rose">${esc(j.status.toUpperCase())}</span>`;
      } else {
        pills += `<span class="kbadge-mint">✓ SENT TO COUNTER PC · READY</span>`;
      }
      const pageTxt = j.billable_pages > 0
        ? `${j.billable_pages} Page${j.billable_pages === 1 ? "" : "s"} × ${j.copies}`
        : `Locked PDF × ${j.copies}`;
      const priceTxt = j.price > 0 ? `${esc(j.currency)}${Number(j.price).toFixed(2)}` : "Price at counter";
      const subTxt = isUnlockedRam ? "Password authenticated in RAM" : (j.status_message || "");
      const choice = String(j.payment_choice || "").toLowerCase();
      const hasMerchantUpi = Boolean(state.info && state.info.upi_id);
      const isUnpaidActive = !j.paid && j.price > 0 && j.status !== "rejected" && j.status !== "cancelled";
      let payCardHtml = "";
      let payPillHtml = "";
      if (j.paid) {
        payPillHtml = `<span class="kbadge-mint">PAID${j.payment_method ? ` · ${esc(String(j.payment_method).toUpperCase())}` : ""} ✓</span>`;
      } else if (isUnpaidActive && hasMerchantUpi) {
        if (choice === "upi") {
          payPillHtml = j.payment_claimed
            ? `<span class="kbadge-amber">UPI CLAIMED · VERIFYING</span>`
            : `<span class="kbadge-amber">UPI · PAYMENT REQUIRED</span>`;
          payCardHtml = renderUpiPayCard({
            amount: j.price,
            currency: j.currency || "₹",
            ref: String(j.ticket_no || j.id),
            jobId: j.id,
            tag: "Print",
            label: `Ticket #${j.ticket_no}`,
            claimed: Boolean(j.payment_claimed),
            claimAttr: `data-claim-job="${esc(j.id)}"`,
            switchAttr: `data-switch-mode="${esc(j.id)}" data-switch-to="cash"`,
            switchLabel: "Switch to Cash instead",
          });
        } else if (choice === "cash") {
          payPillHtml = `<span class="kbadge-amber">CASH · UNPAID</span>`;
          payCardHtml = `
            <div class="kpay-card" style="border-color:#d7d0c4;background:#faf7f1">
              <div style="font-size:0.8rem;color:#2b2a27"><strong>💵 Cash selected (${esc(j.currency)}${Number(j.price).toFixed(2)})</strong> — unpaid yet. Counter staff can approve print and collect cash.</div>
              <button type="button" class="kbtn-sec" style="min-height:34px;font-size:0.78rem" data-switch-mode="${esc(j.id)}" data-switch-to="upi">⚡ Switch to UPI (GPay / PhonePe / QR)</button>
            </div>`;
        } else {
          payPillHtml = `<span class="kbadge-amber">CHOOSE PAYMENT</span>`;
          payCardHtml = `
            <div class="kpay-card">
              <div style="font-size:0.8rem;font-weight:700;color:#161618">Choose payment method (${esc(j.currency)}${Number(j.price).toFixed(2)}) before counter can approve:</div>
              <div class="kpay-apps">
                <button type="button" class="kpay-btn gpay" data-switch-mode="${esc(j.id)}" data-switch-to="upi">⚡ Pay by UPI</button>
                <button type="button" class="kpay-btn" data-switch-mode="${esc(j.id)}" data-switch-to="cash">💵 Cash at Counter</button>
              </div>
            </div>`;
        }
      }

      return `
      <div class="kdoc-card">
        <div class="kdoc-main">
          <div class="kdoc-name">${esc(j.filename)}</div>
          <div class="kdoc-pills">${pills}${payPillHtml}</div>
          <div class="kdoc-meta">
            <span>#${j.ticket_no} · ${pageTxt} · ${j.color_mode === "color" ? "Color" : "B&W"} · ${priceTxt}</span>
            <a class="kdoc-link" href="/api/kiosk/receipt/${esc(j.id)}" target="_blank">Receipt</a>
          </div>
          ${subTxt ? `<div class="kdoc-meta">${esc(subTxt)}</div>` : ""}
          ${payCardHtml}
        </div>
        ${trashBtn}
      </div>`;
    }).join("");
    wrap.querySelectorAll("[data-switch-mode]").forEach((b) => {
      b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          const r = await fetch(`/api/kiosk/my-jobs/${encodeURIComponent(b.dataset.switchMode)}/payment-choice`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ choice: b.dataset.switchTo }),
          });
          if (r.ok) loadMyJobs();
        } finally {
          b.disabled = false;
        }
      });
    });
    wrap.querySelectorAll("[data-claim-job]").forEach((b) => {
      b.addEventListener("click", async () => {
        b.disabled = true;
        b.textContent = "Notifying counter...";
        try {
          const r = await fetch(`/api/kiosk/my-jobs/${encodeURIComponent(b.dataset.claimJob)}/claim-paid`, { method: "POST" });
          if (r.ok) loadMyJobs();
        } catch (_) {
          b.disabled = false;
        }
      });
    });
    wrap.querySelectorAll("[data-cancel]").forEach((b) => {
      b.addEventListener("click", async () => {
        const res = await fetch(`/api/kiosk/my-jobs/${b.dataset.cancel}`, { method: "DELETE" });
        if (res.ok) loadMyJobs();
        else {
          const err = await res.json().catch(() => ({}));
          alert(err.detail || "Could not delete file.");
        }
      });
    });
  }

  async function loadInfo() {
    const res = await fetch("/api/kiosk/info");
    if (!res.ok) return;
    state.info = await res.json();
    $("#shopName").textContent = state.info.shop_name;
    $("#pausedBanner").classList.toggle("hidden", state.info.kiosk_enabled);
    if (state.info.customer_name && state.info.customer_name.toLowerCase() !== "walk-in guest") {
      state.customerName = state.info.customer_name;
    }
    updateNameChip();
    updateRateHint();
    if ($("#payMerchantBox")) {
      $("#payMerchantBox").textContent = state.info.upi_id
        ? `🔒 Verified Shop UPI: ${state.info.upi_payee_name || state.info.shop_name} (${state.info.upi_id})`
        : "Cash at desk (Owner has not added a UPI ID yet)";
    }
    if (state.info.cafe_pin && $("#installSubText")) {
      $("#installSubText").innerHTML = `Install TrayBeam App (50 KB · PIN: <strong>${esc(state.info.cafe_pin)}</strong>) → tap <strong>Share → TrayBeam</strong> inside WhatsApp!`;
    }
    if (!state.customerName) openNameModal(true);
  }

  // ---------- Safe Mismatch-Free NPCI UPI URI Builder (Zero fake mc=7399 / mode=02!) ----------
  function buildVerifiedUpiPayload({ upiId, shopName, amount, orderId, serviceTag = "Print", isMerchant = false, mcc = "" }) {
    const formattedAmt = Number(amount).toFixed(2);
    const cleanShop = String(shopName || "TrayBeam Cafe").replace(/[^a-zA-Z0-9 ]/g, "").trim().slice(0, 40) || "Print Shop";
    const note = `${serviceTag} ${orderId}`.replace(/[^a-zA-Z0-9 ]/g, "").trim().slice(0, 30) || "Print Order";
    const cleanMcc = String(mcc || "").replace(/\D+/g, "");
    const parts = [
      `pa=${encodeURIComponent(String(upiId).trim())}`,
      `pn=${encodeURIComponent(cleanShop)}`,
    ];
    if (isMerchant) {
      if (cleanMcc.length === 4) parts.push(`mc=${cleanMcc}`);
      const txnRef = `TB${Date.now()}${orderId}`.replace(/[^a-zA-Z0-9]/g, "").slice(0, 25);
      parts.push(`tr=${encodeURIComponent(txnRef)}`);
    }
    parts.push(`tn=${encodeURIComponent(note)}`, `am=${formattedAmt}`, "cu=INR");
    const query = parts.join("&");
    return {
      amount: formattedAmt,
      isMerchant: Boolean(isMerchant),
      qrString: `upi://pay?${query}`,
      apps: [
        { id: "gpay", label: `GPay ₹${formattedAmt}`, uri: `tez://upi/pay?${query}` },
        { id: "phonepe", label: `PhonePe ₹${formattedAmt}`, uri: `phonepe://pay?${query}` },
        { id: "paytm", label: `Paytm ₹${formattedAmt}`, uri: `paytmmp://pay?${query}` },
        { id: "other", label: "Any UPI App", uri: `upi://pay?${query}` },
      ],
    };
  }
  const generateTrayBeamUpiPayload = buildVerifiedUpiPayload;

  function renderUpiPayCard({ amount, currency = "₹", ref, jobId = "", qcId = "", tag = "Print", label = "", claimed = false, claimAttr = "", switchAttr = "", switchLabel = "" }) {
    const upiId = (state.info && state.info.upi_id) || "";
    const shop = (state.info && (state.info.upi_payee_name || state.info.shop_name)) || "TrayBeam Cafe";
    const isMerchant = Boolean(state.info && state.info.upi_is_merchant);
    const mcc = (state.info && state.info.upi_mcc) || "";
    if (!upiId || Number(amount) <= 0) return "";
    const p = buildVerifiedUpiPayload({ upiId, shopName: shop, amount, orderId: ref, serviceTag: tag, isMerchant, mcc });
    const qrUrl = jobId
      ? `/api/kiosk/my-jobs/${encodeURIComponent(jobId)}/upi-qr?t=${Date.now()}`
      : (qcId
        ? `/api/kiosk/quick-collect/${encodeURIComponent(qcId)}/upi-qr?t=${Date.now()}`
        : `/api/kiosk/upi-qr?amount=${encodeURIComponent(p.amount)}&ref=${encodeURIComponent(ref)}&tag=${encodeURIComponent(tag)}&t=${Date.now()}`);
    const qrBlock = `
        <div class="kpay-qr-wrap">
          <img src="${qrUrl}" alt="UPI QR for ${esc(currency)}${p.amount}" />
          <div class="kpay-qr-meta">
            <strong>Scan QR (most reliable)</strong><br />
            Amount: <strong>${esc(currency)}${p.amount}</strong><br />
            <code>${esc(upiId)}</code><br />
            <button type="button" class="kmini-pill" style="margin-top:5px" data-copy-upi="${esc(upiId)}">📋 Copy UPI ID</button>
          </div>
        </div>`;
    const appsBlock = isMerchant
      ? `<div style="font-size:0.69rem;color:#4a5568;margin-top:2px">Quick app shortcut (if blocked by your bank app, scan QR above):</div>
        <div class="kpay-apps">
          ${p.apps.map((a) => `<a class="kpay-btn ${a.id}" href="${esc(a.uri)}">${esc(a.label)}</a>`).join("")}
        </div>`
      : `<div style="font-size:0.71rem;color:#5a4a2a;background:#fff4db;border:1px solid #f0d399;padding:6px 8px;border-radius:6px">
          💡 Scan the QR above or tap <strong>Copy UPI ID</strong> to pay <strong>${esc(currency)}${p.amount}</strong> inside GPay / PhonePe / Paytm.
        </div>`;
    return `
      <div class="kpay-card">
        <div class="kpay-head">
          <span class="kpay-amt">${esc(currency)}${p.amount}</span>
          <span class="kpay-tag">${esc(tag)}${label ? ` · ${esc(label)}` : ""}</span>
        </div>
        <div style="font-size:0.71rem;color:#14804a;font-weight:700">🔒 Verified Shop UPI: ${esc(shop)} (${esc(upiId)})</div>
        ${qrBlock + appsBlock}
        <button type="button" class="kpay-claim" ${claimAttr} ${claimed ? "disabled" : ""}>
          ${claimed ? "✓ Payment Sent — Owner Verifying Soundbox..." : `I Have Paid ${esc(currency)}${p.amount} ✓`}
        </button>
        ${switchAttr ? `<button type="button" class="kbtn-sec" style="min-height:32px;font-size:0.74rem" ${switchAttr}>${esc(switchLabel || "Switch to Cash")}</button>` : ""}
      </div>`;
  }

  // Global delegated 1-tap Copy UPI ID fallback (zero blocked intents!)
  document.addEventListener("click", async (ev) => {
    const btn = ev.target.closest("[data-copy-upi]");
    if (!btn) return;
    const upi = btn.dataset.copyUpi || "";
    try {
      await navigator.clipboard.writeText(upi);
    } catch (_) {
      const ta = document.createElement("textarea");
      ta.value = upi;
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand("copy"); } catch (__) {}
      ta.remove();
    }
    const orig = btn.textContent;
    btn.textContent = "✓ Copied!";
    setTimeout(() => { btn.textContent = orig; }, 1600);
  });

  async function loadQuickCollects() {
    const wrap = $("#myQcList");
    const payWrap = $("#payQcList");
    const payBadge = $("#payBadge");
    try {
      const res = await fetch("/api/kiosk/quick-collect");
      if (!res.ok) return;
      const data = await res.json();
      const items = (data.items || []).filter((x) => x.status === "pending" && !x.paid);
      if (payBadge) {
        payBadge.textContent = String(items.length);
        payBadge.classList.toggle("hidden", items.length === 0);
      }
      const htmlCards = items.length ? items.map((x) => `
        <div class="kqc-card">
          <div style="font-size:0.74rem;font-weight:800;letter-spacing:0.06em;color:#e04f00">COUNTER PAYMENT · #${x.receipt_no} · ${esc(x.service_tag || "Service")}</div>
          ${x.note ? `<div class="kdoc-meta" style="margin-top:2px">${esc(x.note)}</div>` : ""}
          ${(state.info && state.info.upi_id && !String(x.note || "").startsWith("[Cash]"))
            ? renderUpiPayCard({
                amount: x.amount,
                currency: x.currency || "₹",
                ref: `QC${x.receipt_no}`,
                qcId: x.id,
                tag: x.service_tag || "Service",
                label: "Counter",
                claimed: Boolean(x.payment_claimed),
                claimAttr: `data-claim-qc="${esc(x.id)}"`,
              })
            : `<div class="kpay-card" style="border-color:#d7d0c4;background:#faf7f1">
                <div style="font-size:0.84rem;color:#2b2a27"><strong>💵 Cash at Desk · ${esc(x.currency || "₹")}${Number(x.amount).toFixed(2)}</strong> — please pay at counter.</div>
              </div>`}
        </div>`).join("") : "";
      if (wrap) {
        wrap.classList.toggle("hidden", !htmlCards);
        wrap.innerHTML = htmlCards;
      }
      if (payWrap) {
        payWrap.innerHTML = htmlCards || `<div class="kempty">No active counter payment requests right now.</div>`;
      }
      [wrap, payWrap].filter(Boolean).forEach((box) => {
        box.querySelectorAll("[data-claim-qc]").forEach((b) => {
          b.addEventListener("click", async () => {
            b.disabled = true;
            b.textContent = "Notifying counter...";
            const r = await fetch(`/api/kiosk/quick-collect/${encodeURIComponent(b.dataset.claimQc)}/claim-paid`, { method: "POST" });
            if (r.ok) loadQuickCollects();
            else b.disabled = false;
          });
        });
      });
    } catch (_) {}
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
    ws.onopen = () => {
      const p = $("#wsPill");
      p.classList.remove("offline");
      p.innerHTML = `<span class="kdot"></span> ENCRYPTED · AUTO-SHRED`;
    };
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.event === "exchange_update") {
          loadExchange();
          const ex = msg.data;
          if (ex && ex.direction === "to_customer" && !ex.wiped && "Notification" in window && Notification.permission === "granted") {
            new Notification("File Received from Counter", { body: `${ex.filename} — tap to download manually.` });
          }
          return;
        }
        if (msg.event === "quick_collect_update") {
          loadQuickCollects();
          return;
        }
        loadMyJobs();
        const j = msg.data;
        if (j && "Notification" in window && Notification.permission === "granted") {
          if (j.status === "completed") new Notification(`Order #${j.ticket_no} Ready!`, { body: `${j.filename} is printed. Collect at counter.` });
          else if (j.status === "rejected") new Notification(`Order #${j.ticket_no} Rejected`, { body: j.status_message });
        }
      } catch (_) {}
    };
    ws.onclose = () => {
      const p = $("#wsPill");
      p.classList.add("offline");
      p.innerHTML = `<span class="kdot"></span> RECONNECTING`;
      setTimeout(connectWs, 3000);
    };
  }

  // ---------- Two-Way Counter File Dropzone (Manual Download Only!) ----------
  function renderExPicked() {
    const wrap = $("#exPicked");
    $("#exSendBtn").disabled = state.exFiles.length === 0;
    wrap.innerHTML = state.exFiles.map((f, i) => `
      <div class="kdoc-card">
        <div class="kdoc-main">
          <div class="kdoc-name">${esc(f.name)}</div>
          <div class="kdoc-meta">${fmtBytes(f.size)} · Ready to send</div>
        </div>
        <button type="button" class="ktrash-btn" data-exrm="${i}" aria-label="Remove">${TRASH_SVG}</button>
      </div>`).join("");
    wrap.querySelectorAll("[data-exrm]").forEach((b) => {
      b.addEventListener("click", () => {
        state.exFiles.splice(Number(b.dataset.exrm), 1);
        renderExPicked();
      });
    });
  }

  async function loadExchange() {
    try {
      const res = await fetch("/api/kiosk/exchange");
      if (!res.ok) return;
      const data = await res.json();
      const all = data.files || [];
      const fromCafe = all.filter((x) => x.direction === "to_customer");
      const toCafe = all.filter((x) => x.direction === "to_cafe");

      const fWrap = $("#exFromCafeList");
      const badge = $("#dzBadge");
      if (badge) {
        badge.textContent = String(fromCafe.length);
        badge.classList.toggle("hidden", fromCafe.length === 0);
      }
      fWrap.innerHTML = fromCafe.length ? fromCafe.map((x) => `
        <div class="kdoc-card">
          <div class="kdoc-main">
            <div class="kdoc-name">${esc(x.filename)}</div>
            <div class="kdoc-pills"><span class="kbadge-mint">FROM COUNTER · READ-ONLY</span></div>
            <div class="kdoc-meta">${fmtBytes(x.file_size)}${x.note ? ` · ${esc(x.note)}` : ""} · ${new Date(x.created_at * 1000).toLocaleTimeString()}</div>
            <a class="kdoc-dl" href="/api/kiosk/exchange/download/${esc(x.id)}" download="${esc(x.filename)}">↓ Download File</a>
          </div>
        </div>`).join("") : `<div class="kempty">No files received from the counter yet.</div>`;

      const tWrap = $("#exToCafeList");
      tWrap.innerHTML = toCafe.length ? toCafe.map((x) => `
        <div class="kdoc-card">
          <div class="kdoc-main">
            <div class="kdoc-name">${esc(x.filename)}</div>
            <div class="kdoc-pills"><span class="kbadge-amber">SENT TO COUNTER</span></div>
            <div class="kdoc-meta">${fmtBytes(x.file_size)}${x.note ? ` · ${esc(x.note)}` : ""} · ${new Date(x.created_at * 1000).toLocaleTimeString()}</div>
          </div>
          <button type="button" class="ktrash-btn" data-exdel="${esc(x.id)}" aria-label="Shred">${TRASH_SVG}</button>
        </div>`).join("") : `<div class="kempty">Files you send to the counter appear here until auto-deleted.</div>`;

      $$("[data-exdel]").forEach((b) => {
        b.addEventListener("click", async () => {
          const r = await fetch(`/api/kiosk/exchange/${encodeURIComponent(b.dataset.exdel)}`, { method: "DELETE" });
          if (r.ok) loadExchange();
          else {
            const err = await r.json().catch(() => ({}));
            alert(err.detail || "Could not delete file.");
          }
        });
      });
    } catch (_) {}
  }

  // ---------- PWA Service Worker + WhatsApp Share Target Receiver ----------
  async function initPwaShareTarget() {
    if ("serviceWorker" in navigator) {
      try { await navigator.serviceWorker.register("/sw.js", { scope: "/" }); } catch (_) {}
    }
    window.addEventListener("beforeinstallprompt", (ev) => {
      ev.preventDefault();
      state.installPrompt = ev;
      $("#installBanner").classList.remove("hidden");
    });
    const instBtn = $("#installBtn");
    if (instBtn) {
      instBtn.addEventListener("click", async () => {
        // Prefer the permanent traybeam.in/app PWA so WhatsApp Share survives tunnel restarts & supports multiple cafés!
        if (state.info && state.info.pwa_app_url && location.hostname !== "127.0.0.1" && location.hostname !== "localhost") {
          window.location.href = state.info.pwa_app_url;
          return;
        }
        if (state.installPrompt) {
          state.installPrompt.prompt();
          try { await state.installPrompt.userChoice; } catch (_) {}
          state.installPrompt = null;
          $("#installBanner").classList.add("hidden");
          return;
        }
        if (state.info && state.info.pwa_app_url) {
          window.open(state.info.pwa_app_url, "_blank", "noopener");
        }
      });
    }

    const params = new URLSearchParams(location.search);
    if (params.has("shared") && "caches" in window) {
      try {
        const cache = await caches.open("traybeam-shared-incoming");
        const keys = await cache.keys();
        const incoming = [];
        for (const req of keys) {
          const resp = await cache.match(req);
          if (!resp) continue;
          const rawName = decodeURIComponent(resp.headers.get("X-Filename") || "shared_file");
          const blob = await resp.blob();
          incoming.push(new File([blob], rawName, { type: blob.type || "application/octet-stream" }));
          await cache.delete(req);
        }
        if (incoming.length) {
          incoming.forEach((f) => state.files.push(f));
          renderPicked();
          const notice = $("#sharedNotice");
          notice.textContent = `✓ Attached ${incoming.length} file(s) from Share Sheet! Pick B&W/Color and tap Send to Print Counter.`;
          notice.classList.remove("hidden");
        }
      } catch (_) {}
      try { history.replaceState(null, "", "/kiosk"); } catch (_) {}
    }
  }

  // Primary View Tabs: Print | Drop Zone | Pay
  function switchCustomerView(view) {
    const isPrint = view === "print";
    const isDz = view === "dropzone";
    const isPay = view === "pay";
    $("#view-print").classList.toggle("hidden", !isPrint);
    $("#view-dropzone").classList.toggle("hidden", !isDz);
    if ($("#view-pay")) $("#view-pay").classList.toggle("hidden", !isPay);
    $("#printDock").classList.toggle("hidden", !isPrint);
    $$(".knav-btn").forEach((b) => {
      const on = b.dataset.view === view;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    if (isDz) loadExchange();
    if (isPay) loadQuickCollects();
  }
  $$(".knav-btn").forEach((b) => b.addEventListener("click", () => switchCustomerView(b.dataset.view)));

  // Pay to Counter tab controls
  state.payTag = "Photocopy";
  if ($("#payQuickAmts")) {
    $("#payQuickAmts").querySelectorAll("[data-pamt]").forEach((b) => b.addEventListener("click", () => {
      if ($("#payAmtInput")) $("#payAmtInput").value = b.dataset.pamt;
    }));
  }
  if ($("#payTagChips")) {
    $("#payTagChips").querySelectorAll("[data-ptag]").forEach((b) => b.addEventListener("click", () => {
      $("#payTagChips").querySelectorAll("[data-ptag]").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      state.payTag = b.dataset.ptag;
    }));
  }
  async function startCustomerPay(mode) {
    const msg = $("#payMsg");
    const amt = parseFloat(($("#payAmtInput") && $("#payAmtInput").value) || "0");
    if (!Number.isFinite(amt) || amt <= 0) {
      if (msg) { msg.className = "kmsg err"; msg.textContent = "Enter a valid amount (₹)."; }
      return;
    }
    try {
      const res = await fetch("/api/kiosk/pay-counter", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          amount: amt,
          service_tag: state.payTag || "Pay to Counter",
          note: ($("#payNoteInput") && $("#payNoteInput").value.trim()) || "",
          payment_method: mode,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not start payment.");
      if ($("#payAmtInput")) $("#payAmtInput").value = "";
      if ($("#payNoteInput")) $("#payNoteInput").value = "";
      if (msg) {
        msg.className = "kmsg ok";
        msg.textContent = mode === "upi"
          ? `✓ Ready! Pay ₹${Number(amt).toFixed(2)} below via GPay/PhonePe/Paytm or scan QR.`
          : `✓ Cash payment of ₹${Number(amt).toFixed(2)} notified to counter!`;
      }
      loadQuickCollects();
    } catch (e) {
      if (msg) { msg.className = "kmsg err"; msg.textContent = e.message; }
    }
  }
  if ($("#payStartUpiBtn")) $("#payStartUpiBtn").addEventListener("click", () => startCustomerPay("upi"));
  if ($("#payStartCashBtn")) $("#payStartCashBtn").addEventListener("click", () => startCustomerPay("cash"));
  if ($("#payRefreshBtn")) $("#payRefreshBtn").addEventListener("click", loadQuickCollects);

  // Language switcher (EN | हिं)
  if ($("#kLangBtn")) {
    $("#kLangBtn").addEventListener("click", () => {
      state.lang = state.lang === "en" ? "hi" : "en";
      localStorage.setItem("lp_lang", state.lang);
      applyLang();
    });
  }

  // Bind UI
  $$(".ktab").forEach((t) => {
    t.addEventListener("click", () => {
      state.mode = t.dataset.mode;
      state.files = [];
      state.rotations = [];
      renderPicked();
      $$(".ktab").forEach((x) => x.classList.toggle("active", x === t));
      applyLang();
    });
  });

  $$("#scanFilterSeg button").forEach((b) => {
    b.addEventListener("click", () => {
      state.scanFilter = b.dataset.flt;
      $$("#scanFilterSeg button").forEach((x) => x.classList.toggle("active", x === b));
    });
  });

  const drop = $("#dropArea");
  drop.addEventListener("click", () => {
    if (state.mode === "camera") $("#camInput").click();
    else $("#fileInput").click();
  });
  if ($("#galPickBtn")) {
    $("#galPickBtn").addEventListener("click", (e) => {
      e.stopPropagation();
      $("#galInput").click();
    });
  }
  $("#fileInput").addEventListener("change", (e) => { addFiles(e.target.files); e.target.value = ""; });
  $("#camInput").addEventListener("change", (e) => { addFiles(e.target.files); e.target.value = ""; });
  if ($("#galInput")) $("#galInput").addEventListener("change", (e) => { addFiles(e.target.files); e.target.value = ""; });

  $("#exPickBtn").addEventListener("click", (e) => { e.stopPropagation(); $("#exFileInput").click(); });
  $("#exPickArea").addEventListener("click", () => $("#exFileInput").click());
  $("#exFileInput").addEventListener("change", (e) => {
    for (const f of Array.from(e.target.files || [])) state.exFiles.push(f);
    e.target.value = "";
    renderExPicked();
  });
  $("#exRefreshBtn").addEventListener("click", loadExchange);
  $("#kNameChip").addEventListener("click", () => openNameModal(false));
  $("#kNameSaveBtn").addEventListener("click", saveCustomerName);
  $("#kNameInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); saveCustomerName(); }
  });

  $("#exSendBtn").addEventListener("click", async () => {
    if (!state.exFiles.length) return;
    const activeName = ($("#custName").value.trim() || state.customerName).trim();
    if (activeName.length < 2) { openNameModal(true); return; }
    const btn = $("#exSendBtn");
    const msg = $("#exMsg");
    btn.disabled = true;
    msg.className = "kmsg";
    msg.textContent = "Sending file(s) to counter...";
    const fd = new FormData();
    state.exFiles.forEach((f) => fd.append("files", f));
    fd.append("customer_name", activeName);
    fd.append("note", $("#exNote").value.trim());
    try {
      const res = await fetch("/api/kiosk/exchange/upload", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Upload failed");
      state.exFiles = [];
      $("#exNote").value = "";
      renderExPicked();
      msg.className = "kmsg ok";
      msg.textContent = `✓ Sent ${(data.files || []).length} file(s) to the counter!`;
      loadExchange();
    } catch (e) {
      msg.className = "kmsg err";
      msg.textContent = e.message;
      btn.disabled = false;
    }
  });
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
  $("#cpMinus").addEventListener("click", () => { state.copies = Math.max(1, state.copies - 1); $("#cpVal").textContent = `[ ${pad2(state.copies)} ]`; });
  $("#cpPlus").addEventListener("click", () => { state.copies = Math.min(100, state.copies + 1); $("#cpVal").textContent = `[ ${pad2(state.copies)} ]`; });

  $("#notifBtn").addEventListener("click", async () => {
    if (!("Notification" in window)) return;
    const perm = await Notification.requestPermission();
    $("#notifBtn").textContent = perm === "granted" ? "Alerts ON ✓" : "Alerts Blocked";
  });

  function showNextEncryptedModal() {
    const modal = $("#kPdfModal");
    const item = state.pendingEncrypted[0];
    if (!item) {
      modal.classList.add("hidden");
      $("#kPdfPass").value = "";
      $("#kPdfPass").type = "password";
      $("#kPdfToggle").textContent = "Show";
      $("#kPdfErr").classList.add("hidden");
      if (state.unlockedTickets.length) {
        const msg = $("#submitMsg");
        msg.className = "kmsg ok";
        msg.textContent = `✓ Sent! Your ticket: ${state.unlockedTickets.join(", ")}. Watch live status below!`;
        state.unlockedTickets = [];
        loadMyJobs();
      }
      return;
    }
    const idx = state.pendingTotal - state.pendingEncrypted.length + 1;
    $("#kPdfStep").textContent = state.pendingTotal > 1
      ? `PROTECTED PDF DETECTED (${idx} OF ${state.pendingTotal})`
      : "PROTECTED PDF DETECTED";
    $("#kPdfFile").textContent = item.filename;
    $("#kPdfPass").value = "";
    $("#kPdfPass").type = "password";
    $("#kPdfToggle").textContent = "Show";
    $("#kPdfErr").classList.add("hidden");
    $("#kPdfErr").textContent = "";
    $("#kPdfUnlock").disabled = false;
    $("#kPdfUnlock").textContent = "Unlock & Send →";
    modal.classList.remove("hidden");
    setTimeout(() => $("#kPdfPass").focus(), 60);
  }

  async function submitPdfUnlock() {
    const item = state.pendingEncrypted[0];
    if (!item) return;
    const pw = $("#kPdfPass").value;
    const errEl = $("#kPdfErr");
    const btn = $("#kPdfUnlock");
    if (!pw) {
      errEl.textContent = "Please enter the PDF password.";
      errEl.classList.remove("hidden");
      $("#kPdfPass").focus();
      return;
    }
    btn.disabled = true;
    btn.textContent = "Unlocking...";
    errEl.classList.add("hidden");
    try {
      const res = await fetch("/api/kiosk/unlock", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pending_id: item.pending_id, password: pw }),
      });
      const data = await res.json();
      if (!res.ok) {
        errEl.textContent = data.detail || "Incorrect PDF password.";
        errEl.classList.remove("hidden");
        $("#kPdfPass").select();
        btn.disabled = false;
        btn.textContent = "Unlock & Send →";
        if (res.status === 404) {
          state.pendingEncrypted.shift();
          setTimeout(showNextEncryptedModal, 1200);
        }
        return;
      }
      if (data.job && data.job.ticket_no != null) {
        state.unlockedTickets.push(`#${data.job.ticket_no}`);
      }
      state.pendingEncrypted.shift();
      $("#kPdfPass").value = "";
      loadMyJobs();
      showNextEncryptedModal();
    } catch (e) {
      errEl.textContent = e.message || "Network error while unlocking.";
      errEl.classList.remove("hidden");
      btn.disabled = false;
      btn.textContent = "Unlock & Send →";
    }
  }

  $("#kPdfToggle").addEventListener("click", () => {
    const inp = $("#kPdfPass");
    const show = inp.type === "password";
    inp.type = show ? "text" : "password";
    $("#kPdfToggle").textContent = show ? "Hide" : "Show";
    inp.focus();
  });
  $("#kPdfCancel").addEventListener("click", () => {
    state.pendingEncrypted = [];
    showNextEncryptedModal();
    if (!state.unlockedTickets.length) {
      const msg = $("#submitMsg");
      msg.className = "kmsg";
      msg.textContent = "Protected PDF upload cancelled.";
    }
  });
  $("#kPdfUnlock").addEventListener("click", submitPdfUnlock);
  $("#kPdfSendLocked").addEventListener("click", async () => {
    const item = state.pendingEncrypted[0];
    if (!item) return;
    const btn = $("#kPdfSendLocked");
    btn.disabled = true;
    try {
      const res = await fetch("/api/kiosk/send-locked", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pending_id: item.pending_id }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not send file.");
      if (data.job && data.job.ticket_no != null) {
        state.unlockedTickets.push(`#${data.job.ticket_no} (locked)`);
      }
      state.pendingEncrypted.shift();
      loadMyJobs();
      showNextEncryptedModal();
    } catch (e) {
      $("#kPdfErr").textContent = e.message;
      $("#kPdfErr").classList.remove("hidden");
    } finally {
      btn.disabled = false;
    }
  });
  $("#kPdfPass").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); submitPdfUnlock(); }
  });

  async function performUpload(paymentChoice) {
    if (!state.files.length) return;
    const activeName = ($("#custName").value.trim() || state.customerName).trim();
    if (activeName.length < 2) { openNameModal(true); return; }
    const btn = $("#submitBtn");
    const msg = $("#submitMsg");
    btn.disabled = true;
    msg.className = "kmsg";
    msg.textContent = state.mode === "camera" ? "Converting camera scan to PDF & sending..." : "Uploading securely to counter...";

    const fd = new FormData();
    state.files.forEach((f) => fd.append("files", f));
    fd.append("customer_name", activeName);
    fd.append("copies", String(state.copies));
    fd.append("color_mode", state.color);
    fd.append("paper_size", $("#paperSize").value);
    fd.append("duplex", String(state.duplex));
    fd.append("nup", $("#nupSel").value);
    fd.append("page_range", $("#pageRange").value.trim() || "all");
    fd.append("note", $("#custNote").value.trim());
    fd.append("merge_as_pdf", String(state.mode === "camera"));
    fd.append("payment_choice", paymentChoice || "");
    if (state.mode === "camera") {
      fd.append("scan_filter", state.scanFilter);
      fd.append("rotations", JSON.stringify(state.rotations));
    }

    try {
      const res = await fetch("/api/kiosk/upload", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Upload failed");
      const created = (data.jobs || []).map((j) => `#${j.ticket_no}`);
      const encList = data.pending_encrypted || [];
      state.files = [];
      state.rotations = [];
      $("#fileInput").value = "";
      $("#camInput").value = "";
      if ($("#galInput")) $("#galInput").value = "";
      renderPicked();
      loadMyJobs();
      if (encList.length) {
        state.unlockedTickets = [...created];
        state.pendingEncrypted = [...encList];
        state.pendingTotal = encList.length;
        msg.className = "kmsg";
        msg.textContent = created.length
          ? `Sent ${created.join(", ")}. Enter password to unlock ${encList.length} protected PDF(s).`
          : `Enter password on your phone to unlock ${encList.length} protected PDF(s) in RAM.`;
        showNextEncryptedModal();
      } else {
        msg.className = "kmsg ok";
        msg.textContent = paymentChoice === "upi"
          ? `✓ Sent ${created.join(", ")}! Complete UPI payment below so counter can print.`
          : (paymentChoice === "cash"
            ? `✓ Sent ${created.join(", ")} (Cash — Unpaid). Counter can approve & collect cash.`
            : `✓ Sent! Your ticket: ${created.join(", ")}. Watch live status below!`);
      }
    } catch (e) {
      msg.className = "kmsg err";
      msg.textContent = e.message;
      btn.disabled = false;
    }
  }

  $("#submitBtn").addEventListener("click", () => {
    if (!state.files.length) return;
    const activeName = ($("#custName").value.trim() || state.customerName).trim();
    if (activeName.length < 2) { openNameModal(true); return; }
    // Ask Cash vs UPI FIRST when merchant UPI is configured!
    if (state.info && state.info.upi_id && $("#kPayModeModal")) {
      const mName = state.info.upi_payee_name || state.info.shop_name || "Shop";
      if ($("#kPayModeMerchant")) $("#kPayModeMerchant").textContent = `🔒 ${mName} · ${state.info.upi_id}`;
      $("#kPayModeModal").classList.remove("hidden");
      return;
    }
    performUpload("cash");
  });
  if ($("#kChooseUpiBtn")) $("#kChooseUpiBtn").addEventListener("click", () => {
    $("#kPayModeModal").classList.add("hidden");
    performUpload("upi");
  });
  if ($("#kChooseCashBtn")) $("#kChooseCashBtn").addEventListener("click", () => {
    $("#kPayModeModal").classList.add("hidden");
    performUpload("cash");
  });
  if ($("#kPayModeCancelBtn")) $("#kPayModeCancelBtn").addEventListener("click", () => {
    $("#kPayModeModal").classList.add("hidden");
  });

  applyLang();
  initPwaShareTarget();
  loadInfo().then(() => { loadMyJobs(); loadQuickCollects(); loadExchange(); connectWs(); });
})();
