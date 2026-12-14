const SERVER_BASE = "http://127.0.0.1:8000";

// In-memory cache mirrored to chrome.storage.session so MV3 service worker sleep doesn't drop items
const tabMedia = new Map(); // tabId -> Map<url, item>
const reqHeadersCache = new Map(); // requestId -> { referer, origin, ts }
const probedHlsUrls = new Set(); // avoid re-probing the same M3U8 URL repeatedly
const socialInfoCache = new Map(); // url -> { ts, items, title }
const socialProbing = new Set(); // urls currently being probed via /api/info

const EXT_VERSION =
  (typeof chrome !== "undefined" &&
    chrome.runtime &&
    chrome.runtime.getManifest &&
    chrome.runtime.getManifest().version) ||
  "1.2.0";

const SOCIAL_PATTERNS = [
  { key: "youtube", label: "YouTube", re: /^https?:\/\/(?:www\.|m\.|music\.)?(?:youtube\.com\/(?:watch|shorts)|youtu\.be\/)/i },
  { key: "x", label: "X / Twitter", re: /^https?:\/\/(?:www\.|mobile\.)?(?:x\.com|twitter\.com)\/.+\/status\//i },
  { key: "facebook_reel", label: "Facebook Reel", re: /^https?:\/\/(?:www\.|m\.|web\.)?facebook\.com\/(?:reel\/|share\/r\/)/i },
  { key: "facebook", label: "Facebook Video", re: /^https?:\/\/(?:www\.|m\.|web\.)?(?:facebook\.com\/(?:watch|.*\/videos\/|share\/v\/)|fb\.watch\/)/i },
  { key: "instagram_reel", label: "Instagram Reel", re: /^https?:\/\/(?:www\.|m\.)?instagram\.com\/(?:reel|reels)\//i },
  { key: "instagram", label: "Instagram", re: /^https?:\/\/(?:www\.|m\.)?instagram\.com\/(?:p|tv)\//i },
  { key: "tiktok", label: "TikTok", re: /^https?:\/\/(?:www\.|m\.|vm\.|vt\.)?tiktok\.com\//i },
];

function detectSocialPage(url) {
  if (!url) return null;
  for (const p of SOCIAL_PATTERNS) {
    if (p.re.test(url)) return p;
  }
  return null;
}

function getHeader(headers, name) {
  if (!headers) return "";
  const low = name.toLowerCase();
  const h = headers.find((x) => (x.name || "").toLowerCase() === low);
  return h ? h.value || "" : "";
}

function parseTotalSize(contentLengthHeader, contentRangeHeader) {
  // HTTP 206 Partial Content: "bytes 0-1048575/1850000000"
  if (contentRangeHeader) {
    const m = /\/(\d+)\s*$/.exec(contentRangeHeader);
    if (m) return parseInt(m[1], 10);
  }
  if (contentLengthHeader && /^\d+$/.test(contentLengthHeader.trim())) {
    return parseInt(contentLengthHeader.trim(), 10);
  }
  return 0;
}

function isIgnoredSegment(url) {
  const low = url.toLowerCase();
  if (low.startsWith("http://127.0.0.1:8000") || low.startsWith("http://localhost:8000")) return true;
  if (low.includes("googlevideo.com/videoplayback")) return true;
  const clean = low.split("?")[0];
  if (
    clean.endsWith(".ts") ||
    clean.endsWith(".m4s") ||
    clean.endsWith(".vtt") ||
    clean.endsWith(".srt") ||
    clean.endsWith(".jpg") ||
    clean.endsWith(".jpeg") ||
    clean.endsWith(".png") ||
    clean.endsWith(".webp") ||
    clean.endsWith(".gif") ||
    clean.endsWith(".svg") ||
    clean.endsWith(".css") ||
    clean.endsWith(".js") ||
    clean.endsWith(".woff") ||
    clean.endsWith(".woff2")
  ) {
    return true;
  }
  return false;
}

function extractQualityHint(url) {
  const m = url.match(/(?:^|[^0-9])(2160|1440|1080|720|480|360)p?(?:[^0-9]|$)/i);
  if (m) return `${m[1]}p`;
  if (/master/i.test(url)) return "Master HD";
  if (/playlist|index/i.test(url)) return "Auto";
  return "";
}

function classifyMediaRequest(url, contentType, totalSize) {
  if (isIgnoredSegment(url)) return null;
  const lowUrl = url.toLowerCase();
  const cleanPath = lowUrl.split("?")[0];
  const ct = (contentType || "").toLowerCase();

  // 1. HLS / DASH manifests (including disguised query/path playlists on movie sites)
  const isM3u8 =
    cleanPath.endsWith(".m3u8") ||
    cleanPath.endsWith(".m3u") ||
    lowUrl.includes(".m3u8?") ||
    lowUrl.includes(".m3u8&") ||
    lowUrl.includes("format=m3u8") ||
    ct.includes("mpegurl") ||
    ct.includes("x-mpegurl");

  const isDash =
    cleanPath.endsWith(".mpd") ||
    lowUrl.includes(".mpd?") ||
    ct.includes("dash+xml");

  if (isM3u8 || isDash) {
    const qHint = extractQualityHint(url);
    return {
      kind: "hls",
      badge: isDash ? "DASH MPD" : qHint ? `HLS ${qHint}` : "HLS M3U8",
      isMaster: /master/i.test(lowUrl),
    };
  }

  // Disguised HLS playlists (e.g. /hls/master, /manifest.txt with text/plain or octet-stream)
  if (
    (/\/hls\/|\/m3u8\/|master\.txt|playlist\.txt|index\.txt/.test(lowUrl) ||
      (/[?&](?:type|ext|format)=m3u8/i.test(lowUrl))) &&
    (ct.includes("text/") || ct.includes("octet-stream") || ct === "")
  ) {
    return {
      kind: "hls",
      badge: "HLS Stream",
      isMaster: /master/i.test(lowUrl),
    };
  }

  // 2. Direct video files (MP4, WebM, MKV, MOV, M4V — including HTTP 206 Content-Range)
  const isVideoExt = /\.(mp4|webm|mkv|mov|m4v|flv)$/.test(cleanPath);
  const isVideoMime = ct.startsWith("video/") && !ct.includes("mp2t");
  const isDisguisedMp4 =
    (ct.includes("octet-stream") || ct === "") &&
    (lowUrl.includes("mime=video") || lowUrl.includes(".mp4?") || lowUrl.includes("/video/"));

  if (isVideoExt || isVideoMime || isDisguisedMp4) {
    // Filter out tiny tracking/preview clips (< 300 KB) if total size is known
    if (totalSize > 0 && totalSize < 300 * 1024) return null;
    const extMatch = cleanPath.match(/\.(mp4|webm|mkv|mov|m4v|flv)$/);
    const qHint = extractQualityHint(url);
    const baseBadge = extMatch ? extMatch[1].toUpperCase() : "VIDEO";
    return {
      kind: "direct",
      badge: qHint ? `${baseBadge} ${qHint}` : baseBadge,
      isMaster: false,
    };
  }

  return null;
}

function scoreMediaItem(item) {
  if (item.isSocialPage) return 10000;
  let score = 0;
  const low = (item.url || "").toLowerCase();
  if (item.kind === "hls") {
    score += 500;
    if (item.isMaster || low.includes("master")) score += 200;
    if (low.includes("2160") || low.includes("4k")) score += 120;
    else if (low.includes("1080")) score += 100;
    else if (low.includes("720")) score += 70;
    else if (low.includes("480")) score += 30;
  } else if (item.kind === "direct") {
    score += 350;
    if (item.size > 0) {
      // Larger video files (movies) rank far above short pre-roll ads
      score += Math.min(400, Math.floor(item.size / (2 * 1024 * 1024)));
    }
  }
  // Penalize obvious ad URLs
  if (/(?:\/ads?\/|preroll|doubleclick|googlesyndication|vast|vpaid|banner)/i.test(low)) {
    score -= 450;
  }
  return score;
}

function sortMediaItems(items) {
  return [...items].sort((a, b) => {
    const diff = scoreMediaItem(b) - scoreMediaItem(a);
    if (diff !== 0) return diff;
    return (b.foundAt || 0) - (a.foundAt || 0);
  });
}

function saveTabMediaToSession(tabId) {
  const map = tabMedia.get(tabId);
  const arr = map ? Array.from(map.values()) : [];
  if (chrome.storage && chrome.storage.session) {
    chrome.storage.session.set({ [`tab_${tabId}`]: arr }).catch(() => {});
  }
}

async function loadTabMedia(tabId) {
  if (tabMedia.has(tabId)) {
    return Array.from(tabMedia.get(tabId).values());
  }
  try {
    if (!chrome.storage || !chrome.storage.session) return [];
    const res = await chrome.storage.session.get(`tab_${tabId}`);
    const arr = res[`tab_${tabId}`] || [];
    const m = new Map();
    arr.forEach((item) => m.set(item.url, item));
    tabMedia.set(tabId, m);
    return arr;
  } catch {
    return [];
  }
}

async function updateBadge(tabId) {
  try {
    const tab = await chrome.tabs.get(tabId);
    const items = await loadTabMedia(tabId);
    const hasSocial = Boolean(detectSocialPage(tab?.url || ""));
    const count = items.length + (hasSocial ? 1 : 0);
    await chrome.action.setBadgeBackgroundColor({ tabId, color: "#2563EB" });
    await chrome.action.setBadgeText({ tabId, text: count > 0 ? String(count) : "" });
  } catch {}
}

function detectBrowserFamily() {
  const ua = (typeof navigator !== "undefined" && navigator.userAgent) || "";
  if (ua.includes("Firefox/")) return "firefox";
  if (ua.includes("Edg/")) return "edge";
  if (ua.includes("Chrome/")) return "chrome";
  return "other";
}

function sendHeartbeat() {
  try {
    fetch(`${SERVER_BASE}/api/ext/heartbeat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        version: EXT_VERSION,
        browser: detectBrowserFamily(),
        user_agent: (typeof navigator !== "undefined" && navigator.userAgent) || "",
      }),
    }).catch(() => {});
  } catch {}
}

async function injectBridgeIntoLocalTabs() {
  try {
    const tabs = await chrome.tabs.query({
      url: ["http://localhost:8000/*", "http://127.0.0.1:8000/*"],
    });
    for (const t of tabs) {
      if (t.id != null) {
        chrome.scripting
          .executeScript({ target: { tabId: t.id }, files: ["bridge.js"] })
          .catch(() => {});
      }
    }
  } catch {}
}

// Notify already-open XT Downloader tabs & backend immediately upon install/startup/reload
function ensureHeartbeatAlarm() {
  try {
    if (chrome.alarms && chrome.alarms.create) {
      chrome.alarms.create("xt_heartbeat", { periodInMinutes: 1 });
    }
  } catch {}
}

sendHeartbeat();
ensureHeartbeatAlarm();

if (chrome.alarms && chrome.alarms.onAlarm) {
  chrome.alarms.onAlarm.addListener((alarm) => {
    if (alarm && alarm.name === "xt_heartbeat") {
      sendHeartbeat();
    }
  });
}

function registerContextMenus() {
  try {
    if (!chrome.contextMenus) return;
    chrome.contextMenus.removeAll(() => {
      chrome.contextMenus.create({
        id: "xt-download-link-36",
        title: "⬇ ดาวน์โหลดด้วย XT Downloader (36 เธรด)",
        contexts: ["link", "image", "audio", "video"],
      });
      chrome.contextMenus.create({
        id: "xt-download-torrent",
        title: "🧲 โหลดบิทด้วย XT Downloader (Torrent / Magnet)",
        contexts: ["link"],
      });
    });
  } catch {}
}

async function injectContentIntoWebTabs() {
  try {
    const tabs = await chrome.tabs.query({ url: ["http://*/*", "https://*/*"] });
    for (const t of tabs) {
      if (t.id == null || isLocalWebAppUrl(t.url)) continue;
      chrome.scripting
        .executeScript({ target: { tabId: t.id, allFrames: true }, files: ["page_sniffer.js"], world: "MAIN" })
        .catch(() => {});
      chrome.scripting
        .insertCSS({ target: { tabId: t.id, allFrames: true }, files: ["content.css"] })
        .catch(() => {});
      chrome.scripting
        .executeScript({ target: { tabId: t.id, allFrames: true }, files: ["content.js"] })
        .catch(() => {});
    }
  } catch {}
}

chrome.runtime.onInstalled.addListener(() => {
  ensureHeartbeatAlarm();
  sendHeartbeat();
  injectBridgeIntoLocalTabs();
  injectContentIntoWebTabs();
  registerContextMenus();
});
if (chrome.runtime.onStartup) {
  chrome.runtime.onStartup.addListener(() => {
    ensureHeartbeatAlarm();
    sendHeartbeat();
    injectBridgeIntoLocalTabs();
    registerContextMenus();
  });
}
if (chrome.permissions && chrome.permissions.onAdded) {
  chrome.permissions.onAdded.addListener(() => {
    sendHeartbeat();
    injectBridgeIntoLocalTabs();
    injectContentIntoWebTabs();
  });
}

function isLocalWebAppUrl(url) {
  return Boolean(url && (url.startsWith("http://localhost:8000") || url.startsWith("http://127.0.0.1:8000")));
}

// Wake up MV3 Event Page / Service Worker immediately whenever user switches to XT Downloader tab!
if (chrome.tabs && chrome.tabs.onActivated) {
  chrome.tabs.onActivated.addListener(async ({ tabId }) => {
    try {
      const tab = await chrome.tabs.get(tabId);
      if (isLocalWebAppUrl(tab?.url)) {
        sendHeartbeat();
        chrome.scripting
          .executeScript({ target: { tabId }, files: ["bridge.js"] })
          .catch(() => {});
      }
    } catch {}
  });
}

// Capture REAL Referer & Origin headers for every request (crucial for cross-origin iframe movie players!)
function onBeforeSendHeadersHandler(details) {
  if (details.tabId < 0) return;
  const referer = getHeader(details.requestHeaders, "referer");
  const origin = getHeader(details.requestHeaders, "origin");
  if (referer || origin) {
    reqHeadersCache.set(details.requestId, {
      referer,
      origin,
      ts: Date.now(),
    });
    if (reqHeadersCache.size > 400) {
      const oldest = reqHeadersCache.keys().next().value;
      reqHeadersCache.delete(oldest);
    }
  }
}

try {
  chrome.webRequest.onBeforeSendHeaders.addListener(
    onBeforeSendHeadersHandler,
    { urls: ["<all_urls>"] },
    ["requestHeaders", "extraHeaders"]
  );
} catch {
  // Firefox does not accept "extraHeaders" and already exposes Referer/Origin in "requestHeaders"
  chrome.webRequest.onBeforeSendHeaders.addListener(
    onBeforeSendHeadersHandler,
    { urls: ["<all_urls>"] },
    ["requestHeaders"]
  );
}

// Network Video Sniffer (XT Downloader Extension v1.2 — supports iframe HLS/MP4 + HTTP 206 Content-Range)
chrome.webRequest.onResponseStarted.addListener(
  (details) => {
    if (details.tabId < 0) return;
    if (details.statusCode && details.statusCode >= 400) return;

    const ct = getHeader(details.responseHeaders, "content-type");
    const clRaw = getHeader(details.responseHeaders, "content-length");
    const crRaw = getHeader(details.responseHeaders, "content-range");
    const totalSize = parseTotalSize(clRaw, crRaw);

    const info = classifyMediaRequest(details.url, ct, totalSize);
    if (!info) return;

    const reqHdr = reqHeadersCache.get(details.requestId) || {};
    reqHeadersCache.delete(details.requestId);

    if (!tabMedia.has(details.tabId)) {
      tabMedia.set(details.tabId, new Map());
    }
    const map = tabMedia.get(details.tabId);
    const existing = map.get(details.url);
    if (existing && existing.size >= totalSize && existing.referer) return;

    chrome.tabs.get(details.tabId, (tab) => {
      if (chrome.runtime.lastError) return;
      const pageTitle = (tab?.title || "Web Video").replace(/\s+[-|•]\s+[^-|•]+$/, "").trim();
      const realReferer = reqHdr.referer || details.documentUrl || details.initiator || tab?.url || "";
      let realOrigin = reqHdr.origin || "";
      if (!realOrigin && realReferer && realReferer.startsWith("http")) {
        try {
          realOrigin = new URL(realReferer).origin;
        } catch {}
      }

      const item = {
        url: details.url,
        kind: info.kind,
        badge: info.badge,
        isMaster: Boolean(info.isMaster),
        size: Math.max(totalSize, existing?.size || 0),
        title: pageTitle || "Web Video",
        referer: realReferer,
        origin: realOrigin,
        qualityLabel: extractQualityHint(details.url),
        kbps: 0,
        durationStr: existing?.durationStr || "",
        foundAt: Date.now(),
      };
      map.set(details.url, item);
      if (map.size > 40) {
        const firstKey = map.keys().next().value;
        map.delete(firstKey);
      }
      saveTabMediaToSession(details.tabId);
      updateBadge(details.tabId);

      // Push real-time update to content scripts in the tab (including player iframes!)
      try {
        chrome.tabs
          .sendMessage(details.tabId, {
            type: "MEDIA_FOUND",
            count: map.size,
            latest: item,
          })
          .catch(() => {});
      } catch {}

      // Auto-probe HLS manifest via local backend to expand variants (1080p HD, 720p, 360p, kbps, exact duration)
      if (info.kind === "hls" && !probedHlsUrls.has(details.url)) {
        probedHlsUrls.add(details.url);
        if (probedHlsUrls.size > 200) probedHlsUrls.clear();
        probeHlsViaBackend(details.tabId, item);
      }
    });
  },
  { urls: ["<all_urls>"] },
  ["responseHeaders"]
);

async function probeHlsViaBackend(tabId, baseItem) {
  try {
    const { header } = await getCookiesForUrls([baseItem.url, baseItem.referer]);
    const resp = await fetch(`${SERVER_BASE}/api/ext/probe-hls`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: baseItem.url,
        referer: baseItem.referer || "",
        origin: baseItem.origin || "",
        user_agent: navigator.userAgent || "",
        cookie_header: header || "",
      }),
    });
    if (!resp.ok) return;
    const data = await resp.json();
    if (!data || !data.is_hls) return;

    const map = tabMedia.get(tabId);
    if (!map) return;

    if (data.variants && data.variants.length > 0) {
      // Remove raw master manifest entry once we have concrete named quality variants
      map.delete(baseItem.url);
      for (const v of data.variants) {
        const prev = map.get(v.url);
        map.set(v.url, {
          url: v.url,
          kind: "hls",
          badge: `MP4 • ${v.quality_label || "HLS"}`,
          isMaster: false,
          size: v.est_size || prev?.size || 0,
          estSizeStr: v.est_size_str || "",
          title: baseItem.title || "Web Video",
          referer: baseItem.referer,
          origin: baseItem.origin,
          qualityLabel: v.quality_label || "",
          height: v.height || 0,
          kbps: v.kbps || 0,
          durationStr: v.duration_str || data.duration_str || "",
          foundAt: Date.now(),
        });
      }
    } else if (data.duration_str) {
      const cur = map.get(baseItem.url);
      if (cur) {
        cur.durationStr = data.duration_str;
        map.set(baseItem.url, cur);
      }
    }

    saveTabMediaToSession(tabId);
    updateBadge(tabId);
    try {
      chrome.tabs
        .sendMessage(tabId, {
          type: "MEDIA_FOUND",
          count: map.size,
        })
        .catch(() => {});
    } catch {}
  } catch {}
}

async function probeSocialPageQualities(tabId, pageUrl, fallbackTitle, socialLabel, force = false) {
  if (!pageUrl) return;
  const cached = socialInfoCache.get(pageUrl);
  if (!force && cached && Date.now() - cached.ts < 10 * 60 * 1000) return;
  if (socialProbing.has(pageUrl)) return;
  socialProbing.add(pageUrl);
  try {
    const resp = await fetch(`${SERVER_BASE}/api/info`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: pageUrl, allow_generic: false }),
    });
    if (!resp.ok) return;
    const data = await resp.json().catch(() => null);
    if (!data || !Array.isArray(data.video_qualities)) return;

    const realTitle = data.title || fallbackTitle || "Video";
    const durStr = data.duration_str && data.duration_str !== "--:--" ? data.duration_str : "";
    const specificQualities = data.video_qualities.filter((q) => q && q.id && q.id !== "best");
    const built = [];

    if (specificQualities.length > 0) {
      specificQualities.slice(0, 8).forEach((q) => {
        built.push({
          url: pageUrl,
          kind: "page",
          badge: socialLabel || "Video",
          quality: String(q.id),
          qualityLabel: q.label || `${q.id}p`,
          estSizeStr: q.filesize || "",
          durationStr: durStr,
          size: 0,
          title: realTitle,
          referer: pageUrl,
          origin: "",
          isSocialPage: true,
        });
      });
    } else {
      built.push({
        url: pageUrl,
        kind: "page",
        badge: socialLabel || "Video",
        quality: "best",
        qualityLabel: "Best HD",
        estSizeStr: "",
        durationStr: durStr,
        size: 0,
        title: realTitle,
        referer: pageUrl,
        origin: "",
        isSocialPage: true,
      });
    }

    socialInfoCache.set(pageUrl, { ts: Date.now(), items: built, title: realTitle, failed: false });
    if (socialInfoCache.size > 40) {
      const firstKey = socialInfoCache.keys().next().value;
      if (firstKey) socialInfoCache.delete(firstKey);
    }

    updateBadge(tabId);
  } catch (err) {
    // Cache short failure (8s) so UI stops spinning and shows clear offline/error hint instead of hanging
    socialInfoCache.set(pageUrl, {
      ts: Date.now(),
      items: [],
      title: fallbackTitle || "Video",
      failed: true,
      error: "กรุณาเปิดโปรแกรม XT Downloader ก่อน แล้วกด 🔄 รีเฟรช",
    });
  } finally {
    socialProbing.delete(pageUrl);
    try {
      chrome.tabs
        .sendMessage(tabId, {
          type: "MEDIA_FOUND",
        })
        .catch(() => {});
    } catch {}
  }
}

// Reset sniffed list on top-level URL navigation & wake heartbeat on XT Downloader tab load
chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  const curUrl = changeInfo.url || tab?.url || "";
  if (isLocalWebAppUrl(curUrl) && (changeInfo.status === "loading" || changeInfo.status === "complete")) {
    sendHeartbeat();
    if (changeInfo.status === "complete") {
      chrome.scripting
        .executeScript({ target: { tabId }, files: ["bridge.js"] })
        .catch(() => {});
    }
  }
  if (changeInfo.url) {
    tabMedia.delete(tabId);
    if (chrome.storage && chrome.storage.session) {
      chrome.storage.session.remove(`tab_${tabId}`).catch(() => {});
    }
    updateBadge(tabId);
    const social = detectSocialPage(changeInfo.url);
    if (social) {
      const cleanTitle = (tab?.title || "Video").replace(/\s+[-|•]\s+[^-|•]+$/, "").trim();
      probeSocialPageQualities(tabId, changeInfo.url, cleanTitle, social.label, false);
    }
  } else if (changeInfo.status === "complete") {
    updateBadge(tabId);
    const social = detectSocialPage(curUrl);
    if (social) {
      const cleanTitle = (tab?.title || "Video").replace(/\s+[-|•]\s+[^-|•]+$/, "").trim();
      probeSocialPageQualities(tabId, curUrl, cleanTitle, social.label, false);
    }
  }
});

chrome.tabs.onRemoved.addListener((tabId) => {
  tabMedia.delete(tabId);
  if (chrome.storage && chrome.storage.session) {
    chrome.storage.session.remove(`tab_${tabId}`).catch(() => {});
  }
});

async function getCookiesForUrls(urls) {
  const seen = new Map();
  for (const u of urls) {
    if (!u || !u.startsWith("http")) continue;
    try {
      const list = await chrome.cookies.getAll({ url: u });
      for (const c of list) {
        seen.set(`${c.domain}|${c.path}|${c.name}`, c);
      }
    } catch {}
  }
  const cookies = Array.from(seen.values());
  const header = cookies.map((c) => `${c.name}=${c.value}`).join("; ");
  return { cookies, header };
}

async function sendToLocalServer(payload) {
  const { cookies, header } = await getCookiesForUrls([payload.url, payload.referer]);

  const body = {
    url: payload.url,
    title: payload.title || "",
    mode: payload.mode || "mp4",
    quality: payload.quality || "best",
    kind: payload.kind || "",
    referer: payload.referer || "",
    origin: payload.origin || "",
    user_agent: navigator.userAgent || "",
    cookie_header: header,
    cookies: cookies,
    threads: 36,
    duration_str: payload.duration_str || "",
  };

  const resp = await fetch(`${SERVER_BASE}/api/ext/download`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `Server error HTTP ${resp.status}`);
  }
  return data;
}

async function sendInterceptToLocalServer({
  url,
  suggestedFilename = "",
  referer = "",
  fileSizeHint = 0,
  force = false,
}) {
  const { header } = await getCookiesForUrls([url, referer]);
  const resp = await fetch(`${SERVER_BASE}/api/filedm/intercept`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      url,
      suggested_filename: suggestedFilename,
      referer,
      user_agent: (typeof navigator !== "undefined" && navigator.userAgent) || "",
      cookie_header: header,
      file_size_hint: fileSizeHint > 0 ? fileSizeHint : 0,
      force,
    }),
  });
  const data = await resp.json().catch(() => ({}));
  return resp.ok && Boolean(data && data.intercepted);
}

async function sendTorrentInterceptToLocalServer({ url, referer = "" }) {
  const { header } = url.toLowerCase().startsWith("magnet:?")
    ? { header: "" }
    : await getCookiesForUrls([url, referer]);
  const resp = await fetch(`${SERVER_BASE}/api/torrent/intercept`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      url,
      referer,
      user_agent: (typeof navigator !== "undefined" && navigator.userAgent) || "",
      cookie_header: header,
    }),
  });
  const data = await resp.json().catch(() => ({}));
  return resp.ok && Boolean(data && data.intercepted);
}

// Right-click menus: 36-Thread File Download + BitTorrent / Magnet
if (chrome.contextMenus && chrome.contextMenus.onClicked) {
  chrome.contextMenus.onClicked.addListener(async (info, tab) => {
    const targetUrl = info.linkUrl || info.srcUrl || "";
    if (!targetUrl) return;
    if (info.menuItemId === "xt-download-torrent" || targetUrl.toLowerCase().startsWith("magnet:?")) {
      try {
        await sendTorrentInterceptToLocalServer({
          url: targetUrl,
          referer: info.pageUrl || tab?.url || "",
        });
      } catch {}
      return;
    }
    if (info.menuItemId === "xt-download-link-36") {
      if (!targetUrl.startsWith("http")) return;
      try {
        await sendInterceptToLocalServer({
          url: targetUrl,
          referer: info.pageUrl || tab?.url || "",
          force: true,
        });
      } catch {}
    }
  });
}

// Universal Browser Download Interception (IDM-style: catches .pdf, .zip, .exe, .iso, etc.)
if (chrome.downloads && chrome.downloads.onCreated) {
  chrome.downloads.onCreated.addListener(async (downloadItem) => {
    try {
      const dlUrl = downloadItem.finalUrl || downloadItem.url || "";
      if (!dlUrl || !dlUrl.startsWith("http")) return;
      if (isLocalWebAppUrl(dlUrl)) return;

      // Respect local toggle (default true)
      const stored = await chrome.storage.local.get("xt_intercept_enabled").catch(() => ({}));
      if (stored && stored.xt_intercept_enabled === false) return;

      // Quick health + settings check (1.2s timeout — if app is closed, browser downloads normally!)
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 1200);
      let serverSettings = null;
      try {
        const sr = await fetch(`${SERVER_BASE}/api/filedm/settings`, { signal: ctrl.signal });
        if (sr.ok) serverSettings = await sr.json();
      } catch {
        return;
      } finally {
        clearTimeout(timer);
      }

      if (!serverSettings || serverSettings.intercept_enabled === false) return;

      // Cancel browser's built-in download & hand over to XT Downloader 36-thread Save Dialog!
      try {
        await chrome.downloads.cancel(downloadItem.id);
        await chrome.downloads.erase({ id: downloadItem.id });
      } catch {}

      let suggested = "";
      if (downloadItem.filename) {
        const parts = String(downloadItem.filename).split(/[\\/]/);
        suggested = parts[parts.length - 1] || "";
      }

      // Route .torrent downloads directly to the BitTorrent client tab!
      const isTorrentFile =
        suggested.toLowerCase().endsWith(".torrent") ||
        dlUrl.split("?")[0].toLowerCase().endsWith(".torrent") ||
        String(downloadItem.mime || "").toLowerCase().includes("x-bittorrent");

      if (isTorrentFile) {
        await sendTorrentInterceptToLocalServer({
          url: dlUrl,
          referer: downloadItem.referrer || "",
        });
        return;
      }

      await sendInterceptToLocalServer({
        url: dlUrl,
        suggestedFilename: suggested,
        referer: downloadItem.referrer || "",
        fileSizeHint: downloadItem.fileSize > 0 ? downloadItem.fileSize : 0,
        force: false,
      });
    } catch {}
  });
}

// Message Router for Popup & Content Scripts (including iframes)
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    try {
      if (msg.type === "REGISTER_SNIFFED_MEDIA" && msg.item && msg.item.url) {
        const tabId = sender.tab?.id;
        if (tabId == null) {
          sendResponse({ ok: false });
          return;
        }
        const tab = await chrome.tabs.get(tabId).catch(() => null);
        const pageTitle = (tab?.title || "Web Video").replace(/\s+[-|•]\s+[^-|•]+$/, "").trim();
        if (!tabMedia.has(tabId)) tabMedia.set(tabId, new Map());
        const map = tabMedia.get(tabId);
        const url = msg.item.url;
        if (!map.has(url)) {
          const item = {
            url,
            kind: msg.item.kind || "hls",
            badge: msg.item.badge || "HLS M3U8",
            isMaster: Boolean(msg.item.isMaster),
            size: 0,
            title: pageTitle || "Web Video",
            referer: msg.item.referer || tab?.url || "",
            origin: msg.item.origin || "",
            qualityLabel: extractQualityHint(url),
            kbps: 0,
            durationStr: "",
            foundAt: Date.now(),
          };
          map.set(url, item);
          saveTabMediaToSession(tabId);
          updateBadge(tabId);
          try {
            chrome.tabs.sendMessage(tabId, { type: "MEDIA_FOUND", count: map.size }).catch(() => {});
          } catch {}
          if (item.kind === "hls") {
            probeAndExpandHls(tabId, item);
          }
        }
        sendResponse({ ok: true });
        return;
      }

      if (msg.type === "GET_TAB_MEDIA") {
        const tabId = msg.tabId ?? sender.tab?.id;
        if (tabId == null) {
          sendResponse({ items: [], pageUrl: "", pageTitle: "" });
          return;
        }
        const tab = await chrome.tabs.get(tabId);
        const pageUrl = tab?.url || "";
        const pageTitle = (tab?.title || "Video").replace(/\s+[-|•]\s+[^-|•]+$/, "").trim();
        const sniffed = await loadTabMedia(tabId);
        const items = [];

        const social = detectSocialPage(pageUrl);
        let probing = false;
        let probeError = "";
        if (social) {
          if (msg.forceRefresh) {
            socialInfoCache.delete(pageUrl);
          }
          const cached = socialInfoCache.get(pageUrl);
          const ttl = cached?.failed ? 8 * 1000 : 10 * 60 * 1000;
          if (cached && Date.now() - cached.ts < ttl) {
            if (cached.items.length > 0) {
              items.push(...cached.items);
            } else {
              probeError = cached.error || "";
              items.push({
                url: pageUrl,
                kind: "page",
                badge: social.label,
                quality: "best",
                size: 0,
                title: pageTitle || tab?.title || "Video",
                referer: pageUrl,
                origin: "",
                isSocialPage: true,
              });
            }
          } else {
            probing = true;
            probeSocialPageQualities(tabId, pageUrl, pageTitle || tab?.title || "Video", social.label, Boolean(msg.forceRefresh));
            items.push({
              url: pageUrl,
              kind: "page",
              badge: social.label,
              quality: "best",
              size: 0,
              title: pageTitle || tab?.title || "Video",
              referer: pageUrl,
              origin: "",
              isSocialPage: true,
            });
          }
        }
        items.push(...sortMediaItems(sniffed));
        sendResponse({ items, pageUrl, pageTitle, probing, probeError });
        return;
      }

      if (msg.type === "SEND_DOWNLOAD") {
        const result = await sendToLocalServer(msg.payload);
        sendResponse({ ok: true, data: result });
        return;
      }

      if (msg.type === "OPEN_IN_WEBAPP") {
        const videoUrl = msg.url || "";
        // First try bringing up the native Windows XT Downloader Desktop App
        try {
          const resp = await fetch(`${SERVER_BASE}/api/desktop/show`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ url: videoUrl }),
          });
          const data = await resp.json().catch(() => ({}));
          if (resp.ok && data && data.shown) {
            sendResponse({ ok: true, desktop: true });
            return;
          }
        } catch {}
        // Fallback to browser tab only if running browser-only mode
        const targetUrl = `${SERVER_BASE}/?url=${encodeURIComponent(videoUrl)}`;
        await chrome.tabs.create({ url: targetUrl });
        sendResponse({ ok: true, desktop: false });
        return;
      }

      if (msg.type === "CHECK_SERVER") {
        sendHeartbeat();
        const health = await fetch(`${SERVER_BASE}/api/health`).then((r) => r.json());
        const queue = await fetch(`${SERVER_BASE}/api/ext/queue`).then((r) => r.json());
        sendResponse({ ok: true, health, queue });
        return;
      }

      if (msg.type === "OPEN_DIR") {
        await fetch(`${SERVER_BASE}/api/ext/open-dir`, { method: "POST" });
        sendResponse({ ok: true });
        return;
      }

      if (msg.type === "INJECT_BRIDGE") {
        await injectBridgeIntoLocalTabs();
        await injectContentIntoWebTabs();
        sendResponse({ ok: true });
        return;
      }

      if (msg.type === "CANCEL_TASK") {
        await fetch(`${SERVER_BASE}/api/ext/cancel/${msg.taskId}`, { method: "POST" });
        sendResponse({ ok: true });
        return;
      }
    } catch (err) {
      sendResponse({ ok: false, error: err.message || "เชื่อมต่อ XT Downloader (localhost:8000) ไม่ได้" });
    }
  })();
  return true;
});
