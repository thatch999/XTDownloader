(() => {
  // DOM Elements
  const dropzone = document.getElementById("ed-dropzone");
  const fileInput = document.getElementById("ed-file-input");
  const fileInfo = document.getElementById("ed-file-info");
  const alertBox = document.getElementById("ed-alert");
  const workspace = document.getElementById("ed-workspace");

  // Quick Tool Palette
  const toolSelectBtn = document.getElementById("ed-tool-select");
  const toolScissorsBtn = document.getElementById("ed-tool-scissors");
  const actTrimBtn = document.getElementById("ed-act-trim");
  const actDeleteBtn = document.getElementById("ed-act-delete");
  const actMuteBtn = document.getElementById("ed-act-mute");
  const actSplitBtn = document.getElementById("ed-act-split");
  const actUndoBtn = document.getElementById("ed-act-undo");
  const actRedoBtn = document.getElementById("ed-act-redo");
  const actResetBtn = document.getElementById("ed-act-reset");
  const toolHintEl = document.getElementById("ed-tool-hint");

  // Transport & Zoom
  const playBtn = document.getElementById("ed-play-btn");
  const playSelBtn = document.getElementById("ed-play-sel-btn");
  const resetSelBtn = document.getElementById("ed-reset-sel-btn");
  const zoomInBtn = document.getElementById("ed-zoom-in");
  const zoomOutBtn = document.getElementById("ed-zoom-out");
  const zoomValEl = document.getElementById("ed-zoom-val");

  // Canvas & Time
  const scrollBox = document.getElementById("ed-waveform-scroll");
  const canvas = document.getElementById("ed-waveform-canvas");
  const ctx = canvas.getContext("2d");

  const curTimeEl = document.getElementById("ed-cur-time");
  const totalTimeEl = document.getElementById("ed-total-time");
  const selDurEl = document.getElementById("ed-sel-dur");
  const startInput = document.getElementById("ed-start-input");
  const endInput = document.getElementById("ed-end-input");

  // Sliders & Controls
  const fadeInSlider = document.getElementById("ed-fade-in");
  const fadeInVal = document.getElementById("ed-fade-in-val");
  const fadeOutSlider = document.getElementById("ed-fade-out");
  const fadeOutVal = document.getElementById("ed-fade-out-val");
  const volumeSlider = document.getElementById("ed-volume");
  const volumeVal = document.getElementById("ed-volume-val");
  const normalizeChk = document.getElementById("ed-normalize");
  const speedSlider = document.getElementById("ed-speed");
  const speedVal = document.getElementById("ed-speed-val");
  const crossfadeSlider = document.getElementById("ed-crossfade");
  const crossfadeVal = document.getElementById("ed-crossfade-val");

  const extraInput = document.getElementById("ed-extra-input");
  const addExtraBtn = document.getElementById("ed-add-extra-btn");
  const extraListEl = document.getElementById("ed-extra-list");

  const outputNameInput = document.getElementById("ed-output-name");
  const formatSelect = document.getElementById("ed-format-select");
  const bitrateGroup = document.getElementById("ed-bitrate-group");
  const bitrateSelect = document.getElementById("ed-bitrate-select");
  const exportBtn = document.getElementById("ed-export-btn");

  const progressSection = document.getElementById("ed-progress-section");
  const progressMessage = document.getElementById("ed-progress-message");
  const progressPercent = document.getElementById("ed-progress-percent");
  const progressFill = document.getElementById("ed-progress-fill");

  const resultBox = document.getElementById("ed-result-box");
  const resultName = document.getElementById("ed-result-name");
  const audioPreview = document.getElementById("ed-audio-preview");
  const downloadBtn = document.getElementById("ed-download-btn");

  // Constants
  const RULER_H = 24;
  const CANVAS_H = 184;
  const MAX_HISTORY = 15;

  // State
  let audioCtx = null;
  let originalBuffer = null;
  let audioBuffer = null;
  let bufferModified = false;
  let peaks = [];
  let mainFile = null;
  let extraFiles = [];

  let duration = 0;
  let startSec = 0;
  let endSec = 0;
  let currentSec = 0;
  let zoom = 1;
  let activeTool = "select"; // "select" | "scissors"
  let splitMarkers = []; // sorted array of seconds
  let hoverSec = null;

  // Undo / Redo Stacks (each entry: { buffer, splits, start, end })
  let undoStack = [];
  let redoStack = [];

  // Playback state
  let sourceNode = null;
  let gainNode = null;
  let isPlaying = false;
  let playStartCtxTime = 0;
  let playOffsetSec = 0;
  let playStopAtSec = null;
  let rafId = null;

  // Pointer drag state
  let dragMode = null; // "start" | "end" | "region" | null
  let dragAnchorSec = 0;
  let dragStartClientX = 0;
  let dragMoved = false;

  // Export state
  let pollTimer = null;
  let completedTaskId = null;
  let completedFilename = "";

  // Helpers
  function setAlert(msg) {
    if (!msg) {
      alertBox.classList.add("hidden");
      alertBox.textContent = "";
      return;
    }
    alertBox.textContent = msg;
    alertBox.classList.remove("hidden");
  }

  function formatTime(sec) {
    if (!Number.isFinite(sec) || sec < 0) sec = 0;
    const mins = Math.floor(sec / 60);
    const rem = sec - mins * 60;
    return `${String(mins).padStart(2, "0")}:${rem.toFixed(2).padStart(5, "0")}`;
  }

  function formatRulerTime(sec) {
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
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

  function setBtnLoading(loading) {
    const label = exportBtn.querySelector(".btn-label");
    const spinner = exportBtn.querySelector(".spinner");
    exportBtn.disabled = loading;
    if (label) label.textContent = loading ? "กำลังประมวลผล..." : "ประมวลผลและส่งออกไฟล์";
    if (spinner) spinner.classList.toggle("hidden", !loading);
  }

  function updateHistoryButtons() {
    actUndoBtn.disabled = undoStack.length === 0;
    actRedoBtn.disabled = redoStack.length === 0;
    actResetBtn.disabled = !bufferModified && splitMarkers.length === 0;
  }

  function pushUndoSnapshot() {
    if (!audioBuffer) return;
    undoStack.push({
      buffer: audioBuffer,
      splits: [...splitMarkers],
      start: startSec,
      end: endSec,
      modified: bufferModified,
    });
    if (undoStack.length > MAX_HISTORY) {
      undoStack.shift();
    }
    redoStack = [];
    updateHistoryButtons();
  }

  function setActiveTool(tool) {
    activeTool = tool;
    const isSel = tool === "select";
    toolSelectBtn.classList.toggle("active", isSel);
    toolScissorsBtn.classList.toggle("active", !isSel);
    if (isSel) {
      toolHintEl.innerHTML =
        '💡 <strong>โหมดคลุมลาก (V):</strong> คลิกค้างแล้วลากคลุมบนคลื่นเสียงเพื่อเลือกช่วง • ดับเบิลคลิกในท่อนที่แบ่งไว้เพื่อคลุมทั้งท่อน • กด <kbd>Delete</kbd> ลบ หรือ <kbd>Space</kbd> เล่น/หยุด';
      canvas.style.cursor = "text";
    } else {
      toolHintEl.innerHTML =
        '✂️ <strong>โหมดกรรไกร (C):</strong> เอาเมาส์ชี้แล้วคลิกตรงจุดที่ต้องการตัดแบ่งท่อนบนคลื่นเสียง จากนั้นสลับกลับโหมดคลุมลาก (<kbd>V</kbd>) แล้วดับเบิลคลิกที่ท่อนเพื่อเลือก/ลบได้ทันที';
      canvas.style.cursor = "crosshair";
    }
    drawWaveform();
  }

  // AudioBuffer Operations (instant in-browser editing)
  function ensureAudioCtx() {
    if (!audioCtx) {
      audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    }
    return audioCtx;
  }

  function applyBufferState(newBuffer, newSplits, newStart, newEnd, isModified) {
    stopPlayback();
    audioBuffer = newBuffer;
    duration = newBuffer.duration;
    splitMarkers = newSplits.filter((s) => s > 0.05 && s < duration - 0.05).sort((a, b) => a - b);
    startSec = Math.max(0, Math.min(newStart, duration));
    endSec = Math.max(startSec, Math.min(newEnd, duration));
    if (endSec - startSec < 0.05) {
      startSec = 0;
      endSec = duration;
    }
    currentSec = Math.min(currentSec, duration);
    bufferModified = isModified;
    peaks = [];

    startInput.max = duration.toFixed(2);
    endInput.max = duration.toFixed(2);
    if (mainFile) {
      const badge = bufferModified ? " • แก้ไขแล้ว" : "";
      fileInfo.textContent = `${mainFile.name} (${formatTime(duration)}${badge})`;
    }
    updateTimeUI();
    updateHistoryButtons();
    drawWaveform();
  }

  function actionTrimSelection() {
    if (!audioBuffer) return;
    if (endSec - startSec < 0.05) {
      setAlert("กรุณาคลุมลากเลือกช่วงเสียงที่ต้องการเก็บก่อนครับ");
      return;
    }
    if (startSec <= 0.02 && endSec >= duration - 0.02) {
      setAlert("ตอนนี้เลือกไว้ทั้งไฟล์อยู่แล้ว ลองคลุมลากเลือกเฉพาะท่อนที่ต้องการเก็บก่อนครับ");
      return;
    }
    setAlert("");
    pushUndoSnapshot();

    const ctxObj = ensureAudioCtx();
    const sr = audioBuffer.sampleRate;
    const chCount = audioBuffer.numberOfChannels;
    const startSample = Math.max(0, Math.floor(startSec * sr));
    const endSample = Math.min(audioBuffer.length, Math.floor(endSec * sr));
    const newLen = Math.max(1, endSample - startSample);

    const newBuf = ctxObj.createBuffer(chCount, newLen, sr);
    for (let ch = 0; ch < chCount; ch++) {
      const src = audioBuffer.getChannelData(ch);
      newBuf.getChannelData(ch).set(src.subarray(startSample, endSample));
    }

    const shiftedSplits = splitMarkers
      .filter((s) => s > startSec + 0.05 && s < endSec - 0.05)
      .map((s) => s - startSec);

    applyBufferState(newBuf, shiftedSplits, 0, newBuf.duration, true);
  }

  function actionDeleteSelection() {
    if (!audioBuffer) return;
    if (endSec - startSec < 0.05) {
      setAlert("กรุณาคลุมลากเลือกช่วงเสียงที่ต้องการลบก่อนครับ");
      return;
    }
    if (startSec <= 0.02 && endSec >= duration - 0.02) {
      setAlert("ไม่สามารถลบเสียงทั้งหมดของไฟล์ได้ กรุณาคลุมเลือกเฉพาะท่อนที่ต้องการลบ");
      return;
    }
    setAlert("");
    pushUndoSnapshot();

    const ctxObj = ensureAudioCtx();
    const sr = audioBuffer.sampleRate;
    const chCount = audioBuffer.numberOfChannels;
    const startSample = Math.max(0, Math.floor(startSec * sr));
    const endSample = Math.min(audioBuffer.length, Math.floor(endSec * sr));
    const leftLen = startSample;
    const rightLen = Math.max(0, audioBuffer.length - endSample);
    const newLen = Math.max(1, leftLen + rightLen);

    const newBuf = ctxObj.createBuffer(chCount, newLen, sr);
    // Tiny 10ms anti-click smoothing at splice boundary
    const fadeSamples = Math.min(Math.floor(sr * 0.01), leftLen, rightLen);

    for (let ch = 0; ch < chCount; ch++) {
      const src = audioBuffer.getChannelData(ch);
      const dst = newBuf.getChannelData(ch);
      if (leftLen > 0) {
        dst.set(src.subarray(0, leftLen), 0);
        for (let i = 0; i < fadeSamples; i++) {
          const g = 1 - i / fadeSamples;
          dst[leftLen - fadeSamples + i] *= g;
        }
      }
      if (rightLen > 0) {
        dst.set(src.subarray(endSample), leftLen);
        for (let i = 0; i < fadeSamples; i++) {
          const g = i / fadeSamples;
          dst[leftLen + i] *= g;
        }
      }
    }

    const cutDur = endSec - startSec;
    const newSplits = [];
    for (const s of splitMarkers) {
      if (s < startSec - 0.03) newSplits.push(s);
      else if (s > endSec + 0.03) newSplits.push(s - cutDur);
    }

    const nextCursor = Math.min(startSec, newBuf.duration);
    currentSec = nextCursor;
    applyBufferState(newBuf, newSplits, 0, newBuf.duration, true);
  }

  function actionMuteSelection() {
    if (!audioBuffer) return;
    if (endSec - startSec < 0.05) {
      setAlert("กรุณาคลุมลากเลือกช่วงเสียงที่ต้องการปิดเสียงก่อนครับ");
      return;
    }
    setAlert("");
    pushUndoSnapshot();

    const ctxObj = ensureAudioCtx();
    const sr = audioBuffer.sampleRate;
    const chCount = audioBuffer.numberOfChannels;
    const startSample = Math.max(0, Math.floor(startSec * sr));
    const endSample = Math.min(audioBuffer.length, Math.floor(endSec * sr));

    const newBuf = ctxObj.createBuffer(chCount, audioBuffer.length, sr);
    for (let ch = 0; ch < chCount; ch++) {
      const src = audioBuffer.getChannelData(ch);
      const dst = newBuf.getChannelData(ch);
      dst.set(src);
      dst.fill(0, startSample, endSample);
    }

    applyBufferState(newBuf, [...splitMarkers], startSec, endSec, true);
  }

  function addSplitMarkerAt(sec) {
    if (!audioBuffer) return;
    if (sec <= 0.05 || sec >= duration - 0.05) return;
    // Avoid duplicate marker within 0.08s
    if (splitMarkers.some((m) => Math.abs(m - sec) < 0.08)) return;
    pushUndoSnapshot();
    splitMarkers.push(sec);
    splitMarkers.sort((a, b) => a - b);
    updateHistoryButtons();
    drawWaveform();
  }

  function actionUndo() {
    if (!undoStack.length) return;
    redoStack.push({
      buffer: audioBuffer,
      splits: [...splitMarkers],
      start: startSec,
      end: endSec,
      modified: bufferModified,
    });
    const prev = undoStack.pop();
    applyBufferState(prev.buffer, prev.splits, prev.start, prev.end, prev.modified);
  }

  function actionRedo() {
    if (!redoStack.length) return;
    undoStack.push({
      buffer: audioBuffer,
      splits: [...splitMarkers],
      start: startSec,
      end: endSec,
      modified: bufferModified,
    });
    const next = redoStack.pop();
    applyBufferState(next.buffer, next.splits, next.start, next.end, next.modified);
  }

  function actionResetOriginal() {
    if (!originalBuffer) return;
    pushUndoSnapshot();
    currentSec = 0;
    applyBufferState(originalBuffer, [], 0, originalBuffer.duration, false);
  }

  // Encode AudioBuffer to 16-bit PCM WAV Blob for server export
  function encodeAudioBufferToWav(buffer) {
    const numChannels = Math.min(2, buffer.numberOfChannels);
    const sampleRate = buffer.sampleRate;
    const length = buffer.length;
    const bytesPerSample = 2;
    const blockAlign = numChannels * bytesPerSample;
    const dataSize = length * blockAlign;
    const ab = new ArrayBuffer(44 + dataSize);
    const view = new DataView(ab);

    function writeStr(offset, str) {
      for (let i = 0; i < str.length; i++) {
        view.setUint8(offset + i, str.charCodeAt(i));
      }
    }

    writeStr(0, "RIFF");
    view.setUint32(4, 36 + dataSize, true);
    writeStr(8, "WAVE");
    writeStr(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM
    view.setUint16(22, numChannels, true);
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * blockAlign, true);
    view.setUint16(32, blockAlign, true);
    view.setUint16(34, 16, true);
    writeStr(36, "data");
    view.setUint32(40, dataSize, true);

    const channels = [];
    for (let ch = 0; ch < numChannels; ch++) {
      channels.push(buffer.getChannelData(ch));
    }

    let offset = 44;
    for (let i = 0; i < length; i++) {
      for (let ch = 0; ch < numChannels; ch++) {
        let sample = channels[ch][i];
        if (sample > 1) sample = 1;
        else if (sample < -1) sample = -1;
        view.setInt16(offset, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
        offset += 2;
      }
    }
    return new Blob([ab], { type: "audio/wav" });
  }

  // Waveform peak calculation & drawing
  function computePeaks(buffer, numBars) {
    const ch0 = buffer.getChannelData(0);
    const ch1 = buffer.numberOfChannels > 1 ? buffer.getChannelData(1) : null;
    const blockSize = Math.max(1, Math.floor(ch0.length / numBars));
    const arr = new Float32Array(numBars);
    let maxPeak = 0.001;
    for (let i = 0; i < numBars; i++) {
      const startIdx = i * blockSize;
      const endIdx = Math.min(ch0.length, startIdx + blockSize);
      let peak = 0;
      const step = Math.max(1, Math.floor((endIdx - startIdx) / 64));
      for (let j = startIdx; j < endIdx; j += step) {
        const v = ch1 ? (Math.abs(ch0[j]) + Math.abs(ch1[j])) * 0.5 : Math.abs(ch0[j]);
        if (v > peak) peak = v;
      }
      arr[i] = peak;
      if (peak > maxPeak) maxPeak = peak;
    }
    for (let i = 0; i < numBars; i++) {
      arr[i] = arr[i] / maxPeak;
    }
    return arr;
  }

  function getCanvasCssWidth() {
    const base = Math.max(300, scrollBox.clientWidth - 2);
    return Math.round(base * zoom);
  }

  function drawWaveform() {
    if (!audioBuffer) return;
    const dpr = window.devicePixelRatio || 1;
    const cssW = getCanvasCssWidth();
    const cssH = CANVAS_H;

    if (canvas.width !== Math.round(cssW * dpr) || canvas.height !== Math.round(cssH * dpr)) {
      canvas.width = Math.round(cssW * dpr);
      canvas.height = Math.round(cssH * dpr);
      canvas.style.width = `${cssW}px`;
      canvas.style.height = `${cssH}px`;
    }

    ctx.save();
    ctx.scale(dpr, dpr);

    // Background
    ctx.fillStyle = "#050507";
    ctx.fillRect(0, 0, cssW, cssH);

    // Top Time Ruler
    ctx.fillStyle = "#0d0d12";
    ctx.fillRect(0, 0, cssW, RULER_H);
    ctx.strokeStyle = "#26262e";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, RULER_H);
    ctx.lineTo(cssW, RULER_H);
    ctx.stroke();

    if (duration > 0) {
      const pxPerSec = cssW / duration;
      const rawStep = 85 / pxPerSec;
      const niceSteps = [1, 2, 5, 10, 15, 30, 60, 120, 300];
      const tickStep = niceSteps.find((s) => s >= rawStep) || 600;
      ctx.fillStyle = "#8f8fa3";
      ctx.font = "11px Inter, sans-serif";
      for (let t = 0; t <= duration; t += tickStep) {
        const x = (t / duration) * cssW;
        ctx.strokeStyle = "#2e2e38";
        ctx.beginPath();
        ctx.moveTo(x, RULER_H - 6);
        ctx.lineTo(x, RULER_H);
        ctx.stroke();
        if (x + 36 < cssW) {
          ctx.fillText(formatRulerTime(t), x + 4, 14);
        }
      }
    }

    const waveH = cssH - RULER_H;
    const midY = RULER_H + waveH / 2;

    // Center baseline
    ctx.strokeStyle = "#1a1a22";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, midY);
    ctx.lineTo(cssW, midY);
    ctx.stroke();

    // Selection shading
    const xStart = duration > 0 ? (startSec / duration) * cssW : 0;
    const xEnd = duration > 0 ? (endSec / duration) * cssW : cssW;
    ctx.fillStyle = "rgba(37, 99, 235, 0.24)";
    ctx.fillRect(xStart, RULER_H, Math.max(1, xEnd - xStart), waveH);

    // Waveform bars
    const barCount = Math.max(140, Math.floor(cssW / 3));
    if (peaks.length !== barCount) {
      peaks = computePeaks(audioBuffer, barCount);
    }
    const barW = cssW / barCount;
    for (let i = 0; i < barCount; i++) {
      const x = i * barW;
      const h = Math.max(2, peaks[i] * (waveH * 0.84));
      const inSel = x >= xStart && x <= xEnd;
      ctx.fillStyle = inSel ? "#60a5fa" : "#3f3f4e";
      ctx.fillRect(x, midY - h / 2, Math.max(1.5, barW - 1), h);
    }

    // Split Markers (yellow dashed lines)
    if (splitMarkers.length > 0 && duration > 0) {
      ctx.save();
      ctx.strokeStyle = "#facc15";
      ctx.lineWidth = 1.5;
      ctx.setLineDash([5, 4]);
      for (const mSec of splitMarkers) {
        const mx = (mSec / duration) * cssW;
        ctx.beginPath();
        ctx.moveTo(mx, RULER_H);
        ctx.lineTo(mx, cssH);
        ctx.stroke();
      }
      ctx.restore();

      // Small scissor tag at top of each split marker
      ctx.fillStyle = "#facc15";
      for (const mSec of splitMarkers) {
        const mx = (mSec / duration) * cssW;
        ctx.fillRect(mx - 3, RULER_H, 6, 8);
      }
    }

    // Start & End Handles (Blue)
    ctx.fillStyle = "#2563eb";
    ctx.fillRect(xStart - 1.5, RULER_H, 3, waveH);
    ctx.fillRect(xEnd - 1.5, RULER_H, 3, waveH);
    // Grip caps
    ctx.fillRect(xStart - 6, RULER_H, 12, 16);
    ctx.fillRect(xEnd - 6, RULER_H, 12, 16);

    // Visual Fade In / Fade Out Curves on Waveform
    const selDur = Math.max(0.05, endSec - startSec);
    const fiSec = Math.min(parseFloat(fadeInSlider.value) || 0, selDur * 0.45);
    const foSec = Math.min(parseFloat(fadeOutSlider.value) || 0, selDur * 0.45);

    if (fiSec > 0 && duration > 0) {
      const fiW = (fiSec / duration) * cssW;
      ctx.save();
      ctx.fillStyle = "rgba(0, 0, 0, 0.45)";
      ctx.beginPath();
      ctx.moveTo(xStart, RULER_H);
      ctx.lineTo(xStart + fiW, RULER_H);
      ctx.lineTo(xStart, cssH);
      ctx.closePath();
      ctx.fill();

      ctx.strokeStyle = "#38bdf8";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(xStart, cssH);
      ctx.lineTo(xStart + fiW, RULER_H);
      ctx.stroke();
      ctx.restore();
    }

    if (foSec > 0 && duration > 0) {
      const foW = (foSec / duration) * cssW;
      ctx.save();
      ctx.fillStyle = "rgba(0, 0, 0, 0.45)";
      ctx.beginPath();
      ctx.moveTo(xEnd - foW, RULER_H);
      ctx.lineTo(xEnd, RULER_H);
      ctx.lineTo(xEnd, cssH);
      ctx.closePath();
      ctx.fill();

      ctx.strokeStyle = "#38bdf8";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(xEnd - foW, RULER_H);
      ctx.lineTo(xEnd, cssH);
      ctx.stroke();
      ctx.restore();
    }

    // Scissors Hover Guide Line
    if (activeTool === "scissors" && hoverSec !== null && duration > 0) {
      const hx = (hoverSec / duration) * cssW;
      ctx.save();
      ctx.strokeStyle = "#facc15";
      ctx.lineWidth = 1.5;
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(hx, RULER_H);
      ctx.lineTo(hx, cssH);
      ctx.stroke();
      ctx.restore();

      const pillText = `✂ ${formatTime(hoverSec)}`;
      ctx.font = "600 11px Inter, sans-serif";
      const tw = ctx.measureText(pillText).width + 12;
      const px = Math.min(cssW - tw - 4, Math.max(4, hx - tw / 2));
      ctx.fillStyle = "#2563eb";
      ctx.fillRect(px, RULER_H + 4, tw, 20);
      ctx.fillStyle = "#ffffff";
      ctx.fillText(pillText, px + 6, RULER_H + 17);
    }

    // Playhead (White)
    const xPlay = duration > 0 ? (currentSec / duration) * cssW : 0;
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(xPlay - 1, RULER_H, 2, waveH);

    ctx.restore();
  }

  function updateTimeUI() {
    curTimeEl.textContent = formatTime(currentSec);
    totalTimeEl.textContent = formatTime(duration);
    selDurEl.textContent = formatTime(Math.max(0, endSec - startSec));
    if (document.activeElement !== startInput) {
      startInput.value = startSec.toFixed(2);
    }
    if (document.activeElement !== endInput) {
      endInput.value = endSec.toFixed(2);
    }
  }

  // Playback via Web Audio API
  function stopPlayback() {
    if (sourceNode) {
      try {
        sourceNode.onended = null;
        sourceNode.stop();
        sourceNode.disconnect();
      } catch {}
      sourceNode = null;
    }
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
    isPlaying = false;
    playBtn.textContent = "▶ เล่น";
  }

  function startPlayback(fromSec, stopAtSec = null) {
    if (!audioBuffer) return;
    stopPlayback();

    const ctxObj = ensureAudioCtx();
    if (ctxObj.state === "suspended") ctxObj.resume();

    const speed = parseFloat(speedSlider.value) || 1.0;
    const vol = (parseFloat(volumeSlider.value) || 100) / 100.0;

    sourceNode = ctxObj.createBufferSource();
    sourceNode.buffer = audioBuffer;
    sourceNode.playbackRate.value = speed;

    gainNode = ctxObj.createGain();
    gainNode.gain.value = vol;

    sourceNode.connect(gainNode);
    gainNode.connect(ctxObj.destination);

    const safeFrom = Math.max(0, Math.min(fromSec, duration - 0.01));
    const playEnd = stopAtSec !== null ? Math.min(duration, stopAtSec) : duration;
    const now = ctxObj.currentTime;

    // Apply live Fade In & Fade Out envelopes during preview playback
    const regStart = stopAtSec !== null ? safeFrom : startSec;
    const regEnd = stopAtSec !== null ? playEnd : endSec;
    const regDur = Math.max(0.1, regEnd - regStart);
    const fi = Math.min(parseFloat(fadeInSlider.value) || 0, regDur * 0.45);
    const fo = Math.min(parseFloat(fadeOutSlider.value) || 0, regDur * 0.45);

    const calcGain = (tSec) => {
      let g = vol;
      if (fi > 0 && tSec < regStart + fi) {
        const ratio = Math.max(0, Math.min(1, (tSec - regStart) / fi));
        g *= ratio;
      }
      if (fo > 0 && tSec > regEnd - fo) {
        const ratio = Math.max(0, Math.min(1, (regEnd - tSec) / fo));
        g *= ratio;
      }
      return Math.max(0.0001, g);
    };

    gainNode.gain.cancelScheduledValues(now);
    gainNode.gain.setValueAtTime(calcGain(safeFrom), now);

    if (fi > 0 && safeFrom < regStart + fi) {
      if (safeFrom < regStart) {
        const fiStartCtx = now + (regStart - safeFrom) / speed;
        gainNode.gain.setValueAtTime(0.0001, fiStartCtx);
      }
      const fiEndCtx = now + (regStart + fi - safeFrom) / speed;
      gainNode.gain.linearRampToValueAtTime(Math.max(0.0001, vol), Math.max(now + 0.01, fiEndCtx));
    }

    if (fo > 0 && playEnd > regEnd - fo) {
      const foStartAudio = Math.max(safeFrom, regEnd - fo);
      const foStartCtx = now + (foStartAudio - safeFrom) / speed;
      const foEndCtx = now + (regEnd - safeFrom) / speed;
      gainNode.gain.setValueAtTime(calcGain(foStartAudio), Math.max(now, foStartCtx));
      gainNode.gain.linearRampToValueAtTime(0.0001, Math.max(foStartCtx + 0.01, foEndCtx));
    }

    playOffsetSec = safeFrom;
    playStopAtSec = stopAtSec;
    playStartCtxTime = now;
    isPlaying = true;
    playBtn.textContent = "⏸ หยุด";

    if (stopAtSec !== null && stopAtSec > safeFrom) {
      sourceNode.start(0, safeFrom, stopAtSec - safeFrom);
    } else {
      sourceNode.start(0, safeFrom);
    }

    sourceNode.onended = () => {
      if (isPlaying) {
        currentSec = playStopAtSec !== null ? playStopAtSec : duration;
        stopPlayback();
        updateTimeUI();
        drawWaveform();
      }
    };

    const tick = () => {
      if (!isPlaying || !audioCtx) return;
      const elapsed = (audioCtx.currentTime - playStartCtxTime) * speed;
      currentSec = Math.min(duration, playOffsetSec + elapsed);
      if (playStopAtSec !== null && currentSec >= playStopAtSec) {
        currentSec = playStopAtSec;
        stopPlayback();
      }
      updateTimeUI();
      drawWaveform();
      if (isPlaying) {
        rafId = requestAnimationFrame(tick);
      }
    };
    rafId = requestAnimationFrame(tick);
  }

  // Load main audio file
  async function loadAudioFile(file) {
    stopPlayback();
    setAlert("");
    resultBox.classList.add("hidden");
    progressSection.classList.add("hidden");

    mainFile = file;
    fileInfo.textContent = `${file.name} (${formatSize(file.size)}) — กำลังอ่านคลื่นเสียง...`;
    fileInfo.classList.remove("hidden");

    try {
      const ctxObj = ensureAudioCtx();
      const arrayBuf = await file.arrayBuffer();
      const decoded = await ctxObj.decodeAudioData(arrayBuf.slice(0));

      originalBuffer = decoded;
      undoStack = [];
      redoStack = [];
      zoom = 1;
      zoomValEl.textContent = "1x";
      currentSec = 0;

      const base = file.name.replace(/\.[^/.]+$/, "") || "audio";
      outputNameInput.value = `${base}_edited`;

      workspace.classList.remove("hidden");
      setActiveTool("select");
      applyBufferState(decoded, [], 0, decoded.duration, false);
    } catch {
      audioBuffer = null;
      originalBuffer = null;
      workspace.classList.add("hidden");
      setAlert("ไม่สามารถถอดรหัสคลื่นเสียงไฟล์นี้ในเบราว์เซอร์ได้ กรุณาลองไฟล์ MP3, WAV, M4A หรือ MP4 อื่น");
    }
  }

  // Dropzone wiring
  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fileInput.click();
    }
  });
  fileInput.addEventListener("change", () => {
    if (fileInput.files && fileInput.files[0]) loadAudioFile(fileInput.files[0]);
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
    if (e.dataTransfer?.files && e.dataTransfer.files[0]) loadAudioFile(e.dataTransfer.files[0]);
  });

  // Canvas Pointer Interaction: Click-and-drag Selection, Handle Resize, Scissors Split, Double-click Segment
  function xToSeconds(clientX) {
    const rect = canvas.getBoundingClientRect();
    const x = Math.max(0, Math.min(clientX - rect.left, rect.width));
    return (x / rect.width) * duration;
  }

  canvas.addEventListener("pointerdown", (e) => {
    if (!audioBuffer || duration <= 0) return;
    const rect = canvas.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const sec = xToSeconds(e.clientX);

    // Scissors mode: single click adds split marker
    if (activeTool === "scissors") {
      addSplitMarkerAt(sec);
      currentSec = sec;
      updateTimeUI();
      drawWaveform();
      return;
    }

    // Select mode: check if grabbing left/right handles first
    const xStart = (startSec / duration) * rect.width;
    const xEnd = (endSec / duration) * rect.width;

    dragStartClientX = e.clientX;
    dragMoved = false;

    if (Math.abs(x - xStart) <= 12) {
      dragMode = "start";
      canvas.setPointerCapture(e.pointerId);
    } else if (Math.abs(x - xEnd) <= 12) {
      dragMode = "end";
      canvas.setPointerCapture(e.pointerId);
    } else {
      // Begin click-and-drag region selection
      dragMode = "region";
      dragAnchorSec = sec;
      canvas.setPointerCapture(e.pointerId);
    }
  });

  canvas.addEventListener("pointermove", (e) => {
    if (!audioBuffer || duration <= 0) return;
    const rect = canvas.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const sec = xToSeconds(e.clientX);

    if (activeTool === "scissors") {
      hoverSec = sec;
      canvas.style.cursor = "crosshair";
      drawWaveform();
      return;
    }

    if (!dragMode) {
      const xStart = (startSec / duration) * rect.width;
      const xEnd = (endSec / duration) * rect.width;
      canvas.style.cursor =
        Math.abs(x - xStart) <= 12 || Math.abs(x - xEnd) <= 12 ? "ew-resize" : "text";
      return;
    }

    if (Math.abs(e.clientX - dragStartClientX) > 4) {
      dragMoved = true;
    }

    if (dragMode === "start") {
      startSec = Math.max(0, Math.min(sec, endSec - 0.05));
    } else if (dragMode === "end") {
      endSec = Math.min(duration, Math.max(sec, startSec + 0.05));
    } else if (dragMode === "region" && dragMoved) {
      startSec = Math.min(dragAnchorSec, sec);
      endSec = Math.max(dragAnchorSec, sec);
    }
    updateTimeUI();
    drawWaveform();
  });

  canvas.addEventListener("pointerup", (e) => {
    if (dragMode === "region" && !dragMoved && audioBuffer) {
      // Simple click without drag -> seek playhead
      currentSec = xToSeconds(e.clientX);
      updateTimeUI();
      drawWaveform();
      if (isPlaying) {
        startPlayback(currentSec, playStopAtSec);
      }
    }
    dragMode = null;
    dragMoved = false;
  });

  canvas.addEventListener("pointerleave", () => {
    if (hoverSec !== null) {
      hoverSec = null;
      drawWaveform();
    }
  });

  canvas.addEventListener("pointercancel", () => {
    dragMode = null;
    dragMoved = false;
  });

  // Double-click inside a split segment selects that entire segment
  canvas.addEventListener("dblclick", (e) => {
    if (!audioBuffer || duration <= 0 || activeTool !== "select") return;
    const sec = xToSeconds(e.clientX);
    const boundaries = [0, ...splitMarkers, duration];
    for (let i = 0; i < boundaries.length - 1; i++) {
      if (sec >= boundaries[i] && sec <= boundaries[i + 1]) {
        startSec = boundaries[i];
        endSec = boundaries[i + 1];
        currentSec = startSec;
        updateTimeUI();
        drawWaveform();
        break;
      }
    }
  });

  // Quick Tool Palette buttons
  toolSelectBtn.addEventListener("click", () => setActiveTool("select"));
  toolScissorsBtn.addEventListener("click", () => setActiveTool("scissors"));
  actTrimBtn.addEventListener("click", actionTrimSelection);
  actDeleteBtn.addEventListener("click", actionDeleteSelection);
  actMuteBtn.addEventListener("click", actionMuteSelection);
  actSplitBtn.addEventListener("click", () => addSplitMarkerAt(currentSec));
  actUndoBtn.addEventListener("click", actionUndo);
  actRedoBtn.addEventListener("click", actionRedo);
  actResetBtn.addEventListener("click", actionResetOriginal);

  // Transport & Zoom buttons
  playBtn.addEventListener("click", () => {
    if (!audioBuffer) return;
    if (isPlaying) {
      stopPlayback();
    } else {
      const from = currentSec >= duration - 0.05 ? 0 : currentSec;
      startPlayback(from, null);
    }
  });

  playSelBtn.addEventListener("click", () => {
    if (!audioBuffer) return;
    startPlayback(startSec, endSec);
  });

  resetSelBtn.addEventListener("click", () => {
    if (!audioBuffer) return;
    startSec = 0;
    endSec = duration;
    updateTimeUI();
    drawWaveform();
  });

  zoomInBtn.addEventListener("click", () => {
    zoom = Math.min(10, zoom + 1);
    zoomValEl.textContent = `${zoom}x`;
    drawWaveform();
  });

  zoomOutBtn.addEventListener("click", () => {
    zoom = Math.max(1, zoom - 1);
    zoomValEl.textContent = `${zoom}x`;
    drawWaveform();
  });

  window.addEventListener("resize", () => {
    if (audioBuffer) drawWaveform();
  });

  // Keyboard shortcuts when Editor tab is active
  window.addEventListener("keydown", (e) => {
    const editorPanel = document.getElementById("tab-editor");
    if (!editorPanel || editorPanel.classList.contains("hidden") || !audioBuffer) return;
    const tag = (e.target && e.target.tagName) || "";
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;

    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      actionUndo();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
      e.preventDefault();
      actionRedo();
      return;
    }
    if (e.code === "Space") {
      e.preventDefault();
      playBtn.click();
    } else if (e.key.toLowerCase() === "v") {
      setActiveTool("select");
    } else if (e.key.toLowerCase() === "c") {
      setActiveTool("scissors");
    } else if (e.key.toLowerCase() === "s") {
      addSplitMarkerAt(currentSec);
    } else if (e.key.toLowerCase() === "t") {
      actionTrimSelection();
    } else if (e.key.toLowerCase() === "m") {
      actionMuteSelection();
    } else if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      actionDeleteSelection();
    }
  });

  // Manual start/end numeric inputs
  startInput.addEventListener("change", () => {
    const val = parseFloat(startInput.value);
    if (Number.isFinite(val)) {
      startSec = Math.max(0, Math.min(val, endSec - 0.05));
      updateTimeUI();
      drawWaveform();
    }
  });
  endInput.addEventListener("change", () => {
    const val = parseFloat(endInput.value);
    if (Number.isFinite(val)) {
      endSec = Math.min(duration, Math.max(val, startSec + 0.05));
      updateTimeUI();
      drawWaveform();
    }
  });

  // Sliders live display
  fadeInSlider.addEventListener("input", () => {
    fadeInVal.textContent = `${parseFloat(fadeInSlider.value).toFixed(1)} วินาที`;
    drawWaveform();
  });
  fadeOutSlider.addEventListener("input", () => {
    fadeOutVal.textContent = `${parseFloat(fadeOutSlider.value).toFixed(1)} วินาที`;
    drawWaveform();
  });
  volumeSlider.addEventListener("input", () => {
    const v = parseInt(volumeSlider.value, 10);
    volumeVal.textContent = `${v}%`;
    if (gainNode) gainNode.gain.value = v / 100.0;
  });
  speedSlider.addEventListener("input", () => {
    const sp = parseFloat(speedSlider.value);
    speedVal.textContent = `${sp.toFixed(2)}x`;
    if (sourceNode) sourceNode.playbackRate.value = sp;
  });
  crossfadeSlider.addEventListener("input", () => {
    crossfadeVal.textContent = `${parseFloat(crossfadeSlider.value).toFixed(1)} วินาที`;
  });

  formatSelect.addEventListener("change", () => {
    bitrateGroup.classList.toggle("hidden", formatSelect.value === "wav");
  });

  // Extra files (Append/Merge)
  function renderExtraFiles() {
    if (!extraFiles.length) {
      extraListEl.classList.add("hidden");
      extraListEl.innerHTML = "";
      return;
    }
    extraListEl.classList.remove("hidden");
    extraListEl.innerHTML = "";
    extraFiles.forEach((f, idx) => {
      const li = document.createElement("li");
      li.className = "extra-item";

      const span = document.createElement("span");
      span.className = "extra-item-name";
      span.textContent = `${idx + 2}. ${f.name} (${formatSize(f.size)})`;

      const rmBtn = document.createElement("button");
      rmBtn.type = "button";
      rmBtn.className = "text-btn";
      rmBtn.textContent = "ลบ";
      rmBtn.addEventListener("click", () => {
        extraFiles.splice(idx, 1);
        renderExtraFiles();
      });

      li.appendChild(span);
      li.appendChild(rmBtn);
      extraListEl.appendChild(li);
    });
  }

  addExtraBtn.addEventListener("click", () => extraInput.click());
  extraInput.addEventListener("change", () => {
    if (extraInput.files && extraInput.files.length) {
      for (const f of extraInput.files) extraFiles.push(f);
      extraInput.value = "";
      renderExtraFiles();
    }
  });

  // Export & Process
  exportBtn.addEventListener("click", async () => {
    if (!mainFile || !audioBuffer) return;
    stopPlayback();
    setAlert("");
    resultBox.classList.add("hidden");

    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }

    progressSection.classList.remove("hidden");
    progressFill.style.width = "0%";
    progressFill.classList.remove("done");
    progressPercent.textContent = "0%";
    progressMessage.textContent = "กำลังเตรียมไฟล์เสียงที่ตัดต่อและส่งเข้า FFmpeg...";
    setBtnLoading(true);

    try {
      let fileToUpload = mainFile;
      let exportStart = startSec;
      let exportEnd = endSec;

      if (bufferModified) {
        // Upload the live-edited AudioBuffer as lossless WAV
        const wavBlob = encodeAudioBufferToWav(audioBuffer);
        const safeBase = (mainFile.name.replace(/\.[^/.]+$/, "") || "audio") + ".wav";
        fileToUpload = new File([wavBlob], safeBase, { type: "audio/wav" });
      }

      const opts = {
        mode: "trim",
        start: Number(exportStart.toFixed(3)),
        end: Number(exportEnd.toFixed(3)),
        fade_in: parseFloat(fadeInSlider.value) || 0,
        fade_out: parseFloat(fadeOutSlider.value) || 0,
        volume: (parseFloat(volumeSlider.value) || 100) / 100.0,
        normalize: normalizeChk.checked,
        speed: parseFloat(speedSlider.value) || 1.0,
        crossfade: parseFloat(crossfadeSlider.value) || 0,
        format: formatSelect.value,
        bitrate: bitrateSelect.value,
        output_name: outputNameInput.value.trim(),
      };

      const formData = new FormData();
      formData.append("file", fileToUpload);
      extraFiles.forEach((ef) => formData.append("extra_files", ef));
      formData.append("options", JSON.stringify(opts));

      const res = await fetch("/api/editor/process", {
        method: "POST",
        body: formData,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "ไม่สามารถเริ่มการตัดต่อเสียงได้");

      const taskId = data.task_id;
      pollTimer = setInterval(async () => {
        try {
          const pr = await fetch(`/api/editor/progress/${taskId}`);
          const pd = await pr.json();
          if (!pr.ok) throw new Error(pd.detail || "ไม่พบสถานะงานตัดต่อเสียง");

          const pct = Math.min(100, Math.max(0, Number(pd.progress || 0)));
          progressFill.style.width = `${pct}%`;
          progressPercent.textContent = `${pct.toFixed(0)}%`;
          progressMessage.textContent = pd.message || "กำลังประมวลผล...";

          if (pd.status === "completed") {
            clearInterval(pollTimer);
            pollTimer = null;
            progressFill.classList.add("done");

            completedTaskId = taskId;
            completedFilename = pd.filename || `edited.${opts.format}`;
            resultName.textContent = completedFilename;
            audioPreview.src = `/api/editor/file/${taskId}?preview=1`;
            resultBox.classList.remove("hidden");
            setBtnLoading(false);
          } else if (pd.status === "error") {
            clearInterval(pollTimer);
            pollTimer = null;
            setAlert(pd.error || "ตัดต่อเสียงไม่สำเร็จ");
            setBtnLoading(false);
          }
        } catch (err) {
          clearInterval(pollTimer);
          pollTimer = null;
          setAlert(err.message || "ขาดการเชื่อมต่อกับเซิร์ฟเวอร์");
          setBtnLoading(false);
        }
      }, 450);
    } catch (err) {
      setAlert(err.message || "ส่งข้อมูลตัดต่อเสียงไม่สำเร็จ");
      progressSection.classList.add("hidden");
      setBtnLoading(false);
    }
  });

  downloadBtn.addEventListener("click", () => {
    if (!completedTaskId) return;
    const a = document.createElement("a");
    a.href = `/api/editor/file/${completedTaskId}`;
    a.download = completedFilename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    downloadBtn.disabled = true;
    downloadBtn.textContent = "กำลังดาวน์โหลดไฟล์ลงเครื่อง...";
    setTimeout(() => {
      downloadBtn.disabled = false;
      downloadBtn.textContent = "ดาวน์โหลดไฟล์ที่ตัดต่อแล้วลงเครื่อง";
    }, 2500);
  });
})();
