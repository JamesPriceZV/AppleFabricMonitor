import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from apple_fabric_monitor.cli import build_parser
from apple_fabric_monitor.server import DEFAULT_HOST, create_server, resolve_static_asset


class TestServerSecurityAndAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server(host="127.0.0.1", port=0, interval_ms=500, chip_id="m5_pro")
        cls.port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_default_host_is_loopback(self):
        self.assertEqual(DEFAULT_HOST, "127.0.0.1")
        args = build_parser().parse_args(["serve"])
        self.assertEqual(args.host, "127.0.0.1")
        self.assertEqual(args.port, 8765)

    def test_static_isolation_blocks_python_and_traversal(self):
        self.assertIsNotNone(resolve_static_asset("/"))
        self.assertIsNotNone(resolve_static_asset("/app.js"))
        self.assertIsNone(resolve_static_asset("/../server.py"))
        self.assertIsNone(resolve_static_asset("/server.py"))
        self.assertIsNone(resolve_static_asset("/.env"))

        for blocked in ("/server.py", "/../server.py", "/cli.py", "/nonexistent.txt"):
            with self.assertRaises(HTTPError) as ctx:
                urlopen(self.base_url + blocked)
            self.assertEqual(ctx.exception.code, 404)

    def test_index_and_api_endpoints(self):
        with urlopen(self.base_url + "/") as resp:
            self.assertEqual(resp.status, 200)
            html = resp.read().decode("utf-8")
            self.assertIn("AppleFabricMonitor", html)

        with urlopen(self.base_url + "/api/v1/status") as resp:
            status = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(status["schema"], "afm.sample.v1")
            self.assertEqual(status["soc"]["id"], "m5_pro")

        with urlopen(self.base_url + "/api/v1/sample") as resp:
            sample = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(sample["schema"], "afm.sample.v1")
            self.assertIn("fabric", sample)
            self.assertIn("health", sample)

        with urlopen(self.base_url + "/api/v1/chips") as resp:
            chips = json.loads(resp.read().decode("utf-8"))
            self.assertGreaterEqual(len(chips["chips"]), 10)

        with urlopen(self.base_url + "/api/telemetry") as resp:
            legacy = json.loads(resp.read().decode("utf-8"))
            self.assertIn("provenance", legacy)

        with urlopen(self.base_url + "/api/presets") as resp:
            presets = json.loads(resp.read().decode("utf-8"))
            self.assertIn("m5_pro", presets)

    def test_post_roofline_endpoint(self):
        body = json.dumps({
            "mode": "llm",
            "chip_id": "m5_pro",
            "active_params_b": 8.0,
            "bits": 4,
            "tok_per_sec": 48.0,
            "context_len": 4096,
            "batch_size": 1,
        }).encode("utf-8")
        req = Request(
            self.base_url + "/api/v1/roofline",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["bottleneck"], "memory_bound")
            self.assertEqual(data["provenance"], "derived")


if __name__ == "__main__":
    unittest.main()
