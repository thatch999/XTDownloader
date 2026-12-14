(() => {
  const urlInput = document.getElementById("filedm-url-input");
  const pasteBtn = document.getElementById("filedm-paste-btn");
  const addBtn = document.getElementById("filedm-add-btn");
  const alertBox = document.getElementById("filedm-alert");
  const interceptChk = document.getElementById("filedm-intercept-chk");
  const defaultDirEl = document.getElementById("filedm-default-dir");
  const pickDefaultDirBtn = document.getElementById("filedm-pick-default-dir-btn");
  const defaultThreadsSel = document.getElementById("filedm-default-threads");

  const countBadge = document.getElementById("filedm-count-badge");
  const clearBtn = document.getElementById("filedm-clear-btn");
  const emptyState = document.getElementById("filedm-empty");
  const queueList = document.getElementById("filedm-queue-list");
  const catBtns = document.querySelectorAll(".filedm-cat-btn");

  // Save Dialog Modal elements
  const modal = document.getElementById("filedm-save-modal");
  const modalClose = document.getElementById("filedm-modal-close");
  const modalCancel = document.getElementById("filedm-modal-cancel");
  const modalQueueBtn = document.getElementById("filedm-modal-queue");
  const modalStartBtn = document.getElementById("filedm-modal-start");
  const modalIcon = document.getElementById("filedm-modal-icon");
  const modalSize = document.getElementById("filedm-modal-size");
  const modalResume = document.getElementById("filedm-modal-resume");
  const modalCat = document.getElementById("filedm-modal-cat");
  const modalUrl = document.getElementById("filedm-modal-url");
  const modalFilename = document.getElementById("filedm-modal-filename");
  const modalSaveDir = document.getElementById("filedm-modal-savedir");
  const modalPickDir = document.getElementById("filedm-modal-pickdir");
  const modalThreads = document.getElementById("filedm-modal-threads");

  if (!queueList) return;

  const CAT_LABELS = {
    documents: { icon: "📄", label: "เอกสาร" },
    compressed: { icon: "📦", label: "ไฟล์บีบอัด" },
    programs: { icon: "💿", label: "โปรแกรม" },
    ai_models: { icon: "🤖", label: "โมเดล AI" },
    media: { icon: "🎬", label: "วิดีโอ / เสียง" },
    other: { icon: "📁", label: "ไฟล์ทั่วไป" },
  };

  let activeCategory = "all";
  let currentSettings = { intercept_enabled: true, default_threads: 36, save_dir: "" };
  let activeDialogCtx = null; // { pending_id, url, total_bytes, resume_capable, referer, user_agent }
  let detailsOpenMap = new Map();
  let pollTimer = null;
  let pollInFlight = false;
  let lastAutoOpenedPendingId = "";

  function showAlert(msg) {
    if (!alertBox) return;
    if (!msg) {
      alertBox.classList.add("hidden");
      alertBox.textContent = "";
      return;
    }
    alertBox.textContent = msg;
    alertBox.classList.remove("hidden");
  }

  function applySettingsUI(s) {
    if (!s) return;
    currentSettings = { ...currentSettings, ...s };
    if (defaultDirEl && s.save_dir) defaultDirEl.textContent = s.save_dir;
    if (interceptChk && typeof s.intercept_enabled === "boolean") {
      interceptChk.checked = s.intercept_enabled;
    }
    if (defaultThreadsSel && s.default_threads) {
      defaultThreadsSel.value = String(s.default_threads);
    }
  }

  function openSaveDialog(info) {
    if (!modal || !info) return;
    activeDialogCtx = {
      pending_id: info.pending_id || "",
      url: info.final_url || info.url || "",
      total_bytes: Number(info.total_bytes || 0),
      resume_capable: info.resume_capable !== false,
      referer: info.referer || "",
      user_agent: info.user_agent || "",
    };

    const catInfo = CAT_LABELS[info.category] || CAT_LABELS.other;
    if (modalIcon) modalIcon.textContent = catInfo.icon;
    if (modalCat) modalCat.textContent = catInfo.label;
    if (modalSize) modalSize.textContent = info.total_str || "ไม่ทราบขนาด";
    if (modalResume) {
      modalResume.textContent = activeDialogCtx.resume_capable ? "Resume: รองรับ ✓" : "Resume: ไม่รองรับ";
      modalResume.className = activeDialogCtx.resume_capable ? "filedm-badge-green" : "filedm-badge-warn";
    }
    if (modalUrl) {
      modalUrl.textContent = activeDialogCtx.url;
      modalUrl.title = activeDialogCtx.url;
    }
    if (modalFilename) modalFilename.value = info.filename || "download.bin";
    if (modalSaveDir) modalSaveDir.value = info.save_dir || currentSettings.save_dir || "";
    if (modalThreads) {
      modalThreads.value = String(info.threads || currentSettings.default_threads || 36);
    }
    modal.classList.remove("hidden");
    setTimeout(() => modalStartBtn && modalStartBtn.focus(), 50);
  }

  async function closeSaveDialog(discardPending = false) {
    if (modal) modal.classList.add("hidden");
    if (discardPending && activeDialogCtx && activeDialogCtx.pending_id) {
      const pid = activeDialogCtx.pending_id;
      fetch(`/api/filedm/pending/${encodeURIComponent(pid)}`, { method: "DELETE" }).catch(() => {});
    }
    activeDialogCtx = null;
  }

  async function confirmSaveDialog(startNow) {
    if (!activeDialogCtx) return;
    const filename = (modalFilename?.value || "").trim();
    const saveDir = (modalSaveDir?.value || "").trim() || currentSettings.save_dir;
    const threads = parseInt(modalThreads?.value || "36", 10) || 36;

    const payload = {
      url: activeDialogCtx.url,
      filename,
      save_dir: saveDir,
      threads,
      start_now: Boolean(startNow),
      pending_id: activeDialogCtx.pending_id || "",
      total_bytes: activeDialogCtx.total_bytes || 0,
      resume_capable: activeDialogCtx.resume_capable,
      referer: activeDialogCtx.referer || "",
      user_agent: activeDialogCtx.user_agent || "",
    };

    const btn = startNow ? modalStartBtn : modalQueueBtn;
    const orig = btn ? btn.textContent : "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = "⏳ กำลังเริ่ม...";
    }
    try {
      const res = await fetch("/api/filedm/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "ไม่สามารถเริ่มดาวน์โหลดได้");
      await closeSaveDialog(false);
      // Switch to ดาวน์โหลดไฟล์ tab automatically
      const tabBtn = document.querySelector('[data-tab="filedm"]');
      if (tabBtn) tabBtn.click();
      pollQueue();
    } catch (err) {
      showAlert(err.message || "เริ่มดาวน์โหลดไม่สำเร็จ");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = orig;
      }
    }
  }

  // Called by desktop_app.py (pywebview evaluate_js) when Extension intercepts a browser download!
  window.xtOpenFileDmDialog = async (pendingId) => {
    if (!pendingId) return;
    lastAutoOpenedPendingId = pendingId;
    try {
      const res = await fetch(`/api/filedm/pending/${encodeURIComponent(pendingId)}`, { cache: "no-store" });
      if (!res.ok) return;
      const item = await res.json();
      openSaveDialog(item);
    } catch {}
  };

  // Manual URL probe & Save Dialog
  async function handleManualAdd() {
    const raw = (urlInput?.value || "").trim();
    if (!raw) {
      showAlert("กรุณาวางลิงก์ดาวน์โหลดไฟล์ก่อน");
      return;
    }
    showAlert("");
    const orig = addBtn.textContent;
    addBtn.disabled = true;
    addBtn.textContent = "⏳ กำลังตรวจสอบไฟล์...";
    try {
      const res = await fetch("/api/filedm/probe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: raw }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "ไม่สามารถตรวจสอบลิงก์ได้");
      openSaveDialog({
        ...data,
        save_dir: currentSettings.save_dir,
        threads: currentSettings.default_threads,
      });
      if (urlInput) urlInput.value = "";
    } catch (err) {
      showAlert(err.message || "ตรวจสอบลิงก์ไม่สำเร็จ");
    } finally {
      addBtn.disabled = false;
      addBtn.textContent = orig;
    }
  }

  if (addBtn) addBtn.addEventListener("click", handleManualAdd);
  if (urlInput) {
    urlInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") handleManualAdd();
    });
  }
  if (pasteBtn && urlInput) {
    pasteBtn.addEventListener("click", async () => {
      try {
        const txt = await navigator.clipboard.readText();
        if (txt) {
          urlInput.value = txt.trim();
          urlInput.focus();
        }
      } catch {
        showAlert("ไม่สามารถอ่านคลิปบอร์ดได้ กรุณากด Ctrl+V");
      }
    });
  }

  // Settings controls
  if (interceptChk) {
    interceptChk.addEventListener("change", () => {
      fetch("/api/filedm/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ intercept_enabled: interceptChk.checked }),
      })
        .then((r) => r.json())
        .then(applySettingsUI)
        .catch(() => {});
    });
  }
  if (defaultThreadsSel) {
    defaultThreadsSel.addEventListener("change", () => {
      fetch("/api/filedm/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ default_threads: parseInt(defaultThreadsSel.value, 10) || 36 }),
      })
        .then((r) => r.json())
        .then(applySettingsUI)
        .catch(() => {});
    });
  }
  if (pickDefaultDirBtn) {
    pickDefaultDirBtn.addEventListener("click", async () => {
      try {
        const res = await fetch("/api/filedm/pick-dir?save_default=1", { method: "POST" });
        const data = await res.json();
        if (data && data.save_dir && !data.cancelled) {
          applySettingsUI({ save_dir: data.save_dir });
        }
      } catch {}
    });
  }

  // Save Dialog buttons
  if (modalClose) modalClose.addEventListener("click", () => closeSaveDialog(true));
  if (modalCancel) modalCancel.addEventListener("click", () => closeSaveDialog(true));
  if (modalStartBtn) modalStartBtn.addEventListener("click", () => confirmSaveDialog(true));
  if (modalQueueBtn) modalQueueBtn.addEventListener("click", () => confirmSaveDialog(false));
  if (modalPickDir) {
    modalPickDir.addEventListener("click", async () => {
      try {
        const cur = encodeURIComponent(modalSaveDir?.value || currentSettings.save_dir || "");
        const res = await fetch(`/api/filedm/pick-dir?initial_dir=${cur}&save_default=1`, { method: "POST" });
        const data = await res.json();
        if (data && data.save_dir && !data.cancelled) {
          if (modalSaveDir) modalSaveDir.value = data.save_dir;
          applySettingsUI({ save_dir: data.save_dir });
        }
      } catch {}
    });
  }
  if (modal) {
    modal.addEventListener("click", (e) => {
      if (e.target === modal) closeSaveDialog(true);
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !modal.classList.contains("hidden")) {
        closeSaveDialog(true);
      }
    });
  }

  // Category filter buttons
  catBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      catBtns.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activeCategory = btn.dataset.cat || "all";
      pollQueue();
    });
  });

  if (clearBtn) {
    clearBtn.addEventListener("click", async () => {
      await fetch("/api/filedm/clear", { method: "POST" });
      pollQueue();
    });
  }

  // Render Queue
  function renderQueue(data) {
    if (data.settings) applySettingsUI(data.settings);

    // Auto-open Save Dialog if a new pending intercept arrived (fallback for browser-mode or missed evaluate_js)
    const pendingList = Array.isArray(data.pending) ? data.pending : [];
    if (pendingList.length > 0 && modal && modal.classList.contains("hidden")) {
      const newest = pendingList[0];
      if (newest.pending_id && newest.pending_id !== lastAutoOpenedPendingId) {
        lastAutoOpenedPendingId = newest.pending_id;
        openSaveDialog(newest);
      }
    }

    const tasks = Array.isArray(data.tasks) ? data.tasks : [];
    if (countBadge) countBadge.textContent = `${tasks.length} งาน`;

    if (!tasks.length) {
      if (emptyState) emptyState.classList.remove("hidden");
      queueList.classList.add("hidden");
      queueList.innerHTML = "";
      scheduleNextPoll(1200);
      return;
    }

    if (emptyState) emptyState.classList.add("hidden");
    queueList.classList.remove("hidden");
    queueList.innerHTML = "";

    let hasActive = false;

    tasks.forEach((t) => {
      const isActive = t.status === "queued" || t.status === "downloading";
      if (isActive) hasActive = true;

      if (!detailsOpenMap.has(t.task_id)) {
        detailsOpenMap.set(t.task_id, isActive);
      }
      const isExpanded = Boolean(detailsOpenMap.get(t.task_id));
      const catInfo = CAT_LABELS[t.category] || CAT_LABELS.other;

      const li = document.createElement("li");
      li.className = `idm-item ${isActive ? "idm-item-active" : ""}`;

      // Header row
      const top = document.createElement("div");
      top.className = "idm-item-top";

      const title = document.createElement("div");
      title.className = "idm-item-title";
      title.textContent = `${catInfo.icon} ${t.filename}`;
      title.title = t.url || t.filename;

      const right = document.createElement("div");
      right.className = "filedm-action-btns";

      const pctVal = Math.min(100, Math.max(0, Number(t.progress || 0)));
      const pctBadge = document.createElement("span");
      pctBadge.className = `progress-percent ${t.status === "completed" ? "done" : ""}`;
      pctBadge.textContent =
        t.status === "completed"
          ? "100% ✓"
          : t.status === "paused"
          ? `⏸ ${pctVal.toFixed(1)}%`
          : t.status === "error"
          ? "ผิดพลาด"
          : t.status === "cancelled"
          ? "ยกเลิก"
          : `${pctVal.toFixed(1)}%`;
      right.appendChild(pctBadge);

      if (isActive) {
        const pauseBtn = document.createElement("button");
        pauseBtn.type = "button";
        pauseBtn.className = "filedm-mini-btn warn";
        pauseBtn.textContent = "⏸ หยุด";
        pauseBtn.addEventListener("click", () => {
          fetch(`/api/filedm/pause/${t.task_id}`, { method: "POST" }).then(pollQueue);
        });
        right.appendChild(pauseBtn);
      } else if (t.status === "paused" || t.status === "error") {
        const resumeBtn = document.createElement("button");
        resumeBtn.type = "button";
        resumeBtn.className = "filedm-mini-btn ok";
        resumeBtn.textContent = "▶ โหลดต่อ";
        resumeBtn.addEventListener("click", () => {
          fetch(`/api/filedm/resume/${t.task_id}`, { method: "POST" }).then(pollQueue);
        });
        right.appendChild(resumeBtn);
      } else if (t.status === "completed") {
        const openBtn = document.createElement("button");
        openBtn.type = "button";
        openBtn.className = "filedm-mini-btn ok";
        openBtn.textContent = "📂 เปิดโฟลเดอร์";
        openBtn.addEventListener("click", () => {
          fetch(`/api/filedm/open-file/${t.task_id}?reveal=1`, { method: "POST" }).catch(() => {});
        });
        right.appendChild(openBtn);
      }

      if (!isActive) {
        const restartBtn = document.createElement("button");
        restartBtn.type = "button";
        restartBtn.className = "filedm-mini-btn";
        restartBtn.title = "ล้างไฟล์ค้างแล้วเริ่มดาวน์โหลดใหม่ตั้งแต่ 0%";
        restartBtn.textContent = "🔄 โหลดใหม่";
        restartBtn.addEventListener("click", () => {
          fetch(`/api/filedm/restart/${t.task_id}`, { method: "POST" }).then(pollQueue);
        });
        right.appendChild(restartBtn);
      }

      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "idm-detail-toggle";
      toggleBtn.textContent = isExpanded ? "ซ่อน ▴" : `${t.connections || 36} เธรด ▾`;
      toggleBtn.addEventListener("click", () => {
        detailsOpenMap.set(t.task_id, !isExpanded);
        renderQueue(data);
      });
      right.appendChild(toggleBtn);

      if (isActive) {
        const cancelBtn = document.createElement("button");
        cancelBtn.type = "button";
        cancelBtn.className = "filedm-mini-btn danger";
        cancelBtn.textContent = "ยกเลิก";
        cancelBtn.addEventListener("click", () => {
          fetch(`/api/filedm/cancel/${t.task_id}`, { method: "POST" }).then(pollQueue);
        });
        right.appendChild(cancelBtn);
      } else {
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "filedm-mini-btn danger";
        delBtn.textContent = "ลบ";
        delBtn.addEventListener("click", () => {
          fetch(`/api/filedm/task/${t.task_id}`, { method: "DELETE" }).then(pollQueue);
        });
        right.appendChild(delBtn);
      }

      top.appendChild(title);
      top.appendChild(right);
      li.appendChild(top);

      // Main Progress Bar
      const track = document.createElement("div");
      track.className = "idm-main-track";
      const fill = document.createElement("div");
      fill.className = `idm-main-fill ${t.status === "completed" ? "done" : isActive ? "running" : ""}`;
      fill.style.width = `${pctVal}%`;
      track.appendChild(fill);
      li.appendChild(track);

      // Meta row
      const meta = document.createElement("div");
      meta.className = "idm-item-meta";
      const leftMeta = document.createElement("span");
      leftMeta.textContent = t.error
        ? `❌ ${t.error}`
        : `${t.message || ""} • ${t.connections || 1} เธรด • ${t.save_dir || ""}`;
      const rightMeta = document.createElement("span");
      const parts = [];
      if (t.downloaded_str && t.total_str) parts.push(`${t.downloaded_str} / ${t.total_str}`);
      else if (t.downloaded_str) parts.push(t.downloaded_str);
      if (t.speed) parts.push(t.speed);
      if (t.eta) parts.push(`เหลือ ${t.eta}`);
      rightMeta.textContent = parts.join(" • ");
      meta.appendChild(leftMeta);
      meta.appendChild(rightMeta);
      li.appendChild(meta);

      // Expanded 36-Thread Segment Map
      if (isExpanded && !t.error) {
        const detailsWrap = document.createElement("div");
        detailsWrap.className = "idm-details-panel";

        const statusGrid = document.createElement("div");
        statusGrid.className = "idm-status-grid";
        const rows = [
          ["สถานะ", t.status === "completed" ? "เสร็จสมบูรณ์ ✓" : t.status === "paused" ? "หยุดชั่วคราว" : "กำลังรับข้อมูล..."],
          ["โหลดแล้ว", t.total_str ? `${t.downloaded_str || "0 B"} / ${t.total_str} (${pctVal.toFixed(1)}%)` : `${t.downloaded_str || "0 B"}`],
          ["ความเร็ว", t.speed || (t.status === "completed" ? "เสร็จสิ้น" : "—")],
          ["เวลาที่เหลือ", t.eta || (t.status === "completed" ? "00:00" : "—")],
          ["Resume", t.resume_capable === false ? "No" : "Yes"],
        ];
        rows.forEach(([k, v]) => {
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

        const segs = Array.isArray(t.segments) ? t.segments : [];
        if (segs.length > 0) {
          const segHeader = document.createElement("div");
          segHeader.className = "idm-seg-label";
          segHeader.textContent = `ความคืบหน้าแยกตามการเชื่อมต่อ (${segs.length} Connections)`;
          detailsWrap.appendChild(segHeader);

          const segTrack = document.createElement("div");
          segTrack.className = segs.length > 12 ? "filedm-seg-track-36" : "idm-seg-track";
          segs.forEach((s) => {
            const slot = document.createElement("div");
            slot.className = "idm-seg-slot";
            slot.style.width = `${s.span_pct || 100 / segs.length}%`;
            slot.title = `Thread #${s.id}: ${s.downloaded_str || "0 B"} (${Number(s.fill_pct || 0).toFixed(0)}%) — ${s.status || ""}`;

            const sFill = document.createElement("div");
            const sPct = Math.min(100, Math.max(0, Number(s.fill_pct || 0)));
            const isSegDone = sPct >= 99.5 || t.status === "completed";
            sFill.className = `idm-seg-fill ${isSegDone ? "done" : sPct > 0 ? "active" : ""}`;
            sFill.style.width = `${t.status === "completed" ? 100 : sPct}%`;
            slot.appendChild(sFill);
            segTrack.appendChild(slot);
          });
          detailsWrap.appendChild(segTrack);
        }

        li.appendChild(detailsWrap);
      }

      queueList.appendChild(li);
    });

    scheduleNextPoll(hasActive ? 500 : 1500);
  }

  function scheduleNextPoll(delayMs) {
    if (pollTimer) clearTimeout(pollTimer);
    pollTimer = setTimeout(pollQueue, delayMs);
  }

  function pollQueue() {
    if (pollInFlight) return;
    pollInFlight = true;
    fetch(`/api/filedm/queue?category=${encodeURIComponent(activeCategory)}`, { cache: "no-store" })
      .then((r) => r.json())
      .then((data) => {
        pollInFlight = false;
        renderQueue(data);
      })
      .catch(() => {
        pollInFlight = false;
        scheduleNextPoll(1500);
      });
  }

  window._xtPollFileDmNow = pollQueue;
  window.addEventListener("focus", pollQueue);
  pollQueue();
})();
