(() => {
  const params = new URLSearchParams(window.location.search);
  const source = (params.get("source") || "filedm").toLowerCase();
  const taskId = params.get("task_id") || "";

  // Sync XT Downloader Pikachu/Dark theme preference from shared localStorage
  try {
    if (localStorage.getItem("xt_theme_mode") !== "dark") {
      document.body.classList.add("theme-pikachu");
    }
  } catch {}

  const titleTextEl = document.getElementById("pop-title-text");
  const flowArrowEl = document.getElementById("pop-flow-arrow");
  const minBtn = document.getElementById("pop-min-btn");
  const closeBtn = document.getElementById("pop-close-btn");

  const tabs = document.querySelectorAll(".pop-tab");
  const panels = {
    status: document.getElementById("panel-status"),
    limiter: document.getElementById("panel-limiter"),
    completion: document.getElementById("panel-completion"),
  };

  const urlEl = document.getElementById("pop-url");
  const statusEl = document.getElementById("pop-status");
  const filesizeEl = document.getElementById("pop-filesize");
  const downloadedEl = document.getElementById("pop-downloaded");
  const rateEl = document.getElementById("pop-rate");
  const etaEl = document.getElementById("pop-eta");
  const resumeEl = document.getElementById("pop-resume");

  const limEnableChk = document.getElementById("lim-enable-chk");
  const limKbpsInput = document.getElementById("lim-kbps-input");
  const limApplyBtn = document.getElementById("lim-apply-btn");
  const limFeedback = document.getElementById("lim-feedback");
  const presetBtns = document.querySelectorAll(".pop-preset-chip");

  const compAutoClose = document.getElementById("comp-autoclose");
  const compOpenFolder = document.getElementById("comp-openfolder");
  const compOpenFile = document.getElementById("comp-openfile");
  const compToast = document.getElementById("comp-toast");
  const compSaveDir = document.getElementById("comp-save-dir");

  const mainFillEl = document.getElementById("pop-main-fill");
  const detailsBtn = document.getElementById("pop-details-btn");
  const openFolderBtn = document.getElementById("pop-open-folder-btn");
  const pauseBtn = document.getElementById("pop-pause-btn");
  const cancelBtn = document.getElementById("pop-cancel-btn");

  const detailsSection = document.getElementById("pop-details-section");
  const segCaptionEl = document.getElementById("pop-seg-caption");
  const segTrackEl = document.getElementById("pop-seg-track");
  const connTbodyEl = document.getElementById("pop-conn-tbody");

  let detailsExpanded = true;
  let lastTask = null;
  let optionsHydrated = false;
  let autoCloseScheduled = false;
  let pollTimer = null;
  let lastNotifiedKey = "";

  // Tab switching
  tabs.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      tabs.forEach((b) => {
        const active = b.dataset.tab === target;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", String(active));
      });
      Object.entries(panels).forEach(([k, el]) => {
        if (el) el.classList.toggle("hidden", k !== target);
      });
    });
  });

  // Window controls
  function closeThisWindow() {
    if (window.pywebview?.api?.close_popup) {
      window.pywebview.api.close_popup();
    } else {
      window.close();
    }
  }

  if (minBtn) {
    minBtn.addEventListener("click", () => {
      window.pywebview?.api?.minimize?.();
    });
  }
  if (closeBtn) {
    closeBtn.addEventListener("click", closeThisWindow);
  }

  // Click URL to copy
  if (urlEl) {
    urlEl.addEventListener("click", async () => {
      const txt = lastTask?.url || "";
      if (!txt) return;
      try {
        await navigator.clipboard.writeText(txt);
        const orig = urlEl.textContent;
        urlEl.textContent = "✓ คัดลอก URL แล้ว!";
        setTimeout(() => {
          urlEl.textContent = orig;
        }, 1200);
      } catch {}
    });
  }

  // Hide / Show Details toggle (resizes native window like IDM)
  if (detailsBtn) {
    detailsBtn.addEventListener("click", () => {
      detailsExpanded = !detailsExpanded;
      detailsSection.classList.toggle("hidden", !detailsExpanded);
      detailsBtn.textContent = detailsExpanded ? "« Hide details" : "Show details »";
      window.pywebview?.api?.set_expanded?.(detailsExpanded);
    });
  }

  // Pause / Resume button
  if (pauseBtn) {
    pauseBtn.addEventListener("click", async () => {
      if (!lastTask) return;
      const st = lastTask.status;
      const act = st === "paused" || st === "error" ? "resume" : "pause";
      pauseBtn.disabled = true;
      try {
        await fetch(`/api/downloads/popup-action/${encodeURIComponent(source)}/${encodeURIComponent(taskId)}/${act}`, {
          method: "POST",
        });
      } catch {}
      setTimeout(() => {
        pauseBtn.disabled = false;
        pollOnce();
      }, 150);
    });
  }

  // Cancel button (cancels actual download, or closes if already finished)
  if (cancelBtn) {
    cancelBtn.addEventListener("click", async () => {
      if (!lastTask) {
        closeThisWindow();
        return;
      }
      if (lastTask.status === "completed" || lastTask.status === "cancelled") {
        closeThisWindow();
        return;
      }
      cancelBtn.disabled = true;
      try {
        await fetch(`/api/downloads/popup-action/${encodeURIComponent(source)}/${encodeURIComponent(taskId)}/cancel`, {
          method: "POST",
        });
      } catch {}
      setTimeout(closeThisWindow, 220);
    });
  }

  if (openFolderBtn) {
    openFolderBtn.addEventListener("click", () => {
      fetch(`/api/downloads/popup-action/${encodeURIComponent(source)}/${encodeURIComponent(taskId)}/open_folder`, {
        method: "POST",
      }).catch(() => {});
    });
  }

  // Save Speed Limiter & Completion Options to backend
  async function saveOptions(payload, feedbackText = "") {
    try {
      const res = await fetch(`/api/downloads/popup-options/${encodeURIComponent(source)}/${encodeURIComponent(taskId)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (res.ok && feedbackText && limFeedback) {
        limFeedback.textContent = feedbackText;
      }
    } catch {}
  }

  function applySpeedLimiter() {
    const enabled = Boolean(limEnableChk?.checked);
    const kbps = Math.max(0, Number(limKbpsInput?.value || 0));
    saveOptions(
      { speed_limit_enabled: enabled, speed_limit_kbps: kbps },
      enabled && kbps > 0
        ? `✓ กำลังจำกัดความเร็วไว้ที่ ${kbps.toLocaleString()} KB/sec`
        : "✓ ปิดการจำกัดความเร็วแล้ว (ดาวน์โหลดเต็มสปีด)"
    );
  }

  if (limApplyBtn) limApplyBtn.addEventListener("click", applySpeedLimiter);
  if (limEnableChk) limEnableChk.addEventListener("change", applySpeedLimiter);
  presetBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const val = Number(btn.dataset.kbps || 0);
      if (val <= 0) {
        if (limEnableChk) limEnableChk.checked = false;
      } else {
        if (limEnableChk) limEnableChk.checked = true;
        if (limKbpsInput) limKbpsInput.value = String(val);
      }
      applySpeedLimiter();
    });
  });

  function pushCompletionOptions() {
    saveOptions({
      completion_options: {
        auto_close: Boolean(compAutoClose?.checked),
        open_folder: Boolean(compOpenFolder?.checked),
        open_file: Boolean(compOpenFile?.checked),
        notify_toast: Boolean(compToast?.checked),
      },
    });
  }
  [compAutoClose, compOpenFolder, compOpenFile, compToast].forEach((el) => {
    if (el) el.addEventListener("change", pushCompletionOptions);
  });

  // Render segments bar & connections table in-place (preserves user scroll!)
  function renderSegments(segs, taskStatus) {
    const list = Array.isArray(segs) ? segs : [];
    const count = list.length;
    if (segCaptionEl) {
      segCaptionEl.textContent =
        count > 0
          ? `Start positions and download progress by connections (${count} connections)`
          : "Start positions and download progress by connections";
    }

    // 1. Segmented Progress Bar
    if (segTrackEl) {
      if (segTrackEl.children.length !== count) {
        segTrackEl.innerHTML = "";
        list.forEach((s) => {
          const slot = document.createElement("div");
          slot.className = "pop-seg-slot";
          slot.style.width = `${s.span_pct || 100 / Math.max(1, count)}%`;
          const fill = document.createElement("div");
          fill.className = "pop-seg-fill";
          slot.appendChild(fill);
          segTrackEl.appendChild(slot);
        });
      }
      list.forEach((s, idx) => {
        const slot = segTrackEl.children[idx];
        if (!slot) return;
        const fill = slot.firstElementChild;
        const sPct = taskStatus === "completed" ? 100 : Math.min(100, Math.max(0, Number(s.fill_pct || 0)));
        if (fill) {
          fill.style.width = `${sPct}%`;
          fill.classList.toggle("done", sPct >= 99.5 || taskStatus === "completed");
        }
        slot.title = `#${s.id}: ${s.downloaded_str || "0 B"} (${sPct.toFixed(0)}%) — ${s.status || ""}`;
      });
    }

    // 2. Connections Table (N. | Downloaded | Info)
    if (connTbodyEl) {
      if (connTbodyEl.children.length !== count) {
        connTbodyEl.innerHTML = "";
        list.forEach((s) => {
          const tr = document.createElement("tr");
          const td1 = document.createElement("td");
          td1.className = "col-n";
          const td2 = document.createElement("td");
          td2.className = "col-dl";
          const td3 = document.createElement("td");
          td3.className = "col-info";
          tr.appendChild(td1);
          tr.appendChild(td2);
          tr.appendChild(td3);
          connTbodyEl.appendChild(tr);
        });
      }
      list.forEach((s, idx) => {
        const tr = connTbodyEl.children[idx];
        if (!tr) return;
        const td1 = tr.children[0];
        const td2 = tr.children[1];
        const td3 = tr.children[2];
        td1.textContent = String(s.id ?? idx + 1);
        td2.textContent = s.downloaded_str || "0 B";
        const infoTxt = taskStatus === "completed" ? "Completed ✓" : s.status || "Receiving data...";
        td3.textContent = infoTxt;
        td3.className =
          "col-info" +
          (infoTxt.includes("Completed") ? " info-done" : infoTxt.includes("Paused") ? " info-paused" : "");
      });
    }
  }

  function formatStatusText(t) {
    if (t.status === "completed") return "Completed ✓ (ดาวน์โหลดเสร็จสมบูรณ์)";
    if (t.status === "paused") return "Paused (หยุดชั่วคราว)";
    if (t.status === "cancelled") return "Cancelled (ยกเลิกแล้ว)";
    if (t.status === "error") return `Error: ${t.error || "ดาวน์โหลดไม่สำเร็จ"}`;
    if (t.status === "processing") return t.message || "Merging / Remuxing...";
    if (t.status === "queued") return "Connecting...";
    return "Receiving data...";
  }

  function renderTask(t) {
    lastTask = t;
    const pct = Math.min(100, Math.max(0, Number(t.progress || 0)));
    const intPct = t.status === "completed" ? 100 : Math.floor(pct);
    const fname = t.filename || t.title || taskId;
    const shortName = fname.length > 48 ? fname.slice(0, 45) + "..." : fname;
    const winTitle = `${intPct}% ${shortName}`;

    document.title = winTitle;
    if (titleTextEl) titleTextEl.textContent = winTitle;

    // Push live title + Taskbar progress bar to Win32 via pywebview bridge
    const notifyKey = `${intPct}|${t.status}|${shortName}`;
    if (notifyKey !== lastNotifiedKey) {
      lastNotifiedKey = notifyKey;
      window.pywebview?.api?.update_progress?.(pct, winTitle, t.status);
    }

    if (flowArrowEl) {
      flowArrowEl.className =
        "pop-flow-arrow" +
        (t.status === "paused"
          ? " paused"
          : t.status === "error"
          ? " error"
          : t.status === "completed"
          ? " done"
          : "");
      flowArrowEl.textContent = t.status === "completed" ? "✓" : t.status === "paused" ? "⏸" : "➔";
    }

    if (urlEl) {
      urlEl.textContent = t.url || "";
      urlEl.title = `${t.url || ""}\n(คลิกเพื่อคัดลอก URL)`;
    }

    if (statusEl) {
      statusEl.textContent = formatStatusText(t);
      statusEl.className =
        "pop-v pop-status-val" +
        (t.status === "completed"
          ? " done"
          : t.status === "paused"
          ? " paused"
          : t.status === "error"
          ? " error"
          : "");
    }

    if (filesizeEl) {
      filesizeEl.textContent = t.total_str || (t.status === "completed" ? t.downloaded_str || "—" : "กำลังตรวจสอบ...");
    }

    if (downloadedEl) {
      const pctDisp = (t.status === "completed" ? 100 : pct).toFixed(2);
      downloadedEl.textContent = `${t.downloaded_str || "0 B"} ( ${pctDisp} % )`;
    }

    if (rateEl) {
      const limNote =
        t.speed_limit_enabled && Number(t.speed_limit_kbps) > 0
          ? ` [จำกัด ${Number(t.speed_limit_kbps).toFixed(0)} KB/s]`
          : "";
      rateEl.textContent =
        (t.speed ? t.speed.replace("/s", "/sec") : t.status === "completed" ? "เสร็จสิ้น" : "—") + limNote;
    }

    if (etaEl) {
      etaEl.textContent = t.eta || (t.status === "completed" ? "0 sec" : "—");
    }

    if (resumeEl) {
      const ok = t.resume_capable !== false;
      resumeEl.textContent = ok ? "Yes" : "No";
      resumeEl.className = `pop-v ${ok ? "pop-resume-yes" : "pop-resume-no"}`;
    }

    if (compSaveDir && t.save_dir) {
      compSaveDir.textContent = `ปลายทาง: ${t.save_dir}`;
      compSaveDir.title = t.save_dir;
    }

    // Hydrate options inputs once
    if (!optionsHydrated) {
      optionsHydrated = true;
      if (limEnableChk) limEnableChk.checked = Boolean(t.speed_limit_enabled);
      if (limKbpsInput && Number(t.speed_limit_kbps) > 0) {
        limKbpsInput.value = String(Math.round(Number(t.speed_limit_kbps)));
      }
      const co = t.completion_options || {};
      if (compAutoClose) compAutoClose.checked = co.auto_close !== false;
      if (compOpenFolder) compOpenFolder.checked = Boolean(co.open_folder);
      if (compOpenFile) compOpenFile.checked = Boolean(co.open_file);
      if (compToast) compToast.checked = Boolean(co.notify_toast);
    }

    // Main Progress Bar
    if (mainFillEl) {
      mainFillEl.style.width = `${t.status === "completed" ? 100 : pct}%`;
      mainFillEl.className =
        "pop-main-fill" +
        (t.status === "paused"
          ? " paused"
          : t.status === "error"
          ? " error"
          : t.status === "completed"
          ? ""
          : " running");
    }

    // Action buttons state
    const isActive = t.status === "queued" || t.status === "downloading" || t.status === "processing";
    if (pauseBtn) {
      if (t.status === "completed" || t.status === "cancelled") {
        pauseBtn.classList.add("hidden");
      } else {
        pauseBtn.classList.remove("hidden");
        pauseBtn.textContent = t.status === "paused" || t.status === "error" ? "Resume" : "Pause";
        pauseBtn.disabled = t.status === "processing";
      }
    }
    if (openFolderBtn) {
      openFolderBtn.classList.toggle("hidden", t.status !== "completed");
    }
    if (cancelBtn) {
      cancelBtn.textContent = t.status === "completed" || t.status === "cancelled" ? "Close" : "Cancel";
    }

    renderSegments(t.segments, t.status);

    // Auto-close smoothly when 100% completed (if enabled — ON by default!)
    if (t.status === "completed" && !autoCloseScheduled) {
      const shouldAutoClose = compAutoClose ? compAutoClose.checked : t.completion_options?.auto_close !== false;
      if (shouldAutoClose) {
        autoCloseScheduled = true;
        if (statusEl) statusEl.textContent = "100% เสร็จสมบูรณ์! กำลังปิดหน้าต่าง...";
        setTimeout(() => {
          window.pywebview?.api?.update_progress?.(100, winTitle, "completed");
          closeThisWindow();
        }, 950);
      }
    } else if (t.status === "cancelled" && !autoCloseScheduled) {
      autoCloseScheduled = true;
      setTimeout(closeThisWindow, 400);
    }

    return isActive;
  }

  async function pollOnce() {
    if (!taskId) return;
    try {
      const res = await fetch(
        `/api/downloads/popup-task/${encodeURIComponent(source)}/${encodeURIComponent(taskId)}`,
        { cache: "no-store" }
      );
      if (res.status === 404) {
        closeThisWindow();
        return;
      }
      if (!res.ok) throw new Error("fetch failed");
      const data = await res.json();
      const isActive = renderTask(data);
      schedulePoll(isActive ? 280 : 1000);
    } catch {
      schedulePoll(1000);
    }
  }

  function schedulePoll(ms) {
    if (pollTimer) clearTimeout(pollTimer);
    if (!autoCloseScheduled) {
      pollTimer = setTimeout(pollOnce, ms);
    }
  }

  // Disable browser right-click menu except inside numeric input
  document.addEventListener("contextmenu", (e) => {
    if (e.target?.tagName !== "INPUT") e.preventDefault();
  });

  pollOnce();
})();
