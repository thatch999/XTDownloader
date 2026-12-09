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

  // =========================================================================
  // Pokémon All-Star PNG Theme (Pokéball + Pikachu + Charmander + Bulbasaur + Squirtle)
  // =========================================================================
  const POKE_BASE = "/static/stickers/pokemon";

  function spawnPokeBubble(clientX, clientY, text) {
    const bubble = document.createElement("div");
    bubble.className = "poke-pop-bubble";
    bubble.textContent = text;
    bubble.style.left = `${clientX}px`;
    bubble.style.top = `${clientY - 12}px`;
    document.body.appendChild(bubble);
    setTimeout(() => bubble.remove(), 1020);
  }

  function attachPokeSticker(hostSelector, idClass, imgSrc, posClass, elClass, sayings, titleText) {
    const host = document.querySelector(hostSelector);
    if (!host || host.querySelector(`.${idClass}`)) return null;

    const wrap = document.createElement("div");
    wrap.className = `poke-sticker ${idClass} ${posClass} ${elClass}`;
    wrap.title = titleText || "คลิกเล่นกับโปเกมอน!";

    const img = document.createElement("img");
    img.src = imgSrc;
    img.alt = "Pokemon";
    img.draggable = false;
    wrap.appendChild(img);

    wrap.addEventListener("click", (e) => {
      e.stopPropagation();
      wrap.classList.remove("poke-boing");
      void wrap.offsetWidth;
      wrap.classList.add("poke-boing");
      const msg = sayings[Math.floor(Math.random() * sayings.length)];
      spawnPokeBubble(e.clientX, e.clientY, msg);
    });

    host.appendChild(wrap);
    return wrap;
  }

  function mountAllPokemonStickers() {
    // 1. Tab: ดาวน์โหลดสื่อ — Pikachu + Cap Pikachu + Pokéball
    attachPokeSticker(
      ".input-card",
      "poke-st-media-1",
      `${POKE_BASE}/pikachu.png?v=${VER}`,
      "poke-pos-top-right",
      "poke-el-electric",
      ["⚡ ปิกา~ พร้อมโหลด!", "⚡ ปิกาจู! ลุยเลย!", "⚡ ชาร์จพลังเต็มร้อย!"],
      "ปิกาจู — ประจำหน้าดาวน์โหลดสื่อ (คลิกเล่นได้!)"
    );
    attachPokeSticker(
      "#idm-queue-card",
      "poke-st-media-2",
      `/static/stickers/pika_sit.png?v=${VER}`,
      "poke-pos-queue-right",
      "poke-el-electric",
      ["⚡ ปิกาจูหมวกเร่งสปีดให้!", "⚡ คิวนี้วิ่งฉิวแน่นอน!"],
      "ปิกาจูหมวกแก๊ป — ประจำคิว Extension"
    );
    attachPokeSticker(
      "#idm-queue-card",
      "poke-st-media-ball",
      `${POKE_BASE}/pokeball.png?v=${VER}`,
      "poke-pos-ball-mini",
      "poke-el-ball",
      ["🔴 ไปเลย โปเกบอล!", "🔴 จับสตรีมเรียบร้อย!"],
      "Poké Ball"
    );

    // 2. Tab: ดาวน์โหลดไฟล์ (36 เธรด) — ฮิโตะคาเงะ (Charmander) + Quick Ball
    attachPokeSticker(
      "#tab-filedm > .card:first-child",
      "poke-st-filedm-1",
      `${POKE_BASE}/charmander.png?v=${VER}`,
      "poke-pos-top-right",
      "poke-el-fire",
      ["🔥 ฮิโตะคาเงะ! เร่งไฟ 36 เธรด!", "🔥 ไฟลุก โหลดไวสุดขีด!", "🔥 คาเงะ~ พร้อมลุย!"],
      "ฮิโตะคาเงะ — ประจำหน้าดาวน์โหลดไฟล์ 36 เธรด"
    );
    attachPokeSticker(
      "#tab-filedm > .card:nth-child(2)",
      "poke-st-filedm-ball",
      `${POKE_BASE}/quickball.png?v=${VER}`,
      "poke-pos-ball-mini",
      "poke-el-ball",
      ["⚡ Quick Ball 36 เธรดความเร็วแสง!"],
      "Quick Ball"
    );

    // 3. Tab: ดาวน์โหลดบิท — เซนิกาเมะ (Squirtle) + Net Ball
    attachPokeSticker(
      "#tab-torrent > .card:first-child",
      "poke-st-torrent-1",
      `${POKE_BASE}/squirtle.png?v=${VER}`,
      "poke-pos-top-right",
      "poke-el-water",
      ["💧 เซนิกาเมะ! ปล่อยน้ำ P2P!", "💧 ซู่~ หา Peer ให้เต็มสปีด!", "💧 เซนิ เซนิ!"],
      "เซนิกาเมะ — ประจำหน้าดาวน์โหลดบิท"
    );
    attachPokeSticker(
      "#tab-torrent > .card:nth-child(2)",
      "poke-st-torrent-ball",
      `${POKE_BASE}/netball.png?v=${VER}`,
      "poke-pos-ball-mini",
      "poke-el-ball",
      ["🕸️ Net Ball จับ Peer ครบทุกสาย!"],
      "Net Ball"
    );

    // 4. Tab: ถอดเสียง AI — ฟูชิกิดาเนะ (Bulbasaur)
    attachPokeSticker(
      "#stem-dropzone",
      "poke-st-stems",
      `${POKE_BASE}/bulbasaur.png?v=${VER}`,
      "poke-pos-drop-right",
      "poke-el-grass",
      ["🌿 ฟูชิกิดาเนะ! แยกแทร็กใสกิ๊ง!", "🌿 ดาเนะ ดาเนะ~ แยกเสียงร้องเนียนๆ!"],
      "ฟูชิกิดาเนะ — ประจำหน้าถอดเสียง AI"
    );

    // 5. Tab: VDO เป็น MP3 — ปิกาจู Rock Star
    attachPokeSticker(
      "#conv-dropzone",
      "poke-st-conv",
      `/static/stickers/pika_dj.png?v=${VER}`,
      "poke-pos-drop-right",
      "poke-el-electric",
      ["🎵 ปิกาจู DJ! แปลง MP3 320 kbps!", "⚡ บีตแน่น เสียงใสกิ๊ง!"],
      "ปิกาจู DJ — ประจำหน้าแปลง VDO เป็น MP3"
    );

    // 6. Tab: ตัดต่อเสียง — ฮิโตะคาเงะ ท่าพิเศษ (HOME)
    attachPokeSticker(
      "#editor-dropzone",
      "poke-st-editor",
      `${POKE_BASE}/charmander_alt.png?v=${VER}`,
      "poke-pos-drop-right",
      "poke-el-fire",
      ["🔥 ฮิโตะคาเงะ! ตัดต่อเสียงคมกริบ!", "🔥 Fade In / Out เนียนสุดๆ!"],
      "ฮิโตะคาเงะ — ประจำหน้าตัดต่อเสียง"
    );

    // 7. Tab: พากย์ไทย AI — คู่หู ฟูชิกิดาเนะ + เซนิกาเมะ (HOME)
    attachPokeSticker(
      "#dub-dropzone",
      "poke-st-dub-1",
      `${POKE_BASE}/bulbasaur_alt.png?v=${VER}`,
      "poke-pos-drop-right",
      "poke-el-grass",
      ["🌿 ฟูชิกิดาเนะพร้อมแปลซับไทย!", "🌿 แปลเนียนเป็นธรรมชาติ!"],
      "ฟูชิกิดาเนะ — ประจำหน้าพากย์ไทย AI"
    );
    attachPokeSticker(
      "#dub-dropzone",
      "poke-st-dub-2",
      `${POKE_BASE}/squirtle_alt.png?v=${VER}`,
      "poke-pos-drop-left",
      "poke-el-water",
      ["💧 เซนิกาเมะพร้อมพากย์ไทย AI!", "💧 เสียงพากย์ชัดแจ๋ว!"],
      "เซนิกาเมะ — ประจำหน้าพากย์ไทย AI"
    );

    // 8. LIVE LOG Panel — Pichu
    attachPokeSticker(
      "#cmd-log-panel",
      "poke-st-log",
      `/static/stickers/pika_sleep.png?v=${VER}`,
      "poke-pos-log",
      "poke-el-electric",
      ["⚡ พิจูเฝ้าหน้าต่าง Log ให้อยู่!"],
      "พิจู — เฝ้าหน้าต่าง LIVE LOG"
    );
  }

  // Unique Pokéball PNG icons for every menu & folder button
  const TAB_BALL_MAP = {
    downloader: "pokeball.png",
    filedm: "quickball.png",
    torrent: "netball.png",
    stems: "masterball.png",
    converter: "greatball.png",
    editor: "ultraball.png",
    dubber: "cherishball.png",
  };

  function stripLeadingEmoji(str) {
    return String(str || "")
      .replace(/^[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{2B00}-\u{2BFF}\uFE0F\s⬇🎵🎬✂️🎙️⚡🧲📂📁🧩🧹🔴🌑]+/u, "")
      .trim();
  }

  function applyPngIconToButton(btn, ballFile, iconClass) {
    if (!btn) return;
    if (!btn.dataset.pokeOrigText) {
      btn.dataset.pokeOrigText = btn.textContent.trim();
    }
    const cleanLabel = stripLeadingEmoji(btn.dataset.pokeOrigText);
    btn.textContent = "";
    const img = document.createElement("img");
    img.src = `${POKE_BASE}/${ballFile}?v=${VER}`;
    img.alt = "";
    img.className = iconClass;
    img.draggable = false;
    btn.appendChild(img);
    btn.appendChild(document.createTextNode(cleanLabel));
  }

  function restoreButtonIcon(btn) {
    if (!btn || !btn.dataset.pokeOrigText) return;
    btn.textContent = btn.dataset.pokeOrigText;
  }

  function syncPokemonIcons(isPokemon) {
    // 1. Main 7 Navigation Tabs (unique Pokéball per tool)
    document.querySelectorAll(".nav-tab[data-tab]").forEach((tab) => {
      const key = tab.dataset.tab;
      const ball = TAB_BALL_MAP[key] || "pokeball.png";
      if (isPokemon) {
        applyPngIconToButton(tab, ball, "poke-menu-ico");
      } else {
        restoreButtonIcon(tab);
      }
    });

    // 2. System Sidebar Buttons (unique Pokéball per system tool)
    const sysMap = [
      [".win-quick-dir-btn", "luxuryball.png"],
      ["#addon-center-btn", "premierball.png"],
      ["#temp-clean-btn", "healball.png"],
    ];
    sysMap.forEach(([sel, ball]) => {
      const el = document.querySelector(sel);
      if (!el) return;
      if (isPokemon) {
        // Keep dynamic MB text fresh on temp-clean-btn
        if (sel === "#temp-clean-btn") {
          const curTxt = el.textContent.trim();
          if (curTxt) el.dataset.pokeOrigText = curTxt.startsWith("🧹") ? curTxt : `🧹 ${stripLeadingEmoji(curTxt)}`;
        }
        applyPngIconToButton(el, ball, "poke-menu-ico");
      } else {
        restoreButtonIcon(el);
      }
    });

    // 3. Folder Buttons across all pages (เปลี่ยนโฟลเดอร์ / เปิดโฟลเดอร์ / เลือกโฟลเดอร์)
    const folderSelectors = [
      "#idm-pick-dir-btn",
      "#idm-open-dir-btn",
      "#filedm-pick-default-dir-btn",
      "#filedm-modal-pickdir",
      "#torrent-pick-dir-btn",
      "#torrent-modal-pickdir",
      "#tc-pick-file-btn",
      "#tc-pick-folder-btn",
      "#tc-pick-outdir-btn",
      "#ext-open-ext-dir-btn",
    ];
    folderSelectors.forEach((sel) => {
      const el = document.querySelector(sel);
      if (!el) return;
      if (isPokemon) {
        const ball = sel.includes("open") ? "pokeball.png" : "luxuryball.png";
        applyPngIconToButton(el, ball, "poke-inline-ico");
      } else {
        restoreButtonIcon(el);
      }
    });
  }

  // =========================================================================
  // 3-Mode Theme Switcher: "dark" -> "pikachu" -> "pokemon"
  // =========================================================================
  const toggleBtn = document.getElementById("pika-theme-btn");
  const MODES = ["dark", "pikachu", "pokemon"];
  let currentMode = "pokemon";

  function applyTheme(mode) {
    currentMode = MODES.includes(mode) ? mode : "pokemon";
    const isPika = currentMode === "pikachu";
    const isPoke = currentMode === "pokemon";

    document.body.classList.toggle("theme-pikachu", isPika);
    document.documentElement.setAttribute("data-theme", currentMode);
    syncPokemonIcons(isPoke);

    if (toggleBtn) {
      if (isPoke) {
        toggleBtn.textContent = "";
        const ico = document.createElement("img");
        ico.src = `${POKE_BASE}/pokeball.png?v=${VER}`;
        ico.alt = "";
        ico.className = "poke-menu-ico";
        toggleBtn.appendChild(ico);
        toggleBtn.appendChild(document.createTextNode("ธีม: โปเกมอน"));
        toggleBtn.title = "กำลังใช้ธีมโปเกมอน All-Star — คลิกเพื่อสลับเป็นธีมมืดปกติ";
      } else if (isPika) {
        toggleBtn.textContent = "⚡ ธีม: ปิกาจู";
        toggleBtn.title = "กำลังใช้ธีมปิกาจู — คลิกเพื่อสลับเป็นธีมโปเกมอน All-Star";
      } else {
        toggleBtn.textContent = "🌑 ธีม: มืดปกติ";
        toggleBtn.title = "กำลังใช้ธีมมืดปกติ — คลิกเพื่อสลับเป็นธีมปิกาจู";
      }
    }
  }

  let saved = "pokemon";
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (MODES.includes(stored)) {
      saved = stored;
    } else {
      localStorage.setItem(STORAGE_KEY, "pokemon");
    }
  } catch {}

  mountAllPikachus();
  mountAllPokemonStickers();
  applyTheme(saved);
  // Re-sync icons once desktop-shell.js finishes mounting sidebar footer buttons
  setTimeout(() => syncPokemonIcons(currentMode === "pokemon"), 150);

  if (toggleBtn) {
    toggleBtn.addEventListener("click", () => {
      const idx = MODES.indexOf(currentMode);
      const next = MODES[(idx + 1) % MODES.length];
      applyTheme(next);
      try {
        localStorage.setItem(STORAGE_KEY, next);
      } catch {}
    });
  }
})();
