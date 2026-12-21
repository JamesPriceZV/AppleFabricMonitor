# AppleFabricMonitor

Live Apple Silicon unified memory fabric and roofline telemetry analyzer for macOS.

Built on the Python 3 standard library with zero required runtime dependencies and a modular HTML/CSS/Canvas web UI.

## Highlights

- **Zero-install baseline:** Runs directly with Python 3.10+ using only the standard library.
- **Unprivileged by default:** Samples GPU utilization and driver memory from macOS `ioreg` (`IOAccelerator`) without `sudo`.
- **Optional privileged telemetry:** Pass `--powermetrics` (when running with `sudo`) to add GPU active residency, frequency, and GPU/DRAM/ANE/CPU/package power.
- **Honest metric provenance:** Every metric carries an explicit provenance kind (`measured`, `derived`, `estimated`, or `unavailable`) and unavailable values are `null`, never `0`.
- **Interactive roofline & history UI:** Log-log roofline plot with ridge point, 75% sustained-DRAM band, LLM inference and custom kernel calculators, and live rolling history charts.
- **Secure defaults:** Binds to `127.0.0.1:8765` by default and serves static assets exclusively from `static/` (never exposing Python source files).

## Quickstart

Run directly from a clone without installing dependencies:

```bash
git clone https://github.com/JamesPriceZV/AppleFabricMonitor.git
cd AppleFabricMonitor
PYTHONPATH=src python3 -m apple_fabric_monitor serve
```

Then open http://127.0.0.1:8765 in your browser.

Or install in editable mode:

```bash
pip install -e .
apple-fabric-monitor serve
```

### CLI Commands

```bash
# Start the local web UI on 127.0.0.1:8765
apple-fabric-monitor serve

# Bind to a custom interface/port explicitly
apple-fabric-monitor serve --host 0.0.0.0 --port 8765

# Enable optional powermetrics sampling (requires sudo)
sudo apple-fabric-monitor serve --powermetrics

# Print a single JSON telemetry sample (afm.sample.v1)
apple-fabric-monitor sample

# Check collector availability and detected Apple Silicon SoC
apple-fabric-monitor doctor
```

## Architecture

```text
src/apple_fabric_monitor/
  cli.py                 # CLI entrypoint (serve, sample, doctor)
  presets.py             # Apple Silicon chip profiles & sysctl SoC detection
  roofline.py            # Pure roofline math (LLM decode, custom kernels, estimates)
  server.py              # Loopback-first ThreadingHTTPServer & static-only handler
  collectors/
    ioreg.py             # Unprivileged IOAccelerator telemetry parser
    powermetrics.py      # Optional privileged powermetrics sampler
  static/
    index.html           # Modular dark-mode web UI
    styles.css
    app.js
```

## API Endpoints

| Endpoint | Description |
| --- | --- |
| `GET /api/v1/status` | Server version, detected SoC, collector health, privilege tier |
| `GET /api/v1/sample` | Latest telemetry snapshot (`afm.sample.v1` with provenance tags) |
| `GET /api/v1/chips` | Built-in Apple Silicon chip presets |
| `POST /api/v1/roofline` | Pure roofline calculation for LLM or custom kernel workloads |
| `GET /api/telemetry` | Compatibility alias for the latest snapshot |
| `GET /api/presets` | Compatibility alias for chip presets |

## Development & Testing

Zero external packages are needed to run the test suite:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

See [`docs/SPEC.md`](docs/SPEC.md) for the full product and engineering specification and roadmap (M0-M5).

## License

[MIT](LICENSE) - Copyright (c) 2026 James Price.
