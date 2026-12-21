"""Telemetry collectors for Apple Silicon macOS hosts."""

from apple_fabric_monitor.collectors.ioreg import parse_ioreg_output, sample_ioreg
from apple_fabric_monitor.collectors.powermetrics import (
    PowermetricsCollector,
    parse_powermetrics_block,
)

__all__ = [
    "PowermetricsCollector",
    "parse_ioreg_output",
    "parse_powermetrics_block",
    "sample_ioreg",
]
