#!/usr/bin/env python3
"""Command-line interface for AppleFabricMonitor."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys

from apple_fabric_monitor import __version__
from apple_fabric_monitor.collectors.ioreg import sample_ioreg
from apple_fabric_monitor.presets import PRESETS_BY_ID, detect_soc
from apple_fabric_monitor.server import DEFAULT_HOST, DEFAULT_PORT, TelemetrySampler, create_server


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="apple-fabric-monitor",
        description="Live Apple Silicon unified memory fabric & roofline telemetry analyzer.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    serve_p = sub.add_parser("serve", help="Start the local telemetry web UI (default)")
    serve_p.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"Bind address (default: {DEFAULT_HOST})",
    )
    serve_p.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"TCP port (default: {DEFAULT_PORT})",
    )
    serve_p.add_argument(
        "--interval",
        type=int,
        default=1000,
        help="Sampling interval in ms (default: 1000)",
    )
    serve_p.add_argument(
        "--powermetrics",
        action="store_true",
        help="Enable privileged powermetrics sampling (requires sudo on macOS)",
    )
    serve_p.add_argument(
        "--chip",
        choices=sorted(PRESETS_BY_ID.keys()),
        default=None,
        help="Override auto-detected Apple Silicon chip preset",
    )

    sample_p = sub.add_parser(
        "sample", help="Print a single afm.sample.v1 JSON telemetry snapshot"
    )
    sample_p.add_argument(
        "--chip",
        choices=sorted(PRESETS_BY_ID.keys()),
        default=None,
        help="Override auto-detected Apple Silicon chip preset",
    )

    sub.add_parser("doctor", help="Check platform, detected SoC, and collector availability")
    return parser


def _cmd_serve(args: argparse.Namespace) -> int:
    server = create_server(
        host=args.host,
        port=args.port,
        interval_ms=args.interval,
        use_powermetrics=args.powermetrics,
        chip_id=args.chip,
    )
    server.sampler.start()
    bound_host, bound_port = server.server_address[:2]
    print(f"AppleFabricMonitor {__version__} listening on http://{bound_host}:{bound_port}")
    if bound_host != "127.0.0.1":
        print("Warning: bound to non-loopback address; telemetry API has no authentication.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        server.shutdown()
        server.server_close()
        server.sampler.stop()
    return 0


def _cmd_sample(args: argparse.Namespace) -> int:
    sampler = TelemetrySampler(chip_id=args.chip)
    print(json.dumps(sampler.collect_once(), indent=2))
    return 0


def _cmd_doctor() -> int:
    preset, raw_brand, matched = detect_soc()
    ioreg_data, ioreg_err = sample_ioreg()
    report = {
        "version": __version__,
        "platform": platform.platform(),
        "system": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "is_root": hasattr(os, "geteuid") and os.geteuid() == 0,
        "soc": {
            "raw_brand": raw_brand,
            "matched": matched,
            "preset": preset.to_dict(),
        },
        "collectors": {
            "ioreg": {
                "binary": shutil.which("ioreg"),
                "ok": ioreg_err is None,
                "error": ioreg_err,
                "sample": ioreg_data,
            },
            "powermetrics": {
                "binary": shutil.which("powermetrics"),
                "requires_root": True,
                "ready": bool(
                    shutil.which("powermetrics")
                    and hasattr(os, "geteuid")
                    and os.geteuid() == 0
                ),
            },
        },
    }
    print(json.dumps(report, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if not args_list or (
        args_list[0].startswith("-")
        and args_list[0] not in ("-h", "--help", "--version")
    ):
        args_list = ["serve", *args_list]

    parser = build_parser()
    args = parser.parse_args(args_list)

    if args.command == "sample":
        return _cmd_sample(args)
    if args.command == "doctor":
        return _cmd_doctor()
    return _cmd_serve(args)


if __name__ == "__main__":
    raise SystemExit(main())
