(() => {
  // =========================================================================
  // Shared Helpers & Navigation
  // =========================================================================
  const deviceBadge = document.getElementById("device-badge");
  const navTabs = document.querySelectorAll(".nav-tab");
  const tabPanels = {
    downloader: document.getElementById("tab-downloader"),
    filedm: document.getElementById("tab-filedm"),
    torrent: document.getElementById("tab-torrent"),
    stems: document.getElementById("tab-stems"),
    converter: document.getElementById("tab-converter"),
    editor: document.getElementById("tab-editor"),
    dubber: document.getElementById("tab-dubber"),
  };

  navTabs.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      navTabs.forEach((t) => {
        const isActive = t.dataset.tab === target;
        t.classList.toggle("active", isActive);
        t.setAttribute("aria-selected", String(isActive));
      });
      Object.entries(tabPanels).forEach(([key, panel]) => {
        if (panel) panel.classList.toggle("hidden", key !== target);
      });
      if (target === "filedm" && typeof window._xtPollFileDmNow === "function") {
        window._xtPollFileDmNow();
      }
      if (target === "torrent" && typeof window._xtPollTorrentNow === "function") {
        window._xtPollTorrentNow();
      }
    });
  });

  function setAlertBox(el, message, type = "error") {
    if (!message) {
      el.classList.add("hidden");
      el.textContent = "";
      el.classList.remove("success");
      return;
    }
    el.textContent = message;
    el.classList.toggle("success", type === "success");
    el.classList.remove("hidden");
  }

  function setButtonLoading(btn, loading, loadingText, defaultText) {
    const label = btn.querySelector(".btn-label");
    const spinner = btn.querySelector(".spinner");
    btn.disabled = loading;
    if (label) label.textContent = loading ? loadingText : defaultText;
    if (spinner) spinner.classList.toggle("hidden", !loading);
  }

  function formatFileSize(bytes) {
    if (!bytes) return "0 B";
    const units = ["B", "KB", "MB", "GB"];
    let val = bytes;
    let i = 0;
    while (val >= 1024 && i < units.length - 1) {
      val /= 1024;
      i++;
    }
    return `${val.toFixed(1)} ${units[i]}`;
  }

  function wireDropzone(dropzoneEl, fileInputEl, onFileSelected) {
    dropzoneEl.addEventListener("click", () => fileInputEl.click());
    dropzoneEl.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fileInputEl.click();
      }
    });
    fileInputEl.addEventListener("change", () => {
      if (fileInputEl.files && fileInputEl.files[0]) {
        onFileSelected(fileInputEl.files[0]);
      }
    });
    ["dragenter", "dragover"].forEach((ev) => {
      dropzoneEl.addEventListener(ev, (e) => {
        e.preventDefault();
        dropzoneEl.classList.add("dragover");
      });
    });
    ["dragleave", "drop"].forEach((ev) => {
      dropzoneEl.addEventListener(ev, (e) => {
        e.preventDefault();
        dropzoneEl.classList.remove("dragover");
      });
    });
    dropzoneEl.addEventListener("drop", (e) => {
      const files = e.dataTransfer?.files;
      if (files && files[0]) {
        onFileSelected(files[0]);
      }
    });
  }

  // Fetch GPU/CPU info badge
  fetch("/api/stems/device")
    .then((r) => r.json())
    .then((d) => {
      if (d && d.label) {
        deviceBadge.textContent = d.label;
        deviceBadge.classList.remove("hidden");
      }
    })
    .catch(() => {});

  // Temp Cleanup Button in Header
  const tempCleanBtn = document.getElementById("temp-clean-btn");
  function refreshTempSize() {
    if (!tempCleanBtn) return;
    fetch("/api/temp/size")
      .then((r) => r.json())
      .then((d) => {
        const mb = Number(d.mb || 0);
        const lbl = mb >= 1024 ? `${(mb / 1024).toFixed(2)} GB` : `${mb.toFixed(1)} MB`;
        tempCleanBtn.textContent = `🧹 ล้างแคช (${lbl})`;
      })
      .catch(() => {});
  }
  if (tempCleanBtn) {
    refreshTempSize();
    setInterval(refreshTempSize, 15000);
    tempCleanBtn.addEventListener("click", async () => {
      tempCleanBtn.disabled = true;
      tempCleanBtn.textContent = "🧹 กำลังล้างไฟล์...";
      try {
        const res = await fetch("/api/temp/cleanup", { method: "POST" });
        const data = await res.json().catch(() => ({}));
        if (data && data.locked_count > 0 && Number(data.remaining_mb || 0) > 0) {
          tempCleanBtn.textContent = `🔒 ค้างล็อก ${Number(data.remaining_mb).toFixed(1)} MB (รีสตาร์ท start.bat)`;
          setTimeout(() => {
            tempCleanBtn.disabled = false;
            refreshTempSize();
          }, 3200);
          return;
        }
      } finally {
        if (!tempCleanBtn.textContent.startsWith("🔒")) {
          tempCleanBtn.disabled = false;
          refreshTempSize();
        }
      }
    });
  }

  // =========================================================================
  // Real-Time CMD Terminal Log Panel (SSE + Client-side Helper)
  // =========================================================================
  const cmdBody = document.getElementById("cmd-log-body");
  const cmdLatestPreview = document.getElementById("cmd-latest-preview");
  const cmdClearBtn = document.getElementById("cmd-clear-btn");
  const cmdToggleBtn = document.getElementById("cmd-toggle-btn");
  const cmdAutoScrollChk = document.getElementById("cmd-autoscroll-chk");

  function appendCmdLine(timeStr, tag, message, level = "info") {
    if (!cmdBody) return;
    if (cmdLatestPreview) {
      cmdLatestPreview.textContent = `[${tag}] ${message}`;
    }
    const div = document.createElement("div");
    div.className = `cmd-line ${level}`;

    const tSpan = document.createElement("span");
    tSpan.className = "cmd-time";
    tSpan.textContent = `[${timeStr}]`;

    const tagSpan = document.createElement("span");
    tagSpan.className = "cmd-tag";
    tagSpan.textContent = `[${tag}]`;

    const msgSpan = document.createElement("span");
    msgSpan.className = "cmd-msg";
    msgSpan.textContent = message;

    div.appendChild(tSpan);
    div.appendChild(tagSpan);
    div.appendChild(msgSpan);
    cmdBody.appendChild(div);

    while (cmdBody.children.length > 400) {
      cmdBody.removeChild(cmdBody.firstChild);
    }
    if (cmdAutoScrollChk && cmdAutoScrollChk.checked) {
      cmdBody.scrollTop = cmdBody.scrollHeight;
    }
  }

  window.xtLog = (tag, message, level = "info") => {
    const now = new Date();
    const ts = now.toTimeString().slice(0, 8);
    appendCmdLine(ts, String(tag || "UI").toUpperCase(), message, level);
  };

  if (cmdToggleBtn && cmdBody) {
    cmdToggleBtn.addEventListener("click", () => {
      const isCol = cmdBody.classList.toggle("collapsed");
      cmdToggleBtn.textContent = isCol ? "กางดู Log" : "พับเก็บ";
    });
  }

  if (cmdClearBtn && cmdBody) {
    cmdClearBtn.addEventListener("click", () => {
      cmdBody.innerHTML = "";
      fetch("/api/logs/clear", { method: "POST" }).catch(() => {});
    });
  }

  // Connect SSE log stream with automatic reconnect
  let lastLogSeq = 0;
  function connectLogStream() {
    if (!cmdBody) return;
    const es = new EventSource(`/api/logs/stream?last_seq=${lastLogSeq}`);
    es.onmessage = (ev) => {
      try {
        const entry = JSON.parse(ev.data);
        if (entry.seq && entry.seq <= lastLogSeq) return;
        if (entry.seq) lastLogSeq = entry.seq;
        appendCmdLine(entry.time || "--:--:--", entry.tag || "LOG", entry.message || "", entry.level || "info");
        if (String(entry.tag || "").toUpperCase() === "XT-EXT" && typeof window._xtPollIdmQueueNow === "function") {
          window._xtPollIdmQueueNow();
        }
        if (String(entry.tag || "").toUpperCase() === "FILE-DM" && typeof window._xtPollFileDmNow === "function") {
          window._xtPollFileDmNow();
        }
        if (String(entry.tag || "").toUpperCase() === "TORRENT" && typeof window._xtPollTorrentNow === "function") {
          window._xtPollTorrentNow();
        }
      } catch {}
    };
    es.onerror = () => {
      es.close();
      setTimeout(connectLogStream, 3000);
    };
  }
  connectLogStream();

  // =========================================================================
  // TAB 1: YouTube / X Downloader
  // =========================================================================
  const HISTORY_KEY = "xt_downloader_history_v1";
  const MAX_HISTORY = 10;

  const urlInput = document.getElementById("url-input");
  const clearBtn = document.getElementById("clear-btn");
  const pasteBtn = document.getElementById("paste-btn");
  const analyzeBtn = document.getElementById("analyze-btn");
  const alertBox = document.getElementById("alert-box");

  const previewCard = document.getElementById("preview-card");
  const mediaThumb = document.getElementById("media-thumb");
  const mediaDuration = document.getElementById("media-duration");
  const mediaPlatform = document.getElementById("media-platform");
  const mediaTitle = document.getElementById("media-title");
  const mediaUploader = document.getElementById("media-uploader");

  const modeMp4Btn = document.getElementById("mode-mp4");
  const modeMp3Btn = document.getElementById("mode-mp3");
  const qualityLabel = document.getElementById("quality-label");
  const qualitySelect = document.getElementById("quality-select");
  const downloadBtn = document.getElementById("download-btn");

  const progressSection = document.getElementById("progress-section");
  const progressMessage = document.getElementById("progress-message");
  const progressPercent = document.getElementById("progress-percent");
  const progressFill = document.getElementById("progress-fill");
  const progressSpeed = document.getElementById("progress-speed");
  const progressEta = document.getElementById("progress-eta");

  const historyCard = document.getElementById("history-card");
  const historyList = document.getElementById("history-list");
  const clearHistoryBtn = document.getElementById("clear-history-btn");

  let currentMedia = null;
  let currentMode = "mp4";
  let dlPollTimer = null;

  function updateClearBtn() {
    clearBtn.classList.toggle("hidden", !urlInput.value.trim());
  }

  function renderQualityOptions() {
    if (!currentMedia) return;
    qualitySelect.innerHTML = "";
    if (currentMode === "mp4") {
      qualityLabel.textContent = "คุณภาพวิดีโอ (MP4)";
      const list = currentMedia.video_qualities || [
        { id: "best", label: "ดีที่สุดอัตโนมัติ (Best)", filesize: null },
      ];
      list.forEach((q) => {
        const opt = document.createElement("option");
        opt.value = q.id;
        opt.textContent = q.filesize ? `${q.label} — ประมาณ ${q.filesize}` : q.label;
        qualitySelect.appendChild(opt);
      });
    } else {
      qualityLabel.textContent = "คุณภาพเสียง (MP3)";
      const list = currentMedia.audio_qualities || [
        { id: "320", label: "320 kbps (สูงสุด)" },
        { id: "256", label: "256 kbps (สูง)" },
        { id: "192", label: "192 kbps (มาตรฐาน)" },
        { id: "128", label: "128 kbps (ไฟล์เล็ก)" },
      ];
      list.forEach((q) => {
        const opt = document.createElement("option");
        opt.value = q.id;
        opt.textContent = q.label;
        qualitySelect.appendChild(opt);
      });
    }
  }

  function switchMode(mode) {
    currentMode = mode;
    const isMp4 = mode === "mp4";
    modeMp4Btn.classList.toggle("active", isMp4);
    modeMp4Btn.setAttribute("aria-selected", String(isMp4));
    modeMp3Btn.classList.toggle("active", !isMp4);
    modeMp3Btn.setAttribute("aria-selected", String(!isMp4));
    renderQualityOptions();
  }

  function resetDlProgress() {
    if (dlPollTimer) {
      clearInterval(dlPollTimer);
      dlPollTimer = null;
    }
    progressSection.classList.add("hidden");
    progressFill.style.width = "0%";
    progressFill.classList.remove("done");
    progressPercent.textContent = "0%";
    progressMessage.textContent = "";
    progressSpeed.textContent = "";
    progressEta.textContent = "";
  }

  function loadHistory() {
    try {
      const raw = localStorage.getItem(HISTORY_KEY);
      return raw ? JSON.parse(raw) : [];
    } catch {
      return [];
    }
  }

  function saveHistoryItem(item) {
    const items = loadHistory();
    items.unshift(item);
    try {
      localStorage.setItem(HISTORY_KEY, JSON.stringify(items.slice(0, MAX_HISTORY)));
    } catch {}
    renderHistory();
  }

  function getPlatformDisplayName(platformKey, labelFromApi) {
    if (labelFromApi) return labelFromApi;
    const map = {
      youtube: "YouTube",
      x: "X / Twitter",
      facebook: "Facebook",
      facebook_reel: "Facebook Reel",
      instagram: "Instagram",
      instagram_reel: "Instagram Reel",
      tiktok: "TikTok",
      web: "Web Video",
    };
    return map[platformKey] || "Video";
  }

  function renderHistory() {
    const items = loadHistory();
    if (!items.length) {
      historyCard.classList.add("hidden");
      historyList.innerHTML = "";
      return;
    }
    historyCard.classList.remove("hidden");
    historyList.innerHTML = "";
    items.forEach((item) => {
      const li = document.createElement("li");
      li.className = "history-item";
      const info = document.createElement("div");
      info.className = "history-info";
      const title = document.createElement("div");
      title.className = "history-title";
      title.textContent = item.title;
      const sub = document.createElement("div");
      sub.className = "history-sub";
      const platformLabel = getPlatformDisplayName(item.platform, item.platformLabel);
      sub.textContent = `${platformLabel} • ${item.mode.toUpperCase()} (${item.qualityLabel}) • ${item.time}`;
      info.appendChild(title);
      info.appendChild(sub);

      const reloadBtn = document.createElement("button");
      reloadBtn.type = "button";
      reloadBtn.className = "btn btn-primary history-reload-btn";
      reloadBtn.textContent = "โหลดซ้ำ";
      reloadBtn.addEventListener("click", () => {
        urlInput.value = item.url;
        updateClearBtn();
        analyzeUrl();
        window.scrollTo({ top: 0, behavior: "smooth" });
      });

      li.appendChild(info);
      li.appendChild(reloadBtn);
      historyList.appendChild(li);
    });
  }

  async function analyzeUrl(allowGeneric = false) {
    const url = urlInput.value.trim();
    if (!url) {
      setAlertBox(alertBox, "กรุณาวางลิงก์ YouTube, X, Facebook, Instagram หรือ TikTok ก่อนตรวจสอบ");
      urlInput.focus();
      return;
    }
    setAlertBox(alertBox, "");
    resetDlProgress();
    setButtonLoading(analyzeBtn, true, "กำลังตรวจสอบ...", "ตรวจสอบลิงก์");

    try {
      const res = await fetch("/api/info", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, allow_generic: allowGeneric }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "ไม่สามารถตรวจสอบลิงก์นี้ได้");

      currentMedia = data;
      currentMedia._allowGeneric = allowGeneric;
      mediaThumb.src = data.thumbnail || "";
      mediaThumb.alt = data.title || "ภาพปกวิดีโอ";
      mediaDuration.textContent = data.duration_str || "--:--";
      mediaPlatform.textContent = getPlatformDisplayName(data.platform, data.platform_label);
      mediaTitle.textContent = data.title || "Untitled";
      mediaUploader.textContent = data.uploader ? `โดย ${data.uploader}` : "";

      switchMode("mp4");
      previewCard.classList.remove("hidden");
    } catch (err) {
      previewCard.classList.add("hidden");
      currentMedia = null;
      setAlertBox(alertBox, err.message || "เกิดข้อผิดพลาดในการเชื่อมต่อกับเซิร์ฟเวอร์");
    } finally {
      setButtonLoading(analyzeBtn, false, "กำลังตรวจสอบ...", "ตรวจสอบลิงก์");
    }
  }

  async function startDownload() {
    if (!currentMedia) return;
    setAlertBox(alertBox, "");
    resetDlProgress();
    progressSection.classList.remove("hidden");
    progressMessage.textContent = "กำลังเริ่มการดาวน์โหลด...";

    const selectedQuality = qualitySelect.value;
    const selectedQualityLabel =
      qualitySelect.options[qualitySelect.selectedIndex]?.textContent || selectedQuality;

    setButtonLoading(downloadBtn, true, "กำลังดาวน์โหลด...", "ดาวน์โหลดลงเครื่อง");
    analyzeBtn.disabled = true;

    try {
      const targetUrl = currentMedia.webpage_url || urlInput.value.trim();
      const res = await fetch("/api/ext/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: targetUrl,
          title: currentMedia.title || "",
          mode: currentMode,
          quality: selectedQuality,
          kind: "page",
          duration_str: currentMedia.duration_str || "",
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "ไม่สามารถเริ่มดาวน์โหลดได้");

      const taskId = data.task_id;
      if (typeof window._xtPollIdmQueueNow === "function") {
        window._xtPollIdmQueueNow();
      }
      dlPollTimer = setInterval(async () => {
        try {
          const pr = await fetch(`/api/downloads/popup-task/media/${encodeURIComponent(taskId)}`, { cache: "no-store" });
          const pd = await pr.json();
          if (!pr.ok) throw new Error(pd.detail || "ไม่พบสถานะงานดาวน์โหลด");

          const pct = Math.min(100, Math.max(0, Number(pd.progress || 0)));
          progressFill.style.width = `${pct}%`;
          progressPercent.textContent = `${pct.toFixed(1)}%`;
          progressMessage.textContent = pd.message || "กำลังดำเนินการ...";
          progressSpeed.textContent = pd.speed ? `ความเร็ว: ${pd.speed}` : "";
          progressEta.textContent = pd.eta ? `เหลือเวลา: ${pd.eta}` : "";

          if (pd.status === "completed") {
            clearInterval(dlPollTimer);
            dlPollTimer = null;
            progressFill.classList.add("done");
            progressPercent.textContent = "100%";
            progressMessage.textContent = `ดาวน์โหลดเสร็จสมบูรณ์! บันทึกที่ ${pd.filename || pd.save_dir || ""}`;

            const timeStr = new Date().toLocaleTimeString("th-TH", {
              hour: "2-digit",
              minute: "2-digit",
            });
            saveHistoryItem({
              title: currentMedia.title,
              url: targetUrl,
              platform: currentMedia.platform,
              platformLabel: getPlatformDisplayName(currentMedia.platform, currentMedia.platform_label),
              mode: currentMode,
              qualityLabel: selectedQualityLabel.split(" — ")[0],
              time: timeStr,
            });

            setButtonLoading(downloadBtn, false, "กำลังดาวน์โหลด...", "ดาวน์โหลดลงเครื่อง");
            analyzeBtn.disabled = false;
            if (typeof window._xtPollIdmQueueNow === "function") {
              window._xtPollIdmQueueNow();
            }
          } else if (pd.status === "cancelled") {
            clearInterval(dlPollTimer);
            dlPollTimer = null;
            progressMessage.textContent = "ยกเลิกการดาวน์โหลดแล้ว";
            setButtonLoading(downloadBtn, false, "กำลังดาวน์โหลด...", "ดาวน์โหลดลงเครื่อง");
            analyzeBtn.disabled = false;
          } else if (pd.status === "error") {
            clearInterval(dlPollTimer);
            dlPollTimer = null;
            setAlertBox(alertBox, pd.error || "ดาวน์โหลดไม่สำเร็จ กรุณาลองใหม่อีกครั้ง");
            setButtonLoading(downloadBtn, false, "กำลังดาวน์โหลด...", "ดาวน์โหลดลงเครื่อง");
            analyzeBtn.disabled = false;
          }
        } catch (err) {
          clearInterval(dlPollTimer);
          dlPollTimer = null;
          setAlertBox(alertBox, err.message || "ขาดการเชื่อมต่อกับเซิร์ฟเวอร์");
          setButtonLoading(downloadBtn, false, "กำลังดาวน์โหลด...", "ดาวน์โหลดลงเครื่อง");
          analyzeBtn.disabled = false;
        }
      }, 500);
    } catch (err) {
      setAlertBox(alertBox, err.message || "เกิดข้อผิดพลาดในการดาวน์โหลด");
      resetDlProgress();
      setButtonLoading(downloadBtn, false, "กำลังดาวน์โหลด...", "ดาวน์โหลดลงเครื่อง");
      analyzeBtn.disabled = false;
    }
  }

  urlInput.addEventListener("input", updateClearBtn);
  urlInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      analyzeUrl();
    }
  });
  clearBtn.addEventListener("click", () => {
    urlInput.value = "";
    updateClearBtn();
    setAlertBox(alertBox, "");
    previewCard.classList.add("hidden");
    currentMedia = null;
    resetDlProgress();
    urlInput.focus();
  });
  pasteBtn.addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        urlInput.value = text.trim();
        updateClearBtn();
        setAlertBox(alertBox, "");
      }
    } catch {
      setAlertBox(alertBox, "ไม่สามารถอ่านคลิปบอร์ดได้ กรุณากด Ctrl+V เพื่อวางลิงก์");
    }
  });
  analyzeBtn.addEventListener("click", () => analyzeUrl(false));
  modeMp4Btn.addEventListener("click", () => switchMode("mp4"));
  modeMp3Btn.addEventListener("click", () => switchMode("mp3"));
  downloadBtn.addEventListener("click", startDownload);
  clearHistoryBtn.addEventListener("click", () => {
    localStorage.removeItem(HISTORY_KEY);
    renderHistory();
  });
  updateClearBtn();
  renderHistory();

  // Cookies upload / clear (optional for login-gated Instagram / Facebook videos)
  const cookiesFileInput = document.getElementById("cookies-file-input");
  const cookiesUploadBtn = document.getElementById("cookies-upload-btn");
  const cookiesClearBtn = document.getElementById("cookies-clear-btn");

  function refreshCookiesStatus() {
    if (!cookiesUploadBtn) return;
    fetch("/api/cookies/status")
      .then((r) => r.json())
      .then((d) => {
        if (d.has_cookies) {
          cookiesUploadBtn.textContent = "🍪 มี cookies.txt พร้อมใช้แล้ว (คลิกเปลี่ยน)";
          cookiesUploadBtn.style.color = "#86efac";
          if (cookiesClearBtn) cookiesClearBtn.classList.remove("hidden");
        } else {
          cookiesUploadBtn.textContent = "🍪 แนบ cookies.txt (ถ้าคลิปต้องล็อกอิน)";
          cookiesUploadBtn.style.color = "";
          if (cookiesClearBtn) cookiesClearBtn.classList.add("hidden");
        }
      })
      .catch(() => {});
  }

  if (cookiesUploadBtn && cookiesFileInput) {
    refreshCookiesStatus();
    cookiesUploadBtn.addEventListener("click", () => cookiesFileInput.click());
    cookiesFileInput.addEventListener("change", async () => {
      const f = cookiesFileInput.files && cookiesFileInput.files[0];
      if (!f) return;
      const fd = new FormData();
      fd.append("file", f);
      try {
        const res = await fetch("/api/cookies/upload", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "อัปโหลด cookies.txt ไม่สำเร็จ");
        setAlertBox(alertBox, "บันทึก cookies.txt เรียบร้อย พร้อมใช้โหลดคลิป IG / Facebook ที่ต้องล็อกอิน!", "success");
        refreshCookiesStatus();
      } catch (err) {
        setAlertBox(alertBox, err.message);
      } finally {
        cookiesFileInput.value = "";
      }
    });
  }
  if (cookiesClearBtn) {
    cookiesClearBtn.addEventListener("click", async () => {
      await fetch("/api/cookies", { method: "DELETE" });
      refreshCookiesStatus();
    });
  }

  // XT Downloader Extension Queue Panel & Live Install Checker
  const idmCountBadge = document.getElementById("idm-count-badge");
  const idmDirLabel = document.getElementById("idm-dir-label");
  const mediaThreadsSelect = document.getElementById("media-threads-select");
  const idmPickDirBtn = document.getElementById("idm-pick-dir-btn");
  const idmOpenDirBtn = document.getElementById("idm-open-dir-btn");
  const idmClearBtn = document.getElementById("idm-clear-btn");
  const idmQueueEmpty = document.getElementById("idm-queue-empty");
  const idmQueueList = document.getElementById("idm-queue-list");

  const extInstallBadge = document.getElementById("ext-install-badge");
  const extCheckBtn = document.getElementById("ext-check-btn");
  const extInstallBanner = document.getElementById("ext-install-banner");
  const extOpenWizardBtn = document.getElementById("ext-open-wizard-btn");
  const extReopenWizardBtn = document.getElementById("ext-reopen-wizard-btn");
  const extEmptyWizardLink = document.getElementById("ext-empty-wizard-link");

  const extModal = document.getElementById("ext-install-modal");
  const extModalClose = document.getElementById("ext-modal-close");
  const extModalStatus = document.getElementById("ext-modal-status");
  const extFolderPathInput = document.getElementById("ext-folder-path-input");
  const extCopyPathBtn = document.getElementById("ext-copy-path-btn");
  const extOpenExtDirBtn = document.getElementById("ext-open-ext-dir-btn");
  const extModalCheckBtn = document.getElementById("ext-modal-check-btn");

  let extInstalled = false;
  let extVersion = "";
  let extPingTimer = null;
  let extPingAnswered = false;

  const isDesktopWindow =
    Boolean(window.pywebview) || new URLSearchParams(window.location.search).get("desktop") === "1";

  function detectPageBrowser() {
    if (isDesktopWindow) return "desktop";
    const ua = navigator.userAgent || "";
    if (ua.includes("Firefox/")) return "firefox";
    if (ua.includes("Edg/")) return "edge";
    if (ua.includes("Chrome/")) return "chrome";
    return "other";
  }

  function formatBrowserLabel(code) {
    if (!code) return "";
    const map = { firefox: "Firefox", chrome: "Chrome", edge: "Edge" };
    return map[code.toLowerCase()] || code;
  }

  function applyExtensionStatusUI(installed, version = "", viaHeartbeatOnly = false, remoteBrowser = "") {
    extInstalled = installed;
    extVersion = version;
    const brLbl = formatBrowserLabel(remoteBrowser);
    if (extInstallBadge) {
      extInstallBadge.classList.remove("installed", "missing", "checking");
      if (installed) {
        extInstallBadge.classList.add("installed");
        extInstallBadge.textContent =
          isDesktopWindow && brLbl
            ? `● เชื่อมต่อแล้ว (${brLbl} • v${version || "1.3.2"})`
            : `● ติดตั้งแล้ว (v${version || "1.3.2"})`;
      } else {
        extInstallBadge.classList.add("missing");
        extInstallBadge.textContent = isDesktopWindow ? "● รอเชื่อมต่อ Extension" : "● ยังไม่ได้ติดตั้ง";
      }
    }
    if (extInstallBanner) {
      extInstallBanner.classList.toggle("hidden", installed);
    }
    if (extReopenWizardBtn) {
      extReopenWizardBtn.classList.toggle("hidden", !installed);
    }
    if (extModalStatus) {
      extModalStatus.classList.remove("installed", "missing", "checking");
      if (installed) {
        extModalStatus.classList.add("installed");
        if (isDesktopWindow && brLbl) {
          extModalStatus.textContent = `✅ เชื่อมต่อกับ XT Downloader Extension บน ${brLbl} (v${version || "1.3.2"}) เรียบร้อย พร้อมรับงานโหลด 8 เธรด!`;
        } else {
          extModalStatus.textContent = viaHeartbeatOnly
            ? `✅ ตรวจพบ XT Downloader Extension (v${version || "1.3.2"}) เชื่อมต่อแล้ว! (แนะนำเปิดแท็บ 'การกำหนดสิทธิ์และข้อมูล' ใน about:addons เพื่ออนุญาตให้จับวิดีโอบนทุกเว็บ)`
            : `✅ ตรวจพบ XT Downloader Extension (v${version || "1.3.2"}) บนเบราว์เซอร์นี้แล้ว พร้อมใช้งานทันที!`;
        }
      } else {
        extModalStatus.classList.add("missing");
        const isFirefox = detectPageBrowser() === "firefox";
        extModalStatus.textContent = isDesktopWindow
          ? "🧩 ติดตั้ง XT Downloader Extension ลงบน Firefox / Chrome / Edge แล้วเปิดเบราว์เซอร์ — หน้าต่างโปรแกรมนี้จะเชื่อมต่อให้อัตโนมัติทันที!"
          : isFirefox
          ? "🦊 ยังไม่พบสัญญาณจากส่วนขยาย — ให้ติดตั้งไฟล์ .XPI รุ่นใหม่แล้วคลิกแท็บ 'การกำหนดสิทธิ์และข้อมูล' ใน about:addons เพื่อเปิดสิทธิ์เข้าถึงเว็บไซต์ จากนั้นกดเช็กอีกครั้ง"
          : "⚠️ ยังไม่พบ XT Downloader Extension บนเบราว์เซอร์นี้ — ทำตาม 3 ขั้นตอนด้านล่างแล้วกดปุ่มเช็กได้เลย";
      }
    }
  }

  function checkExtensionInstalled(forceFresh = false) {
    if (forceFresh) {
      if (extInstallBadge) {
        extInstallBadge.classList.remove("installed", "missing");
        extInstallBadge.classList.add("checking");
        extInstallBadge.textContent = "● กำลังเช็ก...";
      }
      if (extModalStatus) {
        extModalStatus.classList.remove("installed", "missing");
        extModalStatus.classList.add("checking");
        extModalStatus.textContent = "● กำลังส่งสัญญาณตรวจเช็ก XT Downloader Extension...";
      }
      if (document.documentElement?.dataset?.xtExtensionInstalled) {
        delete document.documentElement.dataset.xtExtensionInstalled;
      }
    }
    if (extPingTimer) clearTimeout(extPingTimer);
    extPingAnswered = false;

    // On silent background check (e.g. window focus), trust existing DOM marker immediately
    const existingVer = !forceFresh && document.documentElement?.dataset?.xtExtensionInstalled;
    if (existingVer) {
      applyExtensionStatusUI(true, existingVer, false);
    }

    window.postMessage({ type: "XT_EXT_PING" }, "*");
    document.dispatchEvent(new CustomEvent("xt-ext-ping"));
    extPingTimer = setTimeout(async () => {
      if (extPingAnswered) return;
      const fallbackVer = document.documentElement?.dataset?.xtExtensionInstalled;
      if (fallbackVer) {
        applyExtensionStatusUI(true, fallbackVer, false);
        return;
      }
      // Fallback: check local server heartbeat from extension background script (cross-browser in Desktop App!)
      try {
        const res = await fetch("/api/ext/status");
        const st = await res.json();
        const pageBrowser = detectPageBrowser();
        if (st && st.connected && (isDesktopWindow || !st.browser || st.browser === pageBrowser)) {
          applyExtensionStatusUI(true, st.version || "1.3.2", true, st.browser || "");
          return;
        }
      } catch {}
      applyExtensionStatusUI(false, "", false);
    }, isDesktopWindow ? 120 : 600);
  }

  function handleExtPong(version) {
    extPingAnswered = true;
    if (extPingTimer) clearTimeout(extPingTimer);
    applyExtensionStatusUI(true, version || "1.1.0", false);
  }

  window.addEventListener("message", (event) => {
    if (event.origin !== location.origin || !event.data) return;
    if (event.data.type === "XT_EXT_PONG") {
      handleExtPong(event.data.version);
    }
  });

  document.addEventListener("xt-ext-pong", (event) => {
    const ver = typeof event.detail === "string" ? event.detail : document.documentElement?.dataset?.xtExtensionInstalled;
    handleExtPong(ver);
  });

  async function loadExtFolderInfo() {
    if (!extFolderPathInput) return;
    try {
      const res = await fetch("/api/ext/info");
      const data = await res.json();
      if (data && data.extension_dir) {
        extFolderPathInput.value = data.extension_dir;
      }
    } catch {
      extFolderPathInput.value = "ไม่พบข้อมูลโฟลเดอร์ extension";
    }
  }

  function openExtWizard() {
    if (!extModal) return;
    extModal.classList.remove("hidden");
    loadExtFolderInfo();
    checkExtensionInstalled(true);
  }

  function closeExtWizard() {
    if (!extModal) return;
    extModal.classList.add("hidden");
  }

  async function copyTextWithFeedback(text, btn, doneLabel = "✅ คัดลอกแล้ว!") {
    if (!text) return;
    const orig = btn.textContent;
    try {
      await navigator.clipboard.writeText(text);
      btn.textContent = doneLabel;
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
      btn.textContent = doneLabel;
    }
    setTimeout(() => {
      btn.textContent = orig;
    }, 1800);
  }

  if (extCheckBtn) {
    extCheckBtn.addEventListener("click", () => checkExtensionInstalled(true));
  }
  if (extOpenWizardBtn) {
    extOpenWizardBtn.addEventListener("click", openExtWizard);
  }
  if (extReopenWizardBtn) {
    extReopenWizardBtn.addEventListener("click", openExtWizard);
  }
  if (extEmptyWizardLink) {
    extEmptyWizardLink.addEventListener("click", openExtWizard);
  }
  if (extModalClose) {
    extModalClose.addEventListener("click", closeExtWizard);
  }
  if (extModal) {
    extModal.addEventListener("click", (e) => {
      if (e.target === extModal) closeExtWizard();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !extModal.classList.contains("hidden")) {
        closeExtWizard();
      }
    });
  }
  if (extCopyPathBtn && extFolderPathInput) {
    extCopyPathBtn.addEventListener("click", () => {
      copyTextWithFeedback(extFolderPathInput.value, extCopyPathBtn, "✅ คัดลอกพาธแล้ว!");
    });
  }
  if (extOpenExtDirBtn) {
    extOpenExtDirBtn.addEventListener("click", () => {
      fetch("/api/ext/open-ext-dir", { method: "POST" }).catch(() => {});
    });
  }
  if (extModalCheckBtn) {
    extModalCheckBtn.addEventListener("click", () => checkExtensionInstalled(true));
  }
  document.querySelectorAll(".ext-copy-url-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      copyTextWithFeedback(btn.dataset.copy || "", btn, `✅ คัดลอก ${btn.dataset.copy} แล้ว!`);
    });
  });

  // In Desktop WebView2 mode, save .ZIP / .XPI directly to the download folder to avoid WebView2 download manager network glitches
  document.querySelectorAll('a[href="/api/ext/download-zip"], a[href="/api/ext/download-xpi"]').forEach((link) => {
    link.addEventListener("click", async (e) => {
      if (!isDesktopWindow) return;
      e.preventDefault();
      const fmt = link.getAttribute("href").includes("xpi") ? "xpi" : "zip";
      const origText = link.textContent;
      link.textContent = "⏳ กำลังบันทึกไฟล์...";
      try {
        const res = await fetch(`/api/ext/save-package?fmt=${fmt}`, { method: "POST" });
        const data = await res.json();
        if (!res.ok || !data.ok) throw new Error(data.detail || "บันทึกไฟล์ไม่สำเร็จ");
        link.textContent = `✅ บันทึก ${data.filename} แล้ว!`;
      } catch (err) {
        link.textContent = "❌ บันทึกไม่สำเร็จ";
      }
      setTimeout(() => {
        link.textContent = origText;
      }, 2400);
    });
  });

  // Auto-check extension installation on page load & when user switches back to tab
  checkExtensionInstalled(false);
  window.addEventListener("focus", () => {
    checkExtensionInstalled(false);
    pollIdmQueue();
  });

  const idmDetailsOpenMap = new Map();
  let idmPollTimer = null;
  let idmPollInFlight = false;

  function formatCompactDate(ts) {
    if (!ts) return "—";
    try {
      const d = new Date(Number(ts) * 1000);
      const mon = d.toLocaleString("en-US", { month: "short" });
      const day = String(d.getDate()).padStart(2, "0");
      const hh = String(d.getHours()).padStart(2, "0");
      const mm = String(d.getMinutes()).padStart(2, "0");
      return `${mon} ${day} ${hh}:${mm}`;
    } catch {
      return "—";
    }
  }

  function renderIdmQueue(data) {
    if (!idmQueueList) return;
    if (idmDirLabel && data.download_dir) {
      idmDirLabel.textContent = data.download_dir;
    }
    if (mediaThreadsSelect && data.media_threads && document.activeElement !== mediaThreadsSelect) {
      mediaThreadsSelect.value = String(data.media_threads);
    }
    const tasks = data.tasks || [];
    if (idmCountBadge) {
      idmCountBadge.textContent = `${tasks.length} งาน`;
    }
    if (!tasks.length) {
      idmQueueEmpty.classList.remove("hidden");
      idmQueueList.classList.add("hidden");
      idmQueueList.innerHTML = "";
      scheduleNextIdmPoll(1200);
      return;
    }
    idmQueueEmpty.classList.add("hidden");
    idmQueueList.classList.remove("hidden");
    idmQueueList.classList.add("idm-compact-table");
    idmQueueList.innerHTML = "";

    // Compact IDM Table Header
    const headLi = document.createElement("li");
    headLi.className = "idm-tbl-head";
    headLi.innerHTML =
      '<span class="col-name">File Name</span>' +
      '<span class="col-size">Size</span>' +
      '<span class="col-status">Status</span>' +
      '<span class="col-rate">Transfer rate</span>' +
      '<span class="col-eta">Time left</span>' +
      '<span class="col-date">Date Added</span>' +
      '<span class="col-act">Actions</span>';
    idmQueueList.appendChild(headLi);

    let hasActive = false;

    tasks.forEach((t) => {
      const isActive = t.status === "queued" || t.status === "downloading" || t.status === "processing";
      if (isActive) hasActive = true;

      // Keep rows compact by default (user clicks ▾ to expand inline threads if needed)
      if (!idmDetailsOpenMap.has(t.task_id)) {
        idmDetailsOpenMap.set(t.task_id, false);
      }
      const isExpanded = Boolean(idmDetailsOpenMap.get(t.task_id));

      const li = document.createElement("li");
      li.className = `idm-compact-row ${isActive ? "idm-item-active" : ""}`;

      const row = document.createElement("div");
      row.className = "idm-row-grid";

      const openPopupForTask = async () => {
        try {
          const r = await fetch(`/api/downloads/open-popup/media/${encodeURIComponent(t.task_id)}`, { method: "POST" });
          const d = await r.json().catch(() => ({}));
          if (!d.opened) {
            window.open(
              `/download-popup?source=media&task_id=${encodeURIComponent(t.task_id)}`,
              `xt_pop_media_${t.task_id}`,
              "width=550,height=535,resizable=yes"
            );
          }
        } catch {}
      };

      // Double-click row: open folder if done, or open detached IDM window if active/paused
      row.addEventListener("dblclick", () => {
        if (t.status === "completed") {
          fetch(`/api/ext/open-file/${t.task_id}`, { method: "POST" }).catch(() => {});
        } else if (isActive || t.status === "paused") {
          openPopupForTask();
        }
      });

      // 1. File Name
      const nameCell = document.createElement("div");
      nameCell.className = "idm-cell-name";
      const displayTitle = t.filename || t.title || "media";
      nameCell.title = t.error ? `${displayTitle}\n❌ ${t.error}` : `${displayTitle}\n${t.url || ""}`;
      const ico = document.createElement("span");
      ico.className = "idm-cell-ico";
      ico.textContent = (t.mode || "").toLowerCase() === "mp3" ? "🎵" : "🎬";
      const fnameSpan = document.createElement("span");
      fnameSpan.className = "idm-cell-fname";
      fnameSpan.textContent = displayTitle;
      nameCell.appendChild(ico);
      nameCell.appendChild(fnameSpan);

      // 2. Size
      const sizeCell = document.createElement("div");
      sizeCell.className = "idm-cell-size";
      sizeCell.textContent = t.total_str || (t.downloaded_str && t.downloaded_str !== "0 B" ? t.downloaded_str : "—");

      // 3. Status (Compact inline bar while downloading, clean text when Complete/Paused/Error)
      const pctVal = Math.min(100, Math.max(0, Number(t.progress || 0)));
      const statusCell = document.createElement("div");
      statusCell.className = "idm-cell-status";
      if (t.status === "completed") {
        statusCell.innerHTML = '<span class="idm-st-complete">Complete</span>';
      } else if (t.status === "error") {
        statusCell.innerHTML = '<span class="idm-st-error">Error</span>';
        statusCell.title = t.error || "ดาวน์โหลดไม่สำเร็จ";
      } else if (t.status === "cancelled") {
        statusCell.innerHTML = '<span class="idm-st-cancelled">Cancelled</span>';
      } else {
        const bar = document.createElement("div");
        bar.className = "idm-inline-bar";
        const barFill = document.createElement("div");
        barFill.className = `idm-inline-fill ${t.status === "paused" ? "paused" : ""}`;
        barFill.style.width = `${pctVal}%`;
        bar.appendChild(barFill);
        const txt = document.createElement("span");
        txt.className = t.status === "paused" ? "idm-st-paused" : "idm-st-active";
        txt.textContent =
          t.status === "paused"
            ? `${pctVal.toFixed(0)}% ⏸`
            : t.status === "processing"
            ? "99%"
            : `${pctVal.toFixed(1)}%`;
        statusCell.appendChild(bar);
        statusCell.appendChild(txt);
      }

      // 4. Transfer rate
      const rateCell = document.createElement("div");
      rateCell.className = "idm-cell-rate";
      rateCell.textContent = isActive && t.speed ? t.speed : "—";

      // 5. Time left
      const etaCell = document.createElement("div");
      etaCell.className = "idm-cell-eta";
      etaCell.textContent = isActive && t.eta ? t.eta : "—";

      // 6. Date Added
      const dateCell = document.createElement("div");
      dateCell.className = "idm-cell-date";
      dateCell.textContent = formatCompactDate(t.created_at);

      // 7. Compact Actions
      const actCell = document.createElement("div");
      actCell.className = "idm-cell-actions";

      if (isActive || t.status === "paused") {
        const popBtn = document.createElement("button");
        popBtn.type = "button";
        popBtn.className = "idm-row-btn";
        popBtn.title = "เปิดหน้าต่างดาวน์โหลดแยกแบบ IDM";
        popBtn.textContent = "🪟";
        popBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          openPopupForTask();
        });
        actCell.appendChild(popBtn);
      }

      if (t.status === "queued" || t.status === "downloading") {
        const pauseBtn = document.createElement("button");
        pauseBtn.type = "button";
        pauseBtn.className = "idm-row-btn warn";
        pauseBtn.title = "หยุดชั่วคราว";
        pauseBtn.textContent = "⏸";
        pauseBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          fetch(`/api/ext/pause/${t.task_id}`, { method: "POST" }).then(pollIdmQueue);
        });
        actCell.appendChild(pauseBtn);
      } else if (t.status === "paused" || t.status === "error") {
        const resumeBtn = document.createElement("button");
        resumeBtn.type = "button";
        resumeBtn.className = "idm-row-btn ok";
        resumeBtn.title = "โหลดต่อ";
        resumeBtn.textContent = "▶";
        resumeBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          fetch(`/api/ext/resume/${t.task_id}`, { method: "POST" }).then(pollIdmQueue);
        });
        actCell.appendChild(resumeBtn);
      } else if (t.status === "completed") {
        const openBtn = document.createElement("button");
        openBtn.type = "button";
        openBtn.className = "idm-row-btn ok";
        openBtn.title = "เปิดโฟลเดอร์ชี้ไฟล์";
        openBtn.textContent = "📂";
        openBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          fetch(`/api/ext/open-file/${t.task_id}`, { method: "POST" }).catch(() => {});
        });
        actCell.appendChild(openBtn);
      }

      if (!isActive) {
        const restartBtn = document.createElement("button");
        restartBtn.type = "button";
        restartBtn.className = "idm-row-btn";
        restartBtn.title = "โหลดใหม่ตั้งแต่ 0%";
        restartBtn.textContent = "🔄";
        restartBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          fetch(`/api/ext/restart/${t.task_id}`, { method: "POST" }).then(pollIdmQueue);
        });
        actCell.appendChild(restartBtn);
      }

      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "idm-row-btn";
      toggleBtn.title = isExpanded ? "ซ่อนรายละเอียดเธรด" : "กางดูรายละเอียดเธรด";
      toggleBtn.textContent = isExpanded ? "▴" : "▾";
      toggleBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        idmDetailsOpenMap.set(t.task_id, !isExpanded);
        renderIdmQueue(data);
      });
      actCell.appendChild(toggleBtn);

      if (isActive || t.status === "paused") {
        const cancelBtn = document.createElement("button");
        cancelBtn.type = "button";
        cancelBtn.className = "idm-row-btn danger";
        cancelBtn.title = "ยกเลิกการดาวน์โหลด";
        cancelBtn.textContent = "✕";
        cancelBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          fetch(`/api/ext/cancel/${t.task_id}`, { method: "POST" }).then(pollIdmQueue);
        });
        actCell.appendChild(cancelBtn);
      }

      row.appendChild(nameCell);
      row.appendChild(sizeCell);
      row.appendChild(statusCell);
      row.appendChild(rateCell);
      row.appendChild(etaCell);
      row.appendChild(dateCell);
      row.appendChild(actCell);
      li.appendChild(row);

      // Optional expandable inline thread details when user clicks ▾
      if (isExpanded && !t.error) {
        const detailsWrap = document.createElement("div");
        detailsWrap.className = "idm-details-panel";

        const statusGrid = document.createElement("div");
        statusGrid.className = "idm-status-grid";

        const statusRows = [
          ["Status", t.status === "completed" ? "เสร็จสมบูรณ์ ✓" : t.status === "processing" ? "กำลังรวมไฟล์..." : "Receiving data..."],
          ...(t.duration_str ? [["Duration", t.duration_str]] : []),
          ["Downloaded", t.total_str ? `${t.downloaded_str || "0 B"} / ${t.total_str} (${pctVal.toFixed(1)} %)` : `${t.downloaded_str || "0 B"} (${pctVal.toFixed(1)} %)`],
          ["Transfer rate", t.speed || (t.status === "completed" ? "เสร็จสิ้น" : "กำลังคำนวณ...")],
          ["Time left", t.eta || (t.status === "completed" ? "00:00" : "—")],
          ["Resume", t.resume_capable === false ? "No" : "Yes"],
        ];

        statusRows.forEach(([k, v]) => {
          const cell = document.createElement("div");
          cell.className = "idm-stat-cell";
          const kSpan = document.createElement("span");
          kSpan.className = "idm-stat-k";
          kSpan.textContent = k;
          const vSpan = document.createElement("span");
          vSpan.className = "idm-stat-v";
          vSpan.textContent = v;
          cell.appendChild(kSpan);
          cell.appendChild(vSpan);
          statusGrid.appendChild(cell);
        });
        detailsWrap.appendChild(statusGrid);

        const segs = Array.isArray(t.segments) && t.segments.length ? t.segments : [];
        if (segs.length > 0) {
          const segHeader = document.createElement("div");
          segHeader.className = "idm-seg-label";
          segHeader.textContent = `ตำแหน่งเริ่มต้นและความคืบหน้าแยกตามการเชื่อมต่อ (${segs.length} Connections)`;
          detailsWrap.appendChild(segHeader);

          const segTrack = document.createElement("div");
          segTrack.className = segs.length > 12 ? "filedm-seg-track-36" : "idm-seg-track";
          segs.forEach((s) => {
            const slot = document.createElement("div");
            slot.className = "idm-seg-slot";
            slot.style.width = `${s.span_pct || 100 / segs.length}%`;
            slot.title = `Connection #${s.id}: ${s.downloaded_str || "0 B"} (${Number(s.fill_pct || 0).toFixed(0)}%) — ${s.status || ""}`;

            const sFill = document.createElement("div");
            const sPct = Math.min(100, Math.max(0, Number(s.fill_pct || 0)));
            const isSegDone = sPct >= 99.5 || t.status === "completed";
            sFill.className = `idm-seg-fill ${isSegDone ? "done" : sPct > 0 ? "active" : ""}`;
            sFill.style.width = `${t.status === "completed" ? 100 : sPct}%`;
            slot.appendChild(sFill);
            segTrack.appendChild(slot);
          });
          detailsWrap.appendChild(segTrack);

          const tbl = document.createElement("div");
          tbl.className = "idm-conn-table";

          const thead = document.createElement("div");
          thead.className = "idm-conn-row idm-conn-head";
          thead.innerHTML = "<span>N.</span><span>Downloaded</span><span>Info</span>";
          tbl.appendChild(thead);

          segs.forEach((s) => {
            const cRow = document.createElement("div");
            cRow.className = "idm-conn-row";
            const c1 = document.createElement("span");
            c1.className = "idm-conn-num";
            c1.textContent = String(s.id);
            const c2 = document.createElement("span");
            c2.className = "idm-conn-dl";
            c2.textContent = s.downloaded_str || "0 B";
            const c3 = document.createElement("span");
            const stText = t.status === "completed" ? "Completed ✓" : s.status || "Connecting...";
            c3.className = `idm-conn-info ${stText.includes("Completed") ? "ok" : stText.includes("Receiving") ? "rx" : ""}`;
            c3.textContent = stText;
            cRow.appendChild(c1);
            cRow.appendChild(c2);
            cRow.appendChild(c3);
            tbl.appendChild(cRow);
          });
          detailsWrap.appendChild(tbl);
        }

        li.appendChild(detailsWrap);
      }

      idmQueueList.appendChild(li);
    });

    // Adaptive polling: 500ms while downloading so IDM bars animate smoothly, 1500ms when idle
    scheduleNextIdmPoll(hasActive ? 500 : 1500);
  }

  function scheduleNextIdmPoll(delayMs) {
    if (idmPollTimer) clearTimeout(idmPollTimer);
    idmPollTimer = setTimeout(pollIdmQueue, delayMs);
  }

  function pollIdmQueue() {
    if (!idmQueueList || idmPollInFlight) return;
    idmPollInFlight = true;
    fetch("/api/ext/queue", { cache: "no-store" })
      .then((r) => r.json())
      .then((data) => {
        idmPollInFlight = false;
        renderIdmQueue(data);
      })
      .catch(() => {
        idmPollInFlight = false;
        scheduleNextIdmPoll(1500);
      });
  }
  window._xtPollIdmQueueNow = pollIdmQueue;

  if (idmQueueList) {
    pollIdmQueue();
  }
  if (mediaThreadsSelect) {
    mediaThreadsSelect.addEventListener("change", () => {
      const threads = parseInt(mediaThreadsSelect.value, 10) || 8;
      fetch("/api/ext/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ media_threads: threads }),
      }).catch(() => {});
    });
  }
  if (idmPickDirBtn) {
    idmPickDirBtn.addEventListener("click", async () => {
      const res = await fetch("/api/ext/pick-dir", { method: "POST" });
      const data = await res.json();
      if (data.download_dir && idmDirLabel) idmDirLabel.textContent = data.download_dir;
    });
  }
  if (idmOpenDirBtn) {
    idmOpenDirBtn.addEventListener("click", () => {
      fetch("/api/ext/open-dir", { method: "POST" }).catch(() => {});
    });
  }
  if (idmClearBtn) {
    idmClearBtn.addEventListener("click", async () => {
      await fetch("/api/ext/clear", { method: "POST" });
      pollIdmQueue();
    });
  }

  // Auto-analyze if opened from Browser Extension with ?url=...
  const urlParam = new URLSearchParams(window.location.search).get("url");
  if (urlParam) {
    urlInput.value = urlParam;
    updateClearBtn();
    analyzeUrl(true);
  }

  // =========================================================================
  // TAB 2: AI Stem Separation (Demucs v4)
  // =========================================================================
  const stemDropzone = document.getElementById("stem-dropzone");
  const stemFileInput = document.getElementById("stem-file-input");
  const stemFileInfo = document.getElementById("stem-file-info");
  const stemModelSelect = document.getElementById("stem-model-select");
  const stemFormatSelect = document.getElementById("stem-format-select");
  const stemStartBtn = document.getElementById("stem-start-btn");
  const stemAlert = document.getElementById("stem-alert");

  const stemProgressSection = document.getElementById("stem-progress-section");
  const stemProgressMessage = document.getElementById("stem-progress-message");
  const stemProgressPercent = document.getElementById("stem-progress-percent");
  const stemProgressFill = document.getElementById("stem-progress-fill");

  const stemResultsCard = document.getElementById("stem-results-card");
  const stemResultsSub = document.getElementById("stem-results-sub");
  const stemZipBtn = document.getElementById("stem-zip-btn");
  const stemList = document.getElementById("stem-list");

  let selectedStemFile = null;
  let stemPollTimer = null;

  wireDropzone(stemDropzone, stemFileInput, (file) => {
    selectedStemFile = file;
    stemFileInfo.textContent = `${file.name} (${formatFileSize(file.size)})`;
    stemFileInfo.classList.remove("hidden");
    stemStartBtn.disabled = false;
    setAlertBox(stemAlert, "");
  });

  function resetStemProgress() {
    if (stemPollTimer) {
      clearInterval(stemPollTimer);
      stemPollTimer = null;
    }
    stemProgressSection.classList.add("hidden");
    stemProgressFill.style.width = "0%";
    stemProgressFill.classList.remove("done");
    stemProgressPercent.textContent = "0%";
    stemProgressMessage.textContent = "";
  }

  function renderStemResults(taskId, stems, deviceLabel) {
    stemResultsCard.classList.remove("hidden");
    stemResultsSub.textContent = `แยกเสร็จทั้งหมด ${stems.length} แทร็ก • ประมวลผลด้วย ${deviceLabel}`;
    stemZipBtn.href = `/api/stems/zip/${taskId}`;
    stemList.innerHTML = "";

    stems.forEach((stem) => {
      const row = document.createElement("div");
      row.className = "stem-item";

      const meta = document.createElement("div");
      const title = document.createElement("div");
      title.className = "stem-meta-title";
      title.textContent = stem.label;
      const sub = document.createElement("div");
      sub.className = "stem-meta-sub";
      sub.textContent = `${stem.format.toUpperCase()} • ${stem.size_mb} MB`;
      meta.appendChild(title);
      meta.appendChild(sub);

      const audio = document.createElement("audio");
      audio.className = "audio-player";
      audio.controls = true;
      audio.preload = "none";
      audio.src = `/api/stems/audio/${taskId}/${stem.name}`;

      const dl = document.createElement("a");
      dl.className = "btn btn-primary btn-sm";
      dl.href = `/api/stems/audio/${taskId}/${stem.name}?download=1`;
      dl.download = stem.filename;
      dl.textContent = "ดาวน์โหลด";

      row.appendChild(meta);
      row.appendChild(audio);
      row.appendChild(dl);
      stemList.appendChild(row);
    });
  }

  stemStartBtn.addEventListener("click", async () => {
    if (!selectedStemFile) return;

    setAlertBox(stemAlert, "");
    resetStemProgress();
    stemResultsCard.classList.add("hidden");
    stemProgressSection.classList.remove("hidden");
    stemProgressMessage.textContent = "กำลังอัปโหลดไฟล์เพลงไปยังเซิร์ฟเวอร์...";

    setButtonLoading(stemStartBtn, true, "กำลังถอดเสียงเพลง...", "เริ่มถอดเสียงเพลง");

    try {
      const formData = new FormData();
      formData.append("file", selectedStemFile);
      formData.append("model_mode", stemModelSelect.value);
      formData.append("output_format", stemFormatSelect.value);

      const res = await fetch("/api/stems/separate", {
        method: "POST",
        body: formData,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "ไม่สามารถเริ่มถอดเสียงเพลงได้");

      const taskId = data.task_id;
      stemPollTimer = setInterval(async () => {
        try {
          const pr = await fetch(`/api/stems/progress/${taskId}`);
          const pd = await pr.json();
          if (!pr.ok) throw new Error(pd.detail || "ไม่พบสถานะงานถอดเสียง");

          const pct = Math.min(100, Math.max(0, Number(pd.progress || 0)));
          stemProgressFill.style.width = `${pct}%`;
          stemProgressPercent.textContent = `${pct.toFixed(0)}%`;
          stemProgressMessage.textContent = pd.message || "กำลังประมวลผล...";

          if (pd.status === "completed") {
            clearInterval(stemPollTimer);
            stemPollTimer = null;
            stemProgressFill.classList.add("done");
            renderStemResults(taskId, pd.stems || [], pd.device || "AI");
            setButtonLoading(stemStartBtn, false, "กำลังถอดเสียงเพลง...", "เริ่มถอดเสียงเพลง");
          } else if (pd.status === "error") {
            clearInterval(stemPollTimer);
            stemPollTimer = null;
            setAlertBox(stemAlert, pd.error || "ถอดเสียงเพลงไม่สำเร็จ");
            setButtonLoading(stemStartBtn, false, "กำลังถอดเสียงเพลง...", "เริ่มถอดเสียงเพลง");
          }
        } catch (err) {
          clearInterval(stemPollTimer);
          stemPollTimer = null;
          setAlertBox(stemAlert, err.message || "ขาดการเชื่อมต่อกับเซิร์ฟเวอร์");
          setButtonLoading(stemStartBtn, false, "กำลังถอดเสียงเพลง...", "เริ่มถอดเสียงเพลง");
        }
      }, 800);
    } catch (err) {
      setAlertBox(stemAlert, err.message || "อัปโหลดไฟล์ไม่สำเร็จ");
      resetStemProgress();
      setButtonLoading(stemStartBtn, false, "กำลังถอดเสียงเพลง...", "เริ่มถอดเสียงเพลง");
    }
  });

  // =========================================================================
  // TAB 3: Video to MP3 Converter
  // =========================================================================
  const convDropzone = document.getElementById("conv-dropzone");
  const convFileInput = document.getElementById("conv-file-input");
  const convFileInfo = document.getElementById("conv-file-info");
  const convBitrateSelect = document.getElementById("conv-bitrate-select");
  const convStartBtn = document.getElementById("conv-start-btn");
  const convAlert = document.getElementById("conv-alert");

  const convProgressSection = document.getElementById("conv-progress-section");
  const convProgressMessage = document.getElementById("conv-progress-message");
  const convProgressPercent = document.getElementById("conv-progress-percent");
  const convProgressFill = document.getElementById("conv-progress-fill");

  const convResultBox = document.getElementById("conv-result-box");
  const convResultName = document.getElementById("conv-result-name");
  const convAudioPreview = document.getElementById("conv-audio-preview");
  const convDownloadBtn = document.getElementById("conv-download-btn");

  let selectedConvFile = null;
  let convPollTimer = null;
  let completedConvTaskId = null;
  let completedConvFilename = "";

  wireDropzone(convDropzone, convFileInput, (file) => {
    selectedConvFile = file;
    convFileInfo.textContent = `${file.name} (${formatFileSize(file.size)})`;
    convFileInfo.classList.remove("hidden");
    convStartBtn.disabled = false;
    setAlertBox(convAlert, "");
    convResultBox.classList.add("hidden");
  });

  function resetConvProgress() {
    if (convPollTimer) {
      clearInterval(convPollTimer);
      convPollTimer = null;
    }
    convProgressSection.classList.add("hidden");
    convProgressFill.style.width = "0%";
    convProgressFill.classList.remove("done");
    convProgressPercent.textContent = "0%";
    convProgressMessage.textContent = "";
  }

  convStartBtn.addEventListener("click", async () => {
    if (!selectedConvFile) return;

    setAlertBox(convAlert, "");
    resetConvProgress();
    convResultBox.classList.add("hidden");
    convProgressSection.classList.remove("hidden");
    convProgressMessage.textContent = "กำลังอัปโหลดไฟล์วิดีโอ...";

    setButtonLoading(convStartBtn, true, "กำลังแปลงเป็น MP3...", "แปลงเป็น MP3");

    try {
      const formData = new FormData();
      formData.append("file", selectedConvFile);
      formData.append("bitrate", convBitrateSelect.value);

      const res = await fetch("/api/convert/mp3", {
        method: "POST",
        body: formData,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "ไม่สามารถเริ่มแปลงไฟล์ได้");

      const taskId = data.task_id;
      convPollTimer = setInterval(async () => {
        try {
          const pr = await fetch(`/api/convert/progress/${taskId}`);
          const pd = await pr.json();
          if (!pr.ok) throw new Error(pd.detail || "ไม่พบสถานะงานแปลงไฟล์");

          const pct = Math.min(100, Math.max(0, Number(pd.progress || 0)));
          convProgressFill.style.width = `${pct}%`;
          convProgressPercent.textContent = `${pct.toFixed(0)}%`;
          convProgressMessage.textContent = pd.message || "กำลังแปลงไฟล์...";

          if (pd.status === "completed") {
            clearInterval(convPollTimer);
            convPollTimer = null;
            convProgressFill.classList.add("done");

            completedConvTaskId = taskId;
            completedConvFilename = pd.filename || "converted.mp3";
            convResultName.textContent = completedConvFilename;
            convAudioPreview.src = `/api/convert/file/${taskId}?preview=1`;
            convResultBox.classList.remove("hidden");

            setButtonLoading(convStartBtn, false, "กำลังแปลงเป็น MP3...", "แปลงเป็น MP3");
          } else if (pd.status === "error") {
            clearInterval(convPollTimer);
            convPollTimer = null;
            setAlertBox(convAlert, pd.error || "แปลงไฟล์ไม่สำเร็จ");
            setButtonLoading(convStartBtn, false, "กำลังแปลงเป็น MP3...", "แปลงเป็น MP3");
          }
        } catch (err) {
          clearInterval(convPollTimer);
          convPollTimer = null;
          setAlertBox(convAlert, err.message || "ขาดการเชื่อมต่อกับเซิร์ฟเวอร์");
          setButtonLoading(convStartBtn, false, "กำลังแปลงเป็น MP3...", "แปลงเป็น MP3");
        }
      }, 500);
    } catch (err) {
      setAlertBox(convAlert, err.message || "อัปโหลดไฟล์วิดีโอไม่สำเร็จ");
      resetConvProgress();
      setButtonLoading(convStartBtn, false, "กำลังแปลงเป็น MP3...", "แปลงเป็น MP3");
    }
  });

  convDownloadBtn.addEventListener("click", () => {
    if (!completedConvTaskId) return;
    const a = document.createElement("a");
    a.href = `/api/convert/file/${completedConvTaskId}`;
    a.download = completedConvFilename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    convDownloadBtn.disabled = true;
    convDownloadBtn.textContent = "กำลังดาวน์โหลดไฟล์ MP3 ลงเครื่อง...";
    setTimeout(() => {
      convDownloadBtn.disabled = false;
      convDownloadBtn.textContent = "ดาวน์โหลดไฟล์ MP3 ลงเครื่อง";
    }, 2500);
  });

  // =========================================================================
  // Modular Add-on Manager & Auto-Updater Modal (github.com/thatch999/XTDownloader)
  // =========================================================================
  const addonCenterBtn = document.getElementById("addon-center-btn");
  const addonModal = document.getElementById("addon-update-modal");
  const addonModalClose = document.getElementById("addon-modal-close");
  const updVersionMeta = document.getElementById("upd-version-meta");
  const updStatusBox = document.getElementById("upd-status-box");
  const updChangelogList = document.getElementById("upd-changelog-list");
  const updCheckBtn = document.getElementById("upd-check-btn");
  const updApplyBtn = document.getElementById("upd-apply-btn");
  const updYtdlpBtn = document.getElementById("upd-ytdlp-btn");
  const updProgWrap = document.getElementById("upd-prog-wrap");
  const updProgFill = document.getElementById("upd-prog-fill");
  const updProgMsg = document.getElementById("upd-prog-msg");
  const addonGpuHint = document.getElementById("addon-gpu-hint");
  const addonListEl = document.getElementById("addon-list");

  let addonPollTimer = null;
  let updPollTimer = null;

  function renderUpdateCheck(info) {
    if (!updStatusBox || !info) return;
    updStatusBox.classList.remove("installed", "missing", "checking");
    if (info.error) {
      updStatusBox.classList.add("missing");
      updStatusBox.textContent = `⚠️ ${info.error}`;
    } else if (info.has_update) {
      updStatusBox.classList.add("installed");
      updStatusBox.textContent = `🎉 พบเวอร์ชันใหม่ v${info.latest_version}! (ปัจจุบัน v${info.current_version})`;
      if (addonCenterBtn) {
        addonCenterBtn.classList.add("badge-has-update");
        addonCenterBtn.textContent = `🧩 อัปเดตใหม่ v${info.latest_version}!`;
      }
      if (updApplyBtn) {
        updApplyBtn.classList.remove("hidden");
        updApplyBtn.textContent = info.patch_size_str
          ? `⬇ อัปเดตเป็น v${info.latest_version} (${info.patch_size_str})`
          : `⬇ อัปเดตเป็น v${info.latest_version}`;
      }
    } else {
      updStatusBox.classList.add("installed");
      updStatusBox.textContent = `✅ ${info.message || `คุณใช้เวอร์ชันล่าสุดแล้ว (v${info.current_version})`}`;
      if (updApplyBtn) updApplyBtn.classList.add("hidden");
    }

    if (updChangelogList) {
      const notes = info.changelog || [];
      if (notes.length > 0) {
        updChangelogList.innerHTML = notes.map((n) => `<li>${n}</li>`).join("");
        updChangelogList.classList.remove("hidden");
      } else {
        updChangelogList.classList.add("hidden");
      }
    }
  }

  async function refreshUpdateStatus() {
    try {
      const res = await fetch("/api/update/status");
      const st = await res.json();
      if (updVersionMeta) {
        const modeLbl = st.is_exe ? "Windows EXE" : "Python Local";
        updVersionMeta.textContent = `เวอร์ชันปัจจุบัน: v${st.current_version} (${modeLbl}) • yt-dlp: ${st.ytdlp_version}`;
      }
      if (st.last_check && st.last_check.checked_at) {
        renderUpdateCheck(st.last_check);
      }
    } catch {}
  }

  async function runCheckUpdates(silent = false) {
    if (!silent && updCheckBtn) {
      updCheckBtn.disabled = true;
      updCheckBtn.textContent = "⏳ กำลังเช็ก GitHub...";
    }
    try {
      const res = await fetch("/api/update/check", { method: "POST" });
      const data = await res.json();
      renderUpdateCheck(data);
    } catch (err) {
      if (!silent && updStatusBox) {
        updStatusBox.className = "ext-modal-status missing";
        updStatusBox.textContent = `⚠️ เช็กอัปเดตไม่สำเร็จ: ${err.message}`;
      }
    } finally {
      if (!silent && updCheckBtn) {
        updCheckBtn.disabled = false;
        updCheckBtn.textContent = "🔍 เช็กอัปเดตตอนนี้";
      }
    }
  }

  async function refreshAddonsList() {
    if (!addonListEl) return;
    try {
      const res = await fetch("/api/addons");
      const data = await res.json();
      if (addonGpuHint) {
        addonGpuHint.textContent = data.gpu_name
          ? `พบการ์ดจอ: ${data.gpu_name} (แนะนำรุ่น GPU CUDA) • โฟลเดอร์ส่วนเสริม: ${data.addons_dir}`
          : `ไม่พบการ์ดจอ NVIDIA (แนะนำรุ่น CPU) • โฟลเดอร์ส่วนเสริม: ${data.addons_dir}`;
      }
      addonListEl.innerHTML = "";
      let anyRunning = false;

      (data.addons || []).forEach((a) => {
        const task = a.task;
        const isRunning = task && (task.status === "downloading" || task.status === "installing");
        if (isRunning) anyRunning = true;

        const card = document.createElement("div");
        card.className = `addon-card ${a.recommended ? "recommended" : ""}`;

        const top = document.createElement("div");
        top.className = "addon-card-top";

        const info = document.createElement("div");
        info.style.flex = "1";
        info.style.minWidth = "220px";

        const titleRow = document.createElement("div");
        titleRow.className = "addon-title-row";

        const nameEl = document.createElement("span");
        nameEl.className = "addon-name";
        nameEl.textContent = a.name;
        titleRow.appendChild(nameEl);

        const stPill = document.createElement("span");
        stPill.className = `ext-status-pill ${a.installed ? "installed" : "missing"}`;
        stPill.textContent = a.installed
          ? a.location === "builtin"
            ? "● พร้อมใช้งาน (ติดตั้งในเครื่องแล้ว)"
            : `● ติดตั้งแล้ว (${a.installed_size_str || a.approx_size})`
          : `● ยังไม่ติดตั้ง (${a.approx_size})`;
        titleRow.appendChild(stPill);

        if (a.recommended && !a.installed) {
          const rec = document.createElement("span");
          rec.className = "addon-rec-pill";
          rec.textContent = "⭐ แนะนำสำหรับการ์ดจอของคุณ";
          titleRow.appendChild(rec);
        }

        const desc = document.createElement("div");
        desc.className = "addon-desc";
        desc.textContent = `${a.desc} • แหล่งโหลด: ${a.source_label}`;

        info.appendChild(titleRow);
        info.appendChild(desc);

        const acts = document.createElement("div");
        acts.className = "addon-actions";

        if (isRunning) {
          const cancelBtn = document.createElement("button");
          cancelBtn.type = "button";
          cancelBtn.className = "btn btn-secondary btn-sm";
          cancelBtn.style.color = "#f87171";
          cancelBtn.textContent = "✕ ยกเลิก";
          cancelBtn.addEventListener("click", () => {
            fetch(`/api/addons/cancel/${a.id}`, { method: "POST" }).then(refreshAddonsList);
          });
          acts.appendChild(cancelBtn);
        } else if (a.installed) {
          if (a.can_uninstall) {
            const delBtn = document.createElement("button");
            delBtn.type = "button";
            delBtn.className = "btn btn-secondary btn-sm";
            delBtn.style.color = "#f87171";
            delBtn.textContent = "🗑️ ถอนการติดตั้ง";
            delBtn.addEventListener("click", async () => {
              delBtn.disabled = true;
              await fetch(`/api/addons/${a.id}`, { method: "DELETE" });
              refreshAddonsList();
            });
            acts.appendChild(delBtn);
          }
        } else {
          const dlBtn = document.createElement("button");
          dlBtn.type = "button";
          dlBtn.className = "btn btn-primary btn-sm";
          dlBtn.textContent = `⬇ ดาวน์โหลด (${a.approx_size})`;
          dlBtn.addEventListener("click", async () => {
            dlBtn.disabled = true;
            await fetch(`/api/addons/install/${a.id}`, { method: "POST" });
            refreshAddonsList();
          });
          acts.appendChild(dlBtn);
        }

        top.appendChild(info);
        top.appendChild(acts);
        card.appendChild(top);

        if (task && (isRunning || task.status === "error")) {
          const progWrap = document.createElement("div");
          progWrap.style.display = "flex";
          progWrap.style.flexDirection = "column";
          progWrap.style.gap = "4px";

          if (isRunning) {
            const tr = document.createElement("div");
            tr.className = "progress-track";
            const fl = document.createElement("div");
            fl.className = "progress-fill";
            fl.style.width = `${Math.min(100, Math.max(0, Number(task.progress || 0)))}%`;
            tr.appendChild(fl);
            progWrap.appendChild(tr);
          }
          const sub = document.createElement("div");
          sub.className = "addon-meta-sub";
          if (task.status === "error") {
            sub.style.color = "#fca5a5";
            sub.textContent = `❌ ${task.error || task.message}`;
          } else {
            const metaParts = [task.message, `${Number(task.progress || 0).toFixed(0)}%`];
            if (task.downloaded_str && task.total_str) metaParts.push(`${task.downloaded_str} / ${task.total_str}`);
            if (task.speed) metaParts.push(task.speed);
            if (task.eta) metaParts.push(`ETA ${task.eta}`);
            sub.textContent = metaParts.filter(Boolean).join(" • ");
          }
          progWrap.appendChild(sub);
          card.appendChild(progWrap);
        }

        addonListEl.appendChild(card);
      });

      if (addonPollTimer) clearTimeout(addonPollTimer);
      if (anyRunning && addonModal && !addonModal.classList.contains("hidden")) {
        addonPollTimer = setTimeout(refreshAddonsList, 800);
      }
    } catch {}
  }

  function openAddonModal() {
    if (!addonModal) return;
    addonModal.classList.remove("hidden");
    refreshUpdateStatus();
    refreshAddonsList();
  }

  function closeAddonModal() {
    if (!addonModal) return;
    addonModal.classList.add("hidden");
    if (addonPollTimer) clearTimeout(addonPollTimer);
    if (updPollTimer) clearInterval(updPollTimer);
  }

  if (addonCenterBtn) addonCenterBtn.addEventListener("click", openAddonModal);
  if (addonModalClose) addonModalClose.addEventListener("click", closeAddonModal);
  if (addonModal) {
    addonModal.addEventListener("click", (e) => {
      if (e.target === addonModal) closeAddonModal();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !addonModal.classList.contains("hidden")) closeAddonModal();
    });
  }
  if (updCheckBtn) updCheckBtn.addEventListener("click", () => runCheckUpdates(false));
  if (updApplyBtn) {
    updApplyBtn.addEventListener("click", async () => {
      updApplyBtn.disabled = true;
      if (updProgWrap) updProgWrap.classList.remove("hidden");
      try {
        await fetch("/api/update/apply", { method: "POST" });
        updPollTimer = setInterval(async () => {
          const r = await fetch("/api/update/progress");
          const p = await r.json();
          if (updProgFill) updProgFill.style.width = `${Math.min(100, Number(p.progress || 0))}%`;
          if (updProgMsg) updProgMsg.textContent = p.error ? `❌ ${p.error}` : p.message || "";
          if (p.status === "completed" || p.status === "error") {
            clearInterval(updPollTimer);
            updApplyBtn.disabled = false;
            if (p.status === "completed" && updStatusBox) {
              updStatusBox.className = "ext-modal-status installed";
              updStatusBox.textContent = `✅ ${p.message}`;
            }
          }
        }, 500);
      } catch (err) {
        updApplyBtn.disabled = false;
        if (updProgMsg) updProgMsg.textContent = `❌ ${err.message}`;
      }
    });
  }
  if (updYtdlpBtn) {
    updYtdlpBtn.addEventListener("click", async () => {
      updYtdlpBtn.disabled = true;
      updYtdlpBtn.textContent = "⏳ กำลังอัปเดต yt-dlp...";
      try {
        const res = await fetch("/api/update/ytdlp", { method: "POST" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "อัปเดต yt-dlp ไม่สำเร็จ");
        if (updStatusBox) {
          updStatusBox.className = "ext-modal-status installed";
          updStatusBox.textContent = `✅ ${data.message}`;
        }
        refreshUpdateStatus();
      } catch (err) {
        if (updStatusBox) {
          updStatusBox.className = "ext-modal-status missing";
          updStatusBox.textContent = `⚠️ ${err.message}`;
        }
      } finally {
        updYtdlpBtn.disabled = false;
        updYtdlpBtn.textContent = "🔄 อัปเดต yt-dlp";
      }
    });
  }

  // Silent background update check once on startup
  setTimeout(() => runCheckUpdates(true), 2500);
})();
