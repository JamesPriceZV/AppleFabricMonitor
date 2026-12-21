"""Pure roofline calculations and live fabric bandwidth estimation."""

from __future__ import annotations

KV_BYTES_PER_TOKEN_PER_B_PARAM = 16384.0


def ridge_point(peak_tflops: float, peak_bw_gbps: float) -> float:
    if peak_bw_gbps <= 0:
        raise ValueError("peak_bw_gbps must be positive")
    if peak_tflops <= 0:
        raise ValueError("peak_tflops must be positive")
    return (peak_tflops * 1000.0) / peak_bw_gbps


def classify_bottleneck(arithmetic_intensity: float, ridge: float) -> str:
    if arithmetic_intensity < ridge * 0.9:
        return "memory_bound"
    if arithmetic_intensity > ridge * 1.1:
        return "compute_bound"
    return "ridge"


def evaluate_llm_workload(
    *,
    active_params_b: float,
    bits: float,
    tok_per_sec: float,
    context_len: int,
    batch_size: int,
    peak_bw_gbps: float,
    peak_tflops: float,
) -> dict:
    if active_params_b <= 0:
        raise ValueError("active_params_b must be positive")
    if bits <= 0:
        raise ValueError("bits must be positive")
    if tok_per_sec < 0:
        raise ValueError("tok_per_sec must be non-negative")
    if context_len < 0:
        raise ValueError("context_len must be non-negative")
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")

    weight_bytes = active_params_b * 1e9 * (bits / 8.0)
    kv_bytes = context_len * active_params_b * KV_BYTES_PER_TOKEN_PER_B_PARAM
    bytes_per_step = weight_bytes + kv_bytes
    flops_per_step = 2.0 * active_params_b * 1e9 * batch_size

    ai = flops_per_step / bytes_per_step
    ridge = ridge_point(peak_tflops, peak_bw_gbps)

    achieved_bw_gbps = (bytes_per_step * tok_per_sec) / 1e9
    achieved_tflops = (flops_per_step * tok_per_sec) / 1e12

    mem_ceiling_tflops = (ai * peak_bw_gbps) / 1000.0
    attainable_tflops = min(peak_tflops, mem_ceiling_tflops)
    max_tok_mem = (peak_bw_gbps * 1e9) / bytes_per_step
    max_tok_compute = (peak_tflops * 1e12) / flops_per_step
    theoretical_max_tok_s = min(max_tok_mem, max_tok_compute)

    return {
        "mode": "llm",
        "bytes_per_step": bytes_per_step,
        "flops_per_step": flops_per_step,
        "arithmetic_intensity": ai,
        "ridge_point": ridge,
        "achieved_bw_gbps": achieved_bw_gbps,
        "achieved_tflops": achieved_tflops,
        "attainable_tflops": attainable_tflops,
        "bw_utilization_pct": min(100.0, (achieved_bw_gbps / peak_bw_gbps) * 100.0),
        "compute_utilization_pct": min(100.0, (achieved_tflops / peak_tflops) * 100.0),
        "theoretical_max_tok_s": theoretical_max_tok_s,
        "bottleneck": classify_bottleneck(ai, ridge),
        "provenance": "derived",
    }


def evaluate_custom_kernel(
    *,
    gflops: float,
    memory_gb: float,
    time_ms: float,
    peak_bw_gbps: float,
    peak_tflops: float,
) -> dict:
    if gflops <= 0 or memory_gb <= 0 or time_ms <= 0:
        raise ValueError("gflops, memory_gb, and time_ms must be positive")

    time_s = time_ms / 1000.0
    ai = gflops / memory_gb
    ridge = ridge_point(peak_tflops, peak_bw_gbps)
    achieved_bw_gbps = memory_gb / time_s
    achieved_tflops = (gflops / time_s) / 1000.0
    attainable_tflops = min(peak_tflops, (ai * peak_bw_gbps) / 1000.0)

    return {
        "mode": "kernel",
        "arithmetic_intensity": ai,
        "ridge_point": ridge,
        "achieved_bw_gbps": achieved_bw_gbps,
        "achieved_tflops": achieved_tflops,
        "attainable_tflops": attainable_tflops,
        "bw_utilization_pct": min(100.0, (achieved_bw_gbps / peak_bw_gbps) * 100.0),
        "compute_utilization_pct": min(100.0, (achieved_tflops / peak_tflops) * 100.0),
        "bottleneck": classify_bottleneck(ai, ridge),
        "provenance": "derived",
    }


def estimate_live_fabric(
    *,
    gpu_active_pct: float | None,
    peak_bw_gbps: float,
    gpu_freq_mhz: float | None = None,
    in_use_driver_mb: float | None = None,
) -> dict:
    """Estimate fabric bandwidth from GPU residency, frequency, and footprint.

    Always tagged as 'estimated' ('residency-model-v1'). Returns None
    when GPU activity is unavailable rather than emitting a misleading zero.
    """
    if peak_bw_gbps <= 0:
        raise ValueError("peak_bw_gbps must be positive")
    if gpu_active_pct is None:
        return {
            "bw_gbps": None,
            "tflops": None,
            "freq_factor": None,
            "kind": "unavailable",
            "method": "residency-model-v1",
        }

    clamped_pct = max(0.0, min(100.0, float(gpu_active_pct)))
    freq_factor = 1.0
    if gpu_freq_mhz is not None and gpu_freq_mhz > 0:
        freq_factor = min(1.25, max(0.5, float(gpu_freq_mhz) / 1100.0))

    footprint_factor = 1.0
    if in_use_driver_mb is not None and in_use_driver_mb >= 0:
        footprint_factor = min(1.0, float(in_use_driver_mb) / 18000.0)

    bw_gbps = (
        peak_bw_gbps
        * (clamped_pct / 100.0)
        * 0.82
        * freq_factor
        * (0.65 + 0.35 * footprint_factor)
    )
    tflops = (bw_gbps * 3.5) / 1000.0

    return {
        "bw_gbps": round(bw_gbps, 2),
        "tflops": round(tflops, 3),
        "freq_factor": round(freq_factor, 3),
        "kind": "estimated",
        "method": "residency-model-v1",
    }
