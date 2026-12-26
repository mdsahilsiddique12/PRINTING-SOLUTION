(() => {
  "use strict";

  const EXE_URL = "https://github.com/mdsahilsiddique12/PRINTING-SOLUTION/raw/main/releases/LANPulse.exe";
  const SHA256 = "A04061EDEAE2333164B37AFBB987E0DBA2BCAAC8DE43E878B270061F62AD421D";

  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));

  let toastTimer = null;
  function showToast(msg) {
    const t = $("#toast");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, 2600);
  }

  async function copyText(text, label) {
    try {
      await navigator.clipboard.writeText(text);
    } catch (_) {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    showToast(label || "COPIED TO CLIPBOARD");
  }

  // Mobile nav drawer
  const burger = $("#navBurger");
  const drawer = $("#navDrawer");
  if (burger && drawer) {
    burger.addEventListener("click", () => {
      const open = drawer.classList.toggle("open");
      burger.setAttribute("aria-expanded", String(open));
    });
    drawer.querySelectorAll("a").forEach((a) => {
      a.addEventListener("click", () => {
        drawer.classList.remove("open");
        burger.setAttribute("aria-expanded", "false");
      });
    });
  }

  // Detect mobile user agent to show helpful laptop download hint
  const isMobile = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
  if (isMobile) {
    const notice = $("#mobileNotice");
    if (notice) notice.hidden = false;
  }

  $$(".js-copy-page").forEach((b) => {
    b.addEventListener("click", () => copyText(window.location.href, "PAGE LINK COPIED"));
  });

  // Download modal feedback (lets the native GitHub download proceed straight to Downloads folder)
  const dlModal = $("#dlModal");
  const openModal = () => { if (dlModal) dlModal.hidden = false; };
  const closeModal = () => { if (dlModal) dlModal.hidden = true; };

  $$(".js-download").forEach((link) => {
    link.addEventListener("click", () => {
      setTimeout(openModal, 180);
    });
  });

  if ($("#dlModalClose")) $("#dlModalClose").addEventListener("click", closeModal);
  if (dlModal) {
    dlModal.addEventListener("click", (e) => {
      if (e.target === dlModal) closeModal();
    });
  }
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeModal();
  });

  if ($("#copyDlLinkBtn")) {
    $("#copyDlLinkBtn").addEventListener("click", () => copyText(EXE_URL, "DOWNLOAD URL COPIED"));
  }
  if ($("#copyShaBtn")) {
    $("#copyShaBtn").addEventListener("click", () => copyText(SHA256, "SHA-256 COPIED"));
  }

  // Interactive Console Tabs
  $$(".ctab").forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.dataset.ctab;
      $$(".ctab").forEach((t) => {
        const active = t === tab;
        t.classList.toggle("active", active);
        t.setAttribute("aria-selected", String(active));
      });
      $$(".cpanel").forEach((p) => {
        p.classList.toggle("active", p.dataset.cpanel === target);
      });
    });
  });

  // Sim 01: Silent Print
  let copies = 1;
  let colorMode = "color";
  const paper = $("#simPaper");
  const stamp = $("#simStamp");
  const log = $("#simPrintLog");

  $$("[data-sim-color]").forEach((btn) => {
    btn.addEventListener("click", () => {
      colorMode = btn.dataset.simColor;
      $$("[data-sim-color]").forEach((b) => b.classList.toggle("active", b === btn));
      paper.classList.toggle("bw", colorMode === "bw");
      log.textContent = `Mode: ${colorMode === "bw" ? "Monochrome B&W" : "Full Color"} · ${copies} copy`;
    });
  });
  $("#simCopyMinus").addEventListener("click", () => {
    copies = Math.max(1, copies - 1);
    $("#simCopyVal").textContent = copies;
  });
  $("#simCopyPlus").addEventListener("click", () => {
    copies = Math.min(20, copies + 1);
    $("#simCopyVal").textContent = copies;
  });
  $("#simPrintBtn").addEventListener("click", () => {
    paper.classList.add("printing");
    stamp.textContent = "SPOOLING";
    log.textContent = `Printing ${copies}× ${colorMode === "bw" ? "B&W" : "Color"} silently...`;
    setTimeout(() => {
      stamp.textContent = "WIPED ✓";
      log.textContent = `Sent ${copies}× · Temp file zero-filled & wiped`;
      paper.classList.remove("printing");
      setTimeout(() => { stamp.textContent = "READY"; }, 1800);
    }, 850);
  });

  // Sim 02: Split Remote & Trackpad cursor movement
  $$("[data-sim-orient]").forEach((btn) => {
    btn.addEventListener("click", () => {
      $$("[data-sim-orient]").forEach((b) => b.classList.toggle("active", b === btn));
      $("#simRemoteGrid").classList.toggle("portrait", btn.dataset.simOrient === "portrait");
    });
  });
  const simPad = $("#simPad");
  const simCursor = $("#simCursor");
  if (simPad && simCursor) {
    simPad.addEventListener("pointermove", (e) => {
      const r = simPad.getBoundingClientRect();
      const x = Math.max(10, Math.min(90, ((e.clientX - r.left) / r.width) * 100));
      const y = Math.max(18, Math.min(88, ((e.clientY - r.top) / r.height) * 100));
      simCursor.style.left = `${x}%`;
      simCursor.style.top = `${y}%`;
    });
  }

  // Sim 03: Smart Auto-Hiding QR pattern
  const qrGrid = $("#simQrGrid");
  const qrBox = $("#simQrBox");
  const qrStateLbl = $("#simQrStateLbl");
  const pinEl = $("#simPin");
  const toggleConnBtn = $("#simToggleConn");
  let simulatedConnected = false;

  function renderFakeQr() {
    const grid = $("#simQrGrid");
    if (!grid) return;
    grid.innerHTML = "";
    for (let r = 0; r < 9; r++) {
      for (let c = 0; c < 9; c++) {
        const corner =
          (r < 3 && c < 3) ||
          (r < 3 && c > 5) ||
          (r > 5 && c < 3);
        const on = corner ? !(r === 1 && c === 1 || r === 1 && c === 7 || r === 7 && c === 1) : Math.random() > 0.44;
        const cell = document.createElement("i");
        if (!on) cell.className = "off";
        grid.appendChild(cell);
      }
    }
  }

  function randomPin() {
    const n = Math.floor(100000 + Math.random() * 900000).toString();
    return `${n.slice(0, 3)} ${n.slice(3)}`;
  }

  renderFakeQr();
  $("#simNewPin").addEventListener("click", () => {
    pinEl.textContent = randomPin();
    if (!simulatedConnected) renderFakeQr();
    showToast("ROTATED DYNAMIC PAIRING CODE");
  });
  toggleConnBtn.addEventListener("click", () => {
    simulatedConnected = !simulatedConnected;
    if (simulatedConnected) {
      qrBox.classList.add("concealed");
      qrBox.innerHTML = `<div class="mono" style="text-align:center;font-size:0.72rem;line-height:1.5">✓ CONNECTED<br/><strong>iPhone · .42</strong><br/><span style="opacity:.7">QR HIDDEN</span></div>`;
      qrStateLbl.textContent = "1 DEVICE · QR AUTO-HIDDEN";
      toggleConnBtn.textContent = "Disconnect Phone";
    } else {
      qrBox.classList.remove("concealed");
      qrBox.innerHTML = `<div class="sim-qr-grid" id="simQrGrid"></div>`;
      renderFakeQr();
      pinEl.textContent = randomPin();
      qrStateLbl.textContent = "0 DEVICES · FRESH QR VISIBLE";
      toggleConnBtn.textContent = "Simulate Phone Connect";
    }
  });

  // Scroll reveals
  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("visible");
          observer.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.12 }
  );
  $$(".reveal").forEach((el) => observer.observe(el));
})();
