(() => {
  const magnetInput = document.getElementById("torrent-magnet-input");
  const pasteBtn = document.getElementById("torrent-paste-btn");
  const addMagnetBtn = document.getElementById("torrent-add-magnet-btn");
  const dropzone = document.getElementById("torrent-dropzone");
  const fileInput = document.getElementById("torrent-file-input");
  const defaultDirEl = document.getElementById("torrent-default-dir");
  const pickDirBtn = document.getElementById("torrent-pick-dir-btn");
  const dlLimitInput = document.getElementById("torrent-dl-limit");
  const ulLimitInput = document.getElementById("torrent-ul-limit");
  const stopSeedChk = document.getElementById("torrent-stop-seed-chk");
  const alertBox = document.getElementById("torrent-alert");
  const countBadge = document.getElementById("torrent-count-badge");
  const engineBadge = document.getElementById("torrent-engine-badge");
  const emptyState = document.getElementById("torrent-empty");
  const queueList = document.getElementById("torrent-queue-list");
  const filterBtns = document.querySelectorAll(".torrent-filter-btn");

  // Add / Selective File Modal
  const addModal = document.getElementById("torrent-add-modal");
  const addModalClose = document.getElementById("torrent-modal-close");
  const addModalCancel = document.getElementById("torrent-modal-cancel");
  const addModalStart = document.getElementById("torrent-modal-start");
  const addModalName = document.getElementById("torrent-modal-name");
  const addModalSize = document.getElementById("torrent-modal-size");
  const addModalFcount = document.getElementById("torrent-modal-fcount");
  const addModalSaveDir = document.getElementById("torrent-modal-savedir");
  const addModalPickDir = document.getElementById("torrent-modal-pickdir");
  const addModalSeq = document.getElementById("torrent-modal-seq");
  const addModalStopSeed = document.getElementById("torrent-modal-stopseed");
  const addModalFilesWrap = document.getElementById("torrent-modal-files-wrap");
  const addModalFilesList = document.getElementById("torrent-modal-files-list");
  const selAllBtn = document.getElementById("torrent-sel-all");
  const selNoneBtn = document.getElementById("torrent-sel-none");

  // Live Files Inspector Modal
  const filesModal = document.getElementById("torrent-files-modal");
  const filesModalClose = document.getElementById("tf-modal-close");
  const filesModalDone = document.getElementById("tf-modal-done");
  const filesModalTitle = document.getElementById("tf-modal-title");
  const filesModalList = document.getElementById("tf-modal-list");

  if (!queueList) return;

  let activeFilter = "all";
  let currentSettings = { save_dir: "", download_limit_kbps: 0, upload_limit_kbps: 0, stop_on_complete: true };
  let activePending = null;
  let pollTimer = null;
  let pollInFlight = false;
  let lastAutoOpenedPid = "";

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
    if (stopSeedChk && typeof s.stop_on_complete === "boolean") stopSeedChk.checked = s.stop_on_complete;
    if (dlLimitInput && document.activeElement !== dlLimitInput) dlLimitInput.value = String(s.download_limit_kbps || 0);
    if (ulLimitInput && document.activeElement !== ulLimitInput) ulLimitInput.value = String(s.upload_limit_kbps || 0);
    if (engineBadge) {
      engineBadge.textContent = s.available ? `libtorrent ${s.libtorrent_version || "2.x"} ✓` : "ยังไม่ติดตั้ง libtorrent";
      engineBadge.className = s.available ? "filedm-badge-green" : "filedm-badge-warn";
    }
  }

  function openAddModal(item) {
    if (!addModal || !item) return;
    activePending = item;
    if (addModalName) addModalName.textContent = item.name || "Torrent";
    if (addModalSize) addModalSize.textContent = item.total_str || "รอรับ Metadata";
    if (addModalFcount) addModalFcount.textContent = item.num_files ? `${item.num_files} ไฟล์` : "Magnet Link";
    if (addModalSaveDir) addModalSaveDir.value = item.save_dir || currentSettings.save_dir || "";
    if (addModalSeq) addModalSeq.checked = Boolean(item.sequential);
    if (addModalStopSeed) addModalStopSeed.checked = item.stop_on_complete !== false;

    const files = Array.isArray(item.files) ? item.files : [];
    if (files.length > 0 && addModalFilesWrap && addModalFilesList) {
      addModalFilesWrap.classList.remove("hidden");
      addModalFilesList.innerHTML = "";
      files.forEach((f) => {
        const row = document.createElement("label");
        row.className = "torrent-file-row";
        const left = document.createElement("div");
        left.className = "torrent-file-left";
        const chk = document.createElement("input");
        chk.type = "checkbox";
        chk.checked = true;
        chk.dataset.idx = String(f.index);
        const pathSpan = document.createElement("span");
        pathSpan.className = "torrent-file-path";
        pathSpan.textContent = f.path;
        pathSpan.title = f.path;
        left.appendChild(chk);
        left.appendChild(pathSpan);

        const right = document.createElement("span");
        right.className = "torrent-file-right";
        right.textContent = f.size_str || "";

        row.appendChild(left);
        row.appendChild(right);
        addModalFilesList.appendChild(row);
      });
    } else if (addModalFilesWrap) {
      addModalFilesWrap.classList.add("hidden");
    }

    addModal.classList.remove("hidden");
    setTimeout(() => addModalStart && addModalStart.focus(), 50);
  }

  function closeAddModal(discard = false) {
    if (addModal) addModal.classList.add("hidden");
    if (discard && activePending && activePending.pending_id) {
      fetch(`/api/torrent/pending/${encodeURIComponent(activePending.pending_id)}`, { method: "DELETE" }).catch(() => {});
    }
    activePending = null;
  }

  window.xtOpenTorrentDialog = async (pendingId) => {
    if (!pendingId) return;
    lastAutoOpenedPid = pendingId;
    try {
      const res = await fetch(`/api/torrent/pending/${encodeURIComponent(pendingId)}`, { cache: "no-store" });
      if (!res.ok) return;
      const item = await res.json();
      openAddModal(item);
    } catch {}
  };

  async function inspectLocalTorrentFile(file) {
    if (!file) return;
    showAlert("");
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await fetch("/api/torrent/inspect-file", { method: "POST", body: fd });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "ไม่สามารถอ่านไฟล์ .torrent ได้");
      openAddModal(data);
    } catch (err) {
      showAlert(err.message || "อ่านไฟล์ .torrent ไม่สำเร็จ");
    }
  }

  async function handleAddMagnetOrUrl() {
    const raw = (magnetInput?.value || "").trim();
    if (!raw) {
      showAlert("กรุณาวาง Magnet Link หรือลิงก์ไฟล์ .torrent ก่อน");
      return;
    }
    showAlert("");
    const orig = addMagnetBtn.textContent;
    addMagnetBtn.disabled = true;
    addMagnetBtn.textContent = "⏳ กำลังตรวจสอบ...";
    try {
      if (raw.toLowerCase().startsWith("magnet:?")) {
        const res = await fetch("/api/torrent/intercept", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url: raw }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.detail || "ลิงก์ Magnet ไม่ถูกต้อง");
        if (data.pending) openAddModal(data.pending);
      } else if (raw.startsWith("http://") || raw.startsWith("https://")) {
        const res = await fetch("/api/torrent/intercept", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url: raw }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.detail || "ไม่สามารถดึงไฟล์ .torrent จากลิงก์นี้ได้");
        if (data.pending) openAddModal(data.pending);
      } else {
        throw new Error("กรุณาวางลิงก์ magnet:? หรือลิงก์ http(s)://...torrent");
      }
      if (magnetInput) magnetInput.value = "";
    } catch (err) {
      showAlert(err.message || "เพิ่มบิทไม่สำเร็จ");
    } finally {
      addMagnetBtn.disabled = false;
      addMagnetBtn.textContent = orig;
    }
  }

  async function confirmAddModal() {
    if (!activePending || !activePending.pending_id) return;
    let selectedIndices = null;
    if (addModalFilesWrap && !addModalFilesWrap.classList.contains("hidden") && addModalFilesList) {
      selectedIndices = [];
      addModalFilesList.querySelectorAll('input[type="checkbox"]').forEach((chk) => {
        if (chk.checked) selectedIndices.push(parseInt(chk.dataset.idx, 10));
      });
    }
    const orig = addModalStart.textContent;
    addModalStart.disabled = true;
    addModalStart.textContent = "⏳ กำลังเริ่ม...";
    try {
      const res = await fetch("/api/torrent/confirm", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          pending_id: activePending.pending_id,
          save_dir: (addModalSaveDir?.value || "").trim() || currentSettings.save_dir,
          selected_indices: selectedIndices,
          sequential: Boolean(addModalSeq?.checked),
          stop_on_complete: Boolean(addModalStopSeed?.checked),
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "เริ่มดาวน์โหลดบิทไม่สำเร็จ");
      closeAddModal(false);
      const tabBtn = document.querySelector('[data-tab="torrent"]');
      if (tabBtn) tabBtn.click();
      pollQueue();
    } catch (err) {
      showAlert(err.message || "เริ่มดาวน์โหลดบิทไม่สำเร็จ");
    } finally {
      addModalStart.disabled = false;
      addModalStart.textContent = orig;
    }
  }

  async function openLiveFilesModal(infoHash, name) {
    if (!filesModal || !filesModalList) return;
    if (filesModalTitle) filesModalTitle.textContent = `📋 ไฟล์ใน: ${name}`;
    filesModalList.innerHTML = '<div style="padding:12px;color:var(--text-secondary);">กำลังโหลดรายชื่อไฟล์...</div>';
    filesModal.classList.remove("hidden");
    try {
      const res = await fetch(`/api/torrent/files/${encodeURIComponent(infoHash)}`, { cache: "no-store" });
      const data = await res.json();
      const files = data.files || [];
      filesModalList.innerHTML = "";
      if (!files.length) {
        filesModalList.innerHTML = '<div style="padding:12px;color:var(--text-secondary);">กำลังรอรับ Metadata จาก Peer กรุณาลองอีกครั้งในสักครู่</div>';
        return;
      }
      files.forEach((f) => {
        const row = document.createElement("label");
        row.className = "torrent-file-row";
        const left = document.createElement("div");
        left.className = "torrent-file-left";
        const chk = document.createElement("input");
        chk.type = "checkbox";
        chk.checked = Boolean(f.selected);
        chk.addEventListener("change", () => {
          fetch(`/api/torrent/file-priority/${encodeURIComponent(infoHash)}`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ priorities: { [f.index]: chk.checked ? 4 : 0 } }),
          }).catch(() => {});
        });
        const pathSpan = document.createElement("span");
        pathSpan.className = "torrent-file-path";
        pathSpan.textContent = f.path;
        pathSpan.title = f.path;
        left.appendChild(chk);
        left.appendChild(pathSpan);

        const right = document.createElement("span");
        right.className = "torrent-file-right";
        right.textContent = `${f.size_str} • ${f.progress}%`;

        row.appendChild(left);
        row.appendChild(right);
        filesModalList.appendChild(row);
      });
    } catch {
      filesModalList.innerHTML = '<div style="padding:12px;color:#f87171;">โหลดรายชื่อไฟล์ไม่สำเร็จ</div>';
    }
  }

  // Event wiring
  if (addMagnetBtn) addMagnetBtn.addEventListener("click", handleAddMagnetOrUrl);
  if (magnetInput) {
    magnetInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") handleAddMagnetOrUrl();
    });
  }
  if (pasteBtn && magnetInput) {
    pasteBtn.addEventListener("click", async () => {
      try {
        const txt = await navigator.clipboard.readText();
        if (txt) {
          magnetInput.value = txt.trim();
          magnetInput.focus();
        }
      } catch {
        showAlert("ไม่สามารถอ่านคลิปบอร์ดได้ กรุณากด Ctrl+V");
      }
    });
  }
  if (dropzone && fileInput) {
    dropzone.addEventListener("click", () => fileInput.click());
    fileInput.addEventListener("change", () => {
      if (fileInput.files && fileInput.files[0]) {
        inspectLocalTorrentFile(fileInput.files[0]);
        fileInput.value = "";
      }
    });
    dropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("dragover");
      const f = e.dataTransfer?.files?.[0];
      if (f) inspectLocalTorrentFile(f);
    });
  }

  function saveSpeedLimits() {
    fetch("/api/torrent/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        download_limit_kbps: Math.max(0, parseInt(dlLimitInput?.value || "0", 10) || 0),
        upload_limit_kbps: Math.max(0, parseInt(ulLimitInput?.value || "0", 10) || 0),
        stop_on_complete: Boolean(stopSeedChk?.checked),
      }),
    })
      .then((r) => r.json())
      .then(applySettingsUI)
      .catch(() => {});
  }
  if (stopSeedChk) stopSeedChk.addEventListener("change", saveSpeedLimits);
  if (dlLimitInput) dlLimitInput.addEventListener("change", saveSpeedLimits);
  if (ulLimitInput) ulLimitInput.addEventListener("change", saveSpeedLimits);

  if (pickDirBtn) {
    pickDirBtn.addEventListener("click", async () => {
      try {
        const res = await fetch("/api/torrent/pick-dir?save_default=1", { method: "POST" });
        const data = await res.json();
        if (data && data.save_dir && !data.cancelled) applySettingsUI({ save_dir: data.save_dir });
      } catch {}
    });
  }

  if (addModalClose) addModalClose.addEventListener("click", () => closeAddModal(true));
  if (addModalCancel) addModalCancel.addEventListener("click", () => closeAddModal(true));
  if (addModalStart) addModalStart.addEventListener("click", confirmAddModal);
  if (addModalPickDir) {
    addModalPickDir.addEventListener("click", async () => {
      try {
        const cur = encodeURIComponent(addModalSaveDir?.value || currentSettings.save_dir || "");
        const res = await fetch(`/api/torrent/pick-dir?initial_dir=${cur}&save_default=1`, { method: "POST" });
        const data = await res.json();
        if (data && data.save_dir && !data.cancelled) {
          if (addModalSaveDir) addModalSaveDir.value = data.save_dir;
          applySettingsUI({ save_dir: data.save_dir });
        }
      } catch {}
    });
  }
  if (selAllBtn && addModalFilesList) {
    selAllBtn.addEventListener("click", () => {
      addModalFilesList.querySelectorAll('input[type="checkbox"]').forEach((c) => (c.checked = true));
    });
  }
  if (selNoneBtn && addModalFilesList) {
    selNoneBtn.addEventListener("click", () => {
      addModalFilesList.querySelectorAll('input[type="checkbox"]').forEach((c) => (c.checked = false));
    });
  }

  if (filesModalClose) filesModalClose.addEventListener("click", () => filesModal.classList.add("hidden"));
  if (filesModalDone) filesModalDone.addEventListener("click", () => filesModal.classList.add("hidden"));

  filterBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      filterBtns.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activeFilter = btn.dataset.status || "all";
      pollQueue();
    });
  });

  function renderQueue(data) {
    if (data.settings) applySettingsUI(data.settings);

    const pendingList = Array.isArray(data.pending) ? data.pending : [];
    if (pendingList.length > 0 && addModal && addModal.classList.contains("hidden")) {
      const newest = pendingList[0];
      if (newest.pending_id && newest.pending_id !== lastAutoOpenedPid) {
        lastAutoOpenedPid = newest.pending_id;
        openAddModal(newest);
      }
    }

    const list = Array.isArray(data.torrents) ? data.torrents : [];
    if (countBadge) countBadge.textContent = `${list.length} งาน`;

    if (!list.length) {
      if (emptyState) emptyState.classList.remove("hidden");
      queueList.classList.add("hidden");
      queueList.innerHTML = "";
      scheduleNextPoll(1500);
      return;
    }

    if (emptyState) emptyState.classList.add("hidden");
    queueList.classList.remove("hidden");
    queueList.innerHTML = "";

    let hasActive = false;
    list.forEach((t) => {
      const isRunning = t.status === "downloading" || t.status === "seeding";
      if (isRunning) hasActive = true;

      const li = document.createElement("li");
      li.className = `idm-item ${isRunning ? "idm-item-active" : ""}`;

      const top = document.createElement("div");
      top.className = "idm-item-top";

      const title = document.createElement("div");
      title.className = "idm-item-title";
      title.textContent = `🧲 ${t.name}`;
      title.title = t.save_dir || t.name;

      const right = document.createElement("div");
      right.className = "filedm-action-btns";

      const pctBadge = document.createElement("span");
      pctBadge.className = `progress-percent ${t.status === "completed" || t.status === "seeding" ? "done" : ""}`;
      pctBadge.textContent = t.status === "completed" ? "100% ✓" : `${Number(t.progress || 0).toFixed(1)}%`;
      right.appendChild(pctBadge);

      if (t.paused) {
        const resBtn = document.createElement("button");
        resBtn.type = "button";
        resBtn.className = "filedm-mini-btn ok";
        resBtn.textContent = "▶ โหลดต่อ";
        resBtn.addEventListener("click", () => {
          fetch(`/api/torrent/resume/${encodeURIComponent(t.info_hash)}`, { method: "POST" }).then(pollQueue);
        });
        right.appendChild(resBtn);
      } else {
        const pauseBtn = document.createElement("button");
        pauseBtn.type = "button";
        pauseBtn.className = "filedm-mini-btn warn";
        pauseBtn.textContent = "⏸ หยุด";
        pauseBtn.addEventListener("click", () => {
          fetch(`/api/torrent/pause/${encodeURIComponent(t.info_hash)}`, { method: "POST" }).then(pollQueue);
        });
        right.appendChild(pauseBtn);
      }

      const seqBtn = document.createElement("button");
      seqBtn.type = "button";
      seqBtn.className = `filedm-mini-btn ${t.sequential ? "ok" : ""}`;
      seqBtn.title = "โหลดแบบเรียงชิ้นส่วนต้นไปท้าย (Sequential)";
      seqBtn.textContent = t.sequential ? "🎬 เรียงลำดับ: เปิด" : "🎬 เรียงลำดับ";
      seqBtn.addEventListener("click", () => {
        fetch(`/api/torrent/sequential/${encodeURIComponent(t.info_hash)}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: !t.sequential }),
        }).then(pollQueue);
      });
      right.appendChild(seqBtn);

      const filesBtn = document.createElement("button");
      filesBtn.type = "button";
      filesBtn.className = "filedm-mini-btn";
      filesBtn.textContent = "📋 ไฟล์";
      filesBtn.addEventListener("click", () => openLiveFilesModal(t.info_hash, t.name));
      right.appendChild(filesBtn);

      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "filedm-mini-btn";
      openBtn.textContent = "📂 เปิดโฟลเดอร์";
      openBtn.addEventListener("click", () => {
        fetch(`/api/torrent/open-dir/${encodeURIComponent(t.info_hash)}`, { method: "POST" }).catch(() => {});
      });
      right.appendChild(openBtn);

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "filedm-mini-btn danger";
      delBtn.textContent = "ลบ";
      delBtn.addEventListener("click", () => {
        const delFiles = confirm(`ต้องการลบไฟล์ที่ดาวน์โหลดในเครื่องของ "${t.name}" ด้วยหรือไม่?\n\n• กด OK = ลบคิว + ลบไฟล์ในเครื่อง\n• กด Cancel = ลบเฉพาะคิว (เก็บไฟล์ไว้)`);
        fetch(`/api/torrent/${encodeURIComponent(t.info_hash)}?delete_files=${delFiles ? 1 : 0}`, {
          method: "DELETE",
        }).then(pollQueue);
      });
      right.appendChild(delBtn);

      top.appendChild(title);
      top.appendChild(right);
      li.appendChild(top);

      // Progress bar
      const track = document.createElement("div");
      track.className = "idm-main-track";
      const fill = document.createElement("div");
      fill.className = `idm-main-fill ${t.progress >= 100 ? "done" : isRunning ? "running" : ""}`;
      fill.style.width = `${Math.min(100, Math.max(0, Number(t.progress || 0)))}%`;
      track.appendChild(fill);
      li.appendChild(track);

      // Meta row
      const meta = document.createElement("div");
      meta.className = "idm-item-meta";
      const leftMeta = document.createElement("span");
      leftMeta.textContent = `${t.status_text} • Seeds: ${t.seeds} • Peers: ${t.peers} • Ratio: ${t.ratio}`;
      const rightMeta = document.createElement("span");
      const parts = [`${t.downloaded_str} / ${t.total_str}`, `↓ ${t.dl_speed}`, `↑ ${t.ul_speed}`];
      if (t.eta) parts.push(`เหลือ ${t.eta}`);
      rightMeta.textContent = parts.join(" • ");
      meta.appendChild(leftMeta);
      meta.appendChild(rightMeta);
      li.appendChild(meta);

      queueList.appendChild(li);
    });

    scheduleNextPoll(hasActive ? 1000 : 2000);
  }

  function scheduleNextPoll(delayMs) {
    if (pollTimer) clearTimeout(pollTimer);
    pollTimer = setTimeout(pollQueue, delayMs);
  }

  function pollQueue() {
    if (pollInFlight) return;
    pollInFlight = true;
    fetch(`/api/torrent/queue?status=${encodeURIComponent(activeFilter)}`, { cache: "no-store" })
      .then((r) => r.json())
      .then((data) => {
        pollInFlight = false;
        renderQueue(data);
      })
      .catch(() => {
        pollInFlight = false;
        scheduleNextPoll(2000);
      });
  }

  window._xtPollTorrentNow = pollQueue;
  window.addEventListener("focus", pollQueue);
  pollQueue();

  // =========================================================================
  // Torrent Creator Modal (Create .torrent to Seed / Share)
  // =========================================================================
  const openCreatorBtn = document.getElementById("torrent-open-creator-btn");
  const tcModal = document.getElementById("torrent-creator-modal");
  const tcCloseBtn = document.getElementById("tc-modal-close");
  const tcCancelBtn = document.getElementById("tc-modal-cancel");
  const tcCreateBtn = document.getElementById("tc-create-btn");
  const tcSourcePath = document.getElementById("tc-source-path");
  const tcSourceMeta = document.getElementById("tc-source-meta");
  const tcPickFileBtn = document.getElementById("tc-pick-file-btn");
  const tcPickFolderBtn = document.getElementById("tc-pick-folder-btn");
  const tcFormatSelect = document.getElementById("tc-format-select");
  const tcPieceSelect = document.getElementById("tc-piece-select");
  const tcTrackersInput = document.getElementById("tc-trackers-input");
  const tcFillPublicBtn = document.getElementById("tc-fill-public-trackers");
  const tcCommentInput = document.getElementById("tc-comment-input");
  const tcOutputDir = document.getElementById("tc-output-dir");
  const tcPickOutDirBtn = document.getElementById("tc-pick-outdir-btn");
  const tcPrivateChk = document.getElementById("tc-private-chk");
  const tcSeedNowChk = document.getElementById("tc-seed-now-chk");
  const tcProgressWrap = document.getElementById("tc-progress-wrap");
  const tcProgressMsg = document.getElementById("tc-progress-msg");
  const tcProgressPct = document.getElementById("tc-progress-pct");
  const tcProgressFill = document.getElementById("tc-progress-fill");
  const tcResultBox = document.getElementById("tc-result-box");
  const tcResultPath = document.getElementById("tc-result-path");
  const tcOpenResultBtn = document.getElementById("tc-open-result-btn");
  const tcCopyMagnetBtn = document.getElementById("tc-copy-magnet-btn");
  const tcAlert = document.getElementById("tc-alert");

  const PUBLIC_TRACKERS = [
    "udp://tracker.opentrackr.org:1337/announce",
    "udp://open.stealth.si:80/announce",
    "udp://tracker.torrent.eu.org:451/announce",
    "udp://exodus.desync.com:6969/announce",
    "https://tracker.tamersunion.org:443/announce",
  ].join("\n");

  let tcPollTimer = null;
  let lastCreatedTorrentPath = "";
  let lastCreatedMagnet = "";

  function showTcAlert(msg) {
    if (!tcAlert) return;
    if (!msg) {
      tcAlert.classList.add("hidden");
      tcAlert.textContent = "";
      return;
    }
    tcAlert.textContent = msg;
    tcAlert.classList.remove("hidden");
  }

  function resetTcProgress() {
    if (tcPollTimer) {
      clearInterval(tcPollTimer);
      tcPollTimer = null;
    }
    if (tcProgressWrap) tcProgressWrap.classList.add("hidden");
    if (tcResultBox) tcResultBox.classList.add("hidden");
    showTcAlert("");
  }

  function openTcModal() {
    if (!tcModal) return;
    resetTcProgress();
    tcModal.classList.remove("hidden");
  }

  function closeTcModal() {
    if (tcPollTimer) {
      clearInterval(tcPollTimer);
      tcPollTimer = null;
    }
    if (tcModal) tcModal.classList.add("hidden");
  }

  async function pickSource(mode) {
    showTcAlert("");
    try {
      const res = await fetch(`/api/torrent/pick-source?mode=${mode}`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "เลือกไฟล์ไม่สำเร็จ");
      if (data.cancelled) return;
      if (tcSourcePath) tcSourcePath.value = data.path || "";
      if (tcOutputDir && !tcOutputDir.value) tcOutputDir.value = data.default_output_dir || "";
      if (tcSourceMeta) {
        tcSourceMeta.textContent = `${data.is_dir ? "📂 โฟลเดอร์" : "📄 ไฟล์"}: ${data.name} • ${data.file_count} ไฟล์ • ขนาดรวม ${data.total_str}`;
        tcSourceMeta.classList.remove("hidden");
      }
    } catch (err) {
      showTcAlert(err.message || "ไม่สามารถเลือกไฟล์ต้นทางได้");
    }
  }

  if (openCreatorBtn) openCreatorBtn.addEventListener("click", openTcModal);
  if (tcCloseBtn) tcCloseBtn.addEventListener("click", closeTcModal);
  if (tcCancelBtn) tcCancelBtn.addEventListener("click", closeTcModal);
  if (tcPickFileBtn) tcPickFileBtn.addEventListener("click", () => pickSource("file"));
  if (tcPickFolderBtn) tcPickFolderBtn.addEventListener("click", () => pickSource("folder"));

  if (tcFillPublicBtn && tcTrackersInput) {
    tcFillPublicBtn.addEventListener("click", () => {
      tcTrackersInput.value = PUBLIC_TRACKERS;
    });
  }

  if (tcPickOutDirBtn) {
    tcPickOutDirBtn.addEventListener("click", async () => {
      try {
        const cur = encodeURIComponent(tcOutputDir?.value || currentSettings.save_dir || "");
        const res = await fetch(`/api/torrent/pick-dir?initial_dir=${cur}&save_default=0`, { method: "POST" });
        const data = await res.json();
        if (data && data.save_dir && !data.cancelled && tcOutputDir) {
          tcOutputDir.value = data.save_dir;
        }
      } catch {}
    });
  }

  if (tcOpenResultBtn) {
    tcOpenResultBtn.addEventListener("click", () => {
      if (!lastCreatedTorrentPath) return;
      fetch("/api/torrent/open-path", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: lastCreatedTorrentPath }),
      }).catch(() => {});
    });
  }

  if (tcCopyMagnetBtn) {
    tcCopyMagnetBtn.addEventListener("click", async () => {
      if (!lastCreatedMagnet) return;
      const orig = tcCopyMagnetBtn.textContent;
      try {
        await navigator.clipboard.writeText(lastCreatedMagnet);
        tcCopyMagnetBtn.textContent = "✅ คัดลอก Magnet Link แล้ว!";
      } catch {
        tcCopyMagnetBtn.textContent = "❌ คัดลอกไม่สำเร็จ";
      }
      setTimeout(() => (tcCopyMagnetBtn.textContent = orig), 2000);
    });
  }

  if (tcCreateBtn) {
    tcCreateBtn.addEventListener("click", async () => {
      const src = (tcSourcePath?.value || "").trim();
      if (!src) {
        showTcAlert("กรุณาเลือกไฟล์หรือโฟลเดอร์ต้นทางก่อน");
        return;
      }
      resetTcProgress();
      const trackers = (tcTrackersInput?.value || "")
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);

      const orig = tcCreateBtn.textContent;
      tcCreateBtn.disabled = true;
      tcCreateBtn.textContent = "⏳ กำลังสร้างไฟล์ .torrent...";
      if (tcProgressWrap) tcProgressWrap.classList.remove("hidden");

      try {
        const res = await fetch("/api/torrent/create", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            source_path: src,
            output_dir: (tcOutputDir?.value || "").trim(),
            trackers,
            comment: (tcCommentInput?.value || "").trim(),
            private: Boolean(tcPrivateChk?.checked),
            piece_size_kb: parseInt(tcPieceSelect?.value || "0", 10) || 0,
            torrent_format: tcFormatSelect?.value || "v1",
            start_seeding: Boolean(tcSeedNowChk?.checked),
          }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.detail || "เริ่มสร้างไฟล์ .torrent ไม่สำเร็จ");

        const jobId = data.job_id;
        tcPollTimer = setInterval(async () => {
          try {
            const pr = await fetch(`/api/torrent/create/progress/${encodeURIComponent(jobId)}`, { cache: "no-store" });
            const job = await pr.json();
            const pct = Math.min(100, Math.max(0, Number(job.progress || 0)));
            if (tcProgressFill) tcProgressFill.style.width = `${pct}%`;
            if (tcProgressPct) tcProgressPct.textContent = `${pct.toFixed(0)}%`;
            if (tcProgressMsg) tcProgressMsg.textContent = job.message || "กำลังคำนวณ Hash...";

            if (job.status === "completed") {
              clearInterval(tcPollTimer);
              tcPollTimer = null;
              tcCreateBtn.disabled = false;
              tcCreateBtn.textContent = orig;
              lastCreatedTorrentPath = job.torrent_path || "";
              lastCreatedMagnet = job.magnet_uri || "";
              if (tcResultPath) {
                tcResultPath.textContent = `ไฟล์: ${job.torrent_path} • InfoHash: ${job.info_hash}${job.seeding ? " • กำลังปล่อยไฟล์ (Seeding 100%)" : ""}`;
              }
              if (tcResultBox) tcResultBox.classList.remove("hidden");
              pollQueue();
            } else if (job.status === "error") {
              clearInterval(tcPollTimer);
              tcPollTimer = null;
              tcCreateBtn.disabled = false;
              tcCreateBtn.textContent = orig;
              showTcAlert(job.error || "สร้างไฟล์ .torrent ไม่สำเร็จ");
            }
          } catch {}
        }, 300);
      } catch (err) {
        tcCreateBtn.disabled = false;
        tcCreateBtn.textContent = orig;
        showTcAlert(err.message || "สร้างไฟล์ .torrent ไม่สำเร็จ");
      }
    });
  }
})();
