import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent


def run(*args, graph=ROOT / "services.json"):
    return subprocess.run([sys.executable, str(ROOT / "mapper.py"), "--graph", str(graph), *args, "--json"],
                          capture_output=True, text=True, timeout=5)


class MapperTests(unittest.TestCase):
    def test_real_cli_upstream_and_downstream(self):
        r = run("--service", "cart-api")
        self.assertEqual(r.returncode, 0, r.stderr)
        payload = json.loads(r.stdout)
        self.assertEqual(payload["upstream"]["direct"], ["orders-db", "queue"])
        self.assertEqual(payload["downstream"]["reachable"], ["storefront"])

    def test_transitive_failure_paths_and_unaffected(self):
        r = run("--failed", "orders-db")
        self.assertEqual(r.returncode, 0, r.stderr)
        payload = json.loads(r.stdout)
        affected = {row["service"]: row["route_from_failure"] for row in payload["potentially_affected"]}
        self.assertEqual(affected["storefront"], ["orders-db", "cart-api", "storefront"])
        self.assertEqual(set(affected), {"storefront", "cart-api", "order-worker"})
        self.assertIn("docs", payload["outside_declared_impact"])

    def test_multiple_roots_use_shortest_witness(self):
        r = run("--failed", "orders-db", "--failed", "cart-api")
        self.assertEqual(r.returncode, 0, r.stderr)
        payload = json.loads(r.stdout)
        affected = {row["service"]: row["route_from_failure"] for row in payload["potentially_affected"]}
        self.assertEqual(affected["storefront"], ["cart-api", "storefront"])
        self.assertNotIn("cart-api", affected)

    def test_cycles_terminate_with_precise_groups(self):
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / "graph.json"
            graph.write_text('{"services":{"a":["b"],"b":["a"],"c":["a"],"d":["d"],"x":[]}}')
            r = run("--failed", "b", graph=graph)
            self.assertEqual(r.returncode, 0, r.stderr)
            payload = json.loads(r.stdout)
            self.assertEqual(payload["cycles"], [["a", "b"], ["d"]])
            self.assertEqual([row["service"] for row in payload["potentially_affected"]], ["a", "c"])

    def test_invalid_dependency_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / "graph.json"
            graph.write_text('{"services":{"a":["missing"]}}')
            r = run("--failed", "a", graph=graph)
            self.assertEqual(r.returncode, 2)
            self.assertIn("is not defined", r.stderr)

    def test_unknown_explicit_failure_rejected(self):
        self.assertEqual(run("--failed", "invented").returncode, 2)
