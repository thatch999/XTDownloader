(() => {
  if (window.__XT_CONTENT_LOADED__) return;
  window.__XT_CONTENT_LOADED__ = true;
  const HOST = location.hostname;
  let disabledOnSite = false;
  let dismissedForSession = false;
  let activeVideo = null;
  let barEl = null;
  let menuEl = null;
  let countChipEl = null;
  let streamListEl = null;
  let cachedItems = [];
  let cachedPageTitle = "";
  let cachedProbing = false;
  let cachedProbeError = "";
  let probePollTimer = null;

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return "";
    const units = ["B", "KB", "MB", "GB"];
    let v = bytes;
    let i = 0;
    while (v >= 1024 && i < units.length - 1) {
      v /= 1024;
      i++;
    }
    return `${v.toFixed(1)} ${units[i]}`;
  }

  function formatDurationShort(sec) {
    if (!sec || !isFinite(sec) || sec <= 0) return "";
    const total = Math.round(sec);
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    if (h > 0) return m > 0 ? `${h} ชม. ${m} นาที` : `${h} ชม.`;
    if (m > 0) return `${m} นาที`;
    return `${s} วินาที`;
  }

  function showToast(text, isErr = false) {
    try {
      const el = document.createElement("div");
      el.className = `xt-idm-toast ${isErr ? "xt-err" : ""}`;
      el.textContent = text;
      (document.body || document.documentElement).appendChild(el);
      setTimeout(() => el.remove(), 3600);
    } catch {}
  }

  function findAllVideos(root = document, out = []) {
    try {
      const vids = root.querySelectorAll("video");
      for (const v of vids) out.push(v);
      const all = root.querySelectorAll("*");
      for (const el of all) {
        if (el.shadowRoot) findAllVideos(el.shadowRoot, out);
      }
    } catch {}
    return out;
  }

  function findBestVisibleVideo() {
    const videos = findAllVideos();
    let best = null;
    let bestArea = 0;
    for (const v of videos) {
      const r = v.getBoundingClientRect();
      if (r.width < 200 || r.height < 120) continue;
      if (r.bottom < 20 || r.top > window.innerHeight - 20) continue;
      if (r.right < 20 || r.left > window.innerWidth - 20) continue;
      const area = r.width * r.height + (v.paused ? 0 : 500000);
      if (area > bestArea) {
        bestArea = area;
        best = v;
      }
    }
    return best;
  }

  function fetchTabMedia(forceRefresh = false) {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage({ type: "GET_TAB_MEDIA", forceRefresh }, (resp) => {
          if (chrome.runtime.lastError || !resp) {
            resolve({ items: [], pageTitle: document.title || "", probing: false });
            return;
          }
          cachedItems = resp.items || [];
          cachedPageTitle = resp.pageTitle || document.title || "";
          cachedProbing = Boolean(resp.probing);
          cachedProbeError = resp.probeError || "";
          updateCountChip();
          if (cachedProbing && menuEl && !menuEl.classList.contains("xt-hidden")) {
            if (probePollTimer) clearTimeout(probePollTimer);
            probePollTimer = setTimeout(() => {
              probePollTimer = null;
              if (menuEl && !menuEl.classList.contains("xt-hidden") && cachedProbing) {
                fetchTabMedia(false).then(renderDropdownItems);
              }
            }, 1200);
          }
          resolve(resp);
        });
      } catch {
        resolve({ items: [], pageTitle: document.title || "", probing: false });
      }
    });
  }

  function buildFallbackMediaList(videoEl) {
    const items = [...cachedItems];
    const vSrc = videoEl?.currentSrc || videoEl?.src || "";
    if (vSrc && vSrc.startsWith("http") && !items.some((i) => i.url === vSrc)) {
      items.push({
        url: vSrc,
        kind: vSrc.includes(".m3u8") ? "hls" : "direct",
        badge: vSrc.includes(".m3u8") ? "HLS" : "MP4",
        size: 0,
        title: cachedPageTitle || document.title || "Web Video",
        referer: location.href,
        origin: location.origin,
      });
    }
    if (items.length === 0) {
      items.push({
        url: location.href,
        kind: "page",
        badge: "MP4",
        size: 0,
        title: cachedPageTitle || document.title || "Web Video",
        referer: location.href,
        origin: location.origin,
      });
    }
    return items;
  }

  function getActiveVideoDurationStr() {
    if (activeVideo && isFinite(activeVideo.duration) && activeVideo.duration > 1) {
      return formatDurationShort(activeVideo.duration);
    }
    return "";
  }

  function triggerItemDownload(item, mode) {
    if (menuEl) menuEl.classList.add("xt-hidden");
    const durStr = item.durationStr || getActiveVideoDurationStr();
    const baseTitle = item.title || cachedPageTitle || document.title || "Web Video";
    const fullTitle =
      mode === "mp4" && item.qualityLabel && !baseTitle.includes(item.qualityLabel)
        ? `${baseTitle} (${item.qualityLabel})`
        : baseTitle;

    showToast(`⏳ กำลังส่งงาน (${mode.toUpperCase()}) ไปที่ XT Downloader...`);
    chrome.runtime.sendMessage(
      {
        type: "SEND_DOWNLOAD",
        payload: {
          url: item.url,
          title: fullTitle,
          mode,
          quality: mode === "mp3" ? "320" : item.quality || "best",
          kind: item.kind,
          referer: item.referer || location.href,
          origin: item.origin || location.origin,
          duration_str: durStr,
        },
      },
      (resp) => {
        if (resp && resp.ok) {
          showToast(`✅ เริ่มดาวน์โหลด ${fullTitle.slice(0, 36)} (36 เธรด) แล้ว!`);
        } else {
          showToast(`⚠️ ${resp?.error || "กรุณาเปิด XT Downloader (start.bat) ก่อน"}`, true);
        }
      }
    );
  }

  function buildSpecFragment(item, mode, videoDurFallback) {
    const frag = document.createDocumentFragment();
    const fmt = mode === "mp3" ? "MP3 ไฟล์" : item.kind === "direct" && item.badge ? `${item.badge.split(" ")[0]} ไฟล์` : "MP4 ไฟล์";
    const dur = item.durationStr || videoDurFallback;
    const sz = item.estSizeStr || formatBytes(item.size);

    const parts = [fmt];
    if (dur) parts.push(dur);

    const lead = document.createTextNode(parts.join(", "));
    frag.appendChild(lead);

    if (mode === "mp3") {
      frag.appendChild(document.createTextNode(", "));
      const q = document.createElement("span");
      q.className = "xt-q-hl";
      q.textContent = "เสียง 320 kbps";
      frag.appendChild(q);
    } else if (item.qualityLabel) {
      frag.appendChild(document.createTextNode(", quality "));
      const q = document.createElement("span");
      q.className = "xt-q-hl";
      q.textContent = item.qualityLabel;
      frag.appendChild(q);
    } else if (item.badge && !item.badge.startsWith("MP4")) {
      frag.appendChild(document.createTextNode(", "));
      const q = document.createElement("span");
      q.className = "xt-q-hl";
      q.textContent = item.badge;
      frag.appendChild(q);
    }

    if (mode !== "mp3" && item.kbps && item.kbps > 0) {
      frag.appendChild(document.createTextNode(`, ${item.kbps} kbps`));
    }
    if (mode !== "mp3" && sz) {
      frag.appendChild(document.createTextNode(" "));
      const szSpan = document.createElement("span");
      szSpan.className = "xt-sz-hl";
      szSpan.textContent = `(~${sz})`;
      frag.appendChild(szSpan);
    }
    return frag;
  }

  function renderDropdownItems() {
    if (!streamListEl) return;
    streamListEl.innerHTML = "";
    if (cachedProbing) {
      const hint = document.createElement("div");
      hint.style.cssText = "padding:6px 12px;font-size:12px;color:#93c5fd;border-bottom:1px solid rgba(255,255,255,0.06);";
      hint.textContent = "⏳ กำลังดึงรายการความละเอียดวิดีโอ (4K / 1080p / 720p)...";
      streamListEl.appendChild(hint);
      if (probePollTimer) clearTimeout(probePollTimer);
      probePollTimer = setTimeout(() => {
        probePollTimer = null;
        if (menuEl && !menuEl.classList.contains("xt-hidden") && cachedProbing) {
          fetchTabMedia(false).then(renderDropdownItems);
        }
      }, 1200);
    } else if (cachedProbeError) {
      const hint = document.createElement("div");
      hint.style.cssText = "padding:6px 12px;font-size:12px;color:#fbbf24;border-bottom:1px solid rgba(255,255,255,0.06);";
      hint.textContent = `⚠️ ${cachedProbeError}`;
      streamListEl.appendChild(hint);
    }
    const items = buildFallbackMediaList(activeVideo).slice(0, 10);
    const videoDurFallback = getActiveVideoDurationStr();

    items.forEach((item, idx) => {
      const row = document.createElement("button");
      row.type = "button";
      row.className = "xt-idm-row";
      row.title = `คลิกเพื่อดาวน์โหลด MP4 (36 เธรด)\n${item.url}`;

      const num = document.createElement("span");
      num.className = "xt-row-num";
      num.textContent = `${idx + 1}.`;

      const title = document.createElement("span");
      title.className = "xt-row-title";
      title.textContent = item.title || cachedPageTitle || "Web Video";

      const spec = document.createElement("span");
      spec.className = "xt-row-spec";
      spec.appendChild(buildSpecFragment(item, "mp4", videoDurFallback));

      row.appendChild(num);
      row.appendChild(title);
      row.appendChild(spec);
      row.addEventListener("click", (e) => {
        e.stopPropagation();
        triggerItemDownload(item, "mp4");
      });
      streamListEl.appendChild(row);
    });

    // Add single clean MP3 audio-only option at the bottom (from the top-ranked stream)
    if (items.length > 0) {
      const topItem = items[0];
      const mp3Row = document.createElement("button");
      mp3Row.type = "button";
      mp3Row.className = "xt-idm-row";
      mp3Row.title = "คลิกเพื่อดาวน์โหลดเฉพาะเสียง MP3 (320 kbps)";

      const num = document.createElement("span");
      num.className = "xt-row-num";
      num.textContent = "🎵";

      const title = document.createElement("span");
      title.className = "xt-row-title";
      title.textContent = topItem.title || cachedPageTitle || "Web Video";

      const spec = document.createElement("span");
      spec.className = "xt-row-spec";
      spec.appendChild(buildSpecFragment(topItem, "mp3", videoDurFallback));

      mp3Row.appendChild(num);
      mp3Row.appendChild(title);
      mp3Row.appendChild(spec);
      mp3Row.addEventListener("click", (e) => {
        e.stopPropagation();
        triggerItemDownload(topItem, "mp3");
      });
      streamListEl.appendChild(mp3Row);
    }
  }

  function updateCountChip() {
    if (!countChipEl) return;
    const n = cachedItems.length;
    if (n > 0) {
      countChipEl.textContent = String(n);
      countChipEl.style.display = "inline-flex";
    } else {
      countChipEl.style.display = "none";
    }
  }

  function ensureBar() {
    if (barEl && document.contains(barEl)) return barEl;

    barEl = document.createElement("div");
    barEl.className = "xt-idm-bar";
    barEl.style.display = "none";

    const pill = document.createElement("div");
    pill.className = "xt-idm-pill";

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "xt-idm-btn";

    const xtBadge = document.createElement("span");
    xtBadge.className = "xt-badge";
    xtBadge.textContent = "XT";

    const lbl = document.createElement("span");
    lbl.textContent = "⬇ ดาวน์โหลดวิดีโอนี้";

    countChipEl = document.createElement("span");
    countChipEl.className = "xt-count-chip";
    countChipEl.style.display = "none";

    btn.appendChild(xtBadge);
    btn.appendChild(lbl);
    btn.appendChild(countChipEl);

    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const willOpen = menuEl.classList.contains("xt-hidden");
      if (willOpen) {
        await fetchTabMedia();
        renderDropdownItems();
        menuEl.classList.remove("xt-hidden");
      } else {
        menuEl.classList.add("xt-hidden");
      }
    });

    const dismissBtn = document.createElement("button");
    dismissBtn.type = "button";
    dismissBtn.className = "xt-dismiss-btn";
    dismissBtn.title = "ซ่อนปุ่มลอยสำหรับหน้านี้ชั่วคราว";
    dismissBtn.textContent = "✕";
    dismissBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      dismissedForSession = true;
      barEl.style.display = "none";
      menuEl.classList.add("xt-hidden");
    });

    pill.appendChild(btn);
    pill.appendChild(dismissBtn);

    menuEl = document.createElement("div");
    menuEl.className = "xt-idm-menu xt-hidden";

    // Top bar: Download Best / All + Refresh (IDM Style)
    const topBar = document.createElement("div");
    topBar.className = "xt-menu-top-bar";

    const dlBestBtn = document.createElement("button");
    dlBestBtn.type = "button";
    dlBestBtn.className = "xt-dl-all-btn";
    dlBestBtn.textContent = "⬇ ดาวน์โหลดชัดสุดทันที (Best HD)";
    dlBestBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const first = buildFallbackMediaList(activeVideo)[0];
      if (first) triggerItemDownload(first, "mp4");
    });

    const refreshBtn = document.createElement("button");
    refreshBtn.type = "button";
    refreshBtn.className = "xt-refresh-mini";
    refreshBtn.textContent = "🔄 รีเฟรช";
    refreshBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      refreshBtn.textContent = "⏳...";
      await fetchTabMedia(true);
      renderDropdownItems();
      refreshBtn.textContent = "🔄 รีเฟรช";
    });

    topBar.appendChild(dlBestBtn);
    topBar.appendChild(refreshBtn);

    streamListEl = document.createElement("div");
    streamListEl.className = "xt-stream-list";

    const footer = document.createElement("div");
    footer.className = "xt-menu-footer";

    const openWebBtn = document.createElement("button");
    openWebBtn.type = "button";
    openWebBtn.className = "xt-foot-btn";
    openWebBtn.textContent = "⚙️ เปิดใน XT Downloader";
    openWebBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      menuEl.classList.add("xt-hidden");
      const first = buildFallbackMediaList(activeVideo)[0];
      chrome.runtime.sendMessage({ type: "OPEN_IN_WEBAPP", url: first?.url || location.href });
    });

    const hideHostBtn = document.createElement("button");
    hideHostBtn.type = "button";
    hideHostBtn.className = "xt-foot-btn";
    hideHostBtn.textContent = "✕ ซ่อนปุ่มลอยบนเว็บนี้ถาวร";
    hideHostBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      disabledOnSite = true;
      barEl.style.display = "none";
      chrome.storage.local.get("xt_disabled_hosts", (res) => {
        const set = new Set(res.xt_disabled_hosts || []);
        set.add(HOST);
        chrome.storage.local.set({ xt_disabled_hosts: Array.from(set) });
      });
    });

    footer.appendChild(openWebBtn);
    footer.appendChild(hideHostBtn);

    menuEl.appendChild(topBar);
    menuEl.appendChild(streamListEl);
    menuEl.appendChild(footer);

    barEl.appendChild(pill);
    barEl.appendChild(menuEl);

    (document.body || document.documentElement).appendChild(barEl);
    updateCountChip();
    return barEl;
  }

  function positionBarOverVideo(v) {
    if (disabledOnSite || dismissedForSession || document.fullscreenElement) {
      if (barEl) barEl.style.display = "none";
      return;
    }
    if (!v || !document.contains(v)) {
      if (barEl && (!menuEl || menuEl.classList.contains("xt-hidden"))) {
        barEl.style.display = "none";
      }
      return;
    }
    const rect = v.getBoundingClientRect();
    if (
      rect.width < 200 ||
      rect.height < 120 ||
      rect.bottom < 20 ||
      rect.top > window.innerHeight - 20
    ) {
      if (barEl && (!menuEl || menuEl.classList.contains("xt-hidden"))) {
        barEl.style.display = "none";
      }
      return;
    }
    const bar = ensureBar();
    const top = Math.max(8, Math.min(window.innerHeight - 44, rect.top + 8));
    // Keep right offset safely inside the iframe so opening the dropdown NEVER clips off the left edge
    const rawRight = Math.max(8, window.innerWidth - rect.right + 8);
    const maxSafeRight = Math.max(8, window.innerWidth - 220);
    const right = Math.min(rawRight, maxSafeRight);
    bar.style.top = `${top}px`;
    bar.style.right = `${right}px`;
    bar.style.display = "flex";
    if (menuEl) {
      menuEl.style.maxWidth = `${Math.max(220, window.innerWidth - right - 8)}px`;
    }
  }

  function scanAndDock(forceFetch = false) {
    if (disabledOnSite || dismissedForSession) return;
    if (document.fullscreenElement) {
      if (barEl) barEl.style.display = "none";
      return;
    }
    const best = findBestVisibleVideo();
    if (best) {
      activeVideo = best;
      positionBarOverVideo(best);
      if (forceFetch) fetchTabMedia();
    } else if (barEl && (!menuEl || menuEl.classList.contains("xt-hidden"))) {
      barEl.style.display = "none";
    }
  }

  try {
    chrome.storage.local.get("xt_disabled_hosts", (res) => {
      const list = (res && res.xt_disabled_hosts) || [];
      disabledOnSite = list.includes(HOST);
      if (!disabledOnSite) scanAndDock(true);
    });
  } catch {
    scanAndDock(true);
  }
  // Periodic fallback scan for SPA/Firefox players whose <video> appears after document_idle
  setInterval(() => {
    if (!disabledOnSite && !dismissedForSession && (!activeVideo || !document.contains(activeVideo) || !barEl || barEl.style.display === "none")) {
      scanAndDock(false);
    }
  }, 1500);

  ["play", "playing", "loadedmetadata", "canplay"].forEach((evName) => {
    document.addEventListener(
      evName,
      (e) => {
        if (disabledOnSite || dismissedForSession) return;
        const target = e.target;
        if (target && target.tagName === "VIDEO") {
          activeVideo = target;
          positionBarOverVideo(target);
          fetchTabMedia();
        }
      },
      true
    );
  });

  document.addEventListener(
    "mousemove",
    (e) => {
      if (disabledOnSite || dismissedForSession) return;
      if (barEl && barEl.contains(e.target)) return;
      const videos = findAllVideos();
      for (const v of videos) {
        const r = v.getBoundingClientRect();
        if (
          r.width >= 200 &&
          r.height >= 120 &&
          e.clientX >= r.left &&
          e.clientX <= r.right &&
          e.clientY >= r.top &&
          e.clientY <= r.bottom
        ) {
          activeVideo = v;
          positionBarOverVideo(v);
          return;
        }
      }
    },
    { passive: true }
  );

  document.addEventListener("click", (e) => {
    if (barEl && menuEl && !barEl.contains(e.target)) {
      menuEl.classList.add("xt-hidden");
    }
  });

  window.addEventListener("scroll", () => activeVideo && positionBarOverVideo(activeVideo), { passive: true });
  window.addEventListener("resize", () => scanAndDock(false), { passive: true });
  document.addEventListener("fullscreenchange", () => scanAndDock(false));

  try {
    let mutTimer = null;
    const obs = new MutationObserver(() => {
      if (mutTimer) return;
      mutTimer = setTimeout(() => {
        mutTimer = null;
        scanAndDock(false);
      }, 600);
    });
    obs.observe(document.documentElement || document.body, { childList: true, subtree: true });
  } catch {}

  // Receive confirmed #EXTM3U / <MPD stream URLs sniffed from inside the player's fetch/XHR (catches disguised embed players!)
  window.addEventListener("message", (ev) => {
    if (!ev.data || ev.data.type !== "XT_SNIFFED_STREAM" || !ev.data.url) return;
    try {
      chrome.runtime.sendMessage({
        type: "REGISTER_SNIFFED_MEDIA",
        item: {
          url: ev.data.url,
          kind: ev.data.kind || "hls",
          badge: ev.data.badge || "HLS M3U8",
          isMaster: Boolean(ev.data.isMaster),
          referer: location.href,
          origin: location.origin,
        },
      });
    } catch {}
  });

  try {
    chrome.runtime.onMessage.addListener((msg) => {
      if (msg && msg.type === "MEDIA_FOUND") {
        fetchTabMedia().then(() => {
          scanAndDock(false);
          if (menuEl && !menuEl.classList.contains("xt-hidden")) {
            renderDropdownItems();
          }
        });
      }
    });
  } catch {}
})();
