import unittest

from apple_fabric_monitor.presets import (
    DEFAULT_CHIP_ID,
    detect_soc,
    get_chip_preset,
    legacy_presets_dict,
    match_brand_string,
)


class TestPresets(unittest.TestCase):
    def test_m5_presets_match_expected_specs(self):
        m5_pro = get_chip_preset("m5_pro")
        self.assertEqual(m5_pro.peak_bw_gbps, 307.0)
        self.assertEqual(m5_pro.peak_fp16_tflops, 22.0)
        self.assertEqual(m5_pro.gpu_cores, 20)

        m5_max = get_chip_preset("m5_max")
        self.assertEqual(m5_max.peak_bw_gbps, 614.0)
        self.assertEqual(m5_max.peak_fp16_tflops, 44.0)

        m5_ultra = get_chip_preset("m5_ultra")
        self.assertEqual(m5_ultra.peak_bw_gbps, 1228.0)
        self.assertEqual(m5_ultra.peak_fp16_tflops, 88.0)

    def test_match_brand_string(self):
        self.assertEqual(match_brand_string("Apple M4 Pro").id, "m4_pro")
        self.assertEqual(match_brand_string("Apple M5 Max").id, "m5_max")
        self.assertEqual(match_brand_string("Apple M2").id, "m2")
        self.assertIsNone(match_brand_string("Intel(R) Core(TM) i9"))

    def test_detect_soc_fallback(self):
        preset, raw, matched = detect_soc("Unknown CPU")
        self.assertEqual(preset.id, DEFAULT_CHIP_ID)
        self.assertEqual(raw, "Unknown CPU")
        self.assertFalse(matched)

    def test_legacy_presets_dict(self):
        legacy = legacy_presets_dict()
        self.assertIn("m5_pro", legacy)
        self.assertEqual(legacy["m5_pro"]["peak_bw_gbps"], 307.0)


if __name__ == "__main__":
    unittest.main()
