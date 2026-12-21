"""Optional privileged telemetry via macOS powermetrics."""

from __future__ import annotations

import os
import platform
import re
import subprocess
import threading

_RE_GPU_RES = re.compile(r"GPU\s+HW\s+active\s+residency:\s*([\d.]+)%", re.IGNORECASE)
_RE_GPU_FREQ = re.compile(r"GPU\s+HW\s+active\s+frequency:\s*([\d.]+)\s*MHz", re.IGNORECASE)
_RE_GPU_POWER = re.compile(r"GPU\s+Power:\s*([\d.]+)\s*mW", re.IGNORECASE)
_RE_DRAM_POWER = re.compile(r"DRAM\s+Power:\s*([\d.]+)\s*mW", re.IGNORECASE)
_RE_ANE_POWER = re.compile(r"ANE\s+Power:\s*([\d.]+)\s*mW", re.IGNORECASE)
_RE_CPU_POWER = re.compile(r"CPU\s+Power:\s*([\d.]+)\s*mW", re.IGNORECASE)
_RE_COMBINED_POWER = re.compile(
    r"Combined\s+Power\s*\([^)]*\):\s*([\d.]+)\s*mW", re.IGNORECASE
)


def _match_float(pattern: re.Pattern[str], text: str) -> float | None:
    m = pattern.search(text)
    return float(m.group(1)) if m else None


def parse_powermetrics_block(block: str) -> dict:
    """Parse a single powermetrics sample block."""
    return {
        "gpu_active_pct": _match_float(_RE_GPU_RES, block),
        "gpu_freq_mhz": _match_float(_RE_GPU_FREQ, block),
        "gpu_power_mw": _match_float(_RE_GPU_POWER, block),
        "dram_power_mw": _match_float(_RE_DRAM_POWER, block),
        "ane_power_mw": _match_float(_RE_ANE_POWER, block),
        "cpu_power_mw": _match_float(_RE_CPU_POWER, block),
        "package_power_mw": _match_float(_RE_COMBINED_POWER, block),
    }


class PowermetricsCollector:
    """Streams powermetrics in a daemon thread when root privileges exist."""

    def __init__(self, interval_ms: int = 1000) -> None:
        self.interval_ms = max(250, int(interval_ms))
        self._lock = threading.Lock()
        self._latest: dict | None = None
        self._error: str | None = None
        self._stop = threading.Event()
        self._proc: subprocess.Popen[str] | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        if platform.system() != "Darwin":
            self._error = "powermetrics requires macOS"
            return False
        if os.geteuid() != 0:
            self._error = "powermetrics requires root privileges (run with sudo)"
            return False

        cmd = [
            "powermetrics",
            "--samplers",
            "gpu_power,cpu_power",
            "-i",
            str(self.interval_ms),
        ]
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            self._error = f"failed to launch powermetrics: {exc}"
            return False

        self._thread = threading.Thread(target=self._reader_loop, daemon=True)
        self._thread.start()
        return True

    def _reader_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        lines: list[str] = []
        try:
            for line in self._proc.stdout:
                if self._stop.is_set():
                    break
                if line.startswith("*** Sampled system activity") and lines:
                    parsed = parse_powermetrics_block("".join(lines))
                    with self._lock:
                        self._latest = parsed
                        self._error = None
                    lines = [line]
                else:
                    lines.append(line)
        except Exception as exc:  # pragma: no cover
            with self._lock:
                self._error = f"powermetrics stream error: {exc}"
        finally:
            if not self._stop.is_set():
                code = self._proc.poll()
                with self._lock:
                    if self._error is None:
                        self._error = f"powermetrics exited unexpectedly (code {code})"

    def latest(self) -> tuple[dict | None, str | None]:
        with self._lock:
            return (dict(self._latest) if self._latest is not None else None), self._error

    def stop(self) -> None:
        self._stop.set()
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=2.0)
            except (OSError, subprocess.SubprocessError):
                pass
            self._proc = None
