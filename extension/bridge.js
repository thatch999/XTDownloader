(() => {
  const version =
    (typeof chrome !== "undefined" &&
      chrome.runtime &&
      chrome.runtime.getManifest &&
      chrome.runtime.getManifest().version) ||
    "1.1.0";

  function announce() {
    try {
      if (document.documentElement) {
        document.documentElement.dataset.xtExtensionInstalled = version;
      }
      window.postMessage(
        {
          type: "XT_EXT_PONG",
          version,
          name: "XT Downloader Extension",
        },
        "*"
      );
      // Pass primitive string as detail so Firefox Xray Vision never blocks reading it
      document.dispatchEvent(new CustomEvent("xt-ext-pong", { detail: version }));
    } catch {}
  }

  announce();

  if (!window.__XT_EXT_BRIDGE_BOUND__) {
    window.__XT_EXT_BRIDGE_BOUND__ = true;

    window.addEventListener("message", (event) => {
      if (event.origin !== location.origin) return;
      if (event.data && event.data.type === "XT_EXT_PING") {
        announce();
      }
    });

    document.addEventListener("xt-ext-ping", () => {
      announce();
    });

    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", announce, { once: true });
    }
  }
})();
