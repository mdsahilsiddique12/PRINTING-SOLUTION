/* ============================================================================
   TrayBeam Global Edition (v1.0.0) — Centralized Config & Interactive Logic
   Zero external frameworks. Pure ES6+ vanilla JS.
   ============================================================================ */

const TRAYBEAM_CONFIG = {
  trialDownloadUrl: "https://github.com/mdsahilsiddique12/PRINTING-SOLUTION/raw/main/releases/TrayBeamCafe-Setup.exe",
  sha256Hash: "EC0B88839D827FF40A92EA122B1FD61CD2C19DCC94482AFC0A953317955BE4FA",
  virusTotalUrl: "https://www.virustotal.com/gui/file/caa850860e47b17b422bf1fefef13fb0177d337bb60e3ff50e0a981deb58c8e4/detection",
  supportEmail: "support@traybeam.in",
  // Paste your Gumroad product URLs (e.g. "https://<user>.gumroad.com/l/traybeam") here when live:
  checkoutUrls: {
    solo_29: "",
    pro_69: "",
    business_119: "",
    agency_179: "",
  },
};

const PLANS = {
  solo_29: { name: "Solo Desk", seats: "1 Windows PC · Lifetime", price: "$29.00", period: "one-time" },
  pro_69: { name: "Pro Office & Team", seats: "Up to 3 Windows PCs · Lifetime", price: "$69.00", period: "one-time" },
  business_119: { name: "Business Multi-Desk", seats: "4–6 Windows PCs · Lifetime", price: "$119.00", period: "one-time" },
  agency_179: { name: "Agency & Enterprise", seats: "Up to 10 Windows PCs · Lifetime", price: "$179.00", period: "one-time" },
};

const SAMPLE_DOCS = {
  boarding: {
    file: "Flight_Boarding_Pass.pdf",
    meta: "2 pages · 1 Color (QR + Barcode), 1 B&W",
    colorPages: 1,
    bwPages: 1,
    colorRate: 0.50,
    bwRate: 0.15,
    hex: "4F 8A 1C 92 D4 0B 77 E3  25 50 44 46 2D 31 2E 37\nB2 09 6F A1 33 C8 54 11  7E 4D 88 22 F0 1A 6C 95",
  },
  dhl: {
    file: "DHL_Shipping_Label.pdf",
    meta: "1 page · Monochrome Vector Barcode",
    colorPages: 0,
    bwPages: 1,
    colorRate: 0.50,
    bwRate: 0.15,
    hex: "25 50 44 46 2D 31 2E 34  0A 25 E2 E3 CF D3 0A 31\n8C 14 5A E0 99 31 7B 42  61 D2 0E F8 4A 30 9B 17",
  },
  nda: {
    file: "Signed_NDA_Contract.pdf",
    meta: "6 pages · 2 Color (Blue Ink Seal), 4 B&W",
    colorPages: 2,
    bwPages: 4,
    colorRate: 0.50,
    bwRate: 0.15,
    hex: "9A 3C 71 0E 55 F2 B8 40  18 6D A4 27 CE 83 05 9F\nD1 44 82 6B 03 7A E9 5C  3F B0 12 88 64 A7 2D 01",
  },
};

const PIPELINE_STAGES = [
  {
    code: "STAGE 01",
    title: "Capture, Compress & Unlock",
    desc: "Clean up phone camera shadows with Magic Color or Crisp B&W thresholding, compress PDFs or images to exact KB limits (20 KB to 2 MB), and decrypt password-protected PDFs strictly inside volatile RAM—passwords are never saved to disk or SQLite.",
    metrics: [
      ["CAMERA CLEANUP", "Magic Color / Crisp B&W"],
      ["COMPRESSION TARGET", "20 KB – 2 MB exact"],
      ["PDF PASSWORD STORAGE", "RAM-only (0 bytes disk)"],
      ["OCR ENGINE", "Offline built-in WinRT"],
    ],
  },
  {
    code: "STAGE 02",
    title: "Dual-Transport Isolation",
    desc: "Walk-in clients and hotel guests scan a QR code over an isolated Cloudflare Tunnel (:8445) with zero access to your Wi-Fi password or internal LAN. Internal staff beam large design files over local encrypted TLS (:8444) at full LAN speed.",
    metrics: [
      ["GUEST KIOSK PORT", ":8445 (ISOLATED)"],
      ["INTERNAL DESK PORT", ":8444 (TLS 1.3 LAN)"],
      ["LOCAL LAN THROUGHPUT", "Up to 94 MB/s"],
      ["CLOUD FILE RETENTION", "0 KB stored"],
    ],
  },
  {
    code: "STAGE 03",
    title: "Smart Color/B&W Auto-Split & Routing",
    desc: "TrayBeam inspects every page of mixed PDFs automatically, dispatching color pages to your Color inkjet printer and monochrome text pages to your B&W laser printer. Calculates exact totals and generates clean receipts in one click.",
    metrics: [
      ["PAGE INSPECTION", "Per-page RGB saturation"],
      ["COLOR ROUTE", "Epson EcoTank L3250"],
      ["MONO ROUTE", "HP LaserJet Pro M404"],
      ["JAM RECOVERY", "1-click Repeat Last Job"],
    ],
  },
  {
    code: "STAGE 04",
    title: "Defender Scan & Zero-Fill Shred",
    desc: "Every uploaded document passes Windows Defender CLI scanning plus deep PE/PDF/ZIP structural heuristics before staff can open or print it. Immediately after spooling finishes, temporary files are overwritten with 0x00 bytes and unlinked.",
    metrics: [
      ["MALWARE SHIELD", "Defender CLI + Heuristics"],
      ["BLOCKED PAYLOADS", ".exe .bat .ps1 .scr .js"],
      ["ERASE PATTERN", "0x00 Zero-Fill Overwrite"],
      ["RESIDUAL BYTES", "0 BYTES ON DISK"],
    ],
  },
];

(() => {
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));

  function showToast(msg) {
    const t = $("#toast");
    if (!t) return;
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => t.classList.add("hidden"), 2400);
  }

  // Mobile header menu
  const menuBtn = $("#mobileMenuBtn");
  const mobileNav = $("#mobileNav");
  if (menuBtn && mobileNav) {
    menuBtn.addEventListener("click", () => mobileNav.classList.toggle("open"));
    mobileNav.querySelectorAll("a").forEach((a) => a.addEventListener("click", () => mobileNav.classList.remove("open")));
  }

  // Wire download links & SHA-256 & VirusTotal from single config
  $$("[data-download-trial]").forEach((el) => {
    el.setAttribute("href", TRAYBEAM_CONFIG.trialDownloadUrl);
  });
  $$("[data-vt-link]").forEach((el) => {
    el.setAttribute("href", TRAYBEAM_CONFIG.virusTotalUrl);
  });
  if ($("#sha256Text")) $("#sha256Text").textContent = TRAYBEAM_CONFIG.sha256Hash;
  if ($("#copyShaBtn")) {
    $("#copyShaBtn").addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(TRAYBEAM_CONFIG.sha256Hash);
        showToast("SHA-256 copied to clipboard");
      } catch {
        showToast("Select hash text to copy");
      }
    });
  }

  // ---------- Dual-Screen Hardware Simulator ----------
  if ($("#simPhoneDocs")) {
    let curDocKey = "boarding";
    let simColorMode = "auto"; // auto | bw
    let ticketNum = 109;
    let isShredded = false;

    function computeSplit(doc) {
      if (simColorMode === "bw") {
        const totalP = doc.colorPages + doc.bwPages;
        return { c: 0, b: totalP, total: totalP * doc.bwRate };
      }
      return {
        c: doc.colorPages,
        b: doc.bwPages,
        total: doc.colorPages * doc.colorRate + doc.bwPages * doc.bwRate,
      };
    }

    function renderSimDesk(bump = false) {
      const doc = SAMPLE_DOCS[curDocKey];
      const sp = computeSplit(doc);
      $("#simTkId").textContent = `#${ticketNum} · ${doc.file}`;
      $("#simTkStatus").textContent = isShredded ? "SHREDDED · 0 BYTES ON DISK" : "AWAITING PRINT";
      $("#simTkStatus").style.color = isShredded ? "#059669" : "#EA580C";
      $("#simColorRoute").textContent = sp.c > 0 ? `${sp.c} page(s) · $${(sp.c * doc.colorRate).toFixed(2)}` : "0 pages (Skipped)";
      $("#simBwRoute").textContent = sp.b > 0 ? `${sp.b} page(s) · $${(sp.b * doc.bwRate).toFixed(2)}` : "0 pages (Skipped)";
      $("#simTotalVal").textContent = `$${sp.total.toFixed(2)}`;
      const tk = $("#simTicket");
      tk.classList.toggle("shredded", isShredded);
      const hex = $("#simHexBox");
      if (isShredded) {
        hex.textContent = "00 00 00 00 00 00 00 00  00 00 00 00 00 00 00 00\n00 00 00 00 00 00 00 00  00 00 00 00 · ZERO-FILLED";
        hex.classList.add("zero");
        $("#simShredBtn").textContent = "Shredded ✓ (0 Bytes)";
        $("#simShredBtn").disabled = true;
      } else {
        hex.textContent = doc.hex;
        hex.classList.remove("zero");
        $("#simShredBtn").textContent = "Print & Zero-Shred";
        $("#simShredBtn").disabled = false;
      }
      if (bump) {
        tk.classList.add("pop");
        setTimeout(() => tk.classList.remove("pop"), 220);
      }
    }

    $$(".sim-doc").forEach((btn) => {
      btn.addEventListener("click", () => {
        curDocKey = btn.dataset.doc;
        isShredded = false;
        $$(".sim-doc").forEach((x) => x.classList.toggle("active", x === btn));
        renderSimDesk(true);
      });
    });

    $$("#simModeSeg button").forEach((btn) => {
      btn.addEventListener("click", () => {
        simColorMode = btn.dataset.mode;
        isShredded = false;
        $$("#simModeSeg button").forEach((x) => x.classList.toggle("active", x === btn));
        renderSimDesk(false);
      });
    });

    $("#simSendBtn").addEventListener("click", () => {
      ticketNum += 1;
      isShredded = false;
      renderSimDesk(true);
      showToast(`Ticket #${ticketNum} routed over :8445 → Desk`);
    });

    $("#simShredBtn").addEventListener("click", () => {
      const hex = $("#simHexBox");
      $("#simShredBtn").disabled = true;
      $("#simShredBtn").textContent = "Zero-Filling...";
      hex.textContent = "FF 00 FF 00 00 00 00 00  00 00 00 00 00 00 00 00\n00 00 00 00 00 00 00 00  OVERWRITING BUFFER...";
      setTimeout(() => {
        isShredded = true;
        renderSimDesk(false);
        showToast("Spooled & zero-filled · 0 bytes on disk");
      }, 420);
    });

    renderSimDesk(false);
  }

  // ---------- 4-Stage Interactive Pipeline Stepper ----------
  if ($("#stepperTabs")) {
    let stageIdx = 0;
    let userPaused = false;

    function renderStage(idx) {
      stageIdx = idx;
      const st = PIPELINE_STAGES[idx];
      $$(".step-tab").forEach((b, i) => b.classList.toggle("active", i === idx));
      $("#stepCode").textContent = st.code;
      $("#stepTitle").textContent = st.title;
      $("#stepDesc").textContent = st.desc;
      $("#stepMetrics").innerHTML = st.metrics
        .map(([k, v]) => `<div><span style="color:var(--text-muted)">${k}</span><strong>${v}</strong></div>`)
        .join("");
    }

    $$(".step-tab").forEach((btn, i) => {
      btn.addEventListener("click", () => {
        userPaused = true;
        renderStage(i);
      });
    });

    renderStage(0);
    setInterval(() => {
      if (!userPaused) renderStage((stageIdx + 1) % PIPELINE_STAGES.length);
    }, 5200);
  }

  // ---------- Classified Spec Matrix Filter ----------
  if ($("#specFilters")) {
    $$("#specFilters .filter-pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        const cat = pill.dataset.cat;
        $$("#specFilters .filter-pill").forEach((p) => p.classList.toggle("active", p === pill));
        $$("#specBody tr").forEach((tr) => {
          tr.classList.toggle("hidden", cat !== "all" && tr.dataset.cat !== cat);
        });
      });
    });
  }

  // ---------- Interactive 300 DPI Sheet Placement Spotlight ----------
  if ($("#spotPresetBar")) {
    const fBox = $("#spotFront");
    const bBox = $("#spotBack");
    const lbl = $("#spotDimLabel");
    function applySpot(mode) {
      if (mode === "stacked") {
        fBox.style.cssText = "left:52px;top:44px;width:72px;height:46px;display:grid";
        bBox.style.cssText = "left:52px;top:102px;width:72px;height:46px;display:grid";
        lbl.textContent = "ISO ID-1 Stacked · 85.6 × 54 mm";
      } else if (mode === "side") {
        fBox.style.cssText = "left:12px;top:40px;width:72px;height:46px;display:grid";
        bBox.style.cssText = "left:92px;top:40px;width:72px;height:46px;display:grid";
        lbl.textContent = "ISO ID-1 Side-by-Side · 85.6 × 54 mm";
      } else if (mode === "top") {
        fBox.style.cssText = "left:16px;top:14px;width:144px;height:96px;display:grid";
        bBox.style.display = "none";
        lbl.textContent = "Top-Half Snap · 172 × 114 mm";
      } else {
        fBox.style.cssText = "left:38px;top:86px;width:100px;height:76px;display:grid";
        bBox.style.display = "none";
        lbl.textContent = "Center Single · 119 × 91 mm";
      }
    }
    $$("#spotPresetBar button").forEach((btn) => {
      btn.addEventListener("click", () => {
        $$("#spotPresetBar button").forEach((b) => b.classList.toggle("active", b === btn));
        applySpot(btn.dataset.spot);
      });
    });
    applySpot("stacked");
  }

  // ---------- 1-Click Workspace Profile Switcher Preview ----------
  if ($("#profPicker")) {
    const PROFILES = {
      counter: {
        title: "Drop or Share from Phone",
        desc: "Enables itemized receipts, Quick Collect counter billing, auto-expiring guest timer (15m / 1h / 4h), and vector rubber stamps (PAID, CONFIDENTIAL, APPROVED, DRAFT).",
      },
      hotel: {
        title: "Guest Boarding Pass & Itinerary Drop",
        desc: "Hides retail cash billing, gives lobby guests a clean QR boarding-pass print kiosk, and enforces automatic post-print 0x00 zero-fill shredding.",
      },
      clinic: {
        title: "Confidential Document Drop",
        desc: "Highlights RAM-only password unlock for lab reports and legal records, enforces mandatory zero-fill shredding, and keeps encrypted .lpbackup vaults ready.",
      },
      office: {
        title: "Office Print & File Hub",
        desc: "Centers encrypted LAN Clipboard Beam, PC-to-PC Dropzone, Watched Folder Auto-Print, local remote screen assist, and offline searchable OCR.",
      },
    };
    $$("#profPicker .prof-pick").forEach((btn) => {
      btn.addEventListener("click", () => {
        $$("#profPicker .prof-pick").forEach((b) => b.classList.toggle("active", b === btn));
        const p = PROFILES[btn.dataset.prof] || PROFILES.counter;
        $("#profTitle").textContent = p.title;
        $("#profDesc").textContent = p.desc;
      });
    });
  }

  // ---------- Global USD Checkout Modal ----------
  const modal = $("#checkoutModal");
  if (modal) {
    let activePlan = "pro_69";

    function openCheckout(planKey) {
      activePlan = PLANS[planKey] ? planKey : "pro_69";
      const p = PLANS[activePlan];
      $("#coPlanName").textContent = p.name;
      $("#coPlanSeats").textContent = p.seats;
      $("#coPlanPrice").textContent = `${p.price} ${p.period}`;
      $("#coNotice").classList.add("hidden");
      modal.classList.remove("hidden");
      setTimeout(() => $("#coEmail")?.focus(), 80);
    }

    $$("[data-buy-plan]").forEach((btn) => {
      btn.addEventListener("click", () => openCheckout(btn.dataset.buyPlan));
    });
    $("#coCloseBtn").addEventListener("click", () => modal.classList.add("hidden"));
    modal.addEventListener("click", (e) => { if (e.target === modal) modal.classList.add("hidden"); });
    window.addEventListener("keydown", (e) => { if (e.key === "Escape") modal.classList.add("hidden"); });

    $("#coProceedBtn").addEventListener("click", () => {
      const email = ($("#coEmail").value || "").trim();
      const baseUrl = (TRAYBEAM_CONFIG.checkoutUrls && TRAYBEAM_CONFIG.checkoutUrls[activePlan]) || "";
      if (!baseUrl) {
        const n = $("#coNotice");
        n.innerHTML = `<strong>Checkout Gateway Initializing</strong> — Online card checkout is being activated. Email <a href="mailto:${TRAYBEAM_CONFIG.supportEmail}" style="color:#C2410C;font-weight:700">${TRAYBEAM_CONFIG.supportEmail}</a> for instant licensing or download the full <strong>14-day free trial</strong> immediately.`;
        n.classList.remove("hidden");
        return;
      }
      const sep = baseUrl.includes("?") ? "&" : "?";
      const target = email ? `${baseUrl}${sep}checkout[email]=${encodeURIComponent(email)}` : baseUrl;
      window.location.href = target;
    });
  }
})();
