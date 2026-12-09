(() => {
  const srvStatus = document.getElementById("srv-status");
  const srvOffline = document.getElementById("srv-offline");
  const permWarning = document.getElementById("perm-warning");
  const grantPermBtn = document.getElementById("grant-perm-btn");
  const mediaCount = document.getElementById("media-count");
  const mediaEmpty = document.getElementById("media-empty");
  const mediaList = document.getElementById("media-list");
  const queueSection = document.getElementById("queue-section");
  const queueCount = document.getElementById("queue-count");
  const queueList = document.getElementById("queue-list");
  const openWebBtn = document.getElementById("open-web-btn");
  const openDirBtn = document.getElementById("open-dir-btn");
  const toggleSiteBarBtn = document.getElementById("toggle-site-bar");
  const interceptToggleChk = document.getElementById("intercept-toggle-chk");

  let activeTab = null;
  let serverOnline = false;

  function formatBytes(bytes) {
    if (!bytes) return "";
    const units = ["B", "KB", "MB", "GB"];
    let v = bytes;
    let i = 0;
    while (v >= 1024 && i < units.length - 1) {
      v /= 1024;
      i++;
    }
    return `${v.toFixed(1)} ${units[i]}`;
  }

  function renderMedia(items) {
    mediaCount.textContent = String(items.length);
    mediaList.innerHTML = "";
    if (!items.length) {
      mediaEmpty.classList.remove("hidden");
      return;
    }
    mediaEmpty.classList.add("hidden");

    items.forEach((item) => {
      const li = document.createElement("li");
      li.className = "media-row";

      const top = document.createElement("div");
      top.className = "media-row-top";

      const badge = document.createElement("span");
      badge.className = "type-badge";
      badge.textContent = item.qualityLabel || item.badge || item.kind.toUpperCase();

      const title = document.createElement("div");
      title.className = "media-title";
      title.textContent = item.title || "Video";

      top.appendChild(badge);
      top.appendChild(title);

      const sub = document.createElement("div");
      sub.className = "media-sub";
      const sz = item.estSizeStr || formatBytes(item.size);
      const metaParts = [];
      if (item.durationStr) metaParts.push(item.durationStr);
      if (sz) metaParts.push(`~${sz}`);
      metaParts.push(item.url);
      sub.textContent = metaParts.join(" • ");

      const acts = document.createElement("div");
      acts.className = "media-actions";

      const mp4Btn = document.createElement("button");
      mp4Btn.type = "button";
      mp4Btn.className = "btn btn-blue";
      mp4Btn.textContent = "⬇ MP4 (36 เธรด)";
      mp4Btn.addEventListener("click", () => startExtDownload(item, "mp4", mp4Btn));

      const mp3Btn = document.createElement("button");
      mp3Btn.type = "button";
      mp3Btn.className = "btn btn-dark";
      mp3Btn.textContent = "🎵 MP3";
      mp3Btn.addEventListener("click", () => startExtDownload(item, "mp3", mp3Btn));

      const webBtn = document.createElement("button");
      webBtn.type = "button";
      webBtn.className = "btn btn-dark";
      webBtn.style.flex = "0 0 36px";
      webBtn.title = "เลือกความละเอียดในหน้าเว็บ XT Downloader";
      webBtn.textContent = "⚙️";
      webBtn.addEventListener("click", () => {
        chrome.runtime.sendMessage({ type: "OPEN_IN_WEBAPP", url: item.url });
      });

      acts.appendChild(mp4Btn);
      acts.appendChild(mp3Btn);
      acts.appendChild(webBtn);

      li.appendChild(top);
      li.appendChild(sub);
      li.appendChild(acts);
      mediaList.appendChild(li);
    });
  }

  function startExtDownload(item, mode, btn) {
    if (!serverOnline) {
      srvOffline.classList.remove("hidden");
      return;
    }
    const orig = btn.textContent;
    btn.disabled = true;
    btn.textContent = "⏳ ส่งงาน...";
    chrome.runtime.sendMessage(
      {
        type: "SEND_DOWNLOAD",
        payload: {
          url: item.url,
          title: item.title,
          mode,
          quality: mode === "mp3" ? "320" : item.quality || "best",
          kind: item.kind,
          referer: item.referer || activeTab?.url || "",
          origin: item.origin || "",
        },
      },
      (resp) => {
        if (resp && resp.ok) {
          btn.textContent = "✅ เริ่มโหลดแล้ว";
          pollServer();
        } else {
          btn.textContent = "❌ ไม่สำเร็จ";
        }
        setTimeout(() => {
          btn.disabled = false;
          btn.textContent = orig;
        }, 1800);
      }
    );
  }

  function renderQueue(tasks) {
    const recent = (tasks || []).slice(0, 6);
    queueCount.textContent = String(recent.length);
    if (!recent.length) {
      queueSection.classList.add("hidden");
      return;
    }
    queueSection.classList.remove("hidden");
    queueList.innerHTML = "";

    recent.forEach((t) => {
      const li = document.createElement("li");
      li.className = "media-row";

      const top = document.createElement("div");
      top.className = "media-row-top";
      const title = document.createElement("div");
      title.className = "media-title";
      title.textContent = t.filename || t.title;
      const pct = document.createElement("span");
      pct.style.fontSize = "11px";
      pct.style.fontWeight = "700";
      pct.style.color = t.status === "completed" ? "#4ade80" : t.status === "error" ? "#f87171" : "#60a5fa";
      pct.textContent =
        t.status === "completed" ? "เสร็จแล้ว ✓" : t.status === "error" ? "ผิดพลาด" : `${Math.round(t.progress || 0)}%`;
      top.appendChild(title);
      top.appendChild(pct);

      const track = document.createElement("div");
      track.className = "prog-track";
      const fill = document.createElement("div");
      fill.className = `prog-fill ${t.status === "completed" ? "done" : ""}`;
      fill.style.width = `${Math.min(100, Math.max(0, Number(t.progress || 0)))}%`;
      track.appendChild(fill);

      const sub = document.createElement("div");
      sub.className = "media-sub";
      sub.textContent = t.error
        ? t.error
        : [t.message, t.speed, t.total_str].filter(Boolean).join(" • ");

      li.appendChild(top);
      li.appendChild(track);
      li.appendChild(sub);
      queueList.appendChild(li);
    });
  }

  function pollServer() {
    chrome.runtime.sendMessage({ type: "CHECK_SERVER" }, (resp) => {
      if (resp && resp.ok) {
        serverOnline = true;
        srvStatus.textContent = "● เชื่อมต่อแล้ว (localhost:8000)";
        srvStatus.className = "srv-status ok";
        srvOffline.classList.add("hidden");
        renderQueue(resp.queue?.tasks || []);
      } else {
        serverOnline = false;
        srvStatus.textContent = "● ยังไม่เปิด XT Downloader";
        srvStatus.className = "srv-status err";
        srvOffline.classList.remove("hidden");
      }
    });
  }

  openWebBtn.addEventListener("click", () => {
    chrome.runtime.sendMessage({ type: "OPEN_IN_WEBAPP", url: "" });
  });
  openDirBtn.addEventListener("click", () => {
    chrome.runtime.sendMessage({ type: "OPEN_DIR" });
  });

  if (interceptToggleChk) {
    chrome.storage.local.get("xt_intercept_enabled", (res) => {
      interceptToggleChk.checked = res.xt_intercept_enabled !== false;
    });
    interceptToggleChk.addEventListener("change", () => {
      const enabled = interceptToggleChk.checked;
      chrome.storage.local.set({ xt_intercept_enabled: enabled });
      fetch("http://127.0.0.1:8000/api/filedm/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ intercept_enabled: enabled }),
      }).catch(() => {});
    });
  }

  // Check Firefox MV3 host permissions (Firefox leaves host_permissions off until granted)
  function checkHostPermissions() {
    if (!permWarning || !chrome.permissions || !chrome.permissions.contains) return;
    chrome.permissions.contains(
      { origins: ["http://localhost:8000/*", "http://127.0.0.1:8000/*", "<all_urls>"] },
      (has) => {
        permWarning.classList.toggle("hidden", Boolean(has));
      }
    );
  }
  if (grantPermBtn && chrome.permissions && chrome.permissions.request) {
    grantPermBtn.addEventListener("click", () => {
      chrome.permissions.request(
        { origins: ["<all_urls>", "http://localhost:8000/*", "http://127.0.0.1:8000/*"] },
        (granted) => {
          if (granted) {
            permWarning.classList.add("hidden");
            chrome.runtime.sendMessage({ type: "INJECT_BRIDGE" });
            pollServer();
          }
        }
      );
    });
  }
  checkHostPermissions();

  // Init
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    activeTab = tabs[0] || null;
    if (activeTab) {
      chrome.runtime.sendMessage({ type: "GET_TAB_MEDIA", tabId: activeTab.id }, (resp) => {
        renderMedia((resp && resp.items) || []);
      });

      try {
        const host = new URL(activeTab.url || "").hostname;
        chrome.storage.local.get("xt_disabled_hosts", (res) => {
          const list = res.xt_disabled_hosts || [];
          const isHidden = list.includes(host);
          toggleSiteBarBtn.textContent = isHidden ? "เปิดปุ่มลอยบนเว็บนี้คืน" : "ซ่อนปุ่มลอยบนเว็บนี้";
          toggleSiteBarBtn.addEventListener("click", () => {
            chrome.storage.local.get("xt_disabled_hosts", (r2) => {
              const set = new Set(r2.xt_disabled_hosts || []);
              if (set.has(host)) set.delete(host);
              else set.add(host);
              chrome.storage.local.set({ xt_disabled_hosts: Array.from(set) }, () => {
                toggleSiteBarBtn.textContent = set.has(host)
                  ? "เปิดปุ่มลอยบนเว็บนี้คืน (รีเฟรชหน้า)"
                  : "ซ่อนปุ่มลอยบนเว็บนี้ (รีเฟรชหน้า)";
              });
            });
          });
        });
      } catch {}
    }
  });

  pollServer();
  setInterval(pollServer, 1800);
})();
