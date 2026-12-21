# AppleFabricMonitor — Product & Engineering Specification

## 1. Purpose

AppleFabricMonitor is an open-source, zero-dependency Apple Silicon unified memory fabric and roofline telemetry analyzer for macOS. It pairs a lightweight Python 3 standard-library telemetry server with a clean, modular web UI for analyzing memory-bound vs. compute-bound workloads (especially local LLM inference and custom GPU kernels).

## 2. Core Design Principles

1. **Honest metric provenance:** Every telemetry field is labeled `measured`, `derived`, `estimated`, or `unavailable`. Unavailable metrics are `null` (never `0`) so charts render gaps rather than false zeros.
2. **Unprivileged by default:** Core telemetry runs without `sudo` via `ioreg` (`IOAccelerator`) and `sysctl`. Privileged counters (`powermetrics`) are strictly opt-in.
3. **Zero required runtime dependencies:** Runs out of the box with macOS / Python 3.10+ standard library.
4. **Loopback-first security:** Binds to `127.0.0.1:8765` by default. Non-loopback binding requires an explicit `--host` flag. Static files are served strictly from `static/` with path-traversal protection; Python source files are never exposed.
5. **Zero-flicker UI stability:** Transient polling or stream dropouts retain last-known-good values with a non-shifting status indicator rather than blanking or collapsing panels.

## 3. Telemetry Schema (`afm.sample.v1`)

```json
{
  "schema": "afm.sample.v1",
  "t": 1797828800.12,
  "soc": {
    "id": "m5_pro",
    "name": "Apple M5 Pro",
    "gpu_cores": 20,
    "peak_bw_gbps": 307.0,
    "peak_fp16_tflops": 22.0
  },
  "gpu": {
    "active_pct": { "v": 64.2, "kind": "measured", "src": "ioreg" },
    "freq_mhz": { "v": null, "kind": "unavailable", "src": "powermetrics" }
  },
  "memory": {
    "gpu_in_use_mb": { "v": 18240.0, "kind": "measured", "src": "ioreg" },
    "gpu_alloc_mb": { "v": 20480.0, "kind": "measured", "src": "ioreg" }
  },
  "power_w": {
    "gpu": { "v": null, "kind": "unavailable", "src": "powermetrics" },
    "dram": { "v": null, "kind": "unavailable", "src": "powermetrics" },
    "ane": { "v": null, "kind": "unavailable", "src": "powermetrics" },
    "cpu": { "v": null, "kind": "unavailable", "src": "powermetrics" },
    "package": { "v": null, "kind": "unavailable", "src": "powermetrics" }
  },
  "fabric": {
    "bw_gbps": { "v": 141.0, "kind": "estimated", "method": "residency-model-v1" },
    "tflops": { "v": 0.49, "kind": "estimated", "method": "residency-model-v1" }
  },
  "health": {
    "privileged": false,
    "source": "ioreg",
    "degraded": [],
    "interval_ms": 1000
  }
}
```

## 4. Roofline Model

For an LLM decode workload with active parameters P (in billions), quantization b bits/param, context length C, batch size B, and throughput R tokens/s:

- Bytes per step = P * 1e9 * (b / 8) + C * P * 16384
- FLOPs per step = 2 * P * 1e9 * B
- Arithmetic intensity (FLOP/Byte) = FLOPs / Bytes
- Ridge point (FLOP/Byte) = (Peak TFLOPS * 1000) / Peak BW (GB/s)

Live fabric bandwidth estimation scales against the detected or selected SoC's peak bandwidth (never hardcoded to a single chip) and is explicitly tagged `estimated`.

## 5. Roadmap (M0-M5)

- **M0 (Bootstrap & CI):** Public repository layout, MIT license, zero-dependency Python package, loopback-first server with static-only isolation, modular baseline UI, `unittest` suite, and GitHub Actions CI.
- **M1 (Telemetry & Provenance):** Expanded unprivileged collectors (`sysctl` / `vm_stat` / thermal state), structured `powermetrics` plist/XML parser with fixture tests, full `afm.sample.v1` provenance and degraded-state reporting, and ANE/CPU/package power exposure.
- **M2 (Streaming API & History):** Server-Sent Events (`/api/v1/stream`), server-side ring-buffer history (`/api/v1/history`), JSON/CSV export (`/api/v1/export`), and opt-in allowlisted model-directory scanning.
- **M3 (Modular Frontend & Polish):** ES-module frontend decomposition, provenance badges on every KPI, CPU/ANE/package power and memory pressure panels, selectable history window, light/dark theme tokens, and non-destructive live telemetry display.
- **M4 (Browser Stability & Verification):** Headless Playwright dropout and CLS regression tests in CI alongside comprehensive collector and API tests.
- **M5 (Packaging & Public Release):** `pipx`/Homebrew packaging, documentation (`docs/metrics.md`, `docs/privilege.md`), screenshots, and `v0.1.0` release.
