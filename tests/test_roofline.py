import unittest

from apple_fabric_monitor.roofline import (
    estimate_live_fabric,
    evaluate_custom_kernel,
    evaluate_llm_workload,
    ridge_point,
)


class TestRoofline(unittest.TestCase):
    def test_ridge_point_m5_pro(self):
        # 22 TFLOPS * 1000 / 307 GB/s = 71.661... FLOP/Byte
        self.assertAlmostEqual(ridge_point(22.0, 307.0), 71.6612, places=3)

    def test_llm_memory_bound_decode(self):
        res = evaluate_llm_workload(
            active_params_b=8.0,
            bits=4.0,
            tok_per_sec=50.0,
            context_len=4096,
            batch_size=1,
            peak_bw_gbps=307.0,
            peak_tflops=22.0,
        )
        self.assertEqual(res["bottleneck"], "memory_bound")
        self.assertEqual(res["provenance"], "derived")
        self.assertGreater(res["achieved_bw_gbps"], 200.0)
        self.assertLess(res["arithmetic_intensity"], res["ridge_point"])

    def test_custom_kernel_compute_bound(self):
        res = evaluate_custom_kernel(
            gflops=4096.0,
            memory_gb=10.0,
            time_ms=250.0,
            peak_bw_gbps=307.0,
            peak_tflops=22.0,
        )
        self.assertEqual(res["bottleneck"], "compute_bound")
        self.assertAlmostEqual(res["arithmetic_intensity"], 409.6, places=2)

    def test_estimate_live_fabric_scales_with_soc_peak(self):
        pro = estimate_live_fabric(gpu_active_pct=80.0, peak_bw_gbps=307.0)
        max_chip = estimate_live_fabric(gpu_active_pct=80.0, peak_bw_gbps=614.0)
        self.assertEqual(pro["kind"], "estimated")
        self.assertEqual(pro["method"], "residency-model-v1")
        self.assertAlmostEqual(max_chip["bw_gbps"], pro["bw_gbps"] * 2.0, places=1)

    def test_estimate_live_fabric_unavailable_is_none(self):
        est = estimate_live_fabric(gpu_active_pct=None, peak_bw_gbps=307.0)
        self.assertIsNone(est["bw_gbps"])
        self.assertIsNone(est["tflops"])
        self.assertEqual(est["kind"], "unavailable")


if __name__ == "__main__":
    unittest.main()
