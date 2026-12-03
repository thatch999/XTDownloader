(() => {
  const STORAGE_KEY = "xt_theme_mode"; // "pikachu" | "dark"
  const PIKA_SAYINGS = ["⚡ Pika!", "⚡ Pika-Pika!", "⚡ พิคาจู!", "⚡ ชาร์จเต็มพลัง!", "⚡ Pika~ ✨"];
  const VER = "4.8";

  function spawnPikaPop(clientX, clientY) {
    const bubble = document.createElement("div");
    bubble.className = "pika-pop-bubble";
    bubble.textContent = PIKA_SAYINGS[Math.floor(Math.random() * PIKA_SAYINGS.length)];
    bubble.style.left = `${clientX}px`;
    bubble.style.top = `${clientY - 12}px`;
    document.body.appendChild(bubble);
    setTimeout(() => bubble.remove(), 980);
  }

  function attachPngSticker(hostSelector, className, imgFilename, titleText, withSparks = false) {
    const host = document.querySelector(hostSelector);
    if (!host || host.querySelector(`.${className}`)) return null;

    const wrap = document.createElement("div");
    wrap.className = `pika-sticker ${className}`;
    wrap.title = titleText || "คลิกเล่นกับน้องปิกาจู ⚡";

    const img = document.createElement("img");
    img.src = `/static/stickers/${imgFilename}?v=${VER}`;
    img.alt = "Pikachu";
    img.draggable = false;
    wrap.appendChild(img);

    if (withSparks) {
      const sp1 = document.createElement("span");
      sp1.className = "pika-bolt pika-bolt-1";
      sp1.textContent = "⚡";
      const sp2 = document.createElement("span");
      sp2.className = "pika-bolt pika-bolt-2";
      sp2.textContent = "⚡";
      wrap.appendChild(sp1);
      wrap.appendChild(sp2);
    }

    wrap.addEventListener("click", (e) => {
      e.stopPropagation();
      wrap.classList.remove("pika-boing");
      void wrap.offsetWidth;
      wrap.classList.add("pika-boing");
      spawnPikaPop(e.clientX, e.clientY);
    });

    host.appendChild(wrap);
    return wrap;
  }

  function mountAllPikachus() {
    // 1. URL Input Card (Zone 1): Glossy Jumping Pikachu perched on top-right
    attachPngSticker(
      ".input-card",
      "pika-peek-input",
      "pika_peek.png",
      "ปิกาจูพร้อมโหลดลิงก์! (คลิกเล่นได้ ⚡)",
      true
    );

    // 2. Extension Download Queue Card (Zone 2): Cute Cap Pikachu charging up 8-thread downloads!
    const queuePika = attachPngSticker(
      "#idm-queue-card",
      "pika-sit-queue",
      "pika_sit.png",
      "ปิกาจูหมวกแก๊ปช่วยเร่งสปีด 8 เธรด! (คลิกเล่นได้ ⚡)",
      true
    );

    // 3. Collapsible LIVE LOG Panel: Adorable Baby Pichu standing guard
    attachPngSticker(
      "#cmd-log-panel",
      "pika-sleep-log",
      "pika_sleep.png",
      "พิจูเฝ้าหน้าต่าง Log อยู่! (คลิกเล่นได้ ⚡)",
      false
    );

    // 4. Audio / Video / Dubbing Dropzones: Rock Star Pikachu!
    ["#stem-dropzone", "#conv-dropzone", "#editor-dropzone", "#dub-dropzone"].forEach((sel) => {
      attachPngSticker(
        sel,
        "pika-dj-drop",
        "pika_dj.png",
        "Rock Star ปิกาจูพร้อมลุยงานเสียง! (คลิกเล่นได้ ⚡)",
        true
      );
    });

    // 4b. Extension Guide standalone page support
    if (!document.querySelector(".input-card") && document.querySelector(".guide-shell .card")) {
      attachPngSticker(
        ".guide-shell .card",
        "pika-peek-input",
        "pika_sit.png",
        "ปิกาจูช่วยสอนติดตั้งส่วนขยาย! (คลิกเล่นได้ ⚡)",
        true
      );
    }

    // 5. Watch queue for active downloads to activate electric glow & sparks on Queue Pikachu
    const queueList = document.getElementById("idm-queue-list");
    if (queuePika && queueList) {
      const syncChargeState = () => {
        const isCharging = Boolean(queueList.querySelector(".idm-item-active"));
        queuePika.classList.toggle("pika-charging", isCharging);
      };
      syncChargeState();
      const obs = new MutationObserver(syncChargeState);
      obs.observe(queueList, { childList: true, subtree: true, attributes: true });
    }
  }

  // Theme Toggle Logic
  const toggleBtn = document.getElementById("pika-theme-btn");

  function applyTheme(mode) {
    const isPika = mode === "pikachu";
    document.body.classList.toggle("theme-pikachu", isPika);
    if (toggleBtn) {
      toggleBtn.textContent = isPika ? "⚡ ปิกาจู: เปิดอยู่" : "⚡ ธีมปิกาจู";
      toggleBtn.title = isPika
        ? "คลิกเพื่อสลับกลับไปใช้ธีมดำ-น้ำเงินเดิม"
        : "คลิกเพื่อเปิดธีมปิกาจู (ดำ-เหลือง-ฟ้า พร้อมน้องปิกาจู PNG เกาะตามกล่อง)";
    }
  }

  let saved = "pikachu";
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === "dark" || stored === "pikachu") {
      saved = stored;
    } else {
      localStorage.setItem(STORAGE_KEY, "pikachu");
    }
  } catch {}

  mountAllPikachus();
  applyTheme(saved);

  if (toggleBtn) {
    toggleBtn.addEventListener("click", () => {
      const next = document.body.classList.contains("theme-pikachu") ? "dark" : "pikachu";
      applyTheme(next);
      try {
        localStorage.setItem(STORAGE_KEY, next);
      } catch {}
    });
  }
})();
