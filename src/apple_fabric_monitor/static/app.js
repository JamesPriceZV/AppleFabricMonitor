(function () {
  "use strict";

  const state = {
    chips: [],
    mode: "llm",
    source: "analytical",
    latestSample: null,
    history: [],
    maxHistory: 60,
  };

  const el = (id) => document.getElementById(id);

  function setProv(id, kind) {
    const node = el(id);
    if (!node) return;
    node.textContent = kind;
    node.className = "prov prov-" + kind;
  }

  function num(id, fallback) {
    const v = parseFloat(el(id).value);
    return Number.isFinite(v) ? v : fallback;
  }

  function computeAnalytical() {
    const peakBw = Math.max(1, num("peakBw", 307));
    const peakTflops = Math.max(0.5, num("peakTflops", 22));
    const ridge = (peakTflops * 1000) / peakBw;

    if (state.mode === "kernel") {
      const gflops = Math.max(0.01, num("kernelGflops", 512));
      const memGb = Math.max(0.001, num("kernelMemGb", 8));
      const timeS = Math.max(0.0001, num("kernelTimeMs", 40) / 1000);
      const ai = gflops / memGb;
      const bw = memGb / timeS;
      const tflops = (gflops / timeS) / 1000;
      return {
        ai,
        ridge,
        bw,
        tflops,
        peakBw,
        peakTflops,
        maxLabel: "Attainable",
        maxValue: Math.min(peakTflops, (ai * peakBw) / 1000).toFixed(2) + " TFLOPS",
        prov: "derived",
      };
    }

    const paramsB = Math.max(0.1, num("activeParams", 8));
    const bits = Math.max(1, num("quantBits", 4));
    const tokS = Math.max(0, num("tokPerSec", 48));
    const ctx = Math.max(0, num("contextLen", 4096));
    const batch = Math.max(1, num("batchSize", 1));

    const bytesPerStep = paramsB * 1e9 * (bits / 8) + ctx * paramsB * 16384;
    const flopsPerStep = 2 * paramsB * 1e9 * batch;
    const ai = flopsPerStep / bytesPerStep;
    const bw = (bytesPerStep * tokS) / 1e9;
    const tflops = (flopsPerStep * tokS) / 1e12;
    const maxTok = Math.min((peakBw * 1e9) / bytesPerStep, (peakTflops * 1e12) / flopsPerStep);

    return {
      ai,
      ridge,
      bw,
      tflops,
      peakBw,
      peakTflops,
      maxLabel: "tok/s ceiling",
      maxValue: maxTok.toFixed(1),
      prov: "derived",
    };
  }

  function renderRoofline() {
    const analytical = computeAnalytical();
    let active = analytical;

    if (state.source === "live" && state.latestSample) {
      const fab = state.latestSample.fabric || {};
      const bwVal = fab.bw_gbps ? fab.bw_gbps.v : null;
      const tfVal = fab.tflops ? fab.tflops.v : null;
      const kind = fab.bw_gbps ? fab.bw_gbps.kind : "unavailable";
      active = {
        ...analytical,
        bw: bwVal,
        tflops: tfVal,
        ai: bwVal && tfVal ? (tfVal * 1000) / bwVal : analytical.ai,
        prov: kind,
      };
    }

    el("kpiBw").textContent = active.bw === null ? "N/A" : active.bw.toFixed(1);
    el("kpiCompute").textContent = active.tflops === null ? "N/A" : active.tflops.toFixed(2);
    el("kpiAi").textContent = Number.isFinite(active.ai) ? active.ai.toFixed(2) : "N/A";
    el("kpiMax").textContent = active.maxValue;
    el("kpiMaxSub").textContent = active.maxLabel;

    setProv("provBw", active.prov);
    setProv("provCompute", active.prov);
    setProv("provAi", state.source === "live" ? active.prov : "derived");
    setProv("provMax", "derived");

    const badge = el("verdictBadge");
    if (active.ai < active.ridge * 0.9) {
      badge.textContent = "Memory Bound";
      badge.className = "badge badge-mem";
    } else if (active.ai > active.ridge * 1.1) {
      badge.textContent = "Compute Bound";
      badge.className = "badge badge-compute";
    } else {
      badge.textContent = "Near Ridge Point";
      badge.className = "badge badge-ridge";
    }

    drawRooflineCanvas(active);
  }

  function drawRooflineCanvas(m) {
    const canvas = el("rooflineCanvas");
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    const pad = { l: 58, r: 22, t: 22, b: 40 };
    const pw = w - pad.l - pad.r;
    const ph = h - pad.t - pad.b;

    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = "#0d131f";
    ctx.fillRect(0, 0, w, h);

    const minX = 0.1;
    const maxX = 1000;
    const minY = 0.01;
    const maxY = Math.max(100, m.peakTflops * 1.8);

    const lx = (x) => pad.l + ((Math.log10(x) - Math.log10(minX)) / (Math.log10(maxX) - Math.log10(minX))) * pw;
    const ly = (y) => pad.t + ph - ((Math.log10(y) - Math.log10(minY)) / (Math.log10(maxY) - Math.log10(minY))) * ph;

    // Grid
    ctx.strokeStyle = "#1f2a3d";
    ctx.lineWidth = 1;
    ctx.fillStyle = "#8aa0bc";
    ctx.font = "11px ui-monospace, monospace";
    [0.1, 1, 10, 100, 1000].forEach((v) => {
      const x = lx(v);
      ctx.beginPath();
      ctx.moveTo(x, pad.t);
      ctx.lineTo(x, pad.t + ph);
      ctx.stroke();
      ctx.fillText(String(v), x - 10, pad.t + ph + 16);
    });
    [0.01, 0.1, 1, 10, 100].forEach((v) => {
      if (v > maxY) return;
      const y = ly(v);
      ctx.beginPath();
      ctx.moveTo(pad.l, y);
      ctx.lineTo(pad.l + pw, y);
      ctx.stroke();
      ctx.fillText(String(v), 8, y + 4);
    });

    // 75% sustained DRAM band
    ctx.strokeStyle = "rgba(56, 189, 248, 0.45)";
    ctx.setLineDash([5, 5]);
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    const y75Start = Math.max(minY, (minX * m.peakBw * 0.75) / 1000);
    const x75Ridge = (m.peakTflops * 1000) / (m.peakBw * 0.75);
    ctx.moveTo(lx(minX), ly(y75Start));
    ctx.lineTo(lx(Math.min(maxX, x75Ridge)), ly(m.peakTflops));
    ctx.stroke();
    ctx.setLineDash([]);

    // Peak roofline
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(lx(minX), ly(Math.max(minY, (minX * m.peakBw) / 1000)));
    ctx.lineTo(lx(Math.min(maxX, m.ridge)), ly(m.peakTflops));
    ctx.lineTo(lx(maxX), ly(m.peakTflops));
    ctx.stroke();

    // Ridge point marker
    if (m.ridge >= minX && m.ridge <= maxX) {
      ctx.fillStyle = "#34d399";
      ctx.beginPath();
      ctx.arc(lx(m.ridge), ly(m.peakTflops), 4.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillText("Ridge " + m.ridge.toFixed(1), lx(m.ridge) + 7, ly(m.peakTflops) - 6);
    }

    // Operating point
    if (m.tflops !== null && m.tflops > 0 && m.ai > 0) {
      const px = lx(Math.min(maxX, Math.max(minX, m.ai)));
      const py = ly(Math.min(maxY, Math.max(minY, m.tflops)));
      ctx.fillStyle = state.source === "live" ? "#fbbf24" : "#a78bfa";
      ctx.beginPath();
      ctx.arc(px, py, 6, 0, Math.PI * 2);
      ctx.fill();
    }

    // Axis labels
    ctx.fillStyle = "#93a4bd";
    ctx.fillText("Arithmetic Intensity (FLOP/Byte)", pad.l + pw / 2 - 90, h - 8);
  }

  function drawHistoryCanvas(canvasId, seriesA, seriesB, maxA, maxB, colorA, colorB) {
    const canvas = el(canvasId);
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    const pad = 16;

    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = "#0d131f";
    ctx.fillRect(0, 0, w, h);

    const drawSeries = (vals, maxVal, color) => {
      if (!vals.length) return;
      ctx.strokeStyle = color;
      ctx.lineWidth = 2;
      ctx.beginPath();
      let started = false;
      vals.forEach((v, i) => {
        if (v === null || v === undefined) {
          started = false;
          return;
        }
        const x = pad + (i / Math.max(1, state.maxHistory - 1)) * (w - pad * 2);
        const y = h - pad - (Math.min(maxVal, Math.max(0, v)) / maxVal) * (h - pad * 2);
        if (!started) {
          ctx.moveTo(x, y);
          started = true;
        } else {
          ctx.lineTo(x, y);
        }
      });
      ctx.stroke();
    };

    drawSeries(seriesA, maxA, colorA);
    drawSeries(seriesB, maxB, colorB);
  }

  function renderHistory() {
    const gpuPct = state.history.map((s) => (s.gpu && s.gpu.active_pct ? s.gpu.active_pct.v : null));
    const gpuW = state.history.map((s) => (s.power_w && s.power_w.gpu ? s.power_w.gpu.v : null));
    const memMb = state.history.map((s) => (s.memory && s.memory.gpu_in_use_mb ? s.memory.gpu_in_use_mb.v : null));
    const dramW = state.history.map((s) => (s.power_w && s.power_w.dram ? s.power_w.dram.v : null));

    const maxMem = Math.max(4096, ...memMb.filter((v) => v !== null));
    drawHistoryCanvas("gpuHistoryCanvas", gpuPct, gpuW, 100, 60, "#38bdf8", "#fbbf24");
    drawHistoryCanvas("memHistoryCanvas", memMb, dramW, maxMem, 25, "#34d399", "#a78bfa");

    const last = state.latestSample;
    if (!last) return;
    const g = last.gpu && last.gpu.active_pct && last.gpu.active_pct.v !== null
      ? last.gpu.active_pct.v.toFixed(1) + "% GPU"
      : "GPU N/A";
    const gp = last.power_w && last.power_w.gpu && last.power_w.gpu.v !== null
      ? " | " + last.power_w.gpu.v.toFixed(1) + " W"
      : "";
    el("gpuMeta").textContent = g + gp;

    const m = last.memory && last.memory.gpu_in_use_mb && last.memory.gpu_in_use_mb.v !== null
      ? (last.memory.gpu_in_use_mb.v / 1024).toFixed(2) + " GB in use"
      : "Memory N/A";
    const dp = last.power_w && last.power_w.dram && last.power_w.dram.v !== null
      ? " | DRAM " + last.power_w.dram.v.toFixed(1) + " W"
      : "";
    el("memMeta").textContent = m + dp;
  }

  async function loadChips() {
    const select = el("socSelect");
    try {
      const [chipsRes, statusRes] = await Promise.all([
        fetch("/api/v1/chips"),
        fetch("/api/v1/status"),
      ]);
      const chipsData = await chipsRes.json();
      const statusData = await statusRes.json();
      state.chips = chipsData.chips || [];

      select.textContent = "";
      state.chips.forEach((chip) => {
        const opt = document.createElement("option");
        opt.value = chip.id;
        opt.textContent = chip.name + " (" + chip.peak_bw_gbps + " GB/s)";
        select.appendChild(opt);
      });

      const activeId = statusData.soc ? statusData.soc.id : "m5_pro";
      select.value = activeId;
      applySelectedChip();
    } catch (_err) {
      el("statusPill").textContent = "Standalone mode";
      el("statusPill").className = "status-pill status-degraded";
    }
  }

  function applySelectedChip() {
    const selected = state.chips.find((c) => c.id === el("socSelect").value);
    if (!selected) return;
    el("peakBw").value = String(selected.peak_bw_gbps);
    el("peakTflops").value = String(selected.peak_fp16_tflops);
    renderRoofline();
  }

  async function pollSample() {
    const pill = el("statusPill");
    try {
      const res = await fetch("/api/v1/sample", { cache: "no-store" });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const sample = await res.json();
      state.latestSample = sample;
      state.history.push(sample);
      if (state.history.length > state.maxHistory) state.history.shift();

      const src = sample.health ? sample.health.source : "unknown";
      pill.textContent = src === "unavailable" ? "Degraded (no collector)" : "Live: " + src;
      pill.className = "status-pill " + (src === "unavailable" ? "status-degraded" : "status-live");

      renderHistory();
      if (state.source === "live") renderRoofline();
    } catch (_err) {
      // Retain last-known-good state on transient errors; never blank panels
      pill.textContent = "Reconnecting...";
      pill.className = "status-pill status-degraded";
    }
  }

  function wireEvents() {
    el("socSelect").addEventListener("change", applySelectedChip);
    el("rooflineSource").addEventListener("change", (e) => {
      state.source = e.target.value;
      renderRoofline();
    });

    el("tabLlm").addEventListener("click", () => {
      state.mode = "llm";
      el("tabLlm").classList.add("active");
      el("tabKernel").classList.remove("active");
      el("llmPanel").classList.remove("hidden");
      el("kernelPanel").classList.add("hidden");
      renderRoofline();
    });

    el("tabKernel").addEventListener("click", () => {
      state.mode = "kernel";
      el("tabKernel").classList.add("active");
      el("tabLlm").classList.remove("active");
      el("kernelPanel").classList.remove("hidden");
      el("llmPanel").classList.add("hidden");
      renderRoofline();
    });

    const kernelPresets = {
      vecadd: { gflops: 4, mem: 24, ms: 90 },
      stencil: { gflops: 120, mem: 16, ms: 65 },
      gemm: { gflops: 4096, mem: 12, ms: 240 },
    };
    document.querySelectorAll(".chip-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const preset = kernelPresets[btn.dataset.kernel];
        if (!preset) return;
        el("kernelGflops").value = String(preset.gflops);
        el("kernelMemGb").value = String(preset.mem);
        el("kernelTimeMs").value = String(preset.ms);
        renderRoofline();
      });
    });

    ["activeParams", "quantBits", "tokPerSec", "contextLen", "batchSize",
      "kernelGflops", "kernelMemGb", "kernelTimeMs", "peakBw", "peakTflops"].forEach((id) => {
      el(id).addEventListener("input", renderRoofline);
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    wireEvents();
    renderRoofline();
    loadChips().then(() => {
      pollSample();
      setInterval(pollSample, 1000);
    });
  });
})();
