"""Apple Silicon SoC presets and sysctl hardware detection."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import platform
import re
import subprocess


@dataclass(frozen=True)
class ChipPreset:
    id: str
    name: str
    family: str
    gpu_cores: int
    peak_bw_gbps: float
    peak_fp16_tflops: float

    def to_dict(self) -> dict:
        return asdict(self)


CHIP_PRESETS: tuple[ChipPreset, ...] = (
    ChipPreset("m1", "Apple M1", "M1", 8, 68.25, 2.6),
    ChipPreset("m1_pro", "Apple M1 Pro", "M1", 16, 200.0, 5.2),
    ChipPreset("m1_max", "Apple M1 Max", "M1", 32, 400.0, 10.4),
    ChipPreset("m1_ultra", "Apple M1 Ultra", "M1", 64, 800.0, 21.0),
    ChipPreset("m2", "Apple M2", "M2", 10, 100.0, 3.6),
    ChipPreset("m2_pro", "Apple M2 Pro", "M2", 19, 200.0, 6.8),
    ChipPreset("m2_max", "Apple M2 Max", "M2", 38, 400.0, 13.6),
    ChipPreset("m2_ultra", "Apple M2 Ultra", "M2", 76, 800.0, 27.2),
    ChipPreset("m3", "Apple M3", "M3", 10, 100.0, 4.1),
    ChipPreset("m3_pro", "Apple M3 Pro", "M3", 18, 150.0, 7.4),
    ChipPreset("m3_max", "Apple M3 Max", "M3", 40, 400.0, 16.4),
    ChipPreset("m3_ultra", "Apple M3 Ultra", "M3", 80, 800.0, 32.8),
    ChipPreset("m4", "Apple M4", "M4", 10, 120.0, 4.6),
    ChipPreset("m4_pro", "Apple M4 Pro", "M4", 20, 273.0, 9.2),
    ChipPreset("m4_max", "Apple M4 Max", "M4", 40, 546.0, 18.4),
    ChipPreset("m5", "Apple M5", "M5", 10, 153.6, 11.0),
    ChipPreset("m5_pro", "Apple M5 Pro", "M5", 20, 307.0, 22.0),
    ChipPreset("m5_max", "Apple M5 Max", "M5", 40, 614.0, 44.0),
    ChipPreset("m5_ultra", "Apple M5 Ultra", "M5", 80, 1228.0, 88.0),
)

PRESETS_BY_ID: dict[str, ChipPreset] = {chip.id: chip for chip in CHIP_PRESETS}
DEFAULT_CHIP_ID = "m5_pro"


def get_chip_preset(chip_id: str | None) -> ChipPreset:
    if chip_id and chip_id in PRESETS_BY_ID:
        return PRESETS_BY_ID[chip_id]
    return PRESETS_BY_ID[DEFAULT_CHIP_ID]


def read_sysctl_brand_string() -> str | None:
    if platform.system() != "Darwin":
        return None
    try:
        proc = subprocess.run(
            ["sysctl", "-n", "machdep.cpu.brand_string"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    out = proc.stdout.strip()
    return out or None


def match_brand_string(brand: str | None) -> ChipPreset | None:
    if not brand:
        return None
    normalized = " ".join(brand.strip().lower().split())
    m = re.search(r"\bm([1-5])(?:\s+(ultra|max|pro))?\b", normalized)
    if not m:
        return None
    gen = m.group(1)
    tier = m.group(2)
    chip_id = f"m{gen}_{tier}" if tier else f"m{gen}"
    return PRESETS_BY_ID.get(chip_id)


def detect_soc(brand_string: str | None = None) -> tuple[ChipPreset, str | None, bool]:
    """Return (preset, raw_brand_string, matched)."""
    raw = brand_string if brand_string is not None else read_sysctl_brand_string()
    matched = match_brand_string(raw)
    if matched is not None:
        return matched, raw, True
    return PRESETS_BY_ID[DEFAULT_CHIP_ID], raw, False


def list_chips() -> list[dict]:
    return [chip.to_dict() for chip in CHIP_PRESETS]


def legacy_presets_dict() -> dict[str, dict]:
    """Compatibility mapping for /api/presets."""
    result: dict[str, dict] = {}
    for chip in CHIP_PRESETS:
        result[chip.id] = {
            "name": chip.name,
            "peak_bw_gbps": chip.peak_bw_gbps,
            "peak_tflops": chip.peak_fp16_tflops,
            "gpu_cores": chip.gpu_cores,
        }
    return result
