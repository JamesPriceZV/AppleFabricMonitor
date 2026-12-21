"""Loopback-first HTTP server and telemetry sampler for AppleFabricMonitor."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import threading
import time
from urllib.parse import urlparse

from apple_fabric_monitor import __version__
from apple_fabric_monitor.collectors.ioreg import sample_ioreg
from apple_fabric_monitor.collectors.powermetrics import PowermetricsCollector
from apple_fabric_monitor.presets import (
    ChipPreset,
    detect_soc,
    get_chip_preset,
    legacy_presets_dict,
    list_chips,
)
from apple_fabric_monitor.roofline import (
    estimate_live_fabric,
    evaluate_custom_kernel,
    evaluate_llm_workload,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def _metric(value: float | None, kind: str, src: str) -> dict:
    if value is None:
        return {"v": None, "kind": "unavailable", "src": src}
    return {"v": value, "kind": kind, "src": src}


def _mw_to_w(mw: float | None) -> float | None:
    return round(mw / 1000.0, 3) if mw is not None else None


class TelemetrySampler:
    """Collects periodic snapshots and exposes afm.sample.v1 + legacy views."""

    def __init__(
        self,
        *,
        interval_ms: int = 1000,
        use_powermetrics: bool = False,
        chip_id: str | None = None,
    ) -> None:
        self.interval_ms = max(250, int(interval_ms))
        self.use_powermetrics = bool(use_powermetrics)
        detected, raw_brand, matched = detect_soc()
        self.soc: ChipPreset = get_chip_preset(chip_id) if chip_id else detected
        self.raw_brand = raw_brand
        self.soc_detected = matched
        self.is_root = hasattr(os, "geteuid") and os.geteuid() == 0

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._pm: PowermetricsCollector | None = None
        self._latest_v1: dict = self.collect_once()

    def start(self) -> None:
        if self.use_powermetrics:
            self._pm = PowermetricsCollector(interval_ms=self.interval_ms)
            self._pm.start()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._pm is not None:
            self._pm.stop()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop.is_set():
            sample = self.collect_once()
            with self._lock:
                self._latest_v1 = sample
            self._stop.wait(self.interval_ms / 1000.0)

    def collect_once(self) -> dict:
        now = time.time()
        degraded: list[str] = []

        ioreg_data, ioreg_err = sample_ioreg()
        if ioreg_err:
            degraded.append(f"ioreg: {ioreg_err}")

        pm_data = None
        pm_err = None
        if self._pm is not None:
            pm_data, pm_err = self._pm.latest()
            if pm_err:
                degraded.append(f"powermetrics: {pm_err}")

        active_pct = ioreg_data.get("gpu_active_pct")
        active_src = "ioreg"
        if pm_data and pm_data.get("gpu_active_pct") is not None:
            active_pct = pm_data["gpu_active_pct"]
            active_src = "powermetrics"

        gpu_freq_mhz = pm_data.get("gpu_freq_mhz") if pm_data else None
        in_use_mb = ioreg_data.get("in_use_driver_mb")
        alloc_mb = ioreg_data.get("alloc_driver_mb")

        fabric_est = estimate_live_fabric(
            gpu_active_pct=active_pct,
            peak_bw_gbps=self.soc.peak_bw_gbps,
            gpu_freq_mhz=gpu_freq_mhz,
            in_use_driver_mb=in_use_mb,
        )

        source = (
            "powermetrics"
            if pm_data is not None
            else ("ioreg" if ioreg_err is None else "unavailable")
        )

        return {
            "schema": "afm.sample.v1",
            "t": round(now, 3),
            "soc": self.soc.to_dict(),
            "device_name": ioreg_data.get("device_name") or self.raw_brand or self.soc.name,
            "gpu": {
                "active_pct": _metric(active_pct, "measured", active_src),
                "freq_mhz": _metric(gpu_freq_mhz, "measured", "powermetrics"),
            },
            "memory": {
                "gpu_in_use_mb": _metric(in_use_mb, "measured", "ioreg"),
                "gpu_alloc_mb": _metric(alloc_mb, "measured", "ioreg"),
            },
            "power_w": {
                "gpu": _metric(
                    _mw_to_w(pm_data.get("gpu_power_mw") if pm_data else None),
                    "measured",
                    "powermetrics",
                ),
                "dram": _metric(
                    _mw_to_w(pm_data.get("dram_power_mw") if pm_data else None),
                    "measured",
                    "powermetrics",
                ),
                "ane": _metric(
                    _mw_to_w(pm_data.get("ane_power_mw") if pm_data else None),
                    "measured",
                    "powermetrics",
                ),
                "cpu": _metric(
                    _mw_to_w(pm_data.get("cpu_power_mw") if pm_data else None),
                    "measured",
                    "powermetrics",
                ),
                "package": _metric(
                    _mw_to_w(pm_data.get("package_power_mw") if pm_data else None),
                    "measured",
                    "powermetrics",
                ),
            },
            "fabric": {
                "bw_gbps": {
                    "v": fabric_est["bw_gbps"],
                    "kind": fabric_est["kind"],
                    "method": fabric_est["method"],
                },
                "tflops": {
                    "v": fabric_est["tflops"],
                    "kind": fabric_est["kind"],
                    "method": fabric_est["method"],
                },
                "freq_factor": fabric_est["freq_factor"],
            },
            "health": {
                "privileged": bool(self.use_powermetrics and pm_data is not None),
                "is_root": self.is_root,
                "source": source,
                "degraded": degraded,
                "interval_ms": self.interval_ms,
            },
        }

    def snapshot_v1(self) -> dict:
        with self._lock:
            return json.loads(json.dumps(self._latest_v1))

    def snapshot_legacy(self) -> dict:
        s = self.snapshot_v1()
        pw = s["power_w"]

        def _w_to_mw(entry: dict) -> float | None:
            return round(entry["v"] * 1000.0, 1) if entry["v"] is not None else None

        return {
            "timestamp": s["t"],
            "source": s["health"]["source"],
            "is_root": s["health"]["is_root"],
            "gpu_active_pct": s["gpu"]["active_pct"]["v"],
            "gpu_freq_mhz": s["gpu"]["freq_mhz"]["v"],
            "gpu_power_mw": _w_to_mw(pw["gpu"]),
            "dram_power_mw": _w_to_mw(pw["dram"]),
            "ane_power_mw": _w_to_mw(pw["ane"]),
            "package_power_mw": _w_to_mw(pw["package"]),
            "in_use_driver_mb": s["memory"]["gpu_in_use_mb"]["v"],
            "alloc_driver_mb": s["memory"]["gpu_alloc_mb"]["v"],
            "device_name": s["device_name"],
            "interp_bw_gbps": s["fabric"]["bw_gbps"]["v"],
            "interp_tflops": s["fabric"]["tflops"]["v"],
            "interp_freq_factor": s["fabric"]["freq_factor"],
            "provenance": {
                "fabric_bw": s["fabric"]["bw_gbps"]["kind"],
                "gpu_active_pct": s["gpu"]["active_pct"]["kind"],
            },
        }

    def status(self) -> dict:
        s = self.snapshot_v1()
        return {
            "version": __version__,
            "schema": "afm.sample.v1",
            "soc": s["soc"],
            "soc_detected": self.soc_detected,
            "raw_brand": self.raw_brand,
            "health": s["health"],
        }


def resolve_static_asset(url_path: str, static_dir: Path = STATIC_DIR) -> Path | None:
    """Resolve a URL path strictly inside static_dir.

    Never serves Python files, hidden files, directories, or parent traversal.
    """
    rel = url_path.lstrip("/") or "index.html"
    if rel.endswith("/"):
        rel = f"{rel}index.html"

    parts = Path(rel).parts
    if not parts or any(part in ("..", ".", "") or part.startswith(".") for part in parts):
        return None

    base = static_dir.resolve()
    candidate = (base / rel).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        return None

    if candidate.suffix.lower() in {".py", ".pyc", ".pyo"}:
        return None
    if not candidate.is_file():
        return None
    return candidate


class FabricHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        sampler: TelemetrySampler,
        static_dir: Path = STATIC_DIR,
    ) -> None:
        self.sampler = sampler
        self.static_dir = static_dir.resolve()
        super().__init__(server_address, FabricRequestHandler)


class FabricRequestHandler(BaseHTTPRequestHandler):
    server: FabricHTTPServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _send_json(self, payload: object, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/v1/status":
            self._send_json(self.server.sampler.status())
            return
        if path == "/api/v1/sample":
            self._send_json(self.server.sampler.snapshot_v1())
            return
        if path == "/api/v1/chips":
            self._send_json({"chips": list_chips()})
            return
        if path == "/api/telemetry":
            self._send_json(self.server.sampler.snapshot_legacy())
            return
        if path == "/api/presets":
            self._send_json(legacy_presets_dict())
            return

        asset = resolve_static_asset(path, self.server.static_dir)
        if asset is None:
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            return

        mime, _ = mimetypes.guess_type(str(asset))
        data = asset.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != "/api/v1/roofline":
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json({"error": "Invalid Content-Length"}, status=HTTPStatus.BAD_REQUEST)
            return
        if length <= 0 or length > 65536:
            self._send_json({"error": "Invalid request body size"}, status=HTTPStatus.BAD_REQUEST)
            return

        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json({"error": "Invalid JSON body"}, status=HTTPStatus.BAD_REQUEST)
            return

        if not isinstance(payload, dict):
            self._send_json({"error": "JSON body must be an object"}, status=HTTPStatus.BAD_REQUEST)
            return

        mode = payload.get("mode", "llm")
        chip = get_chip_preset(payload.get("chip_id"))
        peak_bw = float(payload.get("peak_bw_gbps", chip.peak_bw_gbps))
        peak_tflops = float(payload.get("peak_tflops", chip.peak_fp16_tflops))

        try:
            if mode == "kernel":
                result = evaluate_custom_kernel(
                    gflops=float(payload["gflops"]),
                    memory_gb=float(payload["memory_gb"]),
                    time_ms=float(payload["time_ms"]),
                    peak_bw_gbps=peak_bw,
                    peak_tflops=peak_tflops,
                )
            elif mode == "llm":
                result = evaluate_llm_workload(
                    active_params_b=float(payload["active_params_b"]),
                    bits=float(payload.get("bits", 4)),
                    tok_per_sec=float(payload.get("tok_per_sec", 40.0)),
                    context_len=int(payload.get("context_len", 4096)),
                    batch_size=int(payload.get("batch_size", 1)),
                    peak_bw_gbps=peak_bw,
                    peak_tflops=peak_tflops,
                )
            else:
                self._send_json({"error": f"Unknown mode: {mode}"}, status=HTTPStatus.BAD_REQUEST)
                return
        except (KeyError, TypeError, ValueError) as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        self._send_json(result)


def create_server(
    *,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    interval_ms: int = 1000,
    use_powermetrics: bool = False,
    chip_id: str | None = None,
) -> FabricHTTPServer:
    sampler = TelemetrySampler(
        interval_ms=interval_ms,
        use_powermetrics=use_powermetrics,
        chip_id=chip_id,
    )
    return FabricHTTPServer((host, port), sampler)
