import unittest

from apple_fabric_monitor.collectors.ioreg import parse_ioreg_output
from apple_fabric_monitor.collectors.powermetrics import parse_powermetrics_block


SAMPLE_IOREG = """
+-o AGXAcceleratorG16S  <class AGXAcceleratorG16S, id 0x100000512>
    {
      "model" = "Apple M5 Pro"
      "PerformanceStatistics" = {"Device Utilization %"=64,"In use system memory"=19126026240,"Alloc system memory"=21474836480}
    }
"""

SAMPLE_POWERMETRICS = """
*** Sampled system activity (Sun Dec 20 23:55:00 2026 -0500) (1000.12ms elapsed) ***
CPU Power: 4120 mW
GPU Power: 14850 mW
ANE Power: 310 mW
DRAM Power: 5240 mW
Combined Power (CPU + GPU + ANE): 19280 mW
GPU HW active frequency: 1296 MHz
GPU HW active residency:  72.45%
"""


class TestCollectors(unittest.TestCase):
    def test_parse_ioreg_output(self):
        parsed = parse_ioreg_output(SAMPLE_IOREG)
        self.assertEqual(parsed["gpu_active_pct"], 64.0)
        self.assertEqual(parsed["in_use_driver_mb"], 18240.0)
        self.assertEqual(parsed["alloc_driver_mb"], 20480.0)
        self.assertEqual(parsed["device_name"], "Apple M5 Pro")

    def test_parse_ioreg_empty_returns_none_not_zero(self):
        parsed = parse_ioreg_output("no accelerator keys here")
        self.assertIsNone(parsed["gpu_active_pct"])
        self.assertIsNone(parsed["in_use_driver_mb"])
        self.assertIsNone(parsed["alloc_driver_mb"])

    def test_parse_powermetrics_block(self):
        parsed = parse_powermetrics_block(SAMPLE_POWERMETRICS)
        self.assertEqual(parsed["gpu_active_pct"], 72.45)
        self.assertEqual(parsed["gpu_freq_mhz"], 1296.0)
        self.assertEqual(parsed["gpu_power_mw"], 14850.0)
        self.assertEqual(parsed["dram_power_mw"], 5240.0)
        self.assertEqual(parsed["ane_power_mw"], 310.0)
        self.assertEqual(parsed["cpu_power_mw"], 4120.0)
        self.assertEqual(parsed["package_power_mw"], 19280.0)


if __name__ == "__main__":
    unittest.main()
