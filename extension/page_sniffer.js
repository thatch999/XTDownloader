(() => {
  if (window.__XT_PAGE_SNIFFER__) return;
  window.__XT_PAGE_SNIFFER__ = true;

  const reported = new Set();

  function reportStream(url, text) {
    if (!url || typeof url !== "string" || !url.startsWith("http")) return;
    if (reported.has(url)) return;
    const head = (text || "").trimStart().slice(0, 400);
    const isHls = head.startsWith("#EXTM3U");
    const isDash = head.startsWith("<?xml") && head.includes("<MPD") || head.startsWith("<MPD");
    if (!isHls && !isDash) return;

    reported.add(url);
    try {
      window.postMessage(
        {
          type: "XT_SNIFFED_STREAM",
          url,
          kind: "hls",
          badge: isDash ? "DASH MPD" : head.includes("#EXT-X-STREAM-INF") ? "HLS Master" : "HLS M3U8",
          isMaster: head.includes("#EXT-X-STREAM-INF"),
        },
        "*"
      );
    } catch {}
  }

  // 1. Observe window.fetch (used by HLS.js, Shaka, Video.js, Plyr, JWPlayer, embed players)
  const origFetch = window.fetch;
  if (typeof origFetch === "function") {
    window.fetch = function (...args) {
      const promise = origFetch.apply(this, args);
      try {
        const reqUrl = typeof args[0] === "string" ? args[0] : args[0]?.url || "";
        promise
          .then((resp) => {
            if (!resp || !resp.ok) return;
            const ct = (resp.headers?.get("content-type") || "").toLowerCase();
            // Only inspect small text/playlist/unknown responses (never clone huge binary video chunks!)
            const cl = parseInt(resp.headers?.get("content-length") || "0", 10);
            if (cl > 512 * 1024) return;
            if (ct.startsWith("video/") || ct.startsWith("audio/") || ct.includes("font")) return;
            const finalUrl = resp.url || reqUrl;
            if (!finalUrl || !finalUrl.startsWith("http")) return;
            resp
              .clone()
              .text()
              .then((txt) => {
                if (txt && txt.length < 512 * 1024) {
                  reportStream(finalUrl, txt);
                }
              })
              .catch(() => {});
          })
          .catch(() => {});
      } catch {}
      return promise;
    };
  }

  // 2. Observe XMLHttpRequest (used by older HLS.js / JWPlayer / custom embed players)
  const XHR = window.XMLHttpRequest;
  if (XHR && XHR.prototype) {
    const origOpen = XHR.prototype.open;
    const origSend = XHR.prototype.send;
    XHR.prototype.open = function (method, url, ...rest) {
      try {
        this.__xtUrl = typeof url === "string" ? new URL(url, location.href).href : "";
      } catch {
        this.__xtUrl = typeof url === "string" ? url : "";
      }
      return origOpen.call(this, method, url, ...rest);
    };
    XHR.prototype.send = function (...args) {
      try {
        this.addEventListener("load", function () {
          try {
            if (this.status < 200 || this.status >= 400) return;
            if (this.responseType && this.responseType !== "" && this.responseType !== "text") return;
            const txt = this.responseText;
            if (txt && txt.length < 512 * 1024) {
              reportStream(this.responseURL || this.__xtUrl || "", txt);
            }
          } catch {}
        });
      } catch {}
      return origSend.apply(this, args);
    };
  }
})();
