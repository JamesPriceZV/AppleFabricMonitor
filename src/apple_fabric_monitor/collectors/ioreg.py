"""Unprivileged IOAccelerator telemetry via macOS ioreg."""

from __future__ import annotations

import platform
import re
import subprocess

_RE_DEVICE_UTIL = re.compile(r'"Device Utilization %"\s*=\s*(\d+(?:\.\d+)?)')
_RE_IN_USE_MEM = re.compile(r'"In use system memory"\s*=\s*(\d+)')
_RE_ALLOC_MEM = re.compile(r'"Alloc system memory"\s*=\s*(\d+)')
_RE_MODEL = re.compile(r'"model"\s*=\s*"([^"]+)"')


def parse_ioreg_output(text: str) -> dict:
    """Parse key IOAccelerator metrics from ioreg text output."""
    gpu_util = None
    in_use_mb = None
    alloc_mb = None
    device_name = None

    m = _RE_DEVICE_UTIL.search(text)
    if m:
        gpu_util = float(m.group(1))

    m = _RE_IN_USE_MEM.search(text)
    if m:
        in_use_mb = round(int(m.group(1)) / (1024.0 * 1024.0), 1)

    m = _RE_ALLOC_MEM.search(text)
    if m:
        alloc_mb = round(int(m.group(1)) / (1024.0 * 1024.0), 1)

    m = _RE_MODEL.search(text)
    if m:
        device_name = m.group(1).strip()

    return {
        "gpu_active_pct": gpu_util,
        "in_use_driver_mb": in_use_mb,
        "alloc_driver_mb": alloc_mb,
        "device_name": device_name,
    }


def sample_ioreg(timeout_s: float = 2.0) -> tuple[dict, str | None]:
    """Sample unprivileged GPU stats via ioreg.

    Returns (metrics_dict, error_reason). On non-macOS hosts or command
    failures, all metrics are None and error_reason describes why.
    """
    empty = {
        "gpu_active_pct": None,
        "in_use_driver_mb": None,
        "alloc_driver_mb": None,
        "device_name": None,
    }
    if platform.system() != "Darwin":
        return empty, "ioreg requires macOS"

    try:
        proc = subprocess.run(
            ["ioreg", "-r", "-d", "1", "-w", "0", "-c", "IOAccelerator"],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except FileNotFoundError:
        return empty, "ioreg binary not found"
    except subprocess.TimeoutExpired:
        return empty, "ioreg timed out"
    except OSError as exc:
        return empty, f"ioreg error: {exc}"

    if proc.returncode != 0:
        err = (proc.stderr or "").strip() or f"exit code {proc.returncode}"
        return empty, f"ioreg failed: {err}"

    parsed = parse_ioreg_output(proc.stdout)
    if all(v is None for v in parsed.values()):
        return parsed, "ioreg returned no IOAccelerator performance statistics"
    return parsed, None
