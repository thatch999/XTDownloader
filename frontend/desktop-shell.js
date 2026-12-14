(() => {
  const isDesktop =
    Boolean(window.pywebview) ||
    new URLSearchParams(window.location.search).get("desktop") === "1";

  if (!isDesktop) return;

  document.body.classList.add("desktop-app");

  const appShell = document.querySelector(".app-shell");
  const mainNav = document.querySelector(".main-nav");
  const mainContent = document.querySelector(".main-content");
  const cmdPanel = document.getElementById("cmd-log-panel");
  const cmdBody = document.getElementById("cmd-log-body");
  const cmdToggleBtn = document.getElementById("cmd-toggle-btn");
  const cmdLatestPreview = document.getElementById("cmd-latest-preview");
  const deviceBadge = document.getElementById("device-badge");
  const addonCenterBtn = document.getElementById("addon-center-btn");
  const pikaThemeBtn = document.getElementById("pika-theme-btn");
  const tempCleanBtn = document.getElementById("temp-clean-btn");
  const extInstallBadge = document.getElementById("ext-install-badge");

  if (!appShell || !mainNav || !mainContent) return;

  // -----------------------------------------------------------------------
  // 1. Custom Frameless Windows 11 Title Bar (Draggable!)
  // -----------------------------------------------------------------------
  const titlebar = document.createElement("div");
  titlebar.id = "win-titlebar";
  titlebar.className = "win-titlebar";

  const titleLeft = document.createElement("div");
  titleLeft.className = "win-title-left pywebview-drag-region";
  titleLeft.innerHTML = `
    <img class="win-title-icon" src="/static/favicon.png?v=4.3" alt="XT" draggable="false" />
    <span class="win-title-name">XT Downloader</span>
    <span class="win-title-tag">DESKTOP</span>
  `;

  // Double-click titlebar to maximize/restore (native Windows behavior)
  titleLeft.addEventListener("dblclick", () => {
    window.pywebview?.api?.toggle_maximize?.();
  });

  const titleMeta = document.createElement("div");
  titleMeta.className = "win-title-meta pywebview-drag-region";
  const gpuPill = document.createElement("span");
  gpuPill.id = "win-gpu-pill";
  gpuPill.className = "win-title-pill gpu hidden";
  titleMeta.appendChild(gpuPill);

  const controls = document.createElement("div");
  controls.className = "win-caption-controls";

  const minBtn = document.createElement("button");
  minBtn.type = "button";
  minBtn.className = "win-cap-btn";
  minBtn.title = "ย่อหน้าต่าง";
  minBtn.innerHTML =
    '<svg width="11" height="11" viewBox="0 0 11 11"><path d="M1 5.5h9" stroke="currentColor" stroke-width="1.2"/></svg>';
  minBtn.addEventListener("click", () => window.pywebview?.api?.minimize?.());

  const maxBtn = document.createElement("button");
  maxBtn.type = "button";
  maxBtn.className = "win-cap-btn";
  maxBtn.title = "ขยายเต็มจอ / คืนขนาด";
  maxBtn.innerHTML =
    '<svg width="10" height="10" viewBox="0 0 10 10"><rect x="1" y="1" width="8" height="8" fill="none" stroke="currentColor" stroke-width="1.2"/></svg>';
  maxBtn.addEventListener("click", () => window.pywebview?.api?.toggle_maximize?.());

  const closeBtn = document.createElement("button");
  closeBtn.type = "button";
  closeBtn.className = "win-cap-btn close";
  closeBtn.title = "ย่อลง System Tray (ยังรับงานจาก Extension ต่อได้)";
  closeBtn.innerHTML =
    '<svg width="10" height="10" viewBox="0 0 10 10"><path d="M1.2 1.2L8.8 8.8M8.8 1.2L1.2 8.8" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/></svg>';
  closeBtn.addEventListener("click", () => window.pywebview?.api?.close_to_tray?.());

  controls.appendChild(minBtn);
  controls.appendChild(maxBtn);
  controls.appendChild(closeBtn);

  titlebar.appendChild(titleLeft);
  titlebar.appendChild(titleMeta);
  titlebar.appendChild(controls);

  // -----------------------------------------------------------------------
  // 2. Desktop Body: Left Navigation Sidebar + Edge-to-Edge Workspace
  // -----------------------------------------------------------------------
  const bodyWrap = document.createElement("div");
  bodyWrap.className = "win-body";

  const sidebar = document.createElement("aside");
  sidebar.id = "win-sidebar";
  sidebar.className = "win-sidebar";

  const navLabel = document.createElement("div");
  navLabel.className = "win-sidebar-label";
  navLabel.textContent = "เครื่องมือหลัก";
  sidebar.appendChild(navLabel);
  sidebar.appendChild(mainNav);

  const spacer = document.createElement("div");
  spacer.className = "win-sidebar-spacer";
  sidebar.appendChild(spacer);

  const sysLabel = document.createElement("div");
  sysLabel.className = "win-sidebar-label";
  sysLabel.textContent = "จัดการระบบ";
  sidebar.appendChild(sysLabel);

  const sideFooter = document.createElement("div");
  sideFooter.className = "win-sidebar-footer";

  const openDirQuick = document.createElement("button");
  openDirQuick.type = "button";
  openDirQuick.className = "win-quick-dir-btn";
  openDirQuick.textContent = "📂 โฟลเดอร์ดาวน์โหลด";
  openDirQuick.addEventListener("click", () => {
    fetch("/api/ext/open-dir", { method: "POST" }).catch(() => {});
  });
  sideFooter.appendChild(openDirQuick);

  if (addonCenterBtn) sideFooter.appendChild(addonCenterBtn);
  if (pikaThemeBtn) sideFooter.appendChild(pikaThemeBtn);
  if (tempCleanBtn) sideFooter.appendChild(tempCleanBtn);

  sidebar.appendChild(sideFooter);

  const workspace = document.createElement("div");
  workspace.id = "win-workspace";
  workspace.className = "win-workspace";
  workspace.appendChild(mainContent);

  bodyWrap.appendChild(sidebar);
  bodyWrap.appendChild(workspace);

  // -----------------------------------------------------------------------
  // 3. Docked Bottom Terminal Drawer + Fixed Windows Status Bar (28px)
  // -----------------------------------------------------------------------
  const statusbar = document.createElement("div");
  statusbar.id = "win-statusbar";
  statusbar.className = "win-statusbar";

  const sbLeft = document.createElement("div");
  sbLeft.className = "win-sb-left";
  sbLeft.innerHTML = '<span><span class="win-sb-dot"></span>พร้อมใช้งาน (:8000)</span>';

  const sbExtSpan = document.createElement("span");
  sbExtSpan.id = "win-sb-ext";
  sbExtSpan.textContent = "Extension: กำลังเช็ก...";
  sbLeft.appendChild(sbExtSpan);

  const sbLogBtn = document.createElement("button");
  sbLogBtn.type = "button";
  sbLogBtn.className = "win-sb-log-btn";
  sbLogBtn.title = "คลิกเพื่อกาง / พับหน้าต่าง Terminal Log";
  sbLogBtn.textContent = "▶ TERMINAL LOG: พร้อมใช้งาน ▴";

  // Live Download Progress Indicator on Bottom Bar (Auto-hides at 100%)
  const sbDlPill = document.createElement("button");
  sbDlPill.id = "win-sb-dl-pill";
  sbDlPill.type = "button";
  sbDlPill.className = "win-sb-dl-pill hidden";
  sbDlPill.title = "คลิกเพื่อเปิด / ดึงหน้าต่างดาวน์โหลดแยกแบบ IDM ขึ้นมาด้านหน้า";
  sbDlPill.innerHTML = `
    <span class="win-sb-dl-label" id="win-sb-dl-label">⬇ 0%</span>
    <span class="win-sb-dl-track"><span class="win-sb-dl-fill" id="win-sb-dl-fill"></span></span>
    <span class="win-sb-dl-speed" id="win-sb-dl-speed"></span>
  `;

  const sbRight = document.createElement("div");
  sbRight.className = "win-sb-right";
  const sbVerSpan = document.createElement("span");
  sbVerSpan.textContent = "XT Downloader v4.12.0";
  sbRight.appendChild(sbVerSpan);
  fetch("/api/health", { cache: "no-store" })
    .then((r) => r.json())
    .then((d) => {
      if (d && d.version) sbVerSpan.textContent = `XT Downloader v${d.version}`;
    })
    .catch(() => {});

  statusbar.appendChild(sbLeft);
  statusbar.appendChild(sbLogBtn);
  statusbar.appendChild(sbDlPill);
  statusbar.appendChild(sbRight);

  // Hide CMD panel into drawer by default; clicking status bar button toggles it cleanly
  if (cmdPanel) {
    cmdPanel.classList.add("win-drawer-hidden");
    sbLogBtn.addEventListener("click", () => {
      const willShow = cmdPanel.classList.contains("win-drawer-hidden");
      cmdPanel.classList.toggle("win-drawer-hidden", !willShow);
      if (willShow && cmdBody && cmdBody.classList.contains("collapsed") && cmdToggleBtn) {
        cmdToggleBtn.click();
      }
    });
  }

  // Mount new Desktop App Frame inside .app-shell
  appShell.insertBefore(titlebar, appShell.firstChild);
  appShell.insertBefore(bodyWrap, cmdPanel || null);
  appShell.appendChild(statusbar);

  // Sync live GPU label, Extension status, and latest Log line into Title Bar & Status Bar
  const syncLiveStatus = () => {
    if (deviceBadge && !deviceBadge.classList.contains("hidden") && deviceBadge.textContent.trim()) {
      gpuPill.textContent = deviceBadge.textContent.trim();
      gpuPill.classList.remove("hidden");
    }
    if (extInstallBadge && extInstallBadge.textContent.trim()) {
      sbExtSpan.textContent = `Extension: ${extInstallBadge.textContent.trim().replace(/^●\s*/, "")}`;
    }
    if (cmdLatestPreview && cmdLatestPreview.textContent.trim()) {
      sbLogBtn.textContent = `▶ LOG: ${cmdLatestPreview.textContent.trim()} ▴`;
    }
  };
  setInterval(syncLiveStatus, 1000);
  syncLiveStatus();

  // Live Active Download Percentage on Bottom Bar + Main Taskbar Progress (auto-hides at 100%)
  const sbDlLabel = document.getElementById("win-sb-dl-label");
  const sbDlFill = document.getElementById("win-sb-dl-fill");
  const sbDlSpeed = document.getElementById("win-sb-dl-speed");
  let lastPrimaryTask = null;
  let wasDownloading = false;
  let hidePillTimer = null;
  let dlSummaryTimer = null;

  sbDlPill.addEventListener("click", () => {
    if (!lastPrimaryTask) return;
    fetch(
      `/api/downloads/open-popup/${encodeURIComponent(lastPrimaryTask.source)}/${encodeURIComponent(lastPrimaryTask.task_id)}`,
      { method: "POST" }
    ).catch(() => {});
  });

  async function pollActiveDownloadsBar() {
    let nextMs = 1300;
    try {
      const res = await fetch("/api/downloads/active-summary", { cache: "no-store" });
      if (res.ok) {
        const d = await res.json();
        const cnt = Number(d.active_count || 0);
        const pct = Math.min(100, Math.max(0, Number(d.overall_progress || 0)));

        if (cnt > 0) {
          wasDownloading = true;
          lastPrimaryTask = d.primary_task || null;
          if (hidePillTimer) {
            clearTimeout(hidePillTimer);
            hidePillTimer = null;
          }
          sbDlPill.classList.remove("hidden", "done-fade");
          if (sbDlLabel) {
            sbDlLabel.textContent =
              cnt > 1 ? `⬇ กำลังโหลด ${cnt} งาน • ${pct.toFixed(1)}%` : `⬇ กำลังโหลด ${pct.toFixed(1)}%`;
          }
          if (sbDlFill) sbDlFill.style.width = `${pct}%`;
          if (sbDlSpeed) sbDlSpeed.textContent = d.total_speed_str || "";
          window.pywebview?.api?.update_main_taskbar?.(cnt, pct);
          nextMs = 450;
        } else {
          window.pywebview?.api?.update_main_taskbar?.(0, 0);
          if (wasDownloading) {
            wasDownloading = false;
            lastPrimaryTask = null;
            if (sbDlLabel) sbDlLabel.textContent = "✅ 100%";
            if (sbDlFill) sbDlFill.style.width = "100%";
            if (sbDlSpeed) sbDlSpeed.textContent = "";
            sbDlPill.classList.add("done-fade");
            hidePillTimer = setTimeout(() => {
              sbDlPill.classList.add("hidden");
              sbDlPill.classList.remove("done-fade");
            }, 1100);
          } else if (!hidePillTimer) {
            sbDlPill.classList.add("hidden");
          }
        }
      }
    } catch {}
    if (dlSummaryTimer) clearTimeout(dlSummaryTimer);
    dlSummaryTimer = setTimeout(pollActiveDownloadsBar, nextMs);
  }
  pollActiveDownloadsBar();

  // Disable browser right-click context menu on UI chrome (keep normal menu inside text inputs!)
  document.addEventListener("contextmenu", (e) => {
    const tag = (e.target && e.target.tagName) || "";
    const editable =
      tag === "INPUT" ||
      tag === "TEXTAREA" ||
      (e.target && e.target.isContentEditable);
    if (!editable) {
      e.preventDefault();
    }
  });

  // Open target="_blank" external links cleanly in the user's real default browser
  document.addEventListener("click", (e) => {
    const a = e.target && e.target.closest && e.target.closest('a[target="_blank"]');
    if (!a) return;
    const href = a.getAttribute("href") || "";
    if (href && window.pywebview?.api?.open_external) {
      e.preventDefault();
      window.pywebview.api.open_external(href);
    }
  });
})();
