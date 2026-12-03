(() => {
  // =========================================================================
  // DOM Elements
  // =========================================================================
  const savedCard = document.getElementById("dub-saved-card");
  const savedList = document.getElementById("dub-saved-list");
  const refreshSavesBtn = document.getElementById("dub-refresh-saves-btn");

  const dropzone = document.getElementById("dub-dropzone");
  const fileInput = document.getElementById("dub-file-input");
  const fileInfo = document.getElementById("dub-file-info");
  const pickLocalBtn = document.getElementById("dub-pick-local-btn");
  const matchBanner = document.getElementById("dub-match-banner");
  const matchText = document.getElementById("dub-match-text");
  const matchLoadBtn = document.getElementById("dub-match-load-btn");

  const langSelect = document.getElementById("dub-lang-select");
  const modelSelect = document.getElementById("dub-model-select");
  const useVadChk = document.getElementById("dub-use-vad");
  const isolateVocalsChk = document.getElementById("dub-isolate-vocals");

  // 2-Dropdown Translator + Permanent Settings
  const trEngineSelect = document.getElementById("dub-tr-engine");
  const trModelCol = document.getElementById("dub-tr-model-col");
  const trModelSelect = document.getElementById("dub-tr-model-select");
  const trLlmFields = document.getElementById("dub-tr-llm-fields");
  const trCustomModelWrap = document.getElementById("dub-tr-custom-model-wrap");
  const trModelCustom = document.getElementById("dub-tr-model-custom");
  const trApiKeyWrap = document.getElementById("dub-tr-apikey-wrap");
  const trApiKeyInput = document.getElementById("dub-tr-apikey");
  const trBaseUrlGroup = document.getElementById("dub-tr-baseurl-group");
  const trBaseUrlInput = document.getElementById("dub-tr-baseurl");
  const trPromptInput = document.getElementById("dub-tr-prompt");
  const promptChips = document.querySelectorAll(".prompt-chip");
  const lmFetchBtn = document.getElementById("dub-lm-fetch-btn");
  const trTestBtn = document.getElementById("dub-tr-test-btn");
  const trSaveBtn = document.getElementById("dub-tr-save-btn");
  const trStatusEl = document.getElementById("dub-tr-status");

  const transcribeBtn = document.getElementById("dub-transcribe-btn");
  const alertBox = document.getElementById("dub-alert");

  const transProgress = document.getElementById("dub-trans-progress");
  const transMsg = document.getElementById("dub-trans-msg");
  const transPct = document.getElementById("dub-trans-pct");
  const transFill = document.getElementById("dub-trans-fill");

  const studioCard = document.getElementById("dub-studio-card");
  const studioSub = document.getElementById("dub-studio-sub");
  const saveProjBtn = document.getElementById("dub-save-proj-btn");
  const retranslateBtn = document.getElementById("dub-retranslate-btn");
  const relinkBtn = document.getElementById("dub-relink-btn");
  const dlSrtBtn = document.getElementById("dub-dl-srt-btn");
  const dlAssBtn = document.getElementById("dub-dl-ass-btn");

  const videoStage = document.getElementById("dub-video-stage");
  const videoEl = document.getElementById("dub-video-preview");
  const thaiAudioEl = document.getElementById("dub-thai-audio");
  const subOverlay = document.getElementById("dub-sub-overlay");
  const fullscreenBtn = document.getElementById("dub-fullscreen-btn");

  // Fullscreen Floating HUD
  const fsHud = document.getElementById("dub-fs-hud");
  const fsFontSelect = document.getElementById("dub-fs-font");
  const fsBgModeSelect = document.getElementById("dub-fs-bgmode");
  const fsSizeDecBtn = document.getElementById("dub-fs-size-dec");
  const fsSizeIncBtn = document.getElementById("dub-fs-size-inc");
  const fsSizeLbl = document.getElementById("dub-fs-size-lbl");
  const fsLockBtn = document.getElementById("dub-fs-lock");
  const fsCenterBtn = document.getElementById("dub-fs-center");
  const fsBottomBtn = document.getElementById("dub-fs-bottom");
  const fsTopBtn = document.getElementById("dub-fs-top");
  const fsAudioBtn = document.getElementById("dub-fs-audio");
  const fsExitBtn = document.getElementById("dub-fs-exit");

  const posReadout = document.getElementById("dub-pos-readout");
  const sampleBtn = document.getElementById("dub-sample-btn");
  const lockPosBtn = document.getElementById("dub-lock-pos-btn");
  const centerXBtn = document.getElementById("dub-center-x-btn");
  const resetPosBtn = document.getElementById("dub-reset-pos-btn");

  const offsetValEl = document.getElementById("dub-offset-val");
  const offsetMinusBtn = document.getElementById("dub-offset-minus");
  const offsetPlusBtn = document.getElementById("dub-offset-plus");

  const trackOrigBtn = document.getElementById("dub-track-orig");
  const trackThaiBtn = document.getElementById("dub-track-thai");
  const audioHintEl = document.getElementById("dub-audio-hint");

  const fontSelect = document.getElementById("dub-font-select");
  const fontSizeSlider = document.getElementById("dub-fontsize-slider");
  const fontSizeVal = document.getElementById("dub-fontsize-val");
  const outlineSlider = document.getElementById("dub-outline-slider");
  const outlineVal = document.getElementById("dub-outline-val");
  const colorInput = document.getElementById("dub-color-input");
  const swatches = document.querySelectorAll(".swatch");

  // Black Bar Styler controls
  const bgModeSelect = document.getElementById("dub-bg-mode");
  const bgColorCol = document.getElementById("dub-bg-color-col");
  const bgColorInput = document.getElementById("dub-bg-color");
  const bgSwatches = document.querySelectorAll(".bg-swatch");
  const bgSlidersWrap = document.getElementById("dub-bg-sliders");
  const bgOpacitySlider = document.getElementById("dub-bg-opacity");
  const bgOpacityVal = document.getElementById("dub-bg-opacity-val");
  const bgPaddingSlider = document.getElementById("dub-bg-padding");
  const bgPaddingVal = document.getElementById("dub-bg-padding-val");

  const segCountBadge = document.getElementById("dub-seg-count");
  const segTbody = document.getElementById("dub-seg-tbody");

  const enableDubChk = document.getElementById("dub-enable-dub");
  const enableSubChk = document.getElementById("dub-enable-sub");
  const voiceOptionsWrap = document.getElementById("dub-voice-options");
  const voiceSelect = document.getElementById("dub-voice-select");
  const keepBgmChk = document.getElementById("dub-keep-bgm");
  const bgmSlider = document.getElementById("dub-bgm-slider");
  const bgmVal = document.getElementById("dub-bgm-val");
  const outputModeSelect = document.getElementById("dub-output-mode");
  const reuseAudioRow = document.getElementById("dub-reuse-audio-row");
  const reuseAudioChk = document.getElementById("dub-reuse-audio-chk");
  const saveLocalRow = document.getElementById("dub-save-local-row");
  const saveLocalChk = document.getElementById("dub-save-local-chk");

  const renderBtn = document.getElementById("dub-render-btn");
  const renderProgress = document.getElementById("dub-render-progress");
  const renderMsg = document.getElementById("dub-render-msg");
  const renderPct = document.getElementById("dub-render-pct");
  const renderFill = document.getElementById("dub-render-fill");

  const resultBox = document.getElementById("dub-result-box");
  const resultName = document.getElementById("dub-result-name");
  const resultNote = document.getElementById("dub-result-note");
  const downloadBtn = document.getElementById("dub-download-btn");
  const dlAudioBtn = document.getElementById("dub-dl-audio-btn");

  // =========================================================================
  // Provider Model Presets
  // =========================================================================
  const CJK_REGEX = /[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/;
  const CUSTOM_MODEL_SENTINEL = "__custom__";

  const MODEL_PRESETS = {
    gemini: [
      { id: "gemini-2.5-flash", label: "Gemini 2.5 Flash (แนะนำ — เร็วและแปลไทยเนียน)" },
      { id: "gemini-2.5-flash-lite", label: "Gemini 2.5 Flash-Lite (ไวสุด / ประหยัด)" },
      { id: "gemini-2.5-pro", label: "Gemini 2.5 Pro (แม่นยำสูงสุด)" },
    ],
    openrouter: [
      { id: "google/gemma-4-26b-a4b-it", label: "Gemma 4 26B IT (google/gemma-4-26b-a4b-it)" },
      { id: "google/gemini-2.5-flash", label: "Gemini 2.5 Flash (google/gemini-2.5-flash)" },
      { id: "deepseek/deepseek-chat-v3-0324", label: "DeepSeek V3 (deepseek/deepseek-chat-v3-0324)" },
      { id: "openai/gpt-4o-mini", label: "GPT-4o mini (openai/gpt-4o-mini)" },
      { id: "anthropic/claude-3.5-haiku", label: "Claude 3.5 Haiku (anthropic/claude-3.5-haiku)" },
    ],
    lmstudio: [],
    openai: [
      { id: "gpt-4o-mini", label: "GPT-4o mini (แนะนำ — เร็วและประหยัด)" },
      { id: "gpt-4o", label: "GPT-4o (แม่นยำสูง)" },
    ],
    custom: [],
  };

  const PROMPT_PRESETS = {
    natural:
      "แปลเป็นภาษาไทยพูดที่เป็นธรรมชาติ เหมือนบทพากย์หนังและซับไทยมืออาชีพ\n" +
      "- เลือกใช้สรรพนาม (ฉัน/นาย/เธอ/หนู/ผม/แก) และน้ำเสียงให้เหมาะกับความสัมพันธ์และอารมณ์ของตัวละครในฉาก\n" +
      "- ใช้คำสั้น กระชับ อ่านง่าย พูดทันจังหวะปาก ไม่แปลตรงตัวแบบภาษาหนังสือ\n" +
      "- ชื่อตัวละครและสถานที่ให้ทับศัพท์เป็นภาษาไทยให้สม่ำเสมอทั้งเรื่อง",
    drama:
      "แปลเป็นภาษาไทยแนวดราม่า/โรแมนติก ให้เข้าถึงอารมณ์ความรู้สึกของตัวละครอย่างลึกซึ้ง\n" +
      "- ใช้น้ำเสียงอ่อนโยน อบอุ่น หรือเจ็บปวดตามจังหวะอารมณ์ของฉาก\n" +
      "- เลือกคำแทนตัวและคำลงท้าย (นะ, คะ, ครับ, สิ, ล่ะ) ให้ดูสมจริงเหมือนคนไทยคุยกันในชีวิตจริง\n" +
      "- ห้ามแปลแข็งทื่อหรือแปลตรงตัวตามไวยากรณ์ต่างประเทศ",
    action:
      "แปลเป็นภาษาไทยแนวแอ็กชัน/ตลก แบบเป็นกันเองและมีพลัง\n" +
      "- ใช้ภาษาพูดสั้น กระชับ ฉับไว ใช้คำอุทาน สแลง หรือคำกันเอง (แก/กู/มึง/เฮ้ย/บ้าเอ๊ย) ได้ตามความเหมาะสมของอารมณ์ตัวละคร\n" +
      "- เน้นจังหวะมุกตลกและอารมณ์ฉากให้สนุกและเป็นธรรมชาติ",
    unfiltered:
      "แปลบทพูดภาพยนตร์ตามความหมายและอารมณ์ต้นฉบับอย่างตรงไปตรงมา 100% เป็นภาษาพูดธรรมชาติของคนไทย\n" +
      "- ห้ามปรับคำพูดให้สุภาพเกินจริง ห้ามตัดทอนหรือแปลอ้อมโลก ให้คงอารมณ์ บรรยากาศ และความใกล้ชิดของบทสนทนาไว้ครบถ้วน\n" +
      "- เลือกสรรพนาม (หนู/พี่/เธอ/ฉัน/คุณ/พ่อ/แม่) ให้ตรงกับความสัมพันธ์ของตัวละคร\n" +
      "- แปลให้สั้น กระชับ พูดลื่นปากเวลาพากย์เสียง",
  };

  // =========================================================================
  // State
  // =========================================================================
  let apiSettings = {
    active_provider: "google",
    prompt_preset: "natural",
    custom_prompt: PROMPT_PRESETS.natural,
    providers: {
      gemini: { api_key: "", model: "gemini-2.5-flash", base_url: "" },
      openrouter: { api_key: "", model: "google/gemma-4-26b-a4b-it", base_url: "https://openrouter.ai/api/v1" },
      lmstudio: { api_key: "lm-studio", model: "", base_url: "http://localhost:1234/v1" },
      openai: { api_key: "", model: "gpt-4o-mini", base_url: "https://api.openai.com/v1" },
      custom: { api_key: "", model: "", base_url: "http://localhost:11434/v1" },
    },
  };
  let lmStudioLoadedModels = [];

  let selectedFile = null;
  let selectedLocalPath = null;
  let selectedLocalName = null;
  let matchedProjectId = null;

  let currentTaskId = null;
  let currentProjectId = null;
  let segments = [];
  let subOffset = 0.0;
  let posX = 50;
  let posY = 88;
  let posLocked = false;
  let showSampleWhenSilent = false; // Strict: ONLY show subtitles when speaking (unless user clicks 'โชว์ตัวอย่างซับ' or tweaks style while paused)
  let isDraggingSub = false;
  let transPoll = null;
  let renderPoll = null;
  let syncRafId = null;
  let hudHideTimer = null;

  let activeAudioMode = "orig"; // "orig" | "thai"
  let hasThaiAudio = false;
  let vttBlobUrl = null;
  let linePreviewAudio = null;

  // =========================================================================
  // Helpers
  // =========================================================================
  function setAlert(msg) {
    if (!msg) {
      alertBox.classList.add("hidden");
      alertBox.textContent = "";
      return;
    }
    alertBox.textContent = msg;
    alertBox.classList.remove("hidden");
  }

  function setTrStatus(msg, cls = "") {
    if (!trStatusEl) return;
    trStatusEl.textContent = msg || "";
    trStatusEl.className = `tr-status-msg ${cls}`.trim();
  }

  function formatSize(bytes) {
    const units = ["B", "KB", "MB", "GB"];
    let val = bytes || 0;
    let idx = 0;
    while (val >= 1024 && idx < units.length - 1) {
      val /= 1024;
      idx++;
    }
    return `${val.toFixed(1)} ${units[idx]}`;
  }

  function setBtnLoading(btn, loading, loadingText, defaultText) {
    const lbl = btn.querySelector(".btn-label");
    const sp = btn.querySelector(".spinner");
    btn.disabled = loading;
    if (lbl) lbl.textContent = loading ? loadingText : defaultText;
    if (sp) sp.classList.toggle("hidden", !loading);
  }

  function getShiftedSegments() {
    return segments.map((s) => {
      const st = Math.max(0, Number((Number(s.start) + subOffset).toFixed(2)));
      const en = Math.max(st + 0.1, Number((Number(s.end) + subOffset).toFixed(2)));
      return { ...s, start: st, end: en };
    });
  }

  function getSubStyle() {
    const mode = bgModeSelect ? bgModeSelect.value : "none";
    return {
      font_name: fontSelect.value || "Prompt",
      font_size: parseInt(fontSizeSlider.value, 10) || 34,
      text_color: colorInput.value || "#FFFFFF",
      outline: parseFloat(outlineSlider.value) || 0,
      bg_box: mode !== "none",
      bg_mode: mode,
      bg_opacity: parseInt(bgOpacitySlider?.value || "80", 10),
      bg_color: bgColorInput?.value || "#000000",
      bg_padding: parseInt(bgPaddingSlider?.value || "10", 10),
      pos_x: Number(posX.toFixed(1)),
      pos_y: Number(posY.toFixed(1)),
    };
  }

  function hexToRgba(hex, alpha01) {
    const c = (hex || "#000000").replace("#", "");
    const r = parseInt(c.slice(0, 2), 16) || 0;
    const g = parseInt(c.slice(2, 4), 16) || 0;
    const b = parseInt(c.slice(4, 6), 16) || 0;
    return `rgba(${r}, ${g}, ${b}, ${alpha01.toFixed(2)})`;
  }

  function syncBgControlsVisibility() {
    const mode = bgModeSelect ? bgModeSelect.value : "none";
    const hasBar = mode !== "none";
    if (bgColorCol) bgColorCol.classList.toggle("hidden", !hasBar);
    if (bgSlidersWrap) bgSlidersWrap.classList.toggle("hidden", !hasBar);
    if (fsBgModeSelect && fsBgModeSelect.value !== mode) {
      fsBgModeSelect.value = mode;
    }
  }

  // =========================================================================
  // 2-Dropdown Translator + Permanent Server Settings (saved_projects/settings.json)
  // =========================================================================
  function getActiveModelId() {
    if (trModelSelect.value === CUSTOM_MODEL_SENTINEL || !trModelSelect.value) {
      return (trModelCustom.value || "").trim();
    }
    return trModelSelect.value;
  }

  function populateModelDropdown(provider, savedModel) {
    trModelSelect.innerHTML = "";
    const presets =
      provider === "lmstudio"
        ? lmStudioLoadedModels.map((id) => ({ id, label: id }))
        : MODEL_PRESETS[provider] || [];

    presets.forEach((p) => {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.label;
      trModelSelect.appendChild(opt);
    });

    const custOpt = document.createElement("option");
    custOpt.value = CUSTOM_MODEL_SENTINEL;
    custOpt.textContent = "กำหนดชื่อโมเดลเอง (Custom)...";
    trModelSelect.appendChild(custOpt);

    if (savedModel && presets.some((p) => p.id === savedModel)) {
      trModelSelect.value = savedModel;
      trCustomModelWrap.classList.add("hidden");
      trModelCustom.value = savedModel;
    } else if (savedModel) {
      trModelSelect.value = CUSTOM_MODEL_SENTINEL;
      trCustomModelWrap.classList.remove("hidden");
      trModelCustom.value = savedModel;
    } else if (presets.length > 0) {
      trModelSelect.value = presets[0].id;
      trCustomModelWrap.classList.add("hidden");
      trModelCustom.value = presets[0].id;
    } else {
      trModelSelect.value = CUSTOM_MODEL_SENTINEL;
      trCustomModelWrap.classList.remove("hidden");
      trModelCustom.value = "";
    }
  }

  function highlightPromptPreset(presetName) {
    promptChips.forEach((c) => {
      c.classList.toggle("active", c.dataset.preset === presetName);
    });
  }

  function captureCurrentProviderToState() {
    const prov = trEngineSelect.value;
    apiSettings.active_provider = prov;
    if (trPromptInput) {
      apiSettings.custom_prompt = trPromptInput.value;
    }
    if (prov !== "google" && apiSettings.providers[prov]) {
      apiSettings.providers[prov].api_key = trApiKeyInput.value.trim();
      apiSettings.providers[prov].model = getActiveModelId();
      if (prov === "lmstudio" || prov === "custom") {
        apiSettings.providers[prov].base_url = trBaseUrlInput.value.trim();
      }
    }
  }

  function renderProviderUI(provider) {
    const isGoogle = provider === "google";
    trModelCol.classList.toggle("hidden", isGoogle);
    trLlmFields.classList.toggle("hidden", isGoogle);
    if (isGoogle) {
      setTrStatus("");
      return;
    }

    const pCfg = apiSettings.providers[provider] || { api_key: "", model: "", base_url: "" };
    populateModelDropdown(provider, pCfg.model || "");
    trApiKeyInput.value = pCfg.api_key || "";
    trBaseUrlInput.value = pCfg.base_url || (provider === "lmstudio" ? "http://localhost:1234/v1" : "");

    const showUrl = provider === "lmstudio" || provider === "custom";
    trBaseUrlGroup.classList.toggle("hidden", !showUrl);
    lmFetchBtn.classList.toggle("hidden", provider !== "lmstudio");
    trApiKeyWrap.classList.toggle("hidden", provider === "lmstudio");
    setTrStatus("");
  }

  function getTranslatorCfg() {
    captureCurrentProviderToState();
    const prov = trEngineSelect.value || "google";
    if (prov === "google") return { engine: "google" };
    const pCfg = apiSettings.providers[prov] || {};
    return {
      engine: prov,
      api_key: pCfg.api_key || "",
      model: pCfg.model || "",
      base_url: pCfg.base_url || "",
      custom_prompt: trPromptInput ? trPromptInput.value.trim() : "",
    };
  }

  async function persistSettingsToServer(silent = false) {
    captureCurrentProviderToState();
    try {
      const res = await fetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(apiSettings),
      });
      if (res.ok && !silent) {
        setTrStatus("✅ บันทึกค่า API ถาวรลงเครื่องแล้ว!", "ok");
      }
    } catch {
      if (!silent) setTrStatus("❌ บันทึกค่า API ไม่สำเร็จ", "err");
    }
  }

  // Load permanent settings from server on startup
  fetch("/api/settings")
    .then((r) => r.json())
    .then((data) => {
      if (data && data.providers) {
        apiSettings = data;
        trEngineSelect.value = data.active_provider || "google";
        if (trPromptInput) {
          trPromptInput.value = data.custom_prompt || PROMPT_PRESETS.natural;
        }
        highlightPromptPreset(data.prompt_preset || "natural");
        renderProviderUI(trEngineSelect.value);
      }
    })
    .catch(() => {
      if (trPromptInput) trPromptInput.value = PROMPT_PRESETS.natural;
      highlightPromptPreset("natural");
      renderProviderUI("google");
    });

  promptChips.forEach((chip) => {
    chip.addEventListener("click", () => {
      const key = chip.dataset.preset;
      if (PROMPT_PRESETS[key] && trPromptInput) {
        trPromptInput.value = PROMPT_PRESETS[key];
        apiSettings.prompt_preset = key;
        highlightPromptPreset(key);
        persistSettingsToServer(true);
        setTrStatus(`เลือกแนวการแปล: ${chip.textContent}`, "ok");
      }
    });
  });

  if (trPromptInput) {
    trPromptInput.addEventListener("change", () => {
      apiSettings.prompt_preset = "custom";
      highlightPromptPreset("");
      persistSettingsToServer(true);
    });
  }

  trEngineSelect.addEventListener("change", () => {
    renderProviderUI(trEngineSelect.value);
    persistSettingsToServer(true);
  });

  trModelSelect.addEventListener("change", () => {
    const isCustom = trModelSelect.value === CUSTOM_MODEL_SENTINEL;
    trCustomModelWrap.classList.toggle("hidden", !isCustom);
    if (!isCustom) trModelCustom.value = trModelSelect.value;
    persistSettingsToServer(true);
  });

  [trModelCustom, trApiKeyInput, trBaseUrlInput].forEach((el) => {
    if (el) el.addEventListener("change", () => persistSettingsToServer(true));
  });

  trSaveBtn.addEventListener("click", () => persistSettingsToServer(false));

  // Fetch loaded models from LM Studio
  lmFetchBtn.addEventListener("click", async () => {
    setTrStatus("กำลังดึงรายชื่อโมเดลจาก LM Studio...");
    lmFetchBtn.disabled = true;
    try {
      const burl = trBaseUrlInput.value.trim() || "http://localhost:1234/v1";
      const res = await fetch("/api/dub/lmstudio-models", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ base_url: burl }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "เชื่อมต่อ LM Studio ไม่ได้");
      lmStudioLoadedModels = data.models || [];
      if (!lmStudioLoadedModels.length) {
        setTrStatus("เชื่อมต่อได้ แต่ยังไม่พบโมเดลที่โหลดอยู่ใน LM Studio", "err");
      } else {
        populateModelDropdown("lmstudio", lmStudioLoadedModels[0]);
        persistSettingsToServer(true);
        setTrStatus(`✅ พบ ${lmStudioLoadedModels.length} โมเดลใน LM Studio (เลือก ${lmStudioLoadedModels[0]} ให้แล้ว)`, "ok");
      }
    } catch (err) {
      setTrStatus(`❌ ${err.message}`, "err");
    } finally {
      lmFetchBtn.disabled = false;
    }
  });

  // Test API connection
  trTestBtn.addEventListener("click", async () => {
    const cfg = getTranslatorCfg();
    setTrStatus("กำลังทดสอบแปล 1 ประโยค...");
    trTestBtn.disabled = true;
    try {
      const res = await fetch("/api/dub/test-translator", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ translator: cfg }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "ทดสอบไม่ผ่าน");
      setTrStatus(`✅ ผ่าน! ตัวอย่างแปล: "${data.sample}"`, "ok");
      persistSettingsToServer(true);
    } catch (err) {
      setTrStatus(`❌ ${err.message}`, "err");
    } finally {
      trTestBtn.disabled = false;
    }
  });

  // =========================================================================
  // Saved Projects Card (List, Load, Match, Save, Relink, Delete)
  // =========================================================================
  async function refreshSavedProjects() {
    try {
      const res = await fetch("/api/dub/projects");
      const data = await res.json();
      const projects = data.projects || [];
      if (!projects.length) {
        savedCard.classList.add("hidden");
        savedList.innerHTML = "";
        return;
      }
      savedCard.classList.remove("hidden");
      savedList.innerHTML = "";

      projects.forEach((p) => {
        const li = document.createElement("li");
        li.className = "saved-proj-item";

        const meta = document.createElement("div");
        meta.className = "saved-proj-meta";

        const title = document.createElement("div");
        title.className = "saved-proj-title";
        title.textContent = p.base_title;

        const sub = document.createElement("div");
        sub.className = "saved-proj-sub";

        const pill1 = document.createElement("span");
        pill1.className = "saved-pill";
        pill1.textContent = `📝 ${p.segment_count} ประโยค (${p.detected_lang})`;
        sub.appendChild(pill1);

        if (p.has_thai_audio) {
          const pill2 = document.createElement("span");
          pill2.className = "saved-pill dubbed";
          pill2.textContent = "🎙️ พากย์ไทยแล้ว";
          sub.appendChild(pill2);
        }

        const infoTxt = document.createElement("span");
        infoTxt.textContent = `${p.size_mb} MB • ${p.updated_str}${p.video_exists ? "" : " • (ไม่พบไฟล์หนังเดิม)"}`;
        sub.appendChild(infoTxt);

        meta.appendChild(title);
        meta.appendChild(sub);

        const actions = document.createElement("div");
        actions.className = "transport-group";

        const loadBtn = document.createElement("button");
        loadBtn.type = "button";
        loadBtn.className = "btn btn-primary btn-sm";
        loadBtn.textContent = "📂 โหลดเซฟ";
        loadBtn.addEventListener("click", () => loadSavedProjectById(p.project_id));

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "btn btn-secondary btn-sm";
        delBtn.textContent = "🗑️ ลบ";
        delBtn.addEventListener("click", async () => {
          await fetch(`/api/dub/projects/${p.project_id}`, { method: "DELETE" });
          refreshSavedProjects();
        });

        actions.appendChild(loadBtn);
        actions.appendChild(delBtn);

        li.appendChild(meta);
        li.appendChild(actions);
        savedList.appendChild(li);
      });
    } catch {}
  }

  async function loadSavedProjectById(projectId) {
    setAlert("");
    matchBanner.classList.add("hidden");
    try {
      const res = await fetch(`/api/dub/projects/${projectId}/load`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "โหลดเซฟไม่สำเร็จ");

      const proj = data.project;
      currentTaskId = data.task_id;
      currentProjectId = proj.project_id;
      selectedLocalPath = data.video_exists ? proj.video_path : null;
      selectedLocalName = proj.base_title;
      segments = proj.segments || [];
      subOffset = Number(proj.sub_offset || 0);
      offsetValEl.textContent = `${subOffset >= 0 ? "+" : ""}${subOffset.toFixed(1)}s`;

      // Restore saved subtitle style (font, size, color, outline, bg_box, position)
      const st = proj.sub_style || {};
      if (st.font_name && Array.from(fontSelect.options).some((o) => o.value === st.font_name)) {
        fontSelect.value = st.font_name;
      }
      if (st.font_size) {
        fontSizeSlider.value = String(st.font_size);
        fontSizeVal.textContent = `${st.font_size} px`;
      }
      if (st.text_color) colorInput.value = st.text_color;
      if (st.outline !== undefined) {
        outlineSlider.value = String(st.outline);
        outlineVal.textContent = `${Number(st.outline).toFixed(1)} px`;
      }
      const restoredBgMode = st.bg_mode || (st.bg_box ? "box" : "none");
      if (bgModeSelect) bgModeSelect.value = restoredBgMode;
      if (st.bg_opacity !== undefined && bgOpacitySlider) {
        bgOpacitySlider.value = String(st.bg_opacity);
        bgOpacityVal.textContent = `${st.bg_opacity}%`;
      }
      if (st.bg_color && bgColorInput) bgColorInput.value = st.bg_color;
      if (st.bg_padding !== undefined && bgPaddingSlider) {
        bgPaddingSlider.value = String(st.bg_padding);
        bgPaddingVal.textContent = `${st.bg_padding} px`;
      }
      syncBgControlsVisibility();
      posX = Number(st.pos_x !== undefined ? st.pos_x : 50);
      posY = Number(st.pos_y !== undefined ? st.pos_y : 88);

      studioSub.textContent = `โหลดเซฟ: ${proj.base_title} • ${segments.length} ประโยค (${proj.detected_lang})`;
      relinkBtn.classList.toggle("hidden", data.video_exists);
      saveLocalRow.classList.toggle("hidden", !data.video_exists);

      if (data.video_exists) {
        videoEl.src = `/api/dub/video/${currentTaskId}`;
      } else {
        videoEl.removeAttribute("src");
        setAlert("โหลดบทแปล/ซับ/เสียงพากย์เรียบร้อย แต่ไม่พบไฟล์หนังต้นฉบับในตำแหน่งเดิม (กดปุ่ม '📂 ชี้ไฟล์หนังใหม่' เพื่อเชื่อมต่อวิดีโอครับ)");
      }

      // Restore saved Thai dub audio if present!
      if (data.has_thai_audio) {
        hasThaiAudio = true;
        thaiAudioEl.src = `/api/dub/audio/${currentTaskId}?t=${Date.now()}`;
        trackThaiBtn.disabled = false;
        trackThaiBtn.textContent = "🎙️ เสียงพากย์ไทย (จากเซฟ — พร้อมฟัง!)";
        fsAudioBtn.classList.remove("hidden");
        reuseAudioRow.classList.remove("hidden");
        reuseAudioChk.checked = true;
        if (dlAudioBtn) {
          dlAudioBtn.href = `/api/dub/audio/${currentTaskId}?download=1`;
          dlAudioBtn.classList.remove("hidden");
        }
        setPreviewAudioMode("thai");
      } else {
        hasThaiAudio = false;
        trackThaiBtn.disabled = true;
        trackThaiBtn.textContent = "🎙️ เสียงพากย์ไทย (รอสร้างในขั้นที่ 2)";
        fsAudioBtn.classList.add("hidden");
        reuseAudioRow.classList.add("hidden");
        setPreviewAudioMode("orig");
      }

      renderSegmentsTable();
      refreshNativeVttTrack();
      studioCard.classList.remove("hidden");
      showSampleWhenSilent = false;
      updateSampleBtnUI();
      updateOverlayForTime(0);
      setTimeout(applySubtitlePreviewStyle, 120);
      studioCard.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) {
      setAlert(err.message || "โหลดเซฟไม่สำเร็จ");
    }
  }

  refreshSavesBtn.addEventListener("click", refreshSavedProjects);
  matchLoadBtn.addEventListener("click", () => {
    if (matchedProjectId) loadSavedProjectById(matchedProjectId);
  });

  // Manual Save Project button
  saveProjBtn.addEventListener("click", async () => {
    if (!currentTaskId || !segments.length) return;
    saveProjBtn.disabled = true;
    const origTxt = saveProjBtn.textContent;
    saveProjBtn.textContent = "⏳ กำลังเซฟ...";
    try {
      const res = await fetch(`/api/dub/projects/${currentTaskId}/save`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          segments,
          style: getSubStyle(),
          sub_offset: subOffset,
          dub_options: {
            voice: voiceSelect.value,
            bgm_volume: (parseInt(bgmSlider.value, 10) || 75) / 100.0,
            output_mode: outputModeSelect.value,
          },
        }),
      });
      if (!res.ok) throw new Error("บันทึกเซฟไม่สำเร็จ");
      saveProjBtn.textContent = "✅ บันทึกเซฟแล้ว!";
      refreshSavedProjects();
      setTimeout(() => {
        saveProjBtn.textContent = origTxt;
        saveProjBtn.disabled = false;
      }, 1500);
    } catch (err) {
      setAlert(err.message || "บันทึกเซฟไม่สำเร็จ");
      saveProjBtn.textContent = origTxt;
      saveProjBtn.disabled = false;
    }
  });

  // Relink moved video file
  relinkBtn.addEventListener("click", async () => {
    if (!currentProjectId) return;
    try {
      const res = await fetch(`/api/dub/projects/${currentProjectId}/relink`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "เชื่อมไฟล์หนังใหม่ไม่สำเร็จ");
      if (!data.cancelled) {
        await loadSavedProjectById(currentProjectId);
        refreshSavedProjects();
      }
    } catch (err) {
      setAlert(err.message || "เชื่อมไฟล์หนังใหม่ไม่สำเร็จ");
    }
  });

  // =========================================================================
  // Native WebVTT Track Fallback & Subtitle Style / Lock / Fullscreen HUD
  // =========================================================================
  function fmtVttTime(sec) {
    sec = Math.max(0, sec);
    const ms = Math.round((sec - Math.floor(sec)) * 1000);
    let total = Math.floor(sec);
    let carryMs = ms;
    if (carryMs >= 1000) {
      total += 1;
      carryMs = 0;
    }
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}.${String(carryMs).padStart(3, "0")}`;
  }

  function refreshNativeVttTrack() {
    videoEl.querySelectorAll("track").forEach((t) => t.remove());
    if (vttBlobUrl) {
      URL.revokeObjectURL(vttBlobUrl);
      vttBlobUrl = null;
    }
    if (!segments.length) return;
    const shifted = getShiftedSegments();
    const lines = ["WEBVTT", ""];
    shifted.forEach((seg, idx) => {
      const txt = (seg.th || seg.orig || "").trim();
      if (!txt) return;
      lines.push(String(idx + 1));
      lines.push(`${fmtVttTime(seg.start)} --> ${fmtVttTime(seg.end)}`);
      lines.push(txt);
      lines.push("");
    });
    const blob = new Blob([lines.join("\n")], { type: "text/vtt;charset=utf-8" });
    vttBlobUrl = URL.createObjectURL(blob);
    const track = document.createElement("track");
    track.kind = "subtitles";
    track.label = "ซับไทย";
    track.srclang = "th";
    track.src = vttBlobUrl;
    track.default = false;
    videoEl.appendChild(track);
  }

  function applySubtitlePreviewStyle() {
    const st = getSubStyle();
    const isFs = document.fullscreenElement === videoStage;
    const stageH = isFs ? window.innerHeight : (videoStage.clientHeight || videoEl.clientHeight || 360);
    const scale = stageH / 720;
    const previewPx = Math.max(12, Math.round(st.font_size * scale));
    const padY = Math.max(3, Math.round(st.bg_padding * scale));
    const padX = Math.max(8, Math.round(st.bg_padding * 1.6 * scale));

    subOverlay.style.left = `${posX}%`;
    subOverlay.style.top = `${posY}%`;
    subOverlay.style.fontFamily = `"${st.font_name}", "Prompt", "Noto Sans Thai", sans-serif`;
    subOverlay.style.fontSize = `${previewPx}px`;
    subOverlay.style.color = st.text_color;

    const isBarFull = st.bg_mode === "bar";
    subOverlay.classList.toggle("bar-full", isBarFull);

    if (st.bg_mode === "none") {
      subOverlay.style.background = "transparent";
      subOverlay.style.padding = "4px 12px";
      subOverlay.style.borderRadius = "6px";
    } else {
      subOverlay.style.background = hexToRgba(st.bg_color, st.bg_opacity / 100);
      subOverlay.style.padding = `${padY}px ${padX}px`;
      subOverlay.style.borderRadius =
        st.bg_mode === "rounded" ? "14px" : st.bg_mode === "bar" ? "0px" : "4px";
    }

    if (st.outline > 0 && (st.bg_mode === "none" || st.bg_mode === "bar")) {
      const o = Math.max(1, Math.round(st.outline * scale));
      subOverlay.style.textShadow = [
        `${o}px ${o}px 0 #000`,
        `-${o}px ${o}px 0 #000`,
        `${o}px -${o}px 0 #000`,
        `-${o}px -${o}px 0 #000`,
        `0 2px 6px rgba(0,0,0,0.85)`,
      ].join(", ");
    } else {
      subOverlay.style.textShadow = "0 1px 4px rgba(0,0,0,0.7)";
    }

    posReadout.textContent = `X: ${Math.round(posX)}% • Y: ${Math.round(posY)}%`;
    if (fsFontSelect && fsFontSelect.value !== st.font_name) {
      fsFontSelect.value = st.font_name;
    }
    if (fsBgModeSelect && fsBgModeSelect.value !== st.bg_mode) {
      fsBgModeSelect.value = st.bg_mode;
    }
    if (fsSizeLbl) fsSizeLbl.textContent = String(st.font_size);
  }

  function updateSampleBtnUI() {
    if (!sampleBtn) return;
    sampleBtn.textContent = showSampleWhenSilent ? "👁️ ซ่อนตัวอย่างซับ" : "👁️ โชว์ตัวอย่างซับ";
  }

  function revealSampleWhilePaused() {
    if (videoEl.paused) {
      showSampleWhenSilent = true;
      updateSampleBtnUI();
      updateOverlayForTime(videoEl.currentTime || 0);
    }
  }

  if (sampleBtn) {
    sampleBtn.addEventListener("click", () => {
      showSampleWhenSilent = !showSampleWhenSilent;
      updateSampleBtnUI();
      updateOverlayForTime(videoEl.currentTime || 0);
    });
    updateSampleBtnUI();
  }

  function setPositionLocked(locked) {
    posLocked = locked;
    subOverlay.classList.toggle("locked", locked);
    const txt = locked ? "🔒 ล็อกตำแหน่งแล้ว" : "🔓 ปลดล็อกลาก";
    if (lockPosBtn) {
      lockPosBtn.textContent = txt;
      lockPosBtn.classList.toggle("btn-primary", locked);
      lockPosBtn.classList.toggle("btn-secondary", !locked);
    }
    if (fsLockBtn) {
      fsLockBtn.textContent = txt;
      fsLockBtn.classList.toggle("active", locked);
    }
  }

  lockPosBtn.addEventListener("click", () => setPositionLocked(!posLocked));
  fsLockBtn.addEventListener("click", () => setPositionLocked(!posLocked));

  // Fullscreen Floating HUD auto-hide & controls
  function wakeFsHud() {
    if (document.fullscreenElement !== videoStage) return;
    fsHud.classList.remove("hud-hidden");
    if (hudHideTimer) clearTimeout(hudHideTimer);
    hudHideTimer = setTimeout(() => {
      if (document.fullscreenElement === videoStage && !isDraggingSub) {
        fsHud.classList.add("hud-hidden");
      }
    }, 3000);
  }

  videoStage.addEventListener("pointermove", wakeFsHud);
  fsHud.addEventListener("pointerenter", () => {
    if (hudHideTimer) clearTimeout(hudHideTimer);
    fsHud.classList.remove("hud-hidden");
  });

  fsFontSelect.addEventListener("change", () => {
    fontSelect.value = fsFontSelect.value;
    applySubtitlePreviewStyle();
    revealSampleWhilePaused();
  });

  if (fsBgModeSelect) {
    fsBgModeSelect.addEventListener("change", () => {
      if (bgModeSelect) bgModeSelect.value = fsBgModeSelect.value;
      syncBgControlsVisibility();
      applySubtitlePreviewStyle();
      revealSampleWhilePaused();
    });
  }

  function stepFontSize(delta) {
    const cur = parseInt(fontSizeSlider.value, 10) || 34;
    const next = Math.max(18, Math.min(72, cur + delta));
    fontSizeSlider.value = String(next);
    fontSizeVal.textContent = `${next} px`;
    applySubtitlePreviewStyle();
  }
  fsSizeDecBtn.addEventListener("click", () => stepFontSize(-2));
  fsSizeIncBtn.addEventListener("click", () => stepFontSize(2));
  fsCenterBtn.addEventListener("click", () => {
    posX = 50;
    applySubtitlePreviewStyle();
  });
  fsBottomBtn.addEventListener("click", () => {
    posX = 50;
    posY = 88;
    applySubtitlePreviewStyle();
  });
  fsTopBtn.addEventListener("click", () => {
    posX = 50;
    posY = 14;
    applySubtitlePreviewStyle();
  });
  fsAudioBtn.addEventListener("click", () => {
    if (!hasThaiAudio) return;
    setPreviewAudioMode(activeAudioMode === "thai" ? "orig" : "thai");
  });
  fsExitBtn.addEventListener("click", () => {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  });

  // 60fps Subtitle + Thai Audio Sync Loop (strictly hides box when nobody is speaking!)
  function updateOverlayForTime(curSec) {
    if (!segments.length) {
      subOverlay.style.display = "none";
      return;
    }
    const shiftedCur = curSec - subOffset;
    const active = segments.find((s) => shiftedCur >= s.start && shiftedCur <= s.end);
    if (active) {
      subOverlay.textContent = active.th || active.orig;
      subOverlay.style.display = "block";
      subOverlay.style.opacity = "1";
    } else if (videoEl.paused && showSampleWhenSilent) {
      subOverlay.textContent = segments[0].th || segments[0].orig || "ตัวอย่างข้อความซับไตเติลภาษาไทย";
      subOverlay.style.display = "block";
      subOverlay.style.opacity = "1";
    } else {
      subOverlay.style.display = "none";
      subOverlay.style.opacity = "0";
    }
  }

  function startSyncLoop() {
    if (syncRafId) cancelAnimationFrame(syncRafId);
    const tick = () => {
      updateOverlayForTime(videoEl.currentTime || 0);
      if (activeAudioMode === "thai" && hasThaiAudio && !videoEl.paused) {
        const diff = Math.abs((thaiAudioEl.currentTime || 0) - (videoEl.currentTime || 0));
        if (diff > 0.25) thaiAudioEl.currentTime = videoEl.currentTime;
      }
      if (!videoEl.paused && !videoEl.ended) {
        syncRafId = requestAnimationFrame(tick);
      } else {
        syncRafId = null;
      }
    };
    syncRafId = requestAnimationFrame(tick);
  }

  function setPreviewAudioMode(mode) {
    if (mode === "thai" && !hasThaiAudio) return;
    activeAudioMode = mode;
    const isThai = mode === "thai";
    trackOrigBtn.classList.toggle("btn-primary", !isThai);
    trackOrigBtn.classList.toggle("btn-secondary", isThai);
    trackThaiBtn.classList.toggle("btn-primary", isThai);
    trackThaiBtn.classList.toggle("btn-secondary", !isThai);
    if (fsAudioBtn) {
      fsAudioBtn.textContent = isThai ? "🎙️ พากย์ไทย" : "🔊 ต้นฉบับ";
      fsAudioBtn.classList.toggle("active", isThai);
    }

    if (isThai) {
      videoEl.muted = true;
      thaiAudioEl.currentTime = videoEl.currentTime || 0;
      thaiAudioEl.playbackRate = videoEl.playbackRate || 1.0;
      if (!videoEl.paused) thaiAudioEl.play().catch(() => {});
      audioHintEl.textContent = "กำลังเล่นเสียงพากย์ไทยซิงก์กับวิดีโอ (กด 'เสียงต้นฉบับ' เพื่อสลับกลับ)";
    } else {
      thaiAudioEl.pause();
      videoEl.muted = false;
      audioHintEl.textContent = hasThaiAudio
        ? "กำลังเล่นเสียงต้นฉบับ (กด 'เสียงพากย์ไทย' เพื่อสลับฟังพากย์ไทย)"
        : "กดปุ่ม 🔊 ในตารางด้านล่างเพื่อลองฟังเสียงพากย์ทีละประโยคได้ทันที";
    }
  }

  trackOrigBtn.addEventListener("click", () => setPreviewAudioMode("orig"));
  trackThaiBtn.addEventListener("click", () => setPreviewAudioMode("thai"));

  videoEl.addEventListener("play", () => {
    // Auto-hide sample placeholder once playback starts so no text lingers during silent parts!
    showSampleWhenSilent = false;
    updateSampleBtnUI();
    startSyncLoop();
    if (activeAudioMode === "thai" && hasThaiAudio) {
      thaiAudioEl.currentTime = videoEl.currentTime || 0;
      thaiAudioEl.playbackRate = videoEl.playbackRate || 1.0;
      thaiAudioEl.play().catch(() => {});
    }
  });
  videoEl.addEventListener("pause", () => {
    thaiAudioEl.pause();
    updateOverlayForTime(videoEl.currentTime || 0);
  });
  videoEl.addEventListener("seeked", () => {
    updateOverlayForTime(videoEl.currentTime || 0);
    if (activeAudioMode === "thai" && hasThaiAudio) {
      thaiAudioEl.currentTime = videoEl.currentTime || 0;
    }
  });
  videoEl.addEventListener("ratechange", () => {
    thaiAudioEl.playbackRate = videoEl.playbackRate || 1.0;
  });

  if (fullscreenBtn) {
    fullscreenBtn.addEventListener("click", async () => {
      try {
        if (document.fullscreenElement === videoStage) {
          await document.exitFullscreen();
        } else {
          await videoStage.requestFullscreen();
        }
      } catch {}
    });
  }

  document.addEventListener("fullscreenchange", () => {
    const isStageFs = document.fullscreenElement === videoStage;
    if (isStageFs) wakeFsHud();
    const isNativeVideoFs = document.fullscreenElement === videoEl;
    for (let i = 0; i < videoEl.textTracks.length; i++) {
      videoEl.textTracks[i].mode = isNativeVideoFs ? "showing" : "hidden";
    }
    setTimeout(applySubtitlePreviewStyle, 60);
  });

  // Load installed Thai fonts (with Prompt first) & voices
  fetch("/api/dub/meta")
    .then((r) => r.json())
    .then((meta) => {
      if (meta.fonts && meta.fonts.length) {
        fontSelect.innerHTML = "";
        fsFontSelect.innerHTML = "";
        meta.fonts.forEach((f) => {
          const opt = document.createElement("option");
          opt.value = f;
          opt.textContent = f;
          fontSelect.appendChild(opt);
          const opt2 = document.createElement("option");
          opt2.value = f;
          opt2.textContent = f;
          fsFontSelect.appendChild(opt2);
        });
      }
      if (meta.voices && meta.voices.length) {
        voiceSelect.innerHTML = "";
        meta.voices.forEach((v) => {
          const opt = document.createElement("option");
          opt.value = v.id;
          opt.textContent = v.label;
          voiceSelect.appendChild(opt);
        });
      }
      applySubtitlePreviewStyle();
    })
    .catch(() => {});

  // Check if selected local movie already has a saved project
  function updateStep1ButtonLabel() {
    const lbl = transcribeBtn.querySelector(".btn-label");
    if (!lbl) return;
    if (matchedProjectId) {
      lbl.textContent = "⚡ โหลดเซฟเดิมของเรื่องนี้ทันที (ไม่ต้องถอดเสียงใหม่)";
    } else {
      lbl.textContent = "ขั้นที่ 1: ถอดเสียงและแปลเป็นภาษาไทย";
    }
  }

  async function checkSavedMatch(filePath) {
    matchedProjectId = null;
    matchBanner.classList.add("hidden");
    updateStep1ButtonLabel();
    try {
      const res = await fetch("/api/dub/projects/match", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ file_path: filePath }),
      });
      const data = await res.json();
      if (data && data.match) {
        matchedProjectId = data.match.project_id;
        const dubbedTxt = data.match.has_thai_audio ? " + มีเสียงพากย์ไทยแล้ว!" : "";
        matchText.textContent = `พบเซฟเดิมของเรื่อง "${data.match.base_title}" (${data.match.segment_count} ประโยค${dubbedTxt})`;
        matchBanner.classList.remove("hidden");
        updateStep1ButtonLabel();
      }
    } catch {}
  }

  // Dropzone wiring
  function onSelectMovie(file) {
    selectedFile = file;
    selectedLocalPath = null;
    selectedLocalName = file.name;
    fileInfo.textContent = `${file.name} (${formatSize(file.size)})`;
    fileInfo.classList.remove("hidden");
    transcribeBtn.disabled = false;
    setAlert("");
    studioCard.classList.add("hidden");
    resultBox.classList.add("hidden");
    if (saveLocalRow) saveLocalRow.classList.add("hidden");
    checkSavedMatch(file.name);
    if (window.xtLog) window.xtLog("DUB", `เลือกไฟล์ผ่านเบราว์เซอร์: ${file.name} (${formatSize(file.size)})`);
  }

  if (pickLocalBtn) {
    pickLocalBtn.addEventListener("click", async () => {
      setAlert("");
      pickLocalBtn.disabled = true;
      const origTxt = pickLocalBtn.textContent;
      pickLocalBtn.textContent = "กำลังเปิดหน้าต่างเลือกไฟล์บนเครื่อง...";
      try {
        const res = await fetch("/api/dub/pick-file", { method: "POST" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "ไม่สามารถเปิดหน้าต่างเลือกไฟล์ได้");
        if (!data.cancelled && data.file_path) {
          selectedFile = null;
          selectedLocalPath = data.file_path;
          selectedLocalName = data.name;
          fileInfo.textContent = `⚡ โหมดอ่านตรงจากเครื่อง: ${data.name} (${formatSize(data.size)})`;
          fileInfo.classList.remove("hidden");
          transcribeBtn.disabled = false;
          studioCard.classList.add("hidden");
          resultBox.classList.add("hidden");
          if (saveLocalRow) saveLocalRow.classList.remove("hidden");
          checkSavedMatch(data.file_path);
        }
      } catch (err) {
        setAlert(err.message || "เปิดหน้าต่างเลือกไฟล์ไม่สำเร็จ");
      } finally {
        pickLocalBtn.disabled = false;
        pickLocalBtn.textContent = origTxt;
      }
    });
  }

  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fileInput.click();
    }
  });
  fileInput.addEventListener("change", () => {
    if (fileInput.files && fileInput.files[0]) onSelectMovie(fileInput.files[0]);
  });
  ["dragenter", "dragover"].forEach((ev) => {
    dropzone.addEventListener(ev, (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
  });
  ["dragleave", "drop"].forEach((ev) => {
    dropzone.addEventListener(ev, (e) => {
      e.preventDefault();
      dropzone.classList.remove("dragover");
    });
  });
  dropzone.addEventListener("drop", (e) => {
    if (e.dataTransfer?.files && e.dataTransfer.files[0]) onSelectMovie(e.dataTransfer.files[0]);
  });

  // Per-line Thai TTS Audition
  async function previewSingleThaiLine(text, btnEl) {
    if (!text || !text.trim()) return;
    if (linePreviewAudio) {
      linePreviewAudio.pause();
      linePreviewAudio = null;
    }
    const origLabel = btnEl.textContent;
    btnEl.disabled = true;
    btnEl.textContent = "⏳";
    try {
      const res = await fetch("/api/dub/preview-line", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: text.trim(),
          voice: voiceSelect.value || "th-TH-NiwatNeural",
        }),
      });
      if (!res.ok) throw new Error("สร้างเสียงพรีวิวไม่สำเร็จ");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      linePreviewAudio = new Audio(url);
      linePreviewAudio.onended = () => URL.revokeObjectURL(url);
      await linePreviewAudio.play();
    } catch (err) {
      setAlert(err.message || "ลองฟังเสียงพากย์ไม่สำเร็จ");
    } finally {
      btnEl.disabled = false;
      btnEl.textContent = origLabel;
    }
  }

  // Render editable subtitle table
  function renderSegmentsTable() {
    segCountBadge.textContent = `${segments.length} ประโยค`;
    segTbody.innerHTML = "";

    segments.forEach((seg, idx) => {
      const tr = document.createElement("tr");

      const tdIdx = document.createElement("td");
      tdIdx.textContent = String(idx + 1);

      const tdTime = document.createElement("td");
      const pair = document.createElement("div");
      pair.className = "sub-time-pair";
      const stIn = document.createElement("input");
      stIn.type = "number";
      stIn.step = "0.1";
      stIn.value = Number(seg.start).toFixed(1);
      stIn.addEventListener("change", () => {
        const v = parseFloat(stIn.value);
        if (Number.isFinite(v) && v >= 0) {
          seg.start = v;
          refreshNativeVttTrack();
        }
      });
      const dash = document.createElement("span");
      dash.textContent = "-";
      const enIn = document.createElement("input");
      enIn.type = "number";
      enIn.step = "0.1";
      enIn.value = Number(seg.end).toFixed(1);
      enIn.addEventListener("change", () => {
        const v = parseFloat(enIn.value);
        if (Number.isFinite(v) && v > seg.start) {
          seg.end = v;
          refreshNativeVttTrack();
        }
      });
      pair.appendChild(stIn);
      pair.appendChild(dash);
      pair.appendChild(enIn);
      tdTime.appendChild(pair);

      const tdOrig = document.createElement("td");
      tdOrig.className = "sub-orig-cell";
      tdOrig.textContent = seg.orig || "";

      const tdTh = document.createElement("td");
      const thIn = document.createElement("input");
      thIn.type = "text";
      thIn.className = "sub-th-input";
      thIn.value = seg.th || "";
      if (CJK_REGEX.test(thIn.value)) {
        thIn.classList.add("cjk-warn");
        thIn.title = "ยังมีตัวอักษรญี่ปุ่น/จีนหลงเหลือ แนะนำให้แก้เป็นภาษาไทย";
      }
      thIn.addEventListener("input", () => {
        seg.th = thIn.value;
        thIn.classList.toggle("cjk-warn", CJK_REGEX.test(thIn.value));
        updateOverlayForTime(videoEl.currentTime || 0);
      });
      thIn.addEventListener("change", refreshNativeVttTrack);
      thIn.addEventListener("focus", () => {
        if (videoEl.readyState >= 1) {
          videoEl.currentTime = Math.max(0, seg.start + subOffset);
          subOverlay.textContent = seg.th || seg.orig;
          subOverlay.style.opacity = "1";
        }
      });
      tdTh.appendChild(thIn);

      const tdListen = document.createElement("td");
      const listenBtn = document.createElement("button");
      listenBtn.type = "button";
      listenBtn.className = "btn btn-secondary btn-sm";
      listenBtn.style.height = "30px";
      listenBtn.style.padding = "0 8px";
      listenBtn.textContent = "🔊";
      listenBtn.title = "ทดลองฟังเสียงพากย์ไทยประโยคนี้";
      listenBtn.addEventListener("click", () => previewSingleThaiLine(seg.th || seg.orig, listenBtn));
      tdListen.appendChild(listenBtn);

      tr.appendChild(tdIdx);
      tr.appendChild(tdTime);
      tr.appendChild(tdOrig);
      tr.appendChild(tdTh);
      tr.appendChild(tdListen);
      segTbody.appendChild(tr);
    });
  }

  // Subtitle Offset buttons
  function updateOffset(delta) {
    subOffset = Number((subOffset + delta).toFixed(1));
    offsetValEl.textContent = `${subOffset >= 0 ? "+" : ""}${subOffset.toFixed(1)}s`;
    updateOverlayForTime(videoEl.currentTime || 0);
    refreshNativeVttTrack();
  }
  offsetMinusBtn.addEventListener("click", () => updateOffset(-0.5));
  offsetPlusBtn.addEventListener("click", () => updateOffset(0.5));

  // Draggable Subtitle Overlay (respects posLocked!)
  subOverlay.addEventListener("pointerdown", (e) => {
    if (posLocked) return;
    e.preventDefault();
    isDraggingSub = true;
    subOverlay.classList.add("dragging");
    subOverlay.setPointerCapture(e.pointerId);
  });

  subOverlay.addEventListener("pointermove", (e) => {
    if (!isDraggingSub || posLocked) return;
    const rect = videoStage.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const nx = ((e.clientX - rect.left) / rect.width) * 100;
    const ny = ((e.clientY - rect.top) / rect.height) * 100;
    posX = Math.max(8, Math.min(92, nx));
    posY = Math.max(8, Math.min(92, ny));
    applySubtitlePreviewStyle();
  });

  subOverlay.addEventListener("pointerup", () => {
    isDraggingSub = false;
    subOverlay.classList.remove("dragging");
  });
  subOverlay.addEventListener("pointercancel", () => {
    isDraggingSub = false;
    subOverlay.classList.remove("dragging");
  });

  centerXBtn.addEventListener("click", () => {
    posX = 50;
    applySubtitlePreviewStyle();
  });
  resetPosBtn.addEventListener("click", () => {
    posX = 50;
    posY = 88;
    applySubtitlePreviewStyle();
  });

  // Live style bindings
  fontSelect.addEventListener("change", () => {
    applySubtitlePreviewStyle();
    revealSampleWhilePaused();
  });
  fontSizeSlider.addEventListener("input", () => {
    fontSizeVal.textContent = `${fontSizeSlider.value} px`;
    applySubtitlePreviewStyle();
    revealSampleWhilePaused();
  });
  outlineSlider.addEventListener("input", () => {
    outlineVal.textContent = `${parseFloat(outlineSlider.value).toFixed(1)} px`;
    applySubtitlePreviewStyle();
    revealSampleWhilePaused();
  });
  colorInput.addEventListener("input", () => {
    applySubtitlePreviewStyle();
    revealSampleWhilePaused();
  });
  swatches.forEach((btn) => {
    btn.addEventListener("click", () => {
      colorInput.value = btn.dataset.color || "#FFFFFF";
      applySubtitlePreviewStyle();
      revealSampleWhilePaused();
    });
  });

  // Black Bar Styler bindings
  if (bgModeSelect) {
    bgModeSelect.addEventListener("change", () => {
      syncBgControlsVisibility();
      applySubtitlePreviewStyle();
      revealSampleWhilePaused();
    });
  }
  if (bgOpacitySlider) {
    bgOpacitySlider.addEventListener("input", () => {
      bgOpacityVal.textContent = `${bgOpacitySlider.value}%`;
      applySubtitlePreviewStyle();
      revealSampleWhilePaused();
    });
  }
  if (bgPaddingSlider) {
    bgPaddingSlider.addEventListener("input", () => {
      bgPaddingVal.textContent = `${bgPaddingSlider.value} px`;
      applySubtitlePreviewStyle();
      revealSampleWhilePaused();
    });
  }
  if (bgColorInput) {
    bgColorInput.addEventListener("input", () => {
      applySubtitlePreviewStyle();
      revealSampleWhilePaused();
    });
  }
  bgSwatches.forEach((btn) => {
    btn.addEventListener("click", () => {
      if (bgColorInput) bgColorInput.value = btn.dataset.bgcolor || "#000000";
      applySubtitlePreviewStyle();
      revealSampleWhilePaused();
    });
  });
  syncBgControlsVisibility();

  videoEl.addEventListener("loadedmetadata", applySubtitlePreviewStyle);
  window.addEventListener("resize", () => {
    if (!studioCard.classList.contains("hidden")) applySubtitlePreviewStyle();
  });

  enableDubChk.addEventListener("change", () => {
    voiceOptionsWrap.classList.toggle("hidden", !enableDubChk.checked);
  });
  bgmSlider.addEventListener("input", () => {
    bgmVal.textContent = `${bgmSlider.value}%`;
  });

  // Download standalone .SRT or .ASS file
  async function downloadSubtitleFile(fmt) {
    if (!currentTaskId || !segments.length) return;
    try {
      const res = await fetch(`/api/dub/subtitles/${currentTaskId}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          format: fmt,
          segments: getShiftedSegments(),
          style: getSubStyle(),
        }),
      });
      if (!res.ok) throw new Error("สร้างไฟล์ซับไม่สำเร็จ");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      const base = (selectedLocalName || selectedFile?.name || "movie").replace(/\.[^/.]+$/, "");
      a.download = `${base}_TH.${fmt}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    } catch (err) {
      setAlert(err.message || "ดาวน์โหลดไฟล์ซับไม่สำเร็จ");
    }
  }

  dlSrtBtn.addEventListener("click", () => downloadSubtitleFile("srt"));
  dlAssBtn.addEventListener("click", () => downloadSubtitleFile("ass"));

  // Re-translate existing segments without re-running Whisper
  if (retranslateBtn) {
    retranslateBtn.addEventListener("click", async () => {
      if (!currentTaskId || !segments.length) return;
      setAlert("");
      persistSettingsToServer(true);
      retranslateBtn.disabled = true;
      const origTxt = retranslateBtn.textContent;
      retranslateBtn.textContent = "⏳ กำลังแปลใหม่...";
      transProgress.classList.remove("hidden");
      transFill.style.width = "5%";
      transFill.classList.remove("done");
      transPct.textContent = "5%";
      transMsg.textContent = "กำลังแปลบทพูดใหม่เป็นภาษาไทย...";

      try {
        const res = await fetch(`/api/dub/retranslate/${currentTaskId}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            segments,
            translator: getTranslatorCfg(),
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "ไม่สามารถแปลใหม่ได้");

        const rePoll = setInterval(async () => {
          try {
            const pr = await fetch(`/api/dub/progress/${currentTaskId}`);
            const pd = await pr.json();
            if (!pr.ok) throw new Error(pd.detail || "ไม่พบสถานะงาน");

            const pct = Math.min(100, Math.max(0, Number(pd.progress || 0)));
            transFill.style.width = `${pct}%`;
            transPct.textContent = `${pct.toFixed(0)}%`;
            transMsg.textContent = pd.message || "กำลังแปลใหม่...";

            if (pd.status === "transcribed") {
              clearInterval(rePoll);
              transFill.classList.add("done");
              segments = pd.segments || segments;
              renderSegmentsTable();
              refreshNativeVttTrack();
              updateOverlayForTime(videoEl.currentTime || 0);
              refreshSavedProjects();
              retranslateBtn.disabled = false;
              retranslateBtn.textContent = origTxt;
            } else if (pd.status === "error") {
              clearInterval(rePoll);
              setAlert(pd.error || "แปลใหม่ไม่สำเร็จ");
              retranslateBtn.disabled = false;
              retranslateBtn.textContent = origTxt;
            }
          } catch (err) {
            clearInterval(rePoll);
            setAlert(err.message || "ขาดการเชื่อมต่อกับเซิร์ฟเวอร์");
            retranslateBtn.disabled = false;
            retranslateBtn.textContent = origTxt;
          }
        }, 600);
      } catch (err) {
        setAlert(err.message || "แปลใหม่ไม่สำเร็จ");
        retranslateBtn.disabled = false;
        retranslateBtn.textContent = origTxt;
      }
    });
  }

  // Step 1: Transcribe & Translate
  function uploadWithProgress(fd) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/dub/transcribe");
      let lastLoggedPct = -10;
      const startTime = Date.now();

      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable && ev.total > 0) {
          const pct = (ev.loaded / ev.total) * 100;
          const elapsedSec = Math.max(0.2, (Date.now() - startTime) / 1000);
          const speedMBs = (ev.loaded / (1024 * 1024) / elapsedSec).toFixed(1);
          transFill.style.width = `${pct.toFixed(1)}%`;
          transPct.textContent = `${pct.toFixed(0)}%`;
          transMsg.textContent = `กำลังอัปโหลดไฟล์หนัง... ${formatSize(ev.loaded)} / ${formatSize(ev.total)} (${speedMBs} MB/s)`;
          if (pct - lastLoggedPct >= 10 || pct >= 100) {
            lastLoggedPct = pct;
            if (window.xtLog) window.xtLog("UPLOAD", `อัปโหลดไฟล์หนัง ${pct.toFixed(0)}% (${speedMBs} MB/s)`);
          }
        }
      };

      xhr.onload = () => {
        try {
          const data = JSON.parse(xhr.responseText || "{}");
          if (xhr.status >= 200 && xhr.status < 300) resolve(data);
          else reject(new Error(data.detail || `เซิร์ฟเวอร์ตอบกลับ HTTP ${xhr.status}`));
        } catch {
          reject(new Error(`เซิร์ฟเวอร์ตอบกลับผิดพลาด (HTTP ${xhr.status})`));
        }
      };
      xhr.onerror = () => reject(new Error("การเชื่อมต่ออัปโหลดขาดหาย"));
      xhr.send(fd);
    });
  }

  transcribeBtn.addEventListener("click", async () => {
    // If a saved project exists for this exact movie, load it instantly instead of wasting time re-transcribing!
    if (matchedProjectId) {
      await loadSavedProjectById(matchedProjectId);
      return;
    }
    if (!selectedFile && !selectedLocalPath) return;
    setAlert("");
    persistSettingsToServer(true);
    matchBanner.classList.add("hidden");
    studioCard.classList.add("hidden");
    resultBox.classList.add("hidden");
    hasThaiAudio = false;
    trackThaiBtn.disabled = true;
    trackThaiBtn.textContent = "🎙️ เสียงพากย์ไทย (รอสร้างในขั้นที่ 2)";
    fsAudioBtn.classList.add("hidden");
    reuseAudioRow.classList.add("hidden");
    setPreviewAudioMode("orig");

    if (transPoll) {
      clearInterval(transPoll);
      transPoll = null;
    }

    transProgress.classList.remove("hidden");
    transFill.style.width = "0%";
    transFill.classList.remove("done");
    transPct.textContent = "0%";
    transMsg.textContent = selectedLocalPath
      ? "กำลังเริ่มถอดเสียงจากไฟล์บนเครื่องโดยตรง (0 วินาที)..."
      : "กำลังอัปโหลดไฟล์หนัง...";

    setBtnLoading(transcribeBtn, true, "กำลังถอดเสียงและแปลไทย...", "ขั้นที่ 1: ถอดเสียงและแปลเป็นภาษาไทย");

    try {
      let data;
      const useVad = useVadChk ? useVadChk.checked : true;
      const isolateVocals = isolateVocalsChk ? isolateVocalsChk.checked : false;
      const trCfg = getTranslatorCfg();

      if (selectedLocalPath) {
        const res = await fetch("/api/dub/transcribe-local", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            file_path: selectedLocalPath,
            source_lang: langSelect.value,
            whisper_model: modelSelect.value,
            use_vad: useVad,
            isolate_vocals: isolateVocals,
            translator: trCfg,
          }),
        });
        data = await res.json();
        if (!res.ok) throw new Error(data.detail || "เริ่มถอดเสียงไม่สำเร็จ");
      } else {
        const fd = new FormData();
        fd.append("file", selectedFile);
        fd.append("source_lang", langSelect.value);
        fd.append("whisper_model", modelSelect.value);
        fd.append("use_vad", String(useVad));
        fd.append("isolate_vocals", String(isolateVocals));
        fd.append("translator", JSON.stringify(trCfg));
        data = await uploadWithProgress(fd);
      }

      currentTaskId = data.task_id;
      transPoll = setInterval(async () => {
        try {
          const pr = await fetch(`/api/dub/progress/${currentTaskId}`);
          const pd = await pr.json();
          if (!pr.ok) throw new Error(pd.detail || "ไม่พบสถานะงาน");

          const pct = Math.min(100, Math.max(0, Number(pd.progress || 0)));
          transFill.style.width = `${pct}%`;
          transPct.textContent = `${pct.toFixed(0)}%`;
          transMsg.textContent = pd.message || "กำลังประมวลผล...";

          if (pd.status === "transcribed") {
            clearInterval(transPoll);
            transPoll = null;
            transFill.classList.add("done");

            currentProjectId = pd.project_id || null;
            segments = pd.segments || [];
            subOffset = 0.0;
            offsetValEl.textContent = "0.0s";
            studioSub.textContent = `ตรวจพบภาษา: ${pd.detected_lang} • ${segments.length} ประโยค • บันทึกเซฟอัตโนมัติแล้ว`;
            videoEl.src = `/api/dub/video/${currentTaskId}`;
            relinkBtn.classList.add("hidden");
            renderSegmentsTable();
            refreshNativeVttTrack();
            refreshSavedProjects();
            studioCard.classList.remove("hidden");
            if (saveLocalRow) saveLocalRow.classList.toggle("hidden", !pd.is_local);
            showSampleWhenSilent = false;
            updateSampleBtnUI();
            updateOverlayForTime(0);
            setTimeout(applySubtitlePreviewStyle, 120);

            setBtnLoading(transcribeBtn, false, "กำลังถอดเสียงและแปลไทย...", "ขั้นที่ 1: ถอดเสียงและแปลเป็นภาษาไทย");
          } else if (pd.status === "error") {
            clearInterval(transPoll);
            transPoll = null;
            setAlert(pd.error || "ถอดเสียง/แปลภาษาไม่สำเร็จ");
            setBtnLoading(transcribeBtn, false, "กำลังถอดเสียงและแปลไทย...", "ขั้นที่ 1: ถอดเสียงและแปลเป็นภาษาไทย");
          }
        } catch (err) {
          clearInterval(transPoll);
          transPoll = null;
          setAlert(err.message || "ขาดการเชื่อมต่อกับเซิร์ฟเวอร์");
          setBtnLoading(transcribeBtn, false, "กำลังถอดเสียงและแปลไทย...", "ขั้นที่ 1: ถอดเสียงและแปลเป็นภาษาไทย");
        }
      }, 700);
    } catch (err) {
      setAlert(err.message || "อัปโหลดไฟล์หนังไม่สำเร็จ");
      transProgress.classList.add("hidden");
      setBtnLoading(transcribeBtn, false, "กำลังถอดเสียงและแปลไทย...", "ขั้นที่ 1: ถอดเสียงและแปลเป็นภาษาไทย");
    }
  });

  // Step 2: Render Final Movie (supports Reuse Saved Thai Audio!)
  renderBtn.addEventListener("click", async () => {
    if (!currentTaskId || !segments.length) return;
    if (!enableDubChk.checked && !enableSubChk.checked) {
      setAlert("กรุณาเลือกเปิดอย่างน้อย 1 อย่าง (เสียงพากย์ไทย หรือ ซับไทย)");
      return;
    }

    setAlert("");
    resultBox.classList.add("hidden");
    if (renderPoll) {
      clearInterval(renderPoll);
      renderPoll = null;
    }

    renderProgress.classList.remove("hidden");
    renderFill.style.width = "0%";
    renderFill.classList.remove("done");
    renderPct.textContent = "0%";
    renderMsg.textContent = "กำลังเริ่มสร้างไฟล์หนัง...";

    setBtnLoading(renderBtn, true, "กำลังสร้างไฟล์หนังพากย์ไทย + ซับไทย...", "ขั้นที่ 2: สร้างไฟล์หนังพากย์ไทย + ซับไทย");

    try {
      const payload = {
        segments: getShiftedSegments(),
        style: getSubStyle(),
        options: {
          enable_dub: enableDubChk.checked,
          enable_sub: enableSubChk.checked,
          reuse_saved_audio: Boolean(hasThaiAudio && reuseAudioChk && reuseAudioChk.checked),
          voice: voiceSelect.value || "th-TH-NiwatNeural",
          keep_bgm: keepBgmChk.checked,
          bgm_volume: (parseInt(bgmSlider.value, 10) || 75) / 100.0,
          output_mode: outputModeSelect.value || "mkv_soft",
          save_next_to_source: saveLocalChk ? saveLocalChk.checked : false,
        },
      };

      const res = await fetch(`/api/dub/render/${currentTaskId}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "เริ่มสร้างไฟล์หนังไม่สำเร็จ");

      renderPoll = setInterval(async () => {
        try {
          const pr = await fetch(`/api/dub/progress/${currentTaskId}`);
          const pd = await pr.json();
          if (!pr.ok) throw new Error(pd.detail || "ไม่พบสถานะงาน");

          const pct = Math.min(100, Math.max(0, Number(pd.progress || 0)));
          renderFill.style.width = `${pct}%`;
          renderPct.textContent = `${pct.toFixed(0)}%`;
          renderMsg.textContent = pd.message || "กำลังสร้างไฟล์หนัง...";

          if (pd.status === "completed") {
            clearInterval(renderPoll);
            renderPoll = null;
            renderFill.classList.add("done");

            if (pd.has_thai_audio) {
              hasThaiAudio = true;
              thaiAudioEl.src = `/api/dub/audio/${currentTaskId}?t=${Date.now()}`;
              trackThaiBtn.disabled = false;
              trackThaiBtn.textContent = "🎙️ เสียงพากย์ไทย (พร้อมฟัง!)";
              fsAudioBtn.classList.remove("hidden");
              reuseAudioRow.classList.remove("hidden");
              reuseAudioChk.checked = true;
              setPreviewAudioMode("thai");
              if (dlAudioBtn) {
                dlAudioBtn.href = `/api/dub/audio/${currentTaskId}?download=1`;
                dlAudioBtn.classList.remove("hidden");
              }
            }

            resultName.textContent = pd.saved_local_path
              ? `✅ บันทึกแล้วที่: ${pd.saved_local_path}`
              : pd.output_filename || "movie_TH_DubSub.mkv";
            if (resultNote) {
              resultNote.textContent = pd.saved_local_path
                ? "ไฟล์ถูกบันทึกลงโฟลเดอร์เดียวกับหนังต้นฉบับและบันทึกเซฟโปรเจกต์เรียบร้อยแล้ว!"
                : "เปิดใน VLC หรือ PotPlayer เพื่อสลับแทร็กเสียง (พากย์ไทย / ต้นฉบับ) และเปิด-ปิดซับไทยได้อิสระครับ";
            }
            downloadBtn.href = `/api/dub/output/${currentTaskId}`;
            downloadBtn.download = pd.output_filename || "";
            resultBox.classList.remove("hidden");
            refreshSavedProjects();

            setBtnLoading(renderBtn, false, "กำลังสร้างไฟล์หนังพากย์ไทย + ซับไทย...", "ขั้นที่ 2: สร้างไฟล์หนังพากย์ไทย + ซับไทย");
          } else if (pd.status === "error") {
            clearInterval(renderPoll);
            renderPoll = null;
            setAlert(pd.error || "สร้างไฟล์หนังไม่สำเร็จ");
            setBtnLoading(renderBtn, false, "กำลังสร้างไฟล์หนังพากย์ไทย + ซับไทย...", "ขั้นที่ 2: สร้างไฟล์หนังพากย์ไทย + ซับไทย");
          }
        } catch (err) {
          clearInterval(renderPoll);
          renderPoll = null;
          setAlert(err.message || "ขาดการเชื่อมต่อกับเซิร์ฟเวอร์");
          setBtnLoading(renderBtn, false, "กำลังสร้างไฟล์หนังพากย์ไทย + ซับไทย...", "ขั้นที่ 2: สร้างไฟล์หนังพากย์ไทย + ซับไทย");
        }
      }, 800);
    } catch (err) {
      setAlert(err.message || "ส่งคำสั่งสร้างไฟล์หนังไม่สำเร็จ");
      renderProgress.classList.add("hidden");
      setBtnLoading(renderBtn, false, "กำลังสร้างไฟล์หนังพากย์ไทย + ซับไทย...", "ขั้นที่ 2: สร้างไฟล์หนังพากย์ไทย + ซับไทย");
    }
  });

  // Init
  refreshSavedProjects();
})();
